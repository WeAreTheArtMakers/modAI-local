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
    if mode == "pressure":
        assert result["retry_skipped"] == "resources"
    if mode == "deadline":
        assert result["retry_skipped"] == "deadline"
    if mode == "twice":
        assert result["first_attempt"]["pytest_timed_out"] and result["pytest_timed_out"]
    if mode == "changed_source":
        assert result["first_attempt"]["pytest_timed_out"] and result["error"]
    if mode == "pressure_after_wait":
        assert result["first_attempt"]["pytest_timed_out"] and not result.get("pytest_workers")


@pytest.mark.parametrize("free,swap,load,ready", [(40, 2, 2, True), (40, 900, 2, False),
                                                   (15, 0, 0, False), (None, 0, 0, False),
                                                   (50, None, 0, False), (60, 0, 30, False)])
def test_headroom_requires_current_telemetry(monkeypatch, free, swap, load, ready):
    monkeypatch.setattr(policy, "mac_resource_snapshot", lambda **kw:
                        ResourceSnapshot(16 * 2**30, free, swapout_pages_per_second=swap))
    monkeypatch.setattr(policy.os, "cpu_count", lambda: 10)
    monkeypatch.setattr(policy.os, "getloadavg", lambda: (load, 0, 0))
    assert policy.ready_for_retry() is ready
