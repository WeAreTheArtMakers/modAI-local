"""Comparisons use real, clean checkouts. A candidate's own report is never sufficient."""
import hashlib
from pathlib import Path
from unittest.mock import Mock

import pytest

from modai.orchestration.alternatives import evaluate
from modai.orchestration.durable import git
from modai.quality.independent import snapshot
from modai.quality.project import CheckResult, VerificationReport


@pytest.fixture
def candidate(tmp_path):
    source = tmp_path / 'source'
    folder = tmp_path / 'candidate'
    source.mkdir()
    folder.mkdir()
    (source / 'a.py').write_text('answer = 3\n')
    git(source, 'init', '-q')
    git(source, 'add', '.')
    git(source, '-c', 'user.name=Demo', '-c', 'user.email=demo@example.invalid', 'commit', '-qm', 'base')
    base = git(source, 'rev-parse', 'HEAD').decode().strip()
    (source / 'a.py').write_text('answer = 4\n')
    patch = folder / 'changes.patch'
    patch.write_bytes(git(source, 'diff'))
    (source / 'a.py').write_text('answer = 3\n')
    state = dict(status="completed", task="Fix a.py", changed_paths=["a.py"], base_commit=base,
                 patch=str(patch), test_baseline=snapshot(source, "guarded"),
                 verification=dict(verdict="PASS", checks=[dict(name="pytest", verdict="PASS")]))
    return source, folder, state, base, "guarded", True


def test_replay_must_pass_additional_acceptance_even_when_pytest_passes(candidate, monkeypatch):
    candidate[2]['probes'] = {"assert": "required"}
    ok = VerificationReport('PASS', [CheckResult("pytest", "PASS")], 1, ["a.py"])
    monkeypatch.setattr("modai.quality.project.ProjectVerifier.verify", Mock(return_value=ok))
    monkeypatch.setattr("modai.quality.probes.run_cases", Mock(return_value=CheckResult("acceptance", "FAIL")))
    assert not evaluate(*candidate)["eligible"]


def test_dirty_replay_cannot_win_with_green_tests(candidate, monkeypatch):
    def changed(verifier, paths):
        (verifier.workspace / "a.py").write_text("answer = 5\n")
        return VerificationReport("PASS", [CheckResult("pytest", "PASS")], 1, paths)
    monkeypatch.setattr("modai.quality.project.ProjectVerifier.verify", changed)
    assert not evaluate(*candidate)["eligible"]


@pytest.mark.parametrize("replayed,eligible", [("pytest", True), ("pytest_impact", False)])
def test_full_suite_supersedes_impact_but_not_vice_versa(candidate, monkeypatch, replayed, eligible):
    candidate[2]["verification"]["checks"].append(dict(name="pytest_impact", verdict="PASS"))
    ok = VerificationReport("PASS", [CheckResult(replayed, "PASS")], 1, ["a.py"])
    monkeypatch.setattr("modai.quality.project.ProjectVerifier.verify", Mock(return_value=ok))
    assert evaluate(*candidate)["eligible"] is eligible


def test_candidate_with_extra_file_must_not_win(candidate):
    candidate[2]["changed_paths"].append("unreported.py")
    assert evaluate(*candidate)["reason"] == "Patch and reported paths differ"


@pytest.mark.parametrize("retry", [False, True])
def test_verified_trial_stops_on_first_green_edit_then_replays(candidate, monkeypatch, tmp_path, retry):
    import orchestrator
    from config import Settings
    from modai.orchestration.alternatives import compare
    from modai.orchestration.scheduler import ResourceSnapshot

    source = candidate[0]
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    (source / "test_a.py").write_text("from a import answer\ndef test_value():\n    assert answer == 4\n")
    git(source, "add", ".")
    git(source, "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", "commit", "-qm", "test")
    client = Mock(spec=["chat"])
    write = {"id": "c", "function": {"name": "write", "arguments": {"path": "a.py", "content": "answer = 4\n"}}}
    wrong = {"id": "b", "function": {"name": "write", "arguments": {"path": "a.py", "content": "answer = 5\n"}}}
    sequence = [wrong, write, write] if retry else [write, write]
    client.chat.side_effect = [{"message": {"content": "", "tool_calls": [call]}} for call in sequence]
    settings = Settings(workspace=str(source), model="sample", trust_project_commands=True,
                        internet_enabled=False, cloud_enabled=False, visual_review=False, stream_output=False,
                        long_memory=True, harness_mode="solo")
    runner = orchestrator.Orchestrator(settings, client=client, resource_probe=ResourceSnapshot)
    runner.isolate = runner.protect_tests = True
    report = compare(runner, source, "Fix only a.py so answer is 4", 2)
    assert client.chat.call_count == report["budget"]["model_calls"] == len(sequence)
    if retry:
        assert "assert 5 == 4" in str(client.chat.call_args_list[1].kwargs["messages"])
    assert len(report["candidates"]) == 2 and all(r["eligible"] for r in report["candidates"])
    assert report["selected"]["sha256"] == hashlib.sha256(Path(report["selected"]["patch"]).read_bytes()).hexdigest()
    assert report["distinct_structures"] == 1
    assert report["learning"]["recorded"] is False
    assert not git(source, "status", "--porcelain")
    assert (source / "a.py").read_text() == "answer = 3\n"


def test_clean_replay_cannot_drop_a_failing_case(candidate, monkeypatch):
    candidate[2]["trial_tests"] = 2
    check = CheckResult("pytest", "PASS", details={"output": "1 passed, 1 skipped in 0.02s"})
    ok = VerificationReport("PASS", [check], 1, ["a.py"])
    monkeypatch.setattr("modai.quality.project.ProjectVerifier.verify", Mock(return_value=ok))
    assert "test count" in evaluate(*candidate)["reason"]


def test_incomplete_delivery_does_not_compete(candidate):
    candidate[2]["delivery"] = {"verdict": "FAIL"}
    assert evaluate(*candidate)["reason"] == "Delivery did not pass"


def test_strategy_order_needs_independent_evidence_in_the_same_scope(candidate, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from config import Settings
    from modai.core.strategy_memory import StrategyMemory

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    agent = SimpleNamespace(settings=Settings(model="one"), low_memory=True, accept_target=None, oracle=None)
    def book(task, base="original"):
        return StrategyMemory(agent, candidate[0], "Fix a.py " + task, base)
    win = dict(eligible=True, policy="invariant", structure="a", lines=1)
    loss = dict(eligible=False, failed_checks=["pytest"])
    assert not book("first").record([win, dict(eligible=False)], win)
    assert not book("first").record([win, dict(win, lines=2)], win)
    for _ in range(3):
        assert book("first").record([win, loss], win)
    assert book("first").order()[1]["invariant"] == 0
    assert book("next").order()[0][0] == "direct"
    assert book("second").record([win, loss], win)
    assert book("next").order()[0][0] == "invariant"
    assert book("next", "new revision").order()[0][0] == "direct"
    agent.settings.model = "another"
    assert book("next").order()[0][0] == "direct"


def test_baseline_extracts_only_one_comparison_from_pytest():
    from modai.core.completion import failing_assertion
    example = "unrelated output\n>  assert compute([1, 2]) == 3, 'do something else'  # message\nE  assert 1 == 3"
    assert failing_assertion(example) == "compute([1, 2]) == 3"
    assert not failing_assertion("> assert value == 'private text'")
    assert not failing_assertion("> assert False; print('ignored')")
    assert not failing_assertion("> assert 5 == (")


@pytest.mark.parametrize("new_dead_code", [True, False])
def test_replay_rejects_new_unreachable_code_but_tolerates_previous_debt(candidate, monkeypatch, new_dead_code):
    source, folder, state, _, profile, trusted = candidate
    existing = "def old():\n    return 3\n    return 7\n\n"
    before = existing + "def in_stock(n):\n    return n >= 0\n"
    after = existing + "def in_stock(n):\n    return n > 0\n" + ("    return n >= 0\n" if new_dead_code else "")
    path = source / "a.py"
    path.write_text(before)
    git(source, "add", ".")
    git(source, "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", "commit", "-qm", "stock")
    state["base_commit"] = git(source, "rev-parse", "HEAD").decode().strip()
    path.write_text(after)
    (folder / "changes.patch").write_bytes(git(source, "diff"))
    path.write_text(before)
    ok = VerificationReport("PASS", [CheckResult("pytest", "PASS")], 1, ["a.py"])
    monkeypatch.setattr("modai.quality.project.ProjectVerifier.verify", Mock(return_value=ok))
    row = evaluate(source, folder, state, state["base_commit"], profile, trusted)
    assert row["eligible"] is not new_dead_code
    if new_dead_code:
        assert "unreachable" in row["reason"]
