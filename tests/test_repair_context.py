"""Context-scoped evidence must not mix different meanings of the same edit."""

from contextlib import closing
import sqlite3

import pytest

from modai.quality import solutions
from modai.quality.edits import Edit
from modai.quality.failure_memory import fingerprint
from modai.quality.repair_context import conditions, decide
from modai.quality.search import Evidence


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.delenv("MODAI_REPAIR_LEARNING", raising=False)


def profile(extra="", key="a", contract=None):
    src = f'def f(data):\n    n = data["{key}"]\n    return n + 3\n{extra}'
    return conditions(src, [3], contract or {"test.py": "A"})[3]


def row(value, ctx, passed=True):
    return fingerprint(value), int(passed), ctx.routine, ctx.module


def test_code_conditions_ignore_comments_and_lines_but_detect_changes():
    src = b'\n# comment\ndef f(data):\n    n = data["a"]\n    return n + 3\n'
    assert conditions(src, [5], {"test.py": "A"})[5] == profile()
    assert profile().routine != profile(key="b").routine
    assert profile().routine != profile(contract={"test.py": "B"}).routine
    assert profile().routine == profile("external = 3").routine
    assert profile().module != profile("external = 3").module
    assert not conditions(b"def :\n", [1], {})
    assert not conditions(b" " * 512001, [1], {})


def test_scope_includes_owner_and_nested_functions():
    code = "class C:\n    def f(self):\n        return 42\n"
    assert conditions(code, [2], {})[2].routine != conditions(code.replace("C:", "B:"), [2], {})[2].routine
    assert conditions("x=1\n", [1], {})[1].routine != conditions("x=1\ny=2\n", [1], {})[1].routine


def test_two_distinct_modules_required_before_transfer():
    one, two, three = profile(), profile("x=1"), profile("x=2")
    rows = [row("add", one), row("add", one)]
    opts = {"add": three, "subtract": three}
    assert decide(opts, rows)["reason"] == "insufficient_contexts"
    rows.append(row("add", two))
    assert decide(opts, rows) == dict(reason="transfer", choice="add", verified=3, rejected=0, contexts=2)
    assert decide({"add": profile(key="b")}, rows)["reason"] == "routine_changed"
    assert decide({"other": three}, rows)["reason"] == "no_evidence"
    assert decide({}, rows)["reason"] == "unknown_context"


def test_never_promote_contradictions_and_prefer_exact_conditions():
    a, b, c = profile(), profile("flag=1"), profile("flag=2")
    wins = [row("x", a), row("x", b)]
    opts = {"x": c, "y": c}
    assert decide(opts, wins + [row("y", b)])["reason"] == "conflicting_solutions"
    assert decide(opts, wins + [row("x", b, False)])["reason"] == "contradicted"
    assert decide(opts, wins + [row("x", c, False)])["choice"] is None
    assert decide(opts, wins + [row("y", c)])["choice"] == "y"
    assert decide(opts, wins + [row("x", c), row("x", c, False)])["reason"] == "contradicted"


def test_upgrade_requires_rechecked_context_and_never_refreshes_expiry(tmp_path, monkeypatch):
    db = tmp_path / "outcomes"
    now = 10000000
    monkeypatch.setattr(solutions.time, "time", lambda: now)
    option = "sensitive_expression"
    ctx = profile(key="private_key")
    proof = fingerprint("proof")
    scope = fingerprint("scope")
    with closing(sqlite3.connect(db)) as con, con:
        con.execute(
            "CREATE TABLE solution_choices (scope TEXT, option TEXT, proof TEXT, passed INTEGER, stamp INTEGER, PRIMARY KEY(scope,option,proof))"
        )
        con.execute(
            "INSERT INTO solution_choices VALUES(?,?,?,?,?)",
            (scope, fingerprint(option), proof, 1, now - 10),
        )
    assert not solutions.assess(db, scope, {option: ctx})["choice"]
    contexts = {(scope, option): ctx}
    assert solutions.record(db, proof, [(scope, option, True)], contexts=contexts)
    assert solutions.assess(db, scope, {option: ctx})["reason"] == "exact"
    assert not solutions.record(db, proof, [(scope, option, True)], contexts=contexts)
    with closing(sqlite3.connect(db)) as con:
        assert con.execute("SELECT stamp FROM solution_choices").fetchall() == [(now - 10,)]
    assert b"sensitive_expression" not in db.read_bytes() and b"private_key" not in db.read_bytes()
    monkeypatch.setenv("MODAI_REPAIR_LEARNING", "0")
    assert not solutions.assess(db, scope, {option: ctx})["choice"]
    monkeypatch.delenv("MODAI_REPAIR_LEARNING")
    now += solutions.TTL
    assert not solutions.assess(db, scope, {option: ctx})["choice"]


def history(db, key, offset=0):
    source = b"\n" * offset + f'def run(data):\n    n=data["{key}"]\n    return n + 3\n'.encode()
    choices = {
        "line": {
            k: Edit("lib.py", offset + 2, offset + 3, f"    return n + {k}\n".encode()) for k in ("2", "4")
        }
    }
    return solutions.MutationHistory(
        db,
        db.parent,
        "guarded",
        {"test_baseline": {"test.py": "x"}},
        Evidence(set(), {"test"}),
        choices,
        {"lib.py": source},
    )


def success(rank, opt):
    data = dict(selected={"line": opt}, trials=[{"selection": {"line": opt}}], passed=True, stable=True)
    return rank.finish(data, {("line", opt): fingerprint(opt)})


def test_two_different_answers_to_same_failing_line_are_kept_separate(tmp_path):
    db = tmp_path / "repairs"
    assert success(history(db, "a"), "2")["learned"]
    assert history(db, "b").preferred is None
    assert success(history(db, "b"), "4")["learned"]
    assert history(db, "a", 2).preferred == ("line", "2")
    assert history(db, "b", 1).preferred == ("line", "4")
    assert history(db, "new").preferred is None


def test_failed_recommendation_is_withdrawn_even_when_no_other_patch_wins(tmp_path):
    db = tmp_path / "repairs"
    assert success(history(db, "a"), "2")["learned"]
    trial = dict(selection={"line": "2"}, valid=False)
    data = dict(selected={}, trials=[trial], passed=False, stable=False)
    proofs = {("line", "2"): fingerprint("2")}
    history(db, "a").finish(data, proofs)
    assert history(db, "a").preferred == ("line", "2")
    trial.update(valid=True, reason="unchanged")
    history(db, "a").finish(data, proofs)
    assert history(db, "a").rank["reason"] == "contradicted"
    assert not history(db, "a").preferred


def test_delivery_names_failed_test_without_parameter_data():
    from modai.quality.delivery import _diagnostic

    text = (
        "bringing up nodes...\n"
        + "." * 1800
        + "\nFAILED tests/test_trial.py::test_check[private-data] - failed\n1 failed, 809 passed in 232.46s"
    )
    result = _diagnostic("pytest", text)
    assert result.startswith("FAILED tests/test_trial.py::test_check")
    assert "private-data" not in result and len(result) <= 350
    assert _diagnostic("pytest", "timed out after 60 seconds") == "timed out after 60 seconds"
    assert _diagnostic("pytest", "." * 900 + "\ncollection failed").endswith("collection failed")


def test_reduction_retries_only_a_measured_timeout(monkeypatch):
    from modai.quality import shrink
    from modai.quality.project import CheckResult
    from unittest.mock import Mock

    timeout = CheckResult("acceptance", "FAIL", ["Acceptance timeout"], {"timed_out": True})
    real = CheckResult("acceptance", "FAIL", ["wrong output"], {"failures": [{}]})
    calls = Mock(side_effect=[timeout, real, real, timeout, timeout])
    monkeypatch.setattr(shrink, "run_cases", calls)
    monkeypatch.setattr(shrink.time, "monotonic", lambda: 50)
    assert shrink._probe(None, {}, None, 54, trace=True) is real
    assert calls.call_count == 2
    assert all(c.kwargs["trace"] and c.kwargs["timeout"] <= 2 for c in calls.call_args_list)
    assert shrink._probe(None, {}, None, 54) is real and calls.call_count == 3
    assert shrink._probe(None, {}, None, 50.1) is timeout and calls.call_count == 4
    assert shrink._probe(None, {}, None, 50) is None and calls.call_count == 4
