"""The only retryable event is a real timeout, with all other gates green."""
from __future__ import annotations

import hashlib
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from modai.orchestration.durable import isolated_copy, build_patch, git, export_patch
from modai.orchestration.scheduler import ResourceSnapshot
from modai.quality import delivery, delivery_retry as policy, delivery_history
from modai.quality.independent import snapshot


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(delivery_history, "RUNS", tmp_path / "history")
    monkeypatch.setattr(policy, "time", SimpleNamespace(sleep=lambda _: None, monotonic=time.monotonic))
    monkeypatch.setattr(policy, "ready_for_retry", lambda: True)
    monkeypatch.delenv("MODAI_DELIVERY_RETRY", raising=False)
    monkeypatch.setenv("MODAI_DELIVERY_WORKERS", "1")
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k nonexistent")
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "30")
    root = tmp_path.resolve() / "source"
    root.mkdir()
    (root / "logic.py").write_text("number = 1\n", encoding="utf-8")
    (root / "test_logic.py").write_text(
        "from logic import number\ndef test_correct(): assert number == 2\ndef test_other(): assert True\n",
        encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "test")
    state = dict(status="completed", task="Fix logic.py", isolated=True, auto_mode=True,
                 verification=dict(verdict="PASS"), changed_paths=["logic.py"],
                 test_baseline=snapshot(root, "guarded"))
    dest = root.parent / "run"
    checkout = isolated_copy(root, dest, state)
    (checkout / "logic.py").write_text("number = 2\n", encoding="utf-8")
    patch = build_patch(checkout, state, "guarded")
    return root, patch, state, "guarded"


def test_timeout_retries_same_patch_in_fresh_copy_and_exports_only_after_pass(sample, monkeypatch):
    root, patch, state, profile = sample
    script = delivery.CodingTools.bash
    workspaces, observed = [], []

    def timed_once(self, argv, timeout, **kw):
        workspaces.append(self.workspace)
        assert kw["clean_env"]
        if len(workspaces) == 1:
            (self.workspace / "ignored.tmp").write_text("leftover", encoding="utf-8")
            raise subprocess.TimeoutExpired(argv, timeout)
        assert not (self.workspace / "ignored.tmp").exists()
        return script(self, argv, timeout, **kw)

    monkeypatch.setattr(delivery.CodingTools, "bash", timed_once)
    result = policy.auto_replay(*sample, trusted=True, checkpoint=observed.append)
    assert result["verdict"] == "PASS" and result["recovered_from_timeout"]
    assert result["pytest_counts"] == {"passed": 2}
    assert result["first_attempt"] == observed[0] and observed[0]["verdict"] == "FAIL"
    assert observed[0]["sha256"] == result["sha256"] == hashlib.sha256(patch).hexdigest()
    assert len(set(workspaces)) == 2 and not any(p.exists() for p in workspaces)
    assert result["total_seconds"] >= result["seconds"]
    state["delivery"] = result
    checkout = Path(state["checkout"])
    saved = export_patch(checkout, checkout.parent, state, profile)
    assert saved.read_bytes() == patch
    assert not git(root, "status", "--porcelain")


@pytest.mark.parametrize("mode,expected", [("twice", 2), ("pressure", 1), ("deadline", 1), ("off", 1),
                                           ("ordinary", 1), ("assertion", 1), ("worker", 1),
                                           ("tamper", 1), ("other_command", 1), ("changed_source", 1),
                                           ("pressure_after_wait", 1)])
def test_no_unbounded_or_concealed_retries(sample, monkeypatch, mode, expected):
    calls = []
    root, patch, state, _ = sample
    if mode == "off":
        monkeypatch.setenv("MODAI_DELIVERY_RETRY", "0")
    if mode == "ordinary":
        state["auto_mode"] = False
    if mode == "pressure":
        monkeypatch.setattr(policy, "ready_for_retry", lambda: False)
    if mode == "pressure_after_wait":
        monkeypatch.setattr(policy, "ready_for_retry", iter([True, False]).__next__)
    if mode == "other_command":
        monkeypatch.setattr(delivery, "discover_commands", lambda *a, **k: [
            ("pytest", [sys.executable, "-m", "pytest", "-q"]), ("go test", ["go", "test", "./..."])])

    def attempt(self, argv, timeout, **kwargs):
        calls.append(argv)
        if mode in {"assertion", "worker"}:
            return {"exit_code": 1 if mode == "assertion" else -9, "output": "timed out after 30 seconds"}
        if mode == "tamper":
            (self.workspace / "test_logic.py").write_text("", encoding="utf-8")
        raise subprocess.TimeoutExpired(argv, timeout)

    def changed(_):
        if mode == "changed_source":
            (root / "dirty").touch()

    monkeypatch.setattr(delivery.CodingTools, "bash", attempt)
    result = policy.auto_replay(*sample, trusted=True, checkpoint=changed,
                                deadline=time.monotonic() + 20 if mode == "deadline" else None)
    assert len(calls) == expected and result["verdict"] == "FAIL"
    assert not result.get("recovered_from_timeout")
    if mode in {"pressure", "pressure_after_wait"}:
        assert result["retry_skipped"] == "resources"
        assert result["pytest_timed_out"] and not result.get("first_attempt")
    if mode == "deadline":
        assert result["retry_skipped"] == "deadline"
    if mode == "twice":
        assert result["first_attempt"]["pytest_timed_out"] and result["pytest_timed_out"]
    if mode == "changed_source":
        assert result["first_attempt"]["pytest_timed_out"] and result["error"]


def test_manual_recheck_does_not_confuse_failure_text_with_timeout(sample, monkeypatch):
    import json

    root, patch, state, profile = sample
    run = Path(state["checkout"]).parent
    monkeypatch.setattr(delivery.CodingTools, "bash", lambda *a, **kw:
                        {"exit_code": 1, "output": "assertion failed: timed out after 30 seconds"})
    failed = policy.auto_replay(*sample, trusted=True)
    assert failed["pytest_timed_out"] is False
    state.update(status="needs_attention", phase="delivery_failed", delivery=failed,
                 workspace=str(root), verification={"checks": [{"name": "pytest", "verdict": "PASS"}]})
    (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError, match="timeout"):
        delivery.recheck(root, run, profile, trusted=True)


@pytest.mark.parametrize("setting,expected", [("adaptive", 2), ("3", 3)])
def test_recheck_resamples_and_limits_automatic_parallelism(sample, monkeypatch, setting, expected):
    monkeypatch.setenv("MODAI_DELIVERY_WORKERS", setting)
    sizes = iter([(1, "system pressure"), (3, "loadfile")])
    monkeypatch.setattr(delivery, "delivery_workers", lambda *a: next(sizes))
    commands = []

    def attempt(self, argv, timeout, **kwargs):
        commands.append(argv)
        if len(commands) == 1:
            raise subprocess.TimeoutExpired(argv, timeout)
        return {"exit_code": 0, "output": "2 passed in 0.12s"}

    monkeypatch.setattr(delivery.CodingTools, "bash", attempt)
    result = policy.auto_replay(*sample, trusted=True)
    assert result["first_attempt"]["pytest_workers"] == 1 and "-n" not in commands[0]
    assert result["pytest_workers"] == expected and result["recovered_from_timeout"]
    assert commands[1] == [*commands[0], "-n", str(expected), "--dist=loadfile", "--max-worker-restart=0"]


@pytest.mark.parametrize("free,swap,load,ready", [(40, 2, 2, True), (40, 900, 2, False),
                                                   (15, 0, 0, False), (None, 0, 0, False),
                                                   (50, None, 0, False), (60, 0, 30, False)])
def test_headroom_requires_current_telemetry(monkeypatch, free, swap, load, ready):
    monkeypatch.setattr(policy, "mac_resource_snapshot", lambda **kw:
                        ResourceSnapshot(16 * 2**30, free, swapout_pages_per_second=swap))
    monkeypatch.setattr(policy.os, "cpu_count", lambda: 10)
    monkeypatch.setattr(policy.os, "getloadavg", lambda: (load, 0, 0))
    assert policy.ready_for_retry() is ready


def preserved(sample):
    import json
    from modai.quality.resume_delivery import pin

    root, patch, state, profile = sample
    path = Path(state["checkout"]).parent
    state.update(engine="coding-harness", workspace=str(root), write_allowed=True,
                 verification=dict(verdict="PASS", checks=[dict(name="pytest", verdict="PASS")]),
                 model="offline", phase="delivery_pending", status="paused")
    pin(state, patch, profile)
    (path / "state.json").write_text(json.dumps(state))
    return path


def test_restart_without_model_replays_frozen_candidate(sample):
    import json
    from modai.quality.resume_delivery import recover

    root, patch, state, profile = sample
    path = preserved(sample)
    result = recover(root, path, profile, trusted=True)
    assert result["recovered"] and result["pytest_counts"] == {"passed": 2}
    assert (path / "changes.patch").read_bytes() == patch
    saved = json.loads((path / "state.json").read_text())
    assert saved["status"] == "completed" and saved["delivery"]["verdict"] == "PASS"
    assert not git(root, "status", "--porcelain")
    with pytest.raises(ValueError):
        recover(root, path, profile, trusted=True)


def test_recovery_rejects_modified_untrusted_or_mismatched_run(sample):
    from modai.quality.resume_delivery import recover

    root, patch, state, profile = sample
    path = preserved(sample)
    before = (path / "state.json").read_bytes()
    for project, trusted, scope in [(root, False, profile), (root.parent, True, profile), (root, True, "strict")]:
        with pytest.raises(ValueError):
            recover(project, path, scope, trusted=trusted)
    (path / "checkout/logic.py").write_text("number = 3\n")
    with pytest.raises(ValueError, match="fingerprint"):
        recover(root, path, profile, trusted=True)
    assert not (path / "changes.patch").exists() and (path / "state.json").read_bytes() == before


def test_recovery_records_new_failure_without_losing_checkpoint(sample, monkeypatch):
    from modai.quality import resume_delivery

    root, patch, state, profile = sample
    path = preserved(sample)
    before = (path / "state.json").read_bytes()
    monkeypatch.setattr(resume_delivery, "replay", lambda *a, **kw: {"verdict": "FAIL"})
    assert resume_delivery.recover(root, path, profile, trusted=True)["verdict"] == "FAIL"
    assert (path / "recovery-report.json").is_file()
    assert not (path / "changes.patch").exists() and (path / "state.json").read_bytes() == before


def test_resuming_delivery_does_not_start_any_model(sample, monkeypatch):
    import json
    import orchestrator
    from config import Settings

    root, patch, state, profile = sample
    folder = preserved(sample)
    monkeypatch.setattr(orchestrator, "RUNS", folder.parent)
    monkeypatch.setattr(orchestrator, "load_settings", lambda: Settings(workspace=str(root), internet_enabled=False))

    def unexpected(*a, **kw):
        raise AssertionError("A new coding attempt was started")

    monkeypatch.setattr(orchestrator.Orchestrator, "_execute_attempt", unexpected)
    assert orchestrator.main(["--overnight", "--resume-automatically", "--allow-write",
                              "--trust-project-commands", "--resume", folder.name]) == 0
    assert (folder / "changes.patch").read_bytes() == patch
    saved = json.loads((folder / "state.json").read_bytes())
    assert saved["delivery_recovery"]["phase"] == "delivery_pending"


def test_timeout_from_prior_version_recovers_from_clean_source(sample):
    import json
    from modai.quality.resume_delivery import recover

    root, patch, state, profile = sample
    folder = preserved(sample)
    state.pop("delivery_ticket")
    state.update(phase="delivery_failed", status="needs_attention",
                 delivery=dict(verdict="FAIL", pytest_timed_out=True, base_commit=state["base_commit"],
                               sha256=hashlib.sha256(patch).hexdigest(), checks=[dict(name="pytest", verdict="FAIL")]))
    state["verification"]["verdict"] = "FAIL"
    state["verification"]["checks"].append(dict(name="delivery", verdict="FAIL"))
    (folder / "state.json").write_text(json.dumps(state))
    report = recover(root, folder, profile, trusted=True)
    assert report["recovered"] and (folder / "changes.patch").read_bytes() == patch
    saved = json.loads((folder / "state.json").read_bytes())
    assert saved["delivery_recovery"]["previous"]["pytest_timed_out"]
    assert saved["verification"]["verdict"] == "PASS"
