"""Historical evidence may influence order, never the acceptance criteria."""

from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modai.core.long_memory import LongMemory
from modai.core.repair_memory import remember, remember_export
from modai.core.review_repair import propose
from modai.core.solution_selection import context, learn
from modai.models.base import ModelResponse
from modai.models.fake import ScriptedRuntime
from modai.orchestration.durable import build_patch, export_patch, git, isolated_copy
from modai.orchestration.patch_search import diagnose
from modai.quality import solutions
from modai.quality.edits import Edit
from modai.quality.failure_memory import fingerprint
from modai.quality.independent import snapshot
from modai.quality.search import Evidence, search
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path.resolve() / "private")
    for var in ("MODAI_REPAIR_LEARNING", "PYTEST_ADDOPTS", "MODAI_PYTEST_TIMEOUT"):
        monkeypatch.delenv(var, raising=False)
    root = tmp_path.resolve() / "project"
    root.mkdir()
    git(root, "init", "-q")
    return root


def commit(root):
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "revision")


def test_balances_expiry_and_no_duplicate_votes(repo, monkeypatch):
    db = repo / "scores"
    scope = fingerprint("scope")
    opts = ["first-choice", "second-choice"]
    now = 10000000
    monkeypatch.setattr(solutions.time, "time", lambda: now)

    def vote(i, option, good=True, **kw):
        return solutions.record(db, fingerprint(i), [(scope, opts[option], good)], **kw)

    assert vote(1, 1)
    assert not vote(1, 1)
    assert not vote(2, 1, when=now - solutions.TTL - 1)
    assert not solutions.select(db, scope, opts[:1])
    assert not solutions.select(db, fingerprint("other"), opts)
    assert vote(2, 0)
    assert not solutions.select(db, scope, opts)
    assert vote(3, 1)
    assert solutions.select(db, scope, opts) == dict(choice=opts[1], verified=2, rejected=0)
    assert vote(4, 1, False)
    assert not solutions.select(db, scope, opts)
    assert vote(5, 0, False)
    assert solutions.select(db, scope, opts)["rejected"] == 1
    assert b"second-choice" not in db.read_bytes()
    now += solutions.TTL + 1
    assert not solutions.select(db, scope, opts)
    monkeypatch.setattr(solutions, "LIMIT", 2)
    assert all(vote(i, 1) for i in range(6, 10))
    assert solutions.select(db, scope, opts)["verified"] == 2
    monkeypatch.setenv("MODAI_REPAIR_LEARNING", "0")
    assert not solutions.select(db, scope, opts)
    assert not vote(10, 0)


def test_malformed_or_linked_memory_falls_back(repo):
    bad = repo / "bad"
    link = repo / "link"
    bad.write_bytes(b"invalid")
    link.symlink_to(bad)
    for db in (link, bad):
        assert not solutions.record(db, "patch", [("scope", "option", True)])
        assert not solutions.select(db, "scope", ["option"])
    assert bad.read_bytes() == b"invalid"


def test_move_line_across_commits_with_one_trial_and_clean_replay(repo):
    runs = repo.parent / "runs"
    src = "def plus_two(n):\n    return n + 3\n"
    (repo / "calc.py").write_text(src)
    test = repo / "test_calc.py"
    test.write_text("from calc import plus_two\ndef test_delta(): assert plus_two(5) == 7\n")
    commit(repo)
    cold = diagnose(repo, runs, "guarded", True, budget=6)
    assert cold["passed"] and len(cold["trials"]) > 1 and cold["solution_memory"]["learned"]
    (repo / "calc.py").write_text("\n" + src)
    commit(repo)
    warm = diagnose(repo, runs, "guarded", True, budget=1)
    assert warm["solution_memory"]["prioritized"] and not warm["skipped"]
    assert warm["passed"] and warm["stable"] and b"+    return n + 2" in Path(warm["patch"]).read_bytes()
    test.write_text(test.read_text().replace("== 7", "== 9"))
    commit(repo)
    changed = diagnose(repo, runs, "guarded", True, budget=1)
    assert not changed["solution_memory"]["matched"] and not changed["passed"]
    assert not git(repo, "status", "--porcelain")


def test_no_credit_for_pairs_incomplete_or_unstable_trials(repo):
    edit = Edit("x.py", 0, 1, b"return 1")
    db = repo / "db"
    rank = solutions.MutationHistory(
        db,
        repo,
        "guarded",
        {"test_baseline": {}},
        Evidence(set(), {"t"}),
        {"x": {"1": edit}},
        {"x.py": b"return 2"},
    )
    for selected, stable, passed in [
        ({"x": "1", "y": "1"}, True, True),
        ({"x": "1"}, False, False),
        ({"x": "1"}, True, False),
    ]:
        data = dict(trials=[], selected=selected, stable=stable, passed=passed)
        assert not rank.finish(data, {("x", "1"): "p"})["learned"]
    assert not db.exists()


def test_priority_cannot_override_exact_rejection_or_replay():
    seen = []

    def assess(p):
        seen.append(p)
        return Evidence({"a"}, set()) if len(seen) == 2 else Evidence(set(), {"a"})

    data = search(
        {"x": ["a", "b", "c"]},
        assess,
        1,
        memory=lambda _: (lambda p: "unchanged" if p["x"] == "c" else None, lambda *a: None),
        strategy=lambda pair: "family",
        prefer=lambda pair: pair[1] in {"b", "c"},
    )
    assert seen == [{}, {"x": "b"}, {"x": "b"}]
    assert data["skipped"][0]["selection"] == {"x": "c"} and not data["stable"] and not data["passed"]


def delivery(repo, directory=False):
    text = "class Tools:\n"
    cases = []
    for method in ("ls", "find"):
        kind, error = (
            ("directory_input", "DirectoryInputError")
            if directory
            else ("negative_limit", "NegativeLimitError")
        )
        cases.append(
            dict(
                node="test_api.py::test_calls",
                path="api.py",
                line=len(text.splitlines()) + 1,
                relation=[kind, "Tools", method],
                exception=error,
            )
        )
        text += f"    def {method}(self, path, limit: int):\n"
        if directory:
            text += "        limit = max(0, limit)\n        target = self._path(path, must_exist=True)\n"
        text += "        return []\n"
    (repo / "api.py").write_text(text)
    (repo / "test_api.py").write_text("def test_calls(): pass\n")
    commit(repo)
    run = repo.parent / "runs" / "20261214-100000-123456"
    run.mkdir(parents=True)
    passed = dict(
        verdict="PASS",
        checks=[
            dict(name=n, verdict="PASS")
            for n in ("test_integrity", "python_quality", "pytest", "pytest_replay")
        ],
    )
    state = dict(
        isolated=True,
        status="completed",
        engine="coding-harness",
        workspace=str(repo),
        handoff={"profile": "guarded"},
        long_memory=True,
        updated_at=datetime.now().isoformat(),
        changed_paths=["api.py"],
        review_case=dict(cases[0], related=cases[1:]),
        verification=passed,
    )
    root = isolated_copy(repo, run, state)
    state["test_baseline"] = snapshot(root, "guarded")
    if directory:
        new = text.replace(
            "must_exist=True)\n",
            "must_exist=True)\n        if not target.is_dir():\n            raise NotADirectoryError(path)\n",
        )
    else:
        new = text.replace("int):\n", "int):\n        limit = max(limit, 0)\n")
    (root / "api.py").write_text(new)
    data = build_patch(root, state, "guarded")
    state["delivery"] = dict(
        passed, base_commit=state["base_commit"], sha256=hashlib.sha256(data).hexdigest()
    )
    patch = export_patch(root, run, state, "guarded")
    (run / "state.json").write_text(json.dumps(state))
    return state, patch, text, new


def writer(repo, state, value):
    run = repo.parent / "runs" / "current"
    tools = CodingTools(repo, ToolPolicy(Capabilities(write=True)), run / "logs")
    tools.protected = state["test_baseline"]
    return SimpleNamespace(
        workspace=repo,
        review_project=repo,
        privacy_profile="guarded",
        run_dir=run,
        task="Review the code",
        coding_tools=tools,
        archive=LongMemory(repo, "guarded"),
        events=Mock(),
        runtime=ScriptedRuntime([ModelResponse(json.dumps({"strategy": value}))]),
        budget={},
        _model_calls=0,
        deadline=None,
        session=SimpleNamespace(pending=lambda: False, aborted=False),
        _record_usage=Mock(),
    )


def test_legacy_group_import_reorders_options_without_forcing_the_writer(repo):
    state, patch, old, new = delivery(repo)
    h = writer(repo, state, "max(0, limit)")
    response = propose(h, state["review_case"], 1)
    assert len(h.runtime.requests) == 1
    request = h.runtime.requests[0]
    assert request["response_format"]["properties"]["strategy"]["enum"] == [
        "max(limit, 0)",
        "max(0, limit)",
        "",
    ]
    assert "clean delivery" in request["messages"][0]["content"]
    h.events.emit.assert_any_call("strategy_decision", turn=1, adopted=False)
    changes = response.tool_calls[0].arguments["edits"]
    assert len(changes) == 2 and all("max(0, limit)" in e["new"] for e in changes)
    assert not remember(h.archive, state, patch, "guarded")
    with closing(sqlite3.connect(h.archive.path)) as db:
        assert db.execute("SELECT count(*) FROM solution_choices").fetchone() == (2,)
    assert b"max(limit, 0)" not in h.archive.path.read_bytes()
    assert (repo / "api.py").read_text() == old


def test_directory_choice_restricts_invalid_options_but_allows_abstention(repo):
    state, patch, _, _ = delivery(repo, True)
    assert remember_export(repo, state, patch, "guarded")
    assert state["repair_memory"]["learned"]
    h = writer(repo, state, "")
    assert not propose(h, state["review_case"], 1)
    assert h.runtime.requests[0]["response_format"]["properties"]["strategy"]["enum"] == [
        "NotADirectoryError",
        "",
    ]
    assert not propose(writer(repo, state, "FileNotFoundError"), state["review_case"], 1)
    assert not git(repo, "status", "--porcelain")


def test_changed_tests_and_corrupt_patch_do_not_influence_writer(repo):
    state, patch, old, new = delivery(repo)
    h = writer(repo, state, "")
    case = state["review_case"]
    assert not learn(h.archive, state, "fake", old, new + "# unrelated\n")
    assert not learn(h.archive, state, "fake", old, new.replace("        limit = max(limit, 0)\n", "", 1))
    assert not remember(LongMemory(repo.parent, "guarded"), state, patch, "guarded")
    assert not remember(h.archive, dict(state, cloud_coder=True), patch, "guarded")
    assert not remember(
        h.archive, dict(state, delivery=dict(state["delivery"], pytest_timed_out=True)), patch, "guarded"
    )
    test = Path(state["checkout"]) / "test_api.py"
    test.write_text("def test_calls(): assert False\n")
    assert not remember(h.archive, state, patch, "guarded")
    patch.write_bytes(patch.read_bytes() + b"tamper")
    assert not propose(h, case, 1)
    assert "clean delivery" not in h.runtime.requests[0]["messages"][0]["content"]
    key = context(case, state["test_baseline"], old.splitlines()[1])
    assert key != context(case, {"test_api.py": "new"}, old.splitlines()[1])
    assert key != context(case, dict(state["test_baseline"], **{"pytest.ini": "new"}), old.splitlines()[1])


def test_unavailable_database_cannot_block_a_verified_patch(repo, monkeypatch):
    from modai.orchestration import patch_search

    (repo / "calc.py").write_text("v = 3\n")
    commit(repo)
    baseline = {"test_baseline": {}, "base_commit": git(repo, "rev-parse", "HEAD").decode().strip()}
    runs = repo.parent / "runs"
    runs.mkdir()
    (runs / "rejections.sqlite3").write_bytes(b"invalid sqlite data")
    calls = []

    def suite(root, **kw):
        calls.append((root / "calc.py").read_text())
        return Evidence({"ok"}, set()) if calls[-1] == "v = 2\n" else Evidence(set(), {"ok"})

    monkeypatch.setattr(patch_search, "suite", suite)
    data = patch_search.evaluate(
        repo,
        runs,
        "guarded",
        baseline,
        {"v": {"a": Edit("calc.py", 0, 1, b"v = 2\n")}},
        {"calc.py": b"v = 3\n"},
        1,
        "mutation",
    )
    assert data["passed"] and calls == ["v = 3\n", "v = 2\n", "v = 2\n"]
    assert "solution_memory" not in data


def test_optional_memory_failure_records_only_the_error_class(repo, monkeypatch):
    from modai.core import repair_memory

    state, patch, _, _ = delivery(repo)
    monkeypatch.setattr(
        repair_memory, "remember", Mock(side_effect=sqlite3.OperationalError("private details"))
    )
    assert remember_export(repo, state, patch, "guarded") is None
    assert state["repair_memory"] == {"save_error": "OperationalError"}
    assert patch.is_file() and state["delivery"]["verdict"] == "PASS"


def test_path_construction_does_not_crowd_out_numeric_division():
    import ast
    from modai.quality.review_plan import _signals

    fn = ast.parse("""def analyze(source, name, count, folder, base: Path):
    path = source / name
    if path.is_file():
        other = source / f"item-{count}"
        return path.stat().st_size / count
    if (folder / name).is_symlink() or folder / name == path:
        return base / name, Path(name) / name
    return count // len(name), count % len(name)
""").body[0]
    signals = list(_signals(fn))
    assert [n for _, kind, n in signals if kind == "variable_divisor"].count(5) == 1
    assert sorted(n for _, kind, n in signals if kind == "variable_divisor") == [5, 8, 8]
    assert min(signals) == (1, "variable_divisor", 5)
    assert sorted(n for rank, kind, n in signals if kind == "path_join" and rank > 1) == [2, 4, 6, 6, 7, 7]


def test_changed_method_loses_rank_and_cannot_inherit_a_sibling_hint(repo):
    state, patch, old, _ = delivery(repo)
    assert remember_export(repo, state, patch, "guarded")
    # The same signature and failing test can mask a change to the method body.
    changed = old.replace("        return []", "        return list(path)", 1)
    (repo / "api.py").write_text(changed)
    h = writer(repo, state, "max(0, limit)")
    assert propose(h, state["review_case"], 1)
    reasons = [
        call.kwargs["reason"] for call in h.events.emit.call_args_list if call.args[0] == "strategy_context"
    ]
    assert reasons == ["routine_changed", "insufficient_contexts"]
    assert all("clean delivery" not in r["messages"][0]["content"] for r in h.runtime.requests)


def test_mixed_review_preferences_require_separate_model_decisions(repo):
    state, patch, old, new = delivery(repo)
    new = new.replace("max(limit, 0)", "max(0, limit)", 1)
    assert learn(LongMemory(repo, "guarded"), state, fingerprint("test"), old, new)
    h = writer(repo, state, "max(0, limit)")
    h.runtime.responses.append(ModelResponse(json.dumps({"strategy": "max(limit, 0)"})))
    response = propose(h, state["review_case"], 1)
    assert len(h.runtime.requests) == 2
    edits = response.tool_calls[0].arguments["edits"]
    assert "max(0, limit)" in edits[0]["new"] and "max(limit, 0)" in edits[1]["new"]


def test_protected_file_change_suppresses_auto_mode_hint(repo):
    state, patch, _, _ = delivery(repo)
    assert remember_export(repo, state, patch, "guarded")
    h = writer(repo, state, "max(0, limit)")
    h.coding_tools.protected = {**h.coding_tools.protected, "test_other.py": fingerprint("unseen")}
    assert propose(h, state["review_case"], 1)
    assert "clean delivery" not in h.runtime.requests[0]["messages"][0]["content"]


@pytest.mark.parametrize("reason", ["timeout", "moved", "tampered", "same"])
def test_only_an_attributed_replay_failure_withdraws_a_suggestion(repo, reason):
    from modai.core.solution_selection import observe_replay
    from modai.quality.project import CheckResult

    state, patch, _, _ = delivery(repo)
    assert remember_export(repo, state, patch, "guarded")
    case = dict(state["review_case"])
    del case["related"]
    h = writer(repo, state, "max(limit, 0)")
    h.review_case = case
    response = propose(h, case, 1)
    h.coding_tools.edit(**response.tool_calls[0].arguments)
    if reason == "tampered":
        with (repo / "api.py").open("a") as fp:
            fp.write("# different patch\n")
    details = (
        {} if reason == "timeout" else dict(node=case["node"], line=case["line"] + int(reason == "moved"))
    )
    observe_replay(h, CheckResult("pytest_replay", "FAIL", [], details))
    assert h._pending_suggestion is None
    assert any(c.args[0] == "strategy_withdrawn" for c in h.events.emit.call_args_list) == (
        reason == "same"
    )
    # A fresh writer at the original code must see the outcome.
    (repo / "api.py").write_bytes(git(repo, "show", "HEAD:api.py"))
    second = writer(repo, state, "")
    assert not propose(second, case, 1)
    evaluations = [
        call.kwargs for call in second.events.emit.call_args_list if call.args[0] == "strategy_context"
    ]
    assert evaluations[0]["reason"] == ("contradicted" if reason == "same" else "exact")


def test_search_learns_opposite_edits_from_a_transitive_import(repo):
    runs = repo.parent / "runs"
    (repo / "test_calc.py").write_text(
        'from calc import compute\ndef test_delta(): assert compute({"v0":5,"v2":3}) == 7\n'
    )
    (repo / "fields.py").write_text("from settings import KEY\n")
    source = "from fields import KEY\ndef compute(data):\n    n = data[KEY]\n    return n + 3\n"
    for i, key in enumerate((0, 2, 0, 2)):
        (repo / "calc.py").write_text("\n" * i + source)
        (repo / "settings.py").write_text(f'KEY = "v{key}"\n')
        commit(repo)
        result = diagnose(repo, runs, "guarded", True, budget=8 if i < 2 else 1)
        assert result["stable"] and result["passed"]
        assert f"+    return n + {key + 2}" in Path(result["patch"]).read_text()
        reason = result["solution_memory"]["reason"]
        if i == 1:
            assert reason == "dependency_changed"
        elif i >= 2:
            assert reason == "exact" and len(result["trials"]) == 1
        assert not git(repo, "status", "--porcelain")
