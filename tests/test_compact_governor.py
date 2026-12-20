"""The managed transport must never fall back to a shared inference server."""
from io import BytesIO
import os
import threading
import time
from unittest.mock import Mock

import httpx
import pytest

from modai.core.compact_create import project, validate
from modai.models.base import ModelResponse
from modai.models.compact import MODEL, ready, receive
from modai.models.magnitude import StrataClient
from modai.orchestration.governor import MemoryGovernor, classify
from modai.orchestration.inference_guard import CallGuard
from modai.orchestration.scheduler import InferencePaused, ResourceSnapshot


def snapshot(free=33, swap=0, thermal="nominal"):
    return ResourceSnapshot(free_percent=free, swapout_pages_per_second=swap, thermal=thermal)


def test_hysteresis_and_conservative_window():
    readings = iter([snapshot(), snapshot(swap=6000), snapshot(27), snapshot()])
    record = {}
    gov = MemoryGovernor(record, readings.__next__)
    assert gov.budget(time.monotonic() + 3, 512) == (64, 64)
    assert record["samples"] == 4 and record["peak_swap_pages_s"] == 6000
    assert record["min_free_percent"] == 27
    for ceiling in (0, 12, 512, 1024):
        assert MemoryGovernor({}, snapshot).budget(time.monotonic() + 1, ceiling) == (min(512, ceiling), 128)


@pytest.mark.parametrize("value", [snapshot(12), snapshot(swap=None), snapshot(thermal="critical"),
                                  snapshot(thermal=None), snapshot(thermal="serious"), snapshot(None)])
def test_stop_on_unavailable_or_hard_pressure(value):
    with pytest.raises(InferencePaused):
        classify(value)


def test_resume_only_owned_acknowledged_pause():
    engine = Mock()
    record = {}
    gov = MemoryGovernor(record, snapshot)
    stop = threading.Event()
    engine.pause.return_value = False
    assert not gov.cool(engine, stop, time.monotonic() + 5)
    engine.pause.return_value = True
    assert gov.cool(engine, stop, time.monotonic() + 5)
    engine.resume.assert_called_once()
    assert record["resumes"] == record["holds"] == 1
    stop.set()
    assert not gov.cool(engine, stop, time.monotonic() + 5)
    assert engine.pause.call_count == 2


def test_budget_cannot_extend_the_wall_clock():
    with pytest.raises(InferencePaused):
        MemoryGovernor({}, snapshot).settle(time.monotonic() - 1)
    client = StrataClient(MODEL, 1)
    client.compact = Mock()
    try:
        with pytest.raises(InferencePaused):
            CallGuard(client, snapshot, .02, {}).run(lambda: time.sleep(.07))
        client.compact.abort.assert_called_once()
    finally:
        client.http.close()


@pytest.mark.parametrize("prefix,valid", [(b"", True), (b"window_probe: PLE\nwindow_probe: init ok\n", True),
                                           (b"bogus\n", False), (b"malformed", False)])
def test_startup_requires_complete_private_slot_header(prefix, valid):
    rd, wr = os.pipe()
    with os.fdopen(rd, "rb") as reader, os.fdopen(wr, "wb", buffering=0) as writer:
        writer.write(prefix + b"READY 2048 stop\n")
        assert ready(reader, time.monotonic() + 1) is valid


def test_partial_banner_cannot_block_startup():
    rd, wr = os.pipe()
    with os.fdopen(rd, "rb") as reader, os.fdopen(wr, "wb", buffering=0) as writer:
        writer.write(b"window_probe:")
        assert not ready(reader, time.monotonic() + .03)


def test_pause_keeps_ids_and_checks_prompt_length():
    ack = threading.Event()
    data = b"T 7\nPAUSED\nT 9\nT 248046\nDONE 3 4 1 2 stop\n"
    ids, metrics = receive(BytesIO(data), 4, 3, ack)
    assert ack.is_set() and ids == [7, 9] and metrics["output_tokens"] == 3
    with pytest.raises(InferencePaused):
        receive(BytesIO(data), 5, 3, ack)


@pytest.mark.parametrize("suffix", [b"", b"DONE 1 2 3 4 stop\n", b"T 248046\nDONE 2 2 3 4 length\n",
                                    b"T 248046\nDONE 2 2 nan 4 stop\n", b"T 248046\nT 3\n",
                                    b"T 248320\n", b"T 248044\nDONE 3 2 3 4 stop\n",
                                    b"T 248046\nDONE 2 2 3 4 stop", b"T 248046\nDONE 2 2 ? 4 stop\n"])
def test_partial_or_inconsistent_results_rejected(suffix):
    with pytest.raises(InferencePaused):
        receive(BytesIO(b"T 11\n" + suffix), 2, 5, threading.Event())


def test_private_slot_never_contacts_http():
    def unexpected(req):
        pytest.fail("HTTP traffic")
    client = StrataClient(MODEL, 1, transport=httpx.MockTransport(unexpected))
    client.compact = Mock()
    client.compact.generate.return_value = ("OK", {"completion_tokens": 2})
    try:
        kw = dict(model=MODEL, options={"num_predict": 5}, messages=[{"role": "user", "content": "Hi"}])
        assert client.chat(**kw)["eval_count"] == 2
        with pytest.raises(ValueError):
            client.chat(**kw, tools=[{}])
    finally:
        client.http.close()


def test_single_create_no_overwrite_or_partial_write(tmp_path):
    target = tmp_path / "Demo.py"
    response = ModelResponse(content="```python\nprint(2)\n```")
    assert project(response, tmp_path, target.name)
    call, = response.tool_calls
    assert call.name == "write" and call.arguments == {"path": "Demo.py", "content": "print(2)\n"}
    for invalid in [ModelResponse(content="x", truncated=True), ModelResponse(content="```python\nx"),
                    ModelResponse(content="abc", error_code="error"), ModelResponse(content="x", stop_reason="length")]:
        assert not project(invalid, tmp_path, target.name)
    target.symlink_to(tmp_path / "missing")
    assert not project(ModelResponse(content="x"), tmp_path, target.name)


def test_cli_requires_fresh_offline_solo():
    from orchestrator import build_parser
    args = build_parser().parse_args(["--auto-mode", "--allow-write", "--mode", "solo", "--model", MODEL,
        "--low-memory", "--no-internet", "--no-project-memory", "--trust-project-commands",
        "--strata-lab", "/tmp/trusted", "--compact-create", "Demo.swift", "Create a demo"])
    validate(args)
    assert args.context_size == 2048 and args.cycles == 1
    for key, value in (("mode", "auto"), ("compact_create", "../d.py"), ("research", True),
                       ("fallback_model", "other"), ("trust_project_commands", False), ("strata_lab", ".")):
        prior = getattr(args, key)
        setattr(args, key, value)
        with pytest.raises(ValueError):
            validate(args)
        setattr(args, key, prior)


def test_protected_creation_workflow(tmp_path, monkeypatch):
    """Simulate only transport and host load. Run the actual write, pytest, and delivery."""
    import json
    from pathlib import Path
    import orchestrator
    from modai.models import compact
    from modai.orchestration.durable import git

    tmp_path = tmp_path.resolve()
    repo = tmp_path / "fixture"
    runs = tmp_path / "runs"
    repo.mkdir()
    runs.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(orchestrator, "mac_resource_snapshot", snapshot)
    (repo / "test_check.py").write_text("def test_value():\n    import demo\n    assert demo.value == 21\n")
    git(repo, "init", "-q")
    git(repo, "add", "test_check.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "checks")
    stub = Mock(process=None, governor=MemoryGovernor({}, snapshot))
    stub.active.is_set.return_value = False
    stub.generate.side_effect = [("OK", {}), ("value = 21", {})]
    monkeypatch.setattr(compact, "CompactEngine", lambda *a: stub)
    code = orchestrator.main(["--workspace", str(repo), "--auto-mode", "--allow-write", "--mode", "solo",
        "--model", MODEL, "--low-memory", "--no-internet", "--no-project-memory", "--trust-project-commands",
        "--strata-lab", "/test", "--compact-create", "demo.py", "Create demo.py with value 21."])
    state = json.loads(next(runs.glob("*/state.json")).read_text())
    assert code == 0 and state["status"] == "completed", state.get("final")
    assert stub.generate.call_count == 2 and not (repo / "demo.py").exists()
    assert state["delivery"]["verdict"] == "PASS" and state["changed_paths"] == ["demo.py"]
    git(repo, "apply", "--check", state["patch"])


def test_paused_before_native_delivery_on_cancellation():
    governor = MemoryGovernor({}, snapshot)
    engine = Mock()
    engine.pause.return_value = None
    assert governor.cool(engine, threading.Event(), time.monotonic() + 2)
    engine.resume.assert_not_called()
    assert governor.record["holds"] == 0


def test_malformed_configuration_cannot_supply_command(tmp_path):
    from modai.models.compact import CompactEngine
    lab = tmp_path / "lab"
    lab.mkdir(mode=0o700)
    config = lab / "compact.json"
    for bad in ["{}", "null", '{"args":["-V"]}', '{"args":null}', '{"args":[]}']:
        config.write_text(bad)
        with pytest.raises(ValueError, match="configuration"):
            CompactEngine(lab, {})


def test_native_pause_resume_and_disconnect(tmp_path):
    import select
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    if not shutil.which("c++"):
        pytest.skip("C++17 compiler unavailable")
    lab = Path(__file__).resolve().parents[1] / "scripts/compact"
    source = tmp_path / "probe.cpp"
    source.write_text("""
#include "interrupt.hpp"
#include <chrono>
#include <thread>
int main() {
    modai_solo = true;
    for (int n = 0; n < 2; n++) {
        std::cout << "STEP " << n << std::endl;
        if (n) return 0;
        pollfd channel{0, POLLIN, 0};
        if (::poll(&channel, 1, 5000) <= 0) return 2;
        try { check_stream_stop(); } catch (const StreamStopped&) { return 3; }
    }
}
""")
    binary = tmp_path / "probe"
    flags = []
    if sys.platform == "darwin":
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        flags = ["-isystem", sdk + "/usr/include/c++/v1"]
    subprocess.run(["c++", "-std=c++17", *flags, "-I", lab, source, "-o", binary], check=True, timeout=60)
    for termination in (b"RESUME\n", b"STOP\n", b""):
        with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as child:
            try:
                assert child.stdout.readline() == b"STEP 0\n"
                child.stdin.write(b"PAUSE\n")
                assert select.select([child.stdout], [], [], 5)[0]
                assert child.stdout.readline() == b"PAUSED\n"
                assert not select.select([child.stdout], [], [], .03)[0]
                child.stdin.write(termination)
                child.stdin.close()
                resumed = termination == b"RESUME\n"
                assert child.wait(timeout=5) == (0 if resumed else 3)
                assert child.stdout.read() == (b"STEP 1\n" if resumed else b"")
            finally:
                if child.poll() is None:
                    child.kill()
