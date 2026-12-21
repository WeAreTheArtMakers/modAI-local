"""Host-independent checks for the serial planner and native retention contract."""
from pathlib import Path
import os
import sys
import shutil
import subprocess
import time
from types import SimpleNamespace

import pytest

from modai.models.base import ModelResponse
from modai.models.experience import ProjectExperience
from modai.models.llamacpp import LlamaCppClient
from modai.orchestration import rotation
from modai.orchestration.scheduler import InferencePaused


@pytest.mark.parametrize("reply, expected", [
    (ModelResponse(content="a\n"), "A"),
    (ModelResponse(content="A", truncated=True), None),
    (ModelResponse(content="B", stop_reason="length"), None),
    (ModelResponse(content="D", tool_calls=[object()]), None),
    (ModelResponse(content="A\nwrite files"), None),
    (ModelResponse(content="C", error_code="bad"), None),
])
def test_planner_output_is_a_choice_only(reply, expected):
    assert rotation.choice(reply) == expected


def test_two_models_must_be_distinct(tmp_path):
    first = tmp_path / "a.gguf"
    first.write_bytes(b"GGUF")
    other = tmp_path / "b.gguf"
    other.hardlink_to(first)
    with pytest.raises(ValueError, match="distinct"):
        rotation.request_for(str(first), str(other), 90, False, "auto")


@pytest.mark.parametrize("pause", [True, False])
def test_planner_closed_before_handoff(tmp_path, pause, monkeypatch):
    calls = []
    model = tmp_path / "writer.gguf"
    model.write_bytes(b"GGUF")
    writer = LlamaCppClient("llamacpp:" + str(model), 60, 2048)
    request = dict(model="llamacpp:planner", writer=writer.model, seconds=120, cache_mib="auto", predictive=True)
    monkeypatch.setattr(rotation, "configure_ssd", lambda *a: (dict(expert_cache_mib=128), "", 42))
    def admission(*args, **options):
        assert options["eco"] and options["continuous"]
        calls.append("admit")
        return 1
    monkeypatch.setattr(rotation, "wait_for_room", admission)
    monkeypatch.setattr(LlamaCppClient, "close", lambda self: calls.append("close " + self.model))
    def generate(self, messages, tools, **kw):
        assert not tools
        calls.append("plan")
        if pause:
            raise InferencePaused("busy")
        return ModelResponse(content="A")
    monkeypatch.setattr(rotation.LocalInferenceScheduler, "generate", generate)
    state = dict(offline=True, isolated=True, mode="solo", auto_mode=True, task="fix",
                 model=writer.model, planner_request=request)
    harness = SimpleNamespace(_record_usage=lambda *a: calls.append("usage"))
    rotation.handoff(state, harness, writer, time.monotonic()+500, lambda s: None)
    assert calls[:4] == ["close " + writer.model, "admit", "plan", "close llamacpp:planner"]
    assert state["rotation"]["released"]
    if pause:
        assert calls[-1] == "admit" and not hasattr(harness, "rotation_hint")
    else:
        assert harness.rotation_hint == rotation.STRATEGIES["A"]
    rotation.handoff(state, harness, writer, time.monotonic()+500, lambda s: None)
    assert calls.count("plan") == 1
    state["cloud_allowed"] = True
    with pytest.raises(ValueError):
        rotation.handoff(state, harness, writer, time.monotonic()+500, lambda s: None)


def test_missing_or_corrupt_native_marker_never_counts_as_active(tmp_path):
    client = LlamaCppClient("llamacpp:foo", 60, 2048)
    client._directory = SimpleNamespace(name=tmp_path)
    client.predictive = True
    file = tmp_path / "modai-routes"
    for content in ("MPC2 1 2 2 0 0", "MPC1 64 100 101 2 2", "MPC1 -1", "MPC1 2 4 1 0 9"):
        file.write_text(content)
        client.read_prediction()
        assert not client.prediction["active"]
    file.write_text("MPC1 64 256 98 45 21 4")
    client.read_prediction()
    assert client.prediction["matches"] == 21 and client.prediction["active"]


def test_predictor_learns_recurrent_followers_without_pinning(tmp_path):
    compiler = shutil.which("c++")
    if not compiler:
        pytest.skip("native compiler unavailable")
    source = tmp_path / "policy.cpp"
    source.write_text('''#include <atomic>
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <vector>
#include "retention.h"
int main() {
    modai_predictor p;
    p.init(2, 10);
    assert(p.factor(1) == 1);
    for (int i=0; i<16; i++) p.learn(0, {1,3}, 1, 1);
    assert(p.factor(1) < 1 && p.factor(3) > 0 && p.factor(3)<1);
    assert(p.factor(11)==1);
    int32_t slots[10] = {};
    slots[3] = 4;
    assert(p.ahead(0, slots, 4)==3);
    assert(p.ahead(0, slots, 5)==-1);
    p.learn(0, {1,3}, 1, 2);
    assert(p.factor(1)==1);
    // The previous leading route no longer predicts the next one.
    // A missing member of a learned pair still earns a single read hint.
    for (int i=0; i<16; i++) {
        p.learn(1, {2,3}, 1, 1);
        p.learn(1, {2}, 1, 1);
    }
    assert(p.scores[1]>=12 && p.suggested[1]==3 && p.ahead(1,slots,4)==3);
    p.learn(1, {2,3}, 1, 3);
    assert(p.ahead(1,slots,4)==-1 && p.factor(13)==1);
    p.learn(-1, {4}, 1, 1);
    p.learn(1, {22}, 1, 1);
    assert(p.factor(-1)==1 && p.factor(100)==1);
    assert(p.window(1)==1);
    for (int i=0; i<12; i++) p.learn(1, {1,4}, 0, 1);
    assert(p.window(1)==8 && p.window(0)==1 && p.factor(14)<0.1);
    for (int i=0; i<16; i++) p.learn(1, {7,8}, 2, 1);
    assert(p.window(1)==1 && p.factor(14)==1);
}
''')
    includes = Path(__file__).resolve().parents[1]/"scripts"/"predictive"
    env = os.environ.copy()
    if sys.platform == "darwin":
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        env.update(SDKROOT=sdk, CPLUS_INCLUDE_PATH=sdk+"/usr/include/c++/v1")
    subprocess.run([compiler, "-std=c++17", "-I", str(includes), str(source), "-o", "policy"],
                   cwd=tmp_path, env=env, check=True)
    subprocess.run([str(tmp_path/"policy")], cwd=tmp_path, env={"MODAI_MOE_PREDICT": "1"}, check=True)
    assert (tmp_path / "modai-routes").read_text().startswith("MPC1 ")


@pytest.mark.parametrize("match,expected", [(True, "z"), (False, "a")])
def test_same_host_resource_costs_break_verified_ties_only(match, expected):
    hardware = ["Darwin", "arm64", 10, 2**34]
    scoring = ProjectExperience("fix orders.py", ["a","z"], hardware=hardware)
    for name, reads in [("a", 100), ("z", 25)]:
        for _ in range(2):
            scoring.observe(dict(model=name, isolated=True, auto_mode=True, status="completed",
                                 verification={"verdict":"PASS"}, delivery={"seconds":1}, elapsed_seconds=5,
                                 hardware=hardware if match or name=="z" else None,
                                 inference_guard={"child_read_bytes": reads}), ["orders.py"])
    assert scoring.decision()["selected"] == expected


def test_large_pre_delivery_budget_keeps_explicit_timeout_and_deadline(monkeypatch, tmp_path):
    from modai.quality import project, pytest_policy
    monkeypatch.delenv("MODAI_PYTEST_TIMEOUT", raising=False)
    monkeypatch.setattr(project, "discover_commands", lambda root: [("pytest", ["pytest", "-q"])])
    timeouts = []
    def capture(argv, limit):
        timeouts.append(limit)
        return {"exit_code": 0}
    verifier = project.ProjectVerifier(tmp_path, "fix", capture)
    verifier._command_checks()
    verifier.large_auto_suite = True
    verifier._command_checks(priority=["tests/test_unit.py::test_first"])
    verifier._command_checks(pytest_node="tests/test_unit.py::test_first")
    monkeypatch.setattr(pytest_policy.time, "monotonic", lambda: 100)
    verifier.pytest_deadline = 820
    verifier._command_checks()
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "60")
    verifier._command_checks()
    assert timeouts == [600, 600, 900, 600, 720, 60]


def test_interrupted_post_plan_wait_is_rechecked_without_replanning(tmp_path, monkeypatch):
    path = tmp_path / "writer.gguf"
    path.write_bytes(b"GGUF")
    client = LlamaCppClient("llamacpp:" + str(path), 60, 2048)
    state = dict(offline=True, isolated=True, mode="solo", auto_mode=True,
                 model=client.model, planner_request={"writer": client.model},
                 rotation={"status":"paused", "released":True})
    samples = []
    def capacity(deadline, **options):
        assert options["eco"] and options["continuous"]
        samples.append(options["size"])
        if len(samples) == 1:
            raise InferencePaused("busy")
        return 3
    monkeypatch.setattr(rotation, "wait_for_room", capacity)
    with pytest.raises(InferencePaused):
        rotation.handoff(state, object(), client, time.monotonic()+200, lambda s: None)
    assert "writer_wait_s" not in state["rotation"]
    rotation.handoff(state, object(), client, time.monotonic()+200, lambda s: None)
    assert samples == [4,4] and state["rotation"]["writer_wait_s"] == 3
