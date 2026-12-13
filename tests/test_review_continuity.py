"""Regression and integration checks for resumable, model-independent review."""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from modai.core.graph import index_scope, project_graph
from modai.core.harness import CodingHarness
from modai.core.long_memory import LongMemory
from modai.core.project_history import _notes_path
from modai.core.repair_memory import hint, remember, signature
from modai.core.review_repair import expression_span, propose
from modai.models.base import ModelResponse
from modai.models.fake import ScriptedRuntime
from modai.orchestration.durable import build_patch, continuation, export_patch, git, isolated_copy
from modai.quality.delivery import replay as deliver
from modai.quality.independent import snapshot
from modai.quality.review import discover, replay
from modai.quality.review_progress import Scan, read_cursor


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "repo"
    root.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path.resolve() / "private")
    for key in ("PYTEST_ADDOPTS", "MODAI_PYTEST_TIMEOUT", "MODAI_REVIEW_MAX_TESTS"):
        monkeypatch.delenv(key, raising=False)
    git(root, "init", "-q")
    (root / "calc.py").write_text('def add(n):\n    return n + "2"\n', encoding="utf-8")
    (root / "test_calc.py").write_text(
        "from calc import add\ndef test_first(): pass\ndef test_second(): pass\n"
        "def test_third(): assert add(1) == 3\n", encoding="utf-8"
    )
    commit(root)
    return root


def commit(root):
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")


def scan(root):
    progress = {}
    problem = discover(root, snapshot(root, "guarded"), "guarded", trusted=True, project=root, progress=progress)
    return problem, progress


def test_resume_keeps_first_unfinished_case_and_replays_in_full(repo, monkeypatch):
    monkeypatch.setenv("MODAI_REVIEW_MAX_TESTS", "1")
    for start in (0, 1):
        case, stats = scan(repo)
        assert case is None
        assert stats == dict(start=start, done=start + 1, total=3, partial=True, timed_out=False)
    case, stats = scan(repo)
    assert stats["start"] == stats["done"] == 2 and not stats["partial"]
    assert case["node"] == "test_calc.py::test_third"
    assert replay(repo, snapshot(repo, "guarded"), case, trusted=True).verdict == "FAIL"
    assert not git(repo, "status", "--porcelain")
    saved = _notes_path(repo).with_suffix(".guarded.scan.json")
    assert "test_calc" not in saved.read_text(encoding="utf-8")
    assert saved.stat().st_mode & 0o777 == 0o600


def test_progress_restarts_on_changed_selection_and_commit(repo, monkeypatch):
    monkeypatch.setenv("MODAI_REVIEW_MAX_TESTS", "1")
    assert scan(repo)[1]["done"] == 1
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k 'first or second'")
    stats = scan(repo)[1]
    assert stats["start"] == 0 and stats["total"] == 2
    (repo / "new.txt").write_text("new revision", encoding="utf-8")
    commit(repo)
    assert scan(repo)[1]["start"] == 0
    assert not scan(repo)[1]["partial"]
    assert scan(repo)[1]["start"] == 0


def test_cursor_restarts_for_reordered_cases_and_invalid_file(tmp_path):
    path = tmp_path / "progress.json"
    items = [SimpleNamespace(nodeid=x) for x in ["A", "B", "C"]]
    first = Scan(path, "scope", 0)
    first.select(items)
    first.done = 1
    first.save()
    assert Scan(path, "scope", 0).select(items) == 1
    assert Scan(path, "scope", 0).select(items[::-1]) == 0
    path.write_text("{", encoding="utf-8")
    assert read_cursor(path, "scope") == {}
    assert Scan(path, "other", 0).select(items) == 0


def test_timeout_resumes_inflight_test(repo, monkeypatch):
    (repo / "test_calc.py").write_text(
        "import time, os\nfrom calc import add\ndef test_ok(): pass\n"
        "def test_late():\n    if os.getenv('MODAI_TEST_WAIT'): time.sleep(20)\n"
        "    assert add(3) == 5\n", encoding="utf-8")
    commit(repo)
    monkeypatch.setenv("MODAI_TEST_WAIT", "1")
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "5")
    case, stats = scan(repo)
    assert not case and stats["timed_out"] and stats["done"] == 1
    monkeypatch.delenv("MODAI_TEST_WAIT")
    monkeypatch.delenv("MODAI_PYTEST_TIMEOUT")
    case, stats = scan(repo)
    assert stats["start"] == 1 and case["node"].endswith("::test_late")


def test_timeout_before_collection_does_not_reuse_old_progress(repo, monkeypatch):
    monkeypatch.setenv("MODAI_REVIEW_MAX_TESTS", "1")
    assert scan(repo)[1]["done"] == 1
    with patch("modai.quality.review._run", side_effect=subprocess.TimeoutExpired("pytest", 5)):
        case, stats = scan(repo)
    assert case is None and stats["timed_out"] and stats["done"] == 0
    assert scan(repo)[1]["start"] == 1


def test_teardown_error_never_advances_past_unfinished_case(repo):
    (repo / "test_calc.py").write_text(
        "import pytest\n@pytest.fixture\ndef broken():\n    yield\n    raise RuntimeError()\n"
        "def test_ok(): pass\ndef test_error(broken): pass\ndef test_last(): pass\n", encoding="utf-8")
    commit(repo)
    case, stats = scan(repo)
    assert case is None and stats["partial"] and stats["done"] == 1
    assert scan(repo)[1] == {**stats, "start": 1}


def test_auto_continuation_needs_time_progress_and_budget(repo):
    state = dict(auto_mode=True, status="paused", cycles_left=1, metrics={"handoff_reason": "review_pending"},
                 review_progress=dict(start=1, done=2, total=3, partial=True))
    deadline = time.monotonic() + 20
    assert continuation(state, repo, deadline) == "review"
    assert continuation(state, repo, 0) is None
    for update in (dict(auto_mode=False), dict(cycles_left=0), dict(changed_paths=["calc.py"]),
                   dict(review_case={"line": 1}), dict(review_progress=dict(start=2, done=2, total=3, partial=True))):
        assert continuation({**state, **update}, repo, deadline) is None


def test_graph_incremental_content_and_reverse_edges(repo):
    root = repo
    src = root / "app.py"
    src.write_text("import futuremod\ndef alpha(): pass\n", encoding="utf-8")
    old = src.stat()
    first = project_graph(root, "", full_edges=True)
    assert first["index"]["parsed"] == 3
    with patch("modai.core.graph._parse", side_effect=AssertionError("reparsed unchanged file")):
        assert project_graph(root, "", full_edges=True)["matches"] == first["matches"]
    src.write_text("import futuremod\ndef gamma(): pass\n", encoding="utf-8")
    os.utime(src, ns=(old.st_atime_ns, old.st_mtime_ns))
    changed = project_graph(root, "gamma")
    assert changed["matches"][0]["path"] == "app.py" and changed["index"]["parsed"] == 1
    (root / "futuremod.py").write_text("def f(): pass\n", encoding="utf-8")
    assert project_graph(root, "futuremod")["matches"][0]["used_by"] == ["app.py"]
    (root / "futuremod.py").unlink()
    removed = project_graph(root, "gamma")
    assert removed["index"]["removed"] == 1 and not removed["matches"][0]["imports"]


def test_graph_isolation_and_recovery(repo, tmp_path):
    (repo / "secret.py").write_text("def hidden(): pass\n", encoding="utf-8")
    commit(repo)
    assert project_graph(repo, "hidden", "strict")["files"] == 2
    assert project_graph(repo, "hidden")["files"] == 3
    graph = _notes_path(repo).with_suffix(".guarded.graph.json")
    assert "return n" not in graph.read_text(encoding="utf-8")
    assert graph.stat().st_mode & 0o777 == 0o600
    clone = isolated_copy(repo, tmp_path / "isolated", {})
    token = index_scope.set((clone.resolve(), repo))
    try:
        assert project_graph(clone, "")["index"]["reused"] == 3
    finally:
        index_scope.reset(token)
    graph.write_text("{bad cache", encoding="utf-8")
    assert project_graph(repo, "")["index"]["parsed"] == 3
    graph.unlink()
    graph.symlink_to(repo / "calc.py")
    assert not project_graph(repo, "")["index"]["persistent"]
    assert (repo / "calc.py").read_text(encoding="utf-8").startswith("def add")


def test_nested_writer_checkout_replays_same_node(repo):
    (repo.parent / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (repo.parent / "conftest.py").write_text("raise RuntimeError('wrong project')\n", encoding="utf-8")
    case, _ = scan(repo)
    assert case["node"] == "test_calc.py::test_third"
    (repo / "calc.py").write_text("def add(n):\n    return n + 2\n", encoding="utf-8")
    assert replay(repo, snapshot(repo, "guarded"), case, trusted=True).verdict == "PASS"


def test_partial_review_pauses_before_model_and_can_resume(repo, tmp_path, monkeypatch):
    runtime = ScriptedRuntime([ModelResponse(json.dumps(
        {"replacement": "n + 2" if sys.version_info >= (3, 11) else "return n + 2"}
    ))])
    monkeypatch.setenv("MODAI_REVIEW_MAX_TESTS", "2")
    for resume in [False, True]:
        harness = CodingHarness(workspace=repo, run_dir=tmp_path / "session", task="Find and fix a bug",
                                runtime=runtime, max_auto_skills=0)
        harness.coding_tools.protected = snapshot(repo, "guarded")
        harness.review_project = repo
        harness.review_enabled = True
        harness.resume_scan = resume
        result = harness.run(resume=resume)
        if not resume:
            assert not runtime.requests and result.status == "paused" and not result.changed_paths
            assert result.metrics["handoff_reason"] == "review_pending"
            assert not git(repo, "status", "--porcelain")
    assert result.status == "completed" and len(runtime.requests) == 1


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Precise source offsets require Python 3.11")
def test_verified_strategy_transfers_without_code_and_never_skips_verification(repo, tmp_path):
    state = {}
    run = tmp_path / "run"
    root = isolated_copy(repo, run, state)
    archive = LongMemory(repo, "guarded")
    baseline = snapshot(root, "guarded")
    agent = CodingHarness(workspace=root, run_dir=tmp_path / "writer", task="Find and fix a bug",
                          runtime=ScriptedRuntime([ModelResponse('{"replacement":"n + 2"}')]),
                          max_auto_skills=0)
    agent.coding_tools.protected = baseline
    agent.review_enabled = True
    result = agent.run()
    assert result.status == "completed"
    state.update(task=agent.task, status=result.status, isolated=True, verification=result.verification,
                 changed_paths=result.changed_paths, test_baseline=baseline, review_case=agent.review_case)
    data = build_patch(root, state, "guarded")
    state["delivery"] = deliver(repo, data, state, "guarded", trusted=True)
    assert state["delivery"]["verdict"] == "PASS"
    exported = export_patch(root, run, state, "guarded")
    case = agent.review_case
    span = expression_span('    return n + "2"', case)
    assert not hint(archive, case, span, [])
    bad = deepcopy(state)
    bad["delivery"]["verdict"] = "FAIL"
    assert not remember(archive, bad, exported, "guarded")
    bad = deepcopy(state)
    bad["delivery"]["checks"] = [c for c in bad["delivery"]["checks"] if c["name"] != "pytest_replay"]
    assert not remember(archive, bad, exported, "guarded")
    exported.write_bytes(data + b"tampered")
    assert not remember(archive, state, exported, "guarded")
    exported.write_bytes(data)
    assert remember(archive, state, exported, "guarded")
    assert not remember(archive, state, exported, "guarded")
    assert "operand types" in hint(archive, case, span, [])
    assert not hint(archive, {**case, "exception": "ZeroDivisionError"}, span, [])
    assert not hint(LongMemory(repo, "strict"), case, span, [])
    assert not hint(LongMemory(tmp_path, "guarded"), case, span, [])
    other = ScriptedRuntime([ModelResponse('{"replacement":"n + 4"}')])
    other.model = "another-writer"
    second = CodingHarness(workspace=repo, run_dir=tmp_path / "next", task="Find and fix a bug",
                           runtime=other, max_auto_skills=0)
    second.archive = archive
    second.coding_tools.protected = baseline
    assert propose(second, case, 1)
    assert "operand types" in other.requests[0]["messages"][0]["content"]
    assert not git(repo, "status", "--porcelain")
    with sqlite3.connect(archive.path) as db:
        rows = db.execute("SELECT * FROM delivered_strategies").fetchall()
        assert rows == [(state["delivery"]["sha256"], signature(case, span), "operand_types")]
        db.execute("INSERT INTO delivered_strategies VALUES (?, ?, ?)", ("b" * 64, rows[0][1], "operator"))
    assert not hint(archive, case, span, [])


def test_keyword_strategy_never_persists_the_literal_or_recommends_unavailable_parameters(repo):
    from modai.core.repair_memory import strategy
    archive = LongMemory(repo, "guarded")
    span = ("", "f.open()", "")
    case = dict(exception="ValueError", callee="open", parameters=["mode", "encoding", "errors"])
    action = strategy(case, span, 'f.open(encoding="a-private-literal")')
    assert action == "keyword:1"
    assert strategy(case, span, 'f.open(errors="ignore")') is None
    assert strategy(case, span, 'g.open(encoding="utf-8")') is None
    with sqlite3.connect(archive.path) as db:
        db.execute("CREATE TABLE delivered_strategies(sha TEXT PRIMARY KEY,signature TEXT,action TEXT)")
        db.execute("INSERT INTO delivered_strategies VALUES (?, ?, ?)", ("a" * 64, signature(case, span), action))
    assert "encoding" in hint(archive, case, span, ["encoding"])
    assert not hint(archive, case, span, ["mode"])
    assert not hint(archive, case, ("", "f.open(1)", ""), ["encoding"])


def test_inspection_skips_identical_timeouts_but_allows_a_focused_test(repo, tmp_path):
    from modai.models.base import ToolCall

    responses = [
        ModelResponse(tool_calls=[ToolCall(str(i), "bash", {"argv": ["python3", "-m", "pytest", *args],
                                                            "timeout": 10})])
        for i, args in enumerate([[], [], [], ["test_calc.py::test_first"]])
    ]
    runtime = ScriptedRuntime([*responses, ModelResponse("No failure reproduced.")])
    agent = CodingHarness(workspace=repo, run_dir=tmp_path / "session", task="Find and fix a bug",
                          runtime=runtime, max_auto_skills=0, max_turns=5)
    agent.coding_tools.protected = snapshot(repo, "guarded")
    agent.review_enabled = agent.recover_tools = True
    with patch("modai.quality.review.discover", return_value=None), patch.object(
            agent.coding_tools, "bash", side_effect=[
                subprocess.TimeoutExpired("pytest", 10), {"exit_code": 0, "output": "1 passed"}
            ]) as run:
        result = agent.run()
    assert run.call_count == 2
    assert "test_calc.py::test_first" in str(run.call_args)
    assert "REPEATED_TIMEOUT" in (tmp_path / "session/session.jsonl").read_text(encoding="utf-8")
    assert not result.changed_paths
