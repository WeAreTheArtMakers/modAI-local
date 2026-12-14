"""Proof and counterexamples for open-ended, trusted repository review."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from modai.core.graph import project_graph
from modai.core.harness import CodingHarness
from modai.models.base import ModelResponse, ToolCall
from modai.models.fake import ScriptedRuntime
from modai.orchestration.durable import git
from modai.quality.independent import snapshot
from modai.quality.review import investigate, replay
from modai.quality.review_plan import hypotheses


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "app"
    root.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path.resolve() / "profile")
    for name in ("PYTEST_ADDOPTS", "MODAI_PYTEST_TIMEOUT", "MODAI_REVIEW_MAX_TESTS"):
        monkeypatch.delenv(name, raising=False)
    git(root, "init", "-q")
    (root / "loader.py").write_text(
        "import json\ndef read(data, retry=False):\n"
        "    first = json.loads(data.read_text())\n"
        "    if retry:\n        return json.loads(data.read_text())\n    return first\n", encoding="utf-8")
    (root / "test_app.py").write_text(
        "from loader import read\n"
        "def test_a(tmp_path):\n    p = tmp_path / 'file.json'\n"
        "    p.write_bytes(b'[1]')\n    assert read(p) == [1]\n"
        "def test_b(tmp_path):\n    p = tmp_path / 'next.json'\n"
        "    p.write_bytes(b'[2]')\n    assert read(p, retry=True) == [2]\n", encoding="utf-8")
    commit(root)
    return root


def commit(root):
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "sample")


def examine(root, **overrides):
    log = []
    options = dict(trusted=True, deadline=None, cancelled=lambda: False,
                   record=lambda check, outcome, next_step, **items: log.append((check, outcome, items)))
    case = investigate(root, snapshot(root, "guarded"), "guarded", **{**options, **overrides})
    return case, log


def harness(root, replies):
    runtime = ScriptedRuntime(replies)
    agent = CodingHarness(workspace=root, run_dir=root.parent / "run", task="Find and fix a bug",
                          runtime=runtime, max_auto_skills=0, max_turns=5)
    agent.review_enabled = True
    agent.review_project = root
    agent.coding_tools.protected = snapshot(root, "guarded")
    events = []
    agent.events.subscribe(lambda item: events.append(item.data) if item.kind == "review_evidence" else None)
    return agent, runtime, events


def test_linked_tests_cover_both_branches_and_scope_the_diagnostic(repo):
    plan = hypotheses(repo, snapshot(repo, "guarded"), "guarded")
    assert len(plan) == 1 and plan[0]["hypothesis"] == "implicit_text_encoding"
    assert plan[0]["nodes"] == ["test_app.py::test_a", "test_app.py::test_b"]
    assert plan[0]["warning_lines"] == [3, 5]
    assert not git(repo, "status", "--porcelain")


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Needs traceback columns")
def test_grouped_review_chases_second_branch_and_revalidates(repo):
    reply = ModelResponse(content=json.dumps({"keyword": "encoding", "value": "utf-8"}))
    agent, runtime, events = harness(repo, [reply, reply])
    result = agent.run()
    assert result.status == "completed", result.final
    assert result.changed_paths == ["loader.py"] and len(runtime.requests) == 2
    assert (repo / "loader.py").read_text(encoding="utf-8").count("encoding='utf-8'") == 2
    assert agent.review_case["node"].endswith("::test_b")
    assert [e["outcome"] for e in events] == [
        "running", "passed", "failed", "confirmed", "fail", "moved", "pass"]
    assert events[5]["line"] == 5
    assert all(c["verdict"] == "PASS" for c in result.verification["checks"])
    assert "file.json" not in json.dumps(events)
    assert {"pytest_replay", "pytest", "test_integrity"} <= {c["name"] for c in result.verification["checks"]}


def test_control_failure_precedes_strict_diagnostic_and_validates_path(repo):
    (repo / "loader.py").write_text("def read(data, retry=False):\n    return 2 / int(retry)\n", encoding="utf-8")
    commit(repo)
    case, log = examine(repo)
    assert case["exception"] == "ZeroDivisionError" and "warning_lines" not in case
    assert log[0][2]["hypothesis"] == "variable_divisor"
    assert log[-1][:2] == ("clean_replay", "confirmed")
    assert replay(repo, snapshot(repo, "guarded"), case, trusted=True).verdict == "FAIL"


def test_unrelated_test_error_and_static_signal_cannot_authorize_a_patch(repo):
    (repo / "test_app.py").write_text(
        "from loader import read\ndef test_only():\n    assert False\n    read(None)\n", encoding="utf-8")
    commit(repo)
    case, log = examine(repo)
    assert not case and log[-1][1] == "inconclusive"


def test_inconsistent_replay_is_rejected(repo):
    failed = dict(node="test_app.py::test_a", path="loader.py", line=3, exception="ValueError")
    with patch("modai.quality.review._run", side_effect=[(failed, False), (None, True)]) as run:
        case, log = examine(repo)
    assert not case and log[-1][1] == "inconsistent"
    assert run.call_args_list[0].args[0] != run.call_args_list[1].args[0]


def test_investigation_does_not_bypass_trust_or_selection(repo, monkeypatch):
    with patch("modai.quality.review._run", side_effect=AssertionError("unexpected execution")):
        with pytest.raises(PermissionError):
            examine(repo, trusted=False)
        assert examine(repo, deadline=0) == (None, [])
        assert examine(repo, cancelled=lambda: True) == (None, [])
        monkeypatch.setenv("PYTEST_ADDOPTS", "-k only_this")
        assert examine(repo) == (None, [])
        monkeypatch.delenv("PYTEST_ADDOPTS")
        monkeypatch.setenv("MODAI_REVIEW_MAX_TESTS", "1")
        assert examine(repo) == (None, [])


def test_tampered_group_cannot_run_extra_tests_or_drop_the_diagnostic(repo):
    baseline = snapshot(repo, "guarded")
    case = dict(node="test_app.py::test_a", path="loader.py", line=3, exception="EncodingWarning")
    with patch("modai.quality.review._run", side_effect=AssertionError("bad scope reached pytest")):
        for items in ({}, {"warning_lines": [True]}, {"warning_lines": [9]},
                      {"warning_lines": [3], "nodes": [case["node"], "--help"]},
                      {"warning_lines": [3], "nodes": [case["node"], case["node"]]}):
            assert replay(repo, baseline, {**case, **items}, trusted=True).verdict == "FAIL"


def test_abstention_and_lossy_values_leave_source_unchanged(repo):
    reply = ModelResponse(content='{"keyword":"encoding","value":"ascii"}')
    agent, runtime, events = harness(repo, [reply, reply])
    result = agent.run()
    assert result.status == "needs_attention" and not result.changed_paths
    assert len(runtime.requests) == 2 and events[-2]["outcome"] == "confirmed"
    assert events[-1]["outcome"] == "not_applied"
    assert not git(repo, "status", "--porcelain")


def test_no_evidence_means_no_automatic_edit_and_no_false_completion(repo):
    call = ToolCall("t", "edit", {"path": "loader.py", "edits": [{"old": "import json", "new": "import os"}]})
    agent, runtime, events = harness(repo, [ModelResponse(tool_calls=[call]), ModelResponse("Fixed.")])
    with patch("modai.quality.review.investigate", return_value=None), patch(
            "modai.quality.review.discover", return_value=None):
        result = agent.run()
    assert result.status == "needs_attention" and not result.changed_paths
    assert "edit" not in [t["function"]["name"] for t in runtime.requests[0]["tools"]]
    assert events[-1]["outcome"] == "inconclusive"
    assert not git(repo, "status", "--porcelain")


def test_duplicate_search_does_not_consume_a_second_tool_execution(repo):
    calls = [ModelResponse(tool_calls=[ToolCall(str(i), "find", {"pattern": "*.py"})]) for i in range(2)]
    agent, _, events = harness(repo, [*calls, ModelResponse("No evidence")])
    with patch("modai.quality.review.investigate", return_value=None), patch(
            "modai.quality.review.discover", return_value=None), patch.object(
            agent.coding_tools, "find", wraps=agent.coding_tools.find) as find:
        result = agent.run()
    assert find.call_count == 1 and result.status == "needs_attention"
    assert any(e["check"] == "find" and e["outcome"] == "repeated" for e in events)


def test_archive_exclusion_is_limited_to_the_installation(repo):
    for category in ("runs", "validation"):
        folder = repo / "memory" / category / "checkout"
        folder.mkdir(parents=True)
        (folder / "old.py").write_text("def unrelated(): pass", encoding="utf-8")
    assert project_graph(repo, "")["files"] == 4
    with patch("modai.core.graph.RUNTIME_MEMORY", repo / "memory"):
        result = project_graph(repo, "")
    assert result["files"] == 2 and result["index"]["removed"] == 2


def test_unicode_endurance_report_in_ascii_locale(tmp_path):
    # A real non-ASCII report must survive both the early stop and the
    # final read after the worker exits. No model or live worker is required.
    data = dict(model="Yerel-Çalışma", interval=60, duration_target=360, status="running",
                revision="abc", started="start", updated="last")
    (tmp_path / "report.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    code = """
import sys
from pathlib import Path
from unittest.mock import patch
from scripts.endurance import supervise
root = Path(sys.argv[1])
model = 'Yerel-\\u00c7al\\u0131\\u015fma'
with patch('scripts.endurance.os.kill', side_effect=ProcessLookupError), patch('scripts.endurance.run') as run:
    (root / 'stop-supervisor').touch()
    supervise(root, 12345, model)
    assert not run.called
    (root / 'stop-supervisor').unlink()
    supervise(root, 12345, model)
    assert run.call_count == 1 and run.call_args.kwargs['previous']['model'] == model
"""
    subprocess.run([sys.executable, "-B", "-X", "utf8=0", "-c", code, str(tmp_path)],
                   cwd=Path(__file__).resolve().parents[1], check=True, timeout=20,
                   env=dict(os.environ, LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0",
                            PYTHONIOENCODING="utf-8"))


@pytest.mark.parametrize("action", ["report", "expression", "constant", "line", "research", "grep"])
def test_utf8_project_in_ascii_process(tmp_path, action):
    """Use ordinary UTF-8 project files and force only the interpreter defaults."""
    (tmp_path / "settings.py").write_text("# süre\ntimeout = 5\n", encoding="utf-8")
    (tmp_path / "cart.py").write_text(
        "# Tüm ürünler\ndef total(items):\n    return sum(items[:1])\n", encoding="utf-8")
    (tmp_path / "quantity.py").write_text(
        "# Türkçe\ndef parse(text):\n    n = int(text)\n    return n\n", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("# sürüm\nhttpx>=0.27\n", encoding="utf-8")
    (tmp_path / "result.json").write_text('{"identity":{},"label":"Türkçe"}', encoding="utf-8")
    code = r"""
from pathlib import Path
import sys
from unittest.mock import patch
from modai.core import constant_repair, expression_repair, line_repair, research
from modai.core.harness import CodingHarness
from modai.models.fake import ScriptedRuntime
from modai.models.base import ModelResponse
from scripts.field_lab import resume
root, action = Path(sys.argv[1]), sys.argv[2]
reply = '{"expression":"sum(items)"}' if action == 'expression' else '{"catch":"ValueError","fallback":"None"}'
agent = CodingHarness(workspace=root, run_dir=root/'run', task='Fix cart.py',
                      runtime=ScriptedRuntime([ModelResponse(content=reply)]), max_auto_skills=0)
tools = agent.coding_tools
tools.protected = {'test_cart.py':'hash'}
if action == 'report':
    assert resume(root/'result.json')['label'] == 'T\u00fcrk\u00e7e'
elif action == 'expression':
    agent.probes = dict(target='cart.py:total', cases=[dict(args=[[1,2]],expected=3)])
    answer = expression_repair.propose(agent,'expected 3, got 1')
    assert answer and answer.tool_calls[0].arguments['edits'][0]['new'].strip() == 'return sum(items)'
elif action == 'constant':
    assert constant_repair.choices(tools,'Fix timeout constant to 8',['settings.py'])[1]
elif action == 'line':
    agent.probes = dict(target='quantity.py:parse', audit_line=3, audit_exception='ValueError')
    assert line_repair.propose(agent,'expected None, got ValueError')
elif action == 'research':
    assert research.project_topics(root) == ['httpx']
    with patch.object(research, 'download', return_value=b'<p>Set a timeout for network operations</p>'):
        rows = research.collect(root,'httpx timeout',online=True)
    assert any(r.get('project_constraint') == '>=0.27' for r in rows)
else:
    assert 'T\u00fcm' in tools.grep('r.nler',glob='*.py')['matches']
"""
    subprocess.run([sys.executable, "-B", "-X", "utf8=0", "-c", code, str(tmp_path), action],
                   cwd=Path(__file__).resolve().parents[1], check=True, timeout=20,
                   env=dict(os.environ, LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0",
                            PYTHONIOENCODING="utf-8"))


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Needs traceback columns")
def test_guided_lookup_uses_replayed_failure_and_rejects_incompatible_defaults(repo):
    (repo / "loader.py").write_text(
        "def label(data):\n    config = data['options']\n    return config.get('label', 'default')\n")
    suite = ("from loader import label\n"
             "def test_missing_options():\n    assert label({}) == 'default'\n"
             "def test_set():\n    assert label({'options': {'label': ''}}) == ''\n")
    (repo / "test_app.py").write_text(suite)
    commit(repo)
    agent, runtime, events = harness(repo, [
        ModelResponse(content=json.dumps({"replacement": "data.get('options', None)"})),
        ModelResponse(content=json.dumps({"replacement": "data.get('options', {})"})),
    ])
    agent.task = "Reproduce the failing test. Fix the missing options case."
    agent.confirm_repair = agent.guided_only = True
    result = agent.run()
    assert result.status == "completed", result.final
    assert len(runtime.requests) == 2
    assert "data.get('options', None)" not in str(runtime.requests[0]["response_format"])
    assert "data.get('options', {})" in (repo / "loader.py").read_text()
    assert (repo / "test_app.py").read_text() == suite
    assert any(e.get("hypothesis") == "scoped_lookup" for e in events)
    assert any(c["name"] == "pytest_replay" and c["verdict"] == "PASS"
               for c in result.verification["checks"])


@pytest.mark.parametrize("task,exc,node", [
    ("Fix missing options", "KeyError", "test_options"),
    ("Fix the missing options test", "ValueError", "test_options"),
    ("Fix the missing options test", "KeyError", "test_other"),
    ("Fix the missing id test", "KeyError", "test_id"),
])
def test_guided_lookup_cannot_guess_scope_or_fall_through_to_other_edits(repo, task, exc, node):
    (repo / "loader.py").write_text("def label(data):\n    return data['options']\n")
    commit(repo)
    agent, runtime, events = harness(repo, [])
    agent.task = task
    agent.confirm_repair = agent.guided_only = True
    unrelated = dict(node="test_app.py::" + node, path="loader.py", line=2,
                     exception=exc, columns=[11, 26])
    with patch("modai.quality.review.discover", return_value=unrelated):
        result = agent.run()
    assert result.status == "needs_attention" and not runtime.requests
    assert not git(repo, "status", "--porcelain")
