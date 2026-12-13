"""A real pytest traceback drives the repair, without test input generation."""

import json
import sys
from unittest.mock import patch

import pytest

from modai.core.harness import CodingHarness
from modai.core.review_repair import expression_span, replacement
from modai.models.base import ModelResponse
from modai.models.fake import ScriptedRuntime
from modai.orchestration.durable import git, build_patch, isolated_copy
from modai.quality.delivery import replay as delivery
from modai.quality.independent import snapshot
from modai.quality.review import discover, replay


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    root = tmp_path.resolve() / "project"
    root.mkdir()
    git(root, "init", "-q")
    (root / "totals.py").write_text('def total(n):\n    return n + "2"\n')
    (root / "test_example.py").write_text(
        "from totals import total\n"
        "def test_result(): assert total(2) == 4\n"
        "def test_another(): assert total(1) == 3\n"
    )
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
    return root


def test_review_repairs_existing_test_and_delivery_requires_all_tests(project, tmp_path):
    state = {}
    work = isolated_copy(project, tmp_path.resolve() / "audit", state)
    baseline = snapshot(work, "guarded")
    task = "Find and fix a real bug in this project"
    agent = CodingHarness(
        workspace=work,
        run_dir=tmp_path / "session",
        task=task,
        max_auto_skills=0,
        runtime=ScriptedRuntime(
            [
                ModelResponse(
                    json.dumps({"replacement": "n + 2" if sys.version_info >= (3, 11) else "return n + 2"})
                )
            ]
        ),
    )
    agent.coding_tools.protected = baseline
    agent.review_enabled = True
    with patch("modai.quality.input_audit.discover", side_effect=AssertionError("no input probes")):
        result = agent.run()
    assert result.status == "completed", result.final
    assert agent.probes is None and {k: v for k, v in agent.review_case.items() if k != "columns"} == dict(
        node="test_example.py::test_result", path="totals.py", line=2, exception="TypeError"
    )
    assert {c["name"] for c in result.verification["checks"]} >= {
        "pytest",
        "pytest_replay",
        "test_integrity",
    }
    state.update(
        test_baseline=baseline,
        task=task,
        status=result.status,
        verification=result.verification,
        changed_paths=result.changed_paths,
        review_case=agent.review_case,
    )
    patch_data = build_patch(work, state, "guarded")
    assert delivery(project, patch_data, state, "guarded", trusted=True)["verdict"] == "PASS"
    # A solution that overfits the selected case cannot pass clean delivery.
    (work / "totals.py").write_text("def total(n):\n    return n * 2\n")
    report = delivery(project, build_patch(work, state, "guarded"), state, "guarded", trusted=True)
    assert report["verdict"] == "FAIL"
    assert any(c["name"] == "pytest_replay" and c["verdict"] == "PASS" for c in report["checks"])
    assert any(c["name"] == "pytest" and c["verdict"] == "FAIL" for c in report["checks"])
    assert not git(project, "status", "--porcelain")


def test_review_respects_permissions_deadline_and_selection(project, monkeypatch):
    baseline = snapshot(project, "guarded")
    with pytest.raises(PermissionError):
        discover(project, baseline, "guarded", trusted=False)
    assert not discover(project, baseline, "guarded", trusted=True, deadline=0)
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k test_missing")
    assert not discover(project, baseline, "guarded", trusted=True)
    for node in [
        "test_example.py::test_missing",
        "-k",
        "totals.py::total",
        "../test_example.py::test_result",
    ]:
        assert replay(project, baseline, dict(node=node), trusted=True).verdict == "FAIL"


def test_failure_in_protected_test_is_not_an_application_error(project):
    test = project / "test_example.py"
    test.write_text("def test_error(): assert int('bad')\n")
    git(project, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qam", "test")
    assert discover(project, snapshot(project, "guarded"), "guarded", trusted=True) is None


@pytest.mark.parametrize(
    "new", ["", "a = 0", "b = load()", "pass", "a = old; print(0)", "a = v\npass", None]
)
def test_unrelated_edits_are_rejected(new):
    assert replacement("    a = load(1)", new) is None


def test_nested_traceback_uses_byte_columns():
    prefix, expr, suffix = "    çıktı = parse(", "source.read_text()", ")"
    end = len((prefix + expr).encode())
    old = prefix + expr + suffix
    assert expression_span(old, {"columns": [len(prefix.encode()), end]}) == (prefix, expr, suffix)
    for col in (None, [-1, 3], [2, 2], [5, end + 1], [0, end + 15]):
        assert expression_span(old, {"columns": col} if col else {}) is None


def test_review_follows_second_application_frame_in_same_test(project, tmp_path):
    source = project / "totals.py"
    source.write_text('def total(n):\n    left = n + "1"\n    return left + "1"\n')
    git(
        project,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qam",
        "two errors",
    )
    edits = ["n + 1", "left + 1"] if sys.version_info >= (3, 11) else ["left = n + 1", "return left + 1"]
    runtime = ScriptedRuntime([ModelResponse(json.dumps({"replacement": line})) for line in edits])
    agent = CodingHarness(
        workspace=project,
        run_dir=tmp_path / "run",
        task="Find and fix a bug in the project",
        runtime=runtime,
        max_auto_skills=0,
    )
    agent.coding_tools.protected = snapshot(project, "guarded")
    agent.review_enabled = True
    result = agent.run()
    assert result.status == "completed", result.final
    assert len(runtime.requests) == 2
    assert agent.review_case["line"] == 3
    assert "left = n + 1" in source.read_text() and "return left + 1" in source.read_text()


def test_queue_round_trip_in_c_locale(project, tmp_path):
    import os
    import subprocess
    from pathlib import Path

    code = r"""
import sys
from pathlib import Path
from modai.orchestration.task_queue import TaskQueue
root = Path(sys.argv[1])
queue = TaskQueue(root, "guarded", root / "runs")
task = "T\u00fcrk\u00e7e g\u00f6revi d\u00fczelt"
job = queue.add(task, {})
assert next(queue.jobs())["task"] == task
assert queue.skip(job["id"])["status"] == "aborted"
"""
    env = dict(
        os.environ,
        HOME=str(tmp_path),
        LC_ALL="C",
        PYTHONUTF8="0",
        PYTHONCOERCECLOCALE="0",
        PYTHONIOENCODING="utf-8",
    )
    subprocess.run(
        [sys.executable, "-X", "utf8=0", "-c", code, str(project)],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        check=True,
        timeout=20,
    )


@pytest.mark.parametrize(
    "reply",
    [
        {"keyword": "limit", "value": "data"},
        {"keyword": "errors", "value": "ignore"},
        {"keyword": "codec", "value": "invalid\nstatement"},
        {"keyword": "codec", "value": ""},
    ],
)
def test_runtime_addition_only_uses_available_parameters(project, tmp_path, reply):
    from modai.core.review_repair import propose

    source = project / "totals.py"
    stmt = "    return convert(n)"
    source.write_text("def total(n):\n" + stmt + "\n")
    case = dict(
        node="test_example.py::test_result",
        path="totals.py",
        line=2,
        columns=[11, len(stmt)],
        exception="ValueError",
        callee="convert",
        parameters=["n", "codec", "errors"],
    )
    runtime = ScriptedRuntime(
        [
            ModelResponse(json.dumps(reply)),
            ModelResponse(json.dumps({"keyword": "codec", "value": "ascii"})),
        ]
    )
    agent = CodingHarness(
        workspace=project, run_dir=tmp_path / "session", task="Find and fix a bug", runtime=runtime
    )
    agent.coding_tools.protected = snapshot(project, "guarded")
    assert propose(agent, case, 1) is None
    valid = propose(agent, case, 2)
    assert valid.tool_calls[0].arguments["edits"] == [
        {"old": stmt, "new": "    return convert(n, codec='ascii')"}
    ]
    assert "n" not in runtime.requests[1]["response_format"]["properties"]["keyword"]["enum"]
    assert source.read_text().endswith(stmt + "\n")


def test_specific_repair_does_not_choose_an_unrelated_failure(project, tmp_path):
    agent = CodingHarness(
        workspace=project,
        run_dir=tmp_path / "session",
        task="Fix the billing screen",
        runtime=ScriptedRuntime([ModelResponse("No change.")]),
        max_turns=1,
    )
    agent.coding_tools.protected = snapshot(project, "guarded")
    agent.review_enabled = True
    with patch("modai.quality.review.discover", side_effect=AssertionError("unrelated scan")):
        agent.run()
    assert not agent.review_case


def test_delivery_cannot_be_masked_by_deleted_previous_workspace(project, tmp_path):
    from contextvars import copy_context
    from tempfile import TemporaryDirectory

    from runtime_context import get_workspace, set_workspace

    def run():
        with TemporaryDirectory(dir=tmp_path) as temporary:
            previous = set_workspace(temporary)
        state = {"base_commit": git(project, "rev-parse", "HEAD").decode().strip()}
        report = delivery(project, b"", state, "guarded", trusted=False)
        assert report["verdict"] == "FAIL" and "--trust-project-commands" in report["error"]
        assert get_workspace() == previous and not previous.exists()

    copy_context().run(run)


@pytest.mark.parametrize("first, second, calls, accepted", [
    (ModelResponse("not JSON"), '{"replacement":"n + 2"}', 2, True),
    (ModelResponse('{"replacement":"n + 3"}', truncated=True), '{"replacement":"n + 2"}', 2, True),
    (ModelResponse('{"replacement":"0"}'), '{"replacement":"1"}', 2, False),
    (ModelResponse('{"replacement":""}'), '{"replacement":"n + 2"}', 1, False),
])
def test_review_invalid_reply_has_only_one_fresh_attempt(project, tmp_path, first, second, calls, accepted):
    from modai.core.review_repair import propose

    runtime = ScriptedRuntime([first, ModelResponse(second)])
    agent = CodingHarness(
        workspace=project, run_dir=tmp_path / "session", task="Find and fix a bug", runtime=runtime
    )
    agent.coding_tools.protected = snapshot(project, "guarded")
    case = dict(node="test_example.py::test_result", path="totals.py", line=2,
                columns=[11, 18], exception="TypeError")
    before = (project / "totals.py").read_bytes()
    proposed = propose(agent, case, 1, retry=True)
    assert len(runtime.requests) == agent._model_calls == calls
    assert bool(proposed) == accepted
    if accepted:
        assert proposed.tool_calls[0].arguments["edits"][0]["new"] == "    return n + 2"
    assert (project / "totals.py").read_bytes() == before


def test_unguided_inspection_switches_from_repeated_read_to_search(project, tmp_path):
    from modai.models.base import ToolCall

    def call(name, **args):
        return ModelResponse(tool_calls=[ToolCall(str(len(args)), name, args)])

    # An inconclusive scan must not push a small model to edit a repeatedly read file.
    runtime = ScriptedRuntime([
        call("read", path="./totals.py"),
        call("read", path="totals.py", start_line=1, end_line=400),
        call("edit", path="totals.py", edits=[{"old": "total", "new": "bogus"}]),
        ModelResponse("No evidence."),
    ])
    agent = CodingHarness(workspace=project, run_dir=tmp_path / "session",
                          task="Find and fix a bug in the project", runtime=runtime,
                          max_auto_skills=0, max_turns=4)
    agent.coding_tools.protected = snapshot(project, "guarded")
    agent.review_enabled = agent.recover_tools = True
    with patch("modai.quality.review.discover", return_value=None):
        result = agent.run()
    assert result.metrics["duplicate_reads"] == 1
    assert {s["function"]["name"] for s in runtime.requests[2]["tools"]} == {"grep", "find"}
    assert result.status == "needs_attention" and len(runtime.requests) == 3
    assert not git(project, "status", "--porcelain")


def test_unguided_inspection_can_follow_new_evidence(project, tmp_path):
    from modai.models.base import ToolCall

    def call(name, **args):
        return ModelResponse(tool_calls=[ToolCall(name, name, args)])

    runtime = ScriptedRuntime([
        call("read", path="totals.py", end_line=1),
        call("read", path="totals.py", start_line=2),
        call("read", path="./totals.py", start_line=2),
        call("find", pattern="*.py"),
        ModelResponse("No repair yet."),
    ])
    agent = CodingHarness(workspace=project, run_dir=tmp_path / "session",
                          task="Find and fix a bug in the project", runtime=runtime,
                          max_auto_skills=0, max_turns=5)
    agent.coding_tools.protected = snapshot(project, "guarded")
    agent.review_enabled = agent.recover_tools = True
    with patch("modai.quality.review.discover", return_value=None):
        result = agent.run()
    tools = [{s["function"]["name"] for s in request["tools"]} for request in runtime.requests]
    assert result.metrics["duplicate_reads"] == 1
    assert "read" in tools[2] and tools[3] == {"find", "grep"} and "read" in tools[4]
    assert not result.changed_paths


def test_inconclusive_discovery_budget_does_not_force_an_edit(project, tmp_path):
    from modai.models.base import ToolCall

    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall(str(i), "find", {"pattern": "*.py", "limit": i + 1})])
        for i in range(8)
    ])
    agent = CodingHarness(workspace=project, run_dir=tmp_path / "session",
                          task="Find and fix a bug in the project", runtime=runtime,
                          max_auto_skills=0, max_turns=8)
    agent.coding_tools.protected = snapshot(project, "guarded")
    agent.review_enabled = agent.recover_tools = True
    with patch("modai.quality.review.discover", return_value=None):
        result = agent.run()
    assert result.status == "needs_attention" and len(runtime.requests) == 6
    assert "Inspection budget" in result.final
    assert not result.changed_paths
