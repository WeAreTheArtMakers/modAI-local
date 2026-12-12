import json
from pathlib import Path
from unittest.mock import Mock

import pytest

import orchestrator
from modai.core.long_memory import LongMemory
from modai.models.base import ModelResponse
from modai.orchestration.durable import git, isolated_copy
from modai.orchestration.patch_search import combine, diagnose
from modai.orchestration.scheduler import ResourceSnapshot, LocalInferenceScheduler, InferencePaused
from modai.orchestration.task_queue import TaskQueue
from modai.orchestration.telemetry import monitor
from modai.quality.edits import split_edits, render, Edit
from modai.quality.independent import snapshot
from scripts.benchmark_bugs import score


@pytest.fixture
def project(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    source = tmp_path / "demo"
    runs = tmp_path / "runs"
    source.mkdir()
    runs.mkdir()
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    git(source, "init", "-q")
    (source / "prices.py").write_text("def add(x,y):\n    return x-y\n\ndef less(x,y):\n    return x+y\n")
    (source / "test_prices.py").write_text(
        "from prices import add,less\ndef test_a(): assert add(5,3)==8\n"
        "def test_b(): assert less(5,3)==2\ndef test_edge(): assert add(3,0)==3\n"
    )
    git(source, "add", ".")
    git(source, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "example")
    return source, runs


@pytest.mark.parametrize("mode", ["function", "line"])
def test_two_repairs_in_one_file(project, mode):
    source, runs = project
    base = (source / "prices.py").read_text()
    for key, old, new in [("a", "x-y", "x+y"), ("b", "x+y", "x-y")]:
        folder = runs / key
        folder.mkdir()
        state = dict(
            engine="coding-harness",
            workspace=str(source),
            task="repair",
            status="needs_attention",
            test_baseline=snapshot(source, "guarded"),
            changed_paths=["prices.py"],
        )
        checkout = isolated_copy(source, folder, state)
        (checkout / "prices.py").write_text(base.replace(old, new))
        (folder / "state.json").write_text(json.dumps(state))
    report = combine(source, runs, ["a", "b"], "guarded", mode=mode)
    assert report["passed"] and len(report["selected"]) == 2
    git(source, "apply", "--check", report["patch"])
    assert not git(source, "status", "--porcelain")


def test_line_boundaries_and_conflicts():
    old = b"def f():\r\n    a=1\r\n    return a\r\n"
    new = b"def f():\r\n    a=2\r\n    return -a\r\n"
    edits = split_edits("x.py", old, new, "line")
    assert len(edits) == 2 and render({"x.py": old}, edits.values())["x.py"] == new
    assert len(split_edits("x.py", old, new, "function")) == 1
    assert render({"x.py": old}, [*edits.values(), Edit("x.py", 1, 3, b"bad")]) is None
    assert render({"x.py": old}, [Edit("x.py", 1, 3, b"bad")]) is None


def test_ochiai_and_test_driven_search(project):
    source, runs = project
    report = diagnose(source, runs, "guarded", True)
    assert report["passed"] and report["trace"]["failures"] == 2
    assert [(s["function"], s["line"]) for s in report["trace"]["sites"]] == [("less", 5), ("add", 2)]
    assert report["trace"]["sites"][1]["score"] < 0.6
    assert not git(source, "status", "--porcelain")
    git(source, "apply", "--check", report["patch"])


def test_memory_keeps_originals_but_filters_outdated_conflicts(project):
    source, runs = project
    db = LongMemory(source, "guarded")
    for i, value in enumerate(
        ["cart@1 timeout 30", "cart@2 timeout 20", "cart@2 timeout 21", "memo old", "memo old"]
    ):
        folder = runs / str(i)
        folder.mkdir()
        (folder / "session.jsonl").write_text(
            json.dumps(dict(type="message", message=dict(role="user", content=value))) + "\n"
        )
        db.sync(folder, verified=True)
    assert db.maintain() == dict(conflict=2, duplicate=1, superseded=1)
    assert not db.search("cart") and len(db.search("memo")) == 1
    assert len(db.search("cart", include_incomplete=True)) == 3
    folder = runs / "new"
    folder.mkdir()
    (folder / "session.jsonl").write_text(
        '{"type":"message","message":{"role":"user","content":"cart@3 timeout 15"}}\n'
    )
    db.sync(folder, verified=True)
    assert [h["excerpt"] for h in db.search("cart")] == ["cart@3 timeout 15"]


def test_heat_pauses_without_calling_model(monkeypatch):
    monkeypatch.setattr("modai.orchestration.telemetry.sample", lambda snap: dict(thermal="critical", time=0))
    state = {}
    runtime = Mock()
    scheduler = LocalInferenceScheduler(runtime, probe=monitor(ResourceSnapshot, state))
    with pytest.raises(InferencePaused, match="thermal"):
        scheduler.generate([], [])
    runtime.generate.assert_not_called()
    assert scheduler.paused_reason and state["resources"]


def test_serious_heat_reduces_output():
    runtime = Mock()
    runtime.generate.return_value = ModelResponse(content="done")
    scheduler = LocalInferenceScheduler(runtime, probe=lambda: ResourceSnapshot(thermal="serious"))
    scheduler.generate([], [], max_output_tokens=4096)
    assert runtime.generate.call_args.kwargs["max_output_tokens"] == 768


def test_unknown_dependency_fails(project):
    source, runs = project
    queue = TaskQueue(source, "guarded", runs)
    with pytest.raises(ValueError, match="earlier"):
        queue.add("Fix prices.py", {}, after="missing")


def test_blind_scoring_requires_location_and_exact_text():
    row = (2, "demo-1", "snippet", 2, "return x+1")
    assert score(row, "2|return x+1")["passed"]
    assert not score(row, "1|return x+1")["passed"]
    assert not score(row, "2|return x+2")["passed"]


def test_auto_mode_is_local_and_scoped(monkeypatch, project):
    source, _ = project

    def run(agent, task, write_allowed, allow_cloud):
        assert agent.auto_mode and agent.isolate and agent.protect_tests and agent.autonomous == 3
        assert agent.settings.long_memory and agent.adaptive and not agent.settings.internet_enabled
        assert write_allowed and not allow_cloud
        return "ok"

    monkeypatch.setattr(orchestrator.Orchestrator, "run_task", run)
    assert (
        orchestrator.main(
            ["--workspace", str(source), "--model", "demo", "--allow-write", "--auto-mode", "fix prices.py"]
        )
        == 0
    )
    assert orchestrator.main(["--auto-mode", "fix prices.py"]) == 1
    assert orchestrator.main(["--auto-mode", "--allow-write", "--low-memory", "--allow-cloud", "x"]) == 1


def test_hybrid_auto_routes_only_with_explicit_permission(monkeypatch, project):
    from config import Settings

    source, _ = project
    monkeypatch.setattr(
        orchestrator,
        "load_settings",
        lambda: Settings(
            workspace=str(source),
            model="demo",
            cloud_enabled=True,
            cloud_provider="openai",
            cloud_model="demo-cloud",
            internet_enabled=False,
        ),
    )
    client = Mock()
    monkeypatch.setattr(orchestrator, "CloudClient", lambda *a: client)

    def run(agent, task, write_allowed, allow_cloud):
        assert agent.hybrid_auto and agent.auto_mode and agent.cloud_client is client
        assert agent.settings.internet_enabled and agent.settings.cloud_enabled
        assert agent.settings.harness_mode == "orchestra" and agent.cloud_budget_handler is None
        assert allow_cloud and write_allowed
        return "ok"

    monkeypatch.setattr(orchestrator.Orchestrator, "run_task", run)
    flags = ["--auto-mode", "--allow-write", "--mode", "orchestra", "--allow-cloud", "research"]
    assert orchestrator.main(flags) == 1
    assert orchestrator.main(["--internet", *flags]) == 0
    client.chat.assert_not_called()


def test_recovery_stages_then_rechecks_and_never_edits_source(project):
    import time

    from modai.orchestration.recovery import search_stage, eligible
    from modai.core.checkpoints import Checkpoints

    source, runs = project
    folder = runs / "one"
    folder.mkdir()
    state = dict(task="Fix prices.py", changed_paths=[], test_baseline=snapshot(source, "guarded"),
                 fault_sites=[{"path":"prices.py"}], cycles_left=1, status="needs_attention",
                 auto_mode=True, isolated=True, write_allowed=True)
    checkout = isolated_copy(source, folder, state)
    deadline = time.monotonic()+600
    assert eligible(state,deadline)
    assert not eligible(dict(state,parent_job={"key":1}),deadline)
    assert not eligible(dict(state,status="paused"),deadline)
    assert not eligible(state,0)
    assert search_stage(source,checkout,runs,folder,state,"guarded",deadline)
    assert state["changed_paths"]==["prices.py"]
    assert "return x+y" in (checkout/"prices.py").read_text().splitlines()[1]
    assert not git(source,"status","--porcelain")
    assert not search_stage(source,checkout,runs,folder,state,"guarded",deadline)
    assert Checkpoints(checkout,folder,"guarded").restore()==["prices.py"]
    assert not git(checkout,"diff","HEAD")


def test_history_links_do_not_record_private_details(project):
    from modai.core.knowledge import Knowledge

    source, runs = project
    state = dict(changed_paths=["prices.py",".env"],fault_sites=[dict(path="prices.py",function="add")],
                 decision_rules=["prices@2 confidential text"],test_baseline=snapshot(source,"guarded"),
                 verification={"checks":[dict(name="pytest",verdict="FAIL",errors=["ValueError: secret"])]})
    Knowledge(LongMemory(source,"guarded")).record("case",state,source,"guarded")
    report=Knowledge(LongMemory(source,"guarded")).query("add prices.py")
    text=json.dumps(report)
    for expected in ("function:prices.py:add","decision:prices@2","error:ValueError","test:test_prices.py"):
        assert expected in text
    for hidden in ("secret","confidential",".env"):
        assert hidden not in text


def test_rollback_refuses_modified_verified_file(project):
    from modai.core.checkpoints import Checkpoints

    source, runs=project
    journal=Checkpoints(source,runs,"guarded")
    journal.verified(["prices.py"])
    target=source/"other.py"
    journal.before_write(target,b"pending")
    target.write_bytes(b"pending")
    (source/"prices.py").write_text("external")
    with pytest.raises(ValueError, match="verified content"):
        journal.restore()
    assert target.read_bytes()==b"pending"
