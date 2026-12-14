"""A schedule is a resource hint, never permission to omit a check."""
import json
import os
from pathlib import Path

import pytest

from modai.quality import delivery_history as timing


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(timing, "RUNS", tmp_path / "runs")
    monkeypatch.delenv("MODAI_PYTEST_TIMEOUT", raising=False)
    return (tmp_path / "repo").resolve()


def test_schedule_uses_slow_tail_same_workers_and_timeout_lower_bound(project, monkeypatch):
    rows = [[2, 620, "passed"], [1, 890, "passed"], [2, 580, "passed"]]
    assert timing.plan([], 2)["seconds"] == 600
    assert timing.plan(rows, 2)["seconds"] == 811
    assert timing.plan(rows, 1)["seconds"] == 900
    rows.append([2, 600, "timeout"])
    assert timing.plan(rows, 2)["seconds"] == 900
    assert timing.plan(rows, 2)["p90_seconds"] == 620
    assert timing.plan(rows + [[2, 100, "passed"]] * 3, 2)["seconds"] == 811
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "75")
    assert timing.plan(rows, 2)["seconds"] == 75


def test_history_bounded_private_and_recovers_from_bad_data(project):
    for i in range(16):
        rows = timing.samples(project, "guarded", {})
        assert timing.save(project, "guarded", rows, 2, 400 + i, "passed")
    assert len(timing.samples(project, "guarded", {})) == timing.WINDOW
    assert timing.samples(project, "strict", {}) == []
    assert timing.samples(project.parent / "other", "guarded", {}) == []
    path = timing._file(project, "guarded")
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    assert str(project) not in path.read_text(encoding="utf-8")
    path.write_text('[[true, 25, "passed"],[1,NaN,"passed"],[2,8,"failed"],{}]', encoding="utf-8")
    assert timing.samples(project, "guarded", {}) == []
    path.write_text("broken", encoding="utf-8")
    assert not timing.samples(project, "guarded", {})


def test_seed_requires_same_workspace_and_protected_suite(project):
    for i, (root, baseline, error) in enumerate([
        (project, {"a": "1"}, "timed out after 600 seconds"),
        (project, {"a": "1"}, "assertion failed"),
        (project, {"b": "2"}, "timed out after 50 seconds"),
        (project.parent, {"a": "1"}, "timed out after 30 seconds"),
    ]):
        folder = timing.RUNS / str(i)
        folder.mkdir(parents=True)
        state = dict(workspace=str(root), isolated=True, engine="coding-harness", verification={},
                     status="needs_attention", test_baseline=baseline, delivery=dict(
                         verdict="FAIL", pytest_workers=2, timings={"pytest": 600, "pytest_queue": 150},
                         checks=[dict(name="pytest", verdict="FAIL", errors=[error])]))
        (folder / "state.json").write_text(json.dumps(state), encoding="utf-8")
    assert timing.samples(project, "guarded", {"a": "1"}) == [[2, 600, "timeout"]]


def test_pressure_and_user_limits_take_precedence(project, monkeypatch):
    assert timing.plan([], 1, "system pressure", large=True)["seconds"] == 900
    assert timing.plan([], 1, "serial", large=True)["seconds"] == 600
    assert timing.plan([], 1, "memory pressure", large=False)["seconds"] == 600
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "40")
    assert timing.plan([], 1, "memory pressure", large=True)["seconds"] == 40


def test_real_delivery_respects_deadline_and_only_learns_full_suite_durations(project, monkeypatch):
    import subprocess
    import time
    from modai.orchestration.durable import git, isolated_copy, build_patch
    from modai.quality.independent import snapshot
    from modai.quality.delivery import replay

    monkeypatch.setenv("MODAI_DELIVERY_WORKERS", "1")
    project.mkdir()
    git(project, "init", "-q")
    (project / "source.py").write_text("x = 1\n", encoding="utf-8")
    (project / "test_main.py").write_text("def test_x(): pass\n", encoding="utf-8")
    git(project, "add", ".")
    git(project, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "test")
    baseline = snapshot(project, "guarded")
    state = dict(task="Fix source.py", status="completed", verification={"verdict": "PASS"},
                 changed_paths=["source.py"], test_baseline=baseline)
    checkout = isolated_copy(project, project.parent / "run", state)
    (checkout / "source.py").write_text("x = 2\n", encoding="utf-8")
    candidate = build_patch(checkout, state, "guarded")
    timing.save(project, "guarded", [], 1, 620, "passed")
    limits = []

    def check(self, argv, seconds, clean_env):
        assert clean_env
        limits.append(seconds)
        if len(limits) == 1:
            raise subprocess.TimeoutExpired(argv, seconds)
        return {"exit_code": 1, "output": "assertion failed"}

    monkeypatch.setattr("modai.quality.delivery.CodingTools.bash", check)
    result = replay(project, candidate, state, "guarded", trusted=True, deadline=time.monotonic() + 60)
    assert result["pytest_budget"]["seconds"] == 811
    assert 1 <= limits[0] <= 60 and result["verdict"] == "FAIL"
    count = len(timing.samples(project, "guarded", baseline))
    assert replay(project, candidate, state, "guarded", trusted=True)["verdict"] == "FAIL"
    assert len(timing.samples(project, "guarded", baseline)) == count


def test_performance_reports_effective_budget_in_both_languages(project):
    from modai.core.project_history import performance
    from modai.orchestration.scheduler import ResourceSnapshot

    folder = timing.RUNS / "run"
    folder.mkdir(parents=True)
    state = dict(engine="coding-harness", status="completed", verification={"verdict": "PASS"},
                 model="local", workspace=str(project), usage={"local_tokens": 10},
                 delivery={"pytest_budget": dict(effective_seconds=811, p90_seconds=620,
                                                 recent_timeouts=1)})
    (folder / "state.json").write_text(json.dumps(state), encoding="utf-8")
    for language, phrase in [("en", "Last pytest budget"), ("tr", "Son pytest bütçesi")]:
        lines = performance(project, timing.RUNS, ResourceSnapshot(), language)
        assert any(phrase in line and "811 s" in line and "p90 620" in line for line in lines)


def test_dashboard_distinguishes_previous_replays_from_cached_results(project):
    from modai.core.project_history import performance
    from modai.orchestration.scheduler import ResourceSnapshot

    folder = timing.RUNS / "latest"
    folder.mkdir(parents=True)
    state = dict(engine="coding-harness", workspace=str(project), model="local", status="needs_attention",
                 usage={"local_tokens": 8}, verification={"verdict": "FAIL"},
                 delivery=dict(seconds=20.4, verdict="FAIL", pytest_budget={"effective_seconds": 600},
                               pytest_runtime="checked_hash", recalled_diagnostics=["one", "two"]))
    (folder / "state.json").write_text(json.dumps(state), encoding="utf-8")
    for language, label in (("tr", "Son temiz teslim"), ("en", "Last clean delivery")):
        lines = performance(project, timing.RUNS, ResourceSnapshot(), language)
        assert any(f"{label} · FAIL · 20.40 s · checked_hash · 2 " in line for line in lines)
