import hashlib
import json

import pytest

from config import Settings
import orchestrator
from modai.models import pressure_history as history
from modai.orchestration.local_handoff import _identity
from modai.orchestration.scheduler import ResourceSnapshot


@pytest.fixture
def pair(tmp_path, monkeypatch):
    root = tmp_path / "work"
    root.mkdir()
    runs = tmp_path / "runs"
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(orchestrator, "get_workspace", lambda: root)
    monkeypatch.setattr(history, "server_binary", lambda: "local")
    writer = tmp_path / "writer.gguf"
    writer.write_bytes(b"GGUFsmall")
    big, small = "strata:compact", "llamacpp:" + str(writer.resolve())
    task = "Fix test.py"
    cfg = Settings(workspace=str(root), model=big, fallback_model=small, auto_model=True, long_memory=True,
                   trust_project_commands=True, harness_mode="solo", context_size=2048, internet_enabled=False)
    snap = ResourceSnapshot(16*1024**3, 40)
    agent = orchestrator.Orchestrator(cfg, resource_probe=lambda: snap)
    agent.auto_mode = agent.low_memory = True
    monkeypatch.setattr(agent, "model_names", lambda: pytest.fail("unexpected service discovery"))
    plan = agent._model_plan(task, True, quiet=True)
    assert plan["primary"] == big
    for i in range(2):
        run = runs / str(i)
        run.mkdir(parents=True)
        patch = run / "changes.patch"
        patch.write_text("guard")
        checks = [dict(name="pytest", verdict="PASS"), dict(name="test_integrity", verdict="PASS")]
        cause = "active swap pressure: 8192 pages/s during generation"
        old = dict(plan, switched=bool(i))
        old["conditions"] = dict(plan["conditions"], at=plan["conditions"]["at"]-10-i)
        state = dict(engine="coding-harness", model_plan=old, workspace=str(root.resolve()), auto_mode=True,
                     status="completed" if i else "paused", write_allowed=True, isolated=True, mode="solo",
                     offline=True, low_memory=True, long_memory=True, model=small if i else big,
                     inference_readiness=dict(status="paused", reason=cause, model=big))
        if i:
            state.update(local_handoff=dict(status="switched", cause=cause, writer_identity=list(_identity(small))),
                         verification=dict(verdict="PASS", checks=checks), base_commit="base", patch=str(patch),
                         delivery=dict(verdict="PASS", checks=checks, base_commit="base", pytest_counts={"passed": 1},
                                       sha256=hashlib.sha256(patch.read_bytes()).hexdigest()))
        (run / "state.json").write_text(json.dumps(state))
    yield agent, task, big, small, runs, writer
    agent.client.http.close()


def test_select_prior_delivery_and_honor_pin(pair):
    agent, task, big, small, _, _ = pair
    plan = agent._model_plan(task, True, quiet=True)
    assert plan["primary"] == small and not plan["fallback"]
    assert plan["pressure_history"] == dict(model=small, pressure_runs=2, verified_transfers=1)
    assert agent._model_plan("Fix other.py", True, quiet=True)["primary"] == big
    agent.explicit_model = True
    assert agent._model_plan(task, True, quiet=True)["primary"] == big


@pytest.mark.parametrize("fault", ["expiry", "one", "unknown", "healthy", "timeout", "memory_off", "edited",
                                   "wrong_writer", "missing_check", "port", "identity", "new_success",
                                   "integrity", "empty", "skipped"])
def test_evidence_is_conditional(pair, fault):
    agent, task, big, _, runs, writer = pair
    p = runs / "1/state.json"
    state = json.loads(p.read_text())
    if fault == "expiry":
        state["model_plan"]["conditions"]["at"] -= 86500
    if fault == "one":
        (runs / "0/state.json").write_text("{}")
    if fault in ("healthy", "unknown"):
        agent.resource_probe = lambda: ResourceSnapshot(16*1024**3, 65 if fault=="healthy" else None)
    if fault == "timeout":
        state["delivery"]["pytest_timed_out"] = True
    if fault == "memory_off":
        agent.no_project_memory = True
    if fault == "edited":
        (runs / "1/changes.patch").write_text("other")
    if fault == "wrong_writer":
        state["model"] = "other"
    if fault == "missing_check":
        state["verification"]["checks"] = []
    if fault == "integrity":
        state["delivery"]["checks"].pop()
    if fault == "empty":
        state["delivery"]["pytest_counts"]["passed"] = 0
    if fault == "skipped":
        state["verification"]["checks"][0]["verdict"] = "SKIP"
    if fault == "port":
        state["model_plan"]["conditions"]["port"] = "9999"
    if fault == "identity":
        writer.write_bytes(b"GGUFnew writer")
    if fault == "new_success":
        state["model"] = big
        state["model_plan"]["switched"] = False
    p.write_text(json.dumps(state))
    assert agent._model_plan(task, True, quiet=True)["primary"] == big
