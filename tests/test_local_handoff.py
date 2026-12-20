from dataclasses import replace
import time
from types import SimpleNamespace

import pytest

from modai.orchestration import local_handoff as handoff
from modai.orchestration.scheduler import ResourceSnapshot


@pytest.fixture
def attempt(tmp_path, monkeypatch):
    primary = "strata:large"
    path = tmp_path / "writer.gguf"
    path.write_bytes(b"GGUFdemo")
    target = "llamacpp:" + str(path)
    monkeypatch.setattr(handoff, "server_binary", lambda: "local")
    monkeypatch.setattr(handoff, "_unchanged", lambda root, base: base == "initial")
    config = SimpleNamespace(trust_project_commands=True, fallback_model=target, internet_enabled=False)
    state = dict(model=primary, mode="solo", offline=True, isolated=True, low_memory=True,
                 auto_mode=True, write_allowed=True, base_commit="initial", status="paused",
                 verification=dict(verdict="MISSING", checks=[]), cycles_left=1, usage={"local_tokens": 91},
                 task="keep me", model_plan=dict(primary=primary, fallback=target, switched=False),
                 inference_readiness=dict(model=primary, status="paused", phase="generate",
                                          reason="active swap pressure: 5000 pages/s during generation"))
    quiet = ResourceSnapshot(total_bytes=16*1024**3, free_percent=42, swapout_pages_per_second=0, thermal="nominal")

    def run(probe=lambda: quiet, clean=True):
        return handoff.switch(state, tmp_path, config, probe, time.monotonic()+30,
                              clean_session=clean, sleep=lambda _: None)

    return state, config, quiet, run, path


@pytest.mark.parametrize("gate", ["swap", "unavailable", "coding"])
def test_one_local_transition_after_three_consecutive_samples(attempt, gate):
    state, config, quiet, run, _ = attempt
    if gate == "coding":
        state["inference_readiness"] = dict(model=state["model"], status="ready")
        state["inference_guard"] = dict(reason="active swap pressure: 5000 pages/s during generation")
    elif gate == "unavailable":
        state["inference_readiness"]["reason"] = "Strata generation unavailable"
    samples = iter([quiet, quiet, replace(quiet, swapout_pages_per_second=64), quiet, quiet, quiet])
    assert run(lambda: next(samples))
    assert state["model"] == config.fallback_model
    assert state["local_handoff"]["samples"] == 6
    assert state["cycles_left"] == 0 and state["cycles_used"] == 1 and state["context_cap"] == 2048
    assert state["task"] == "keep me" and state["usage"]["local_tokens"] == 91
    assert not run()


@pytest.mark.parametrize("change", [
    dict(offline=False), dict(isolated=False), dict(write_allowed=False), dict(auto_mode=False),
    dict(low_memory=False), dict(base_commit="changed"), dict(changed_paths=["main.py"]),
    dict(mode="orchestra"), dict(verification={"verdict": "FAIL"}), dict(cloud_allowed=True),
    dict(cycles_left=0), dict(expires_at=1), dict(research=True), dict(staged={}), dict(parent_job="x"),
])
def test_no_switch_outside_contract(attempt, change):
    state, _, _, run, _ = attempt
    state.update(change)
    assert not run()
    assert state["model"] == "strata:large"


@pytest.mark.parametrize("change", [
    dict(thermal=None), dict(thermal="serious"), dict(free_percent=None), dict(free_percent=12),
    dict(swapout_pages_per_second=4500), dict(swapout_pages_per_second=None), dict(total_bytes=None),
])
def test_fail_closed_on_unknown_or_busy_host(attempt, change):
    state, _, quiet, run, _ = attempt
    assert not run(lambda: replace(quiet, **change))
    assert state["cycles_left"] == 1 and state["status"] == "paused"


def test_not_authorized_or_not_clean(attempt):
    state, config, _, run, _ = attempt
    assert not run(clean=False)
    config.fallback_model = ""
    assert not run()
    config.fallback_model = state["model_plan"]["fallback"]
    for reason in ("thermal pressure", "cancelled", "readiness deadline", "ValueError"):
        state["inference_readiness"]["reason"] = reason
        assert not run()


def test_no_replaced_model_or_dirty_checkout(attempt, monkeypatch):
    state, _, quiet, run, path = attempt
    def swap():
        path.write_bytes(b"GGUFreplaced")
        return quiet
    assert not run(swap)
    order = iter([True, False])
    monkeypatch.setattr(handoff, "_unchanged", lambda root, base: next(order))
    assert not run()
    assert state["cycles_left"] == 1


@pytest.mark.parametrize("fault", [None, "dirty", "no_cycle", "test_timeout", "edited_tests", "no_evidence",
                                   "deadline", "no_rollback", "wrong_tool", "extra_failure"])
def test_only_retry_after_verified_rollback(attempt, fault):
    state, _, _, run, path = attempt
    assert run()
    checks = [dict(name="pytest", verdict="FAIL"), dict(name="test_integrity", verdict="PASS")]
    state.update(status="needs_attention", cycles_left=1, long_memory=True, patch_memory={"learned": 1},
                 metrics=dict(compact_insertion=True), rollback=dict(restored=["x.py"], failed_checks=dict(checks=checks)))
    if fault == "dirty":
        state["base_commit"] = "different"
    if fault == "no_cycle":
        state["cycles_left"] = 0
    if fault == "test_timeout":
        checks[0]["verdict"] = "TIMEOUT"
    if fault == "edited_tests":
        checks[1]["verdict"] = "FAIL"
    if fault == "no_evidence":
        state["patch_memory"].clear()
    if fault == "wrong_tool":
        state["metrics"].clear()
    if fault == "no_rollback":
        state["rollback"].clear()
    if fault == "extra_failure":
        checks.append(dict(name="python_quality", verdict="FAIL"))
    deadline = time.monotonic() + (-1 if fault == "deadline" else 30)
    assert handoff.retry_guard(state, path.parent, deadline) == (fault is None)
    if not fault:
        assert state["cycles_left"] == 0 and state["phase"] == "retry_insertion"
        state.update(status="needs_attention", cycles_left=1, metrics=dict(compact_insertion=True))
        assert not handoff.retry_guard(state, path.parent, deadline)
