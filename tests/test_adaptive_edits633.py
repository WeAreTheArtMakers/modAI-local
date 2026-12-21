"""Regressions for the optional 6.33 Python repair pilot."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import orchestrator
from modai.core import adaptive_edits, repair_evidence, repo_repair
from modai.core.compact_create import validate
from modai.models.ssd_residency import finish
from modai.orchestration.durable import git
from modai.orchestration.scheduler import ResourceSnapshot

BASE = ["--mode", "solo", "--auto-mode", "--allow-write", "--no-internet", "--low-memory",
        "--trust-project-commands", "--repair-repo", "--compact-learn", "--adaptive-solver", "cpu",
        "--share-repair-strategies", "Repair the failing behavior"]


def test_sharing_needs_two_opt_ins():
    parser = orchestrator.build_parser()
    validate(parser.parse_args(BASE))
    for remove in ("--compact-learn", "--repair-repo"):
        args = [s for s in BASE if s != remove] + ["--no-project-memory"]
        with pytest.raises(ValueError, match="share-repair"):
            validate(parser.parse_args(args))


def test_predictive_report_is_per_worker(tmp_path):
    prefix = "MODAI predictive: issued=1 used=1 discarded=0 failed=0 bytes=999\n"
    (tmp_path / "native.log").write_text(
        prefix + "MODAI residency: seeded=0\n"
        "MODAI predictive: issued=4 used=2 discarded=1 failed=1 bytes=8388608\n"
        "MODAI predictive: issued=1 used=0 discarded=1 failed=0 bytes=0\n")
    engine = SimpleNamespace(lab=tmp_path, log_start=len(prefix), residency={"learn": False})
    finish(engine)
    assert engine.residency["predictive"] == dict(issued=5, used=2, discarded=2, failed=1, served_bytes=8388608)


def prior(root, name, workspace, family, *, shared=True, success=True):
    parent = root / name
    parent.mkdir()
    (parent / "changes.patch").write_bytes(b"patch")
    state = dict(workspace=workspace, status="completed", base_commit="a",
                 compact_experience=dict(learn=True), verification=dict(verdict="PASS"),
                 delivery=dict(verdict="PASS", base_commit="a", sha256=hashlib.sha256(b"patch").hexdigest()),
                 project_intelligence=dict(share=shared, schema="schema", attempts=[
                     dict(result="passed" if success else "failed", family=family, shape="empty-input")]))
    (parent / "state.json").write_text(json.dumps(state))


def test_only_verified_cross_project_votes(tmp_path):
    prior(tmp_path, "1", "old", "guard")
    prior(tmp_path, "2", "old", "guard")
    prior(tmp_path, "3", "private", "guard", shared=False)
    prior(tmp_path, "4", "current", "fallback")
    prior(tmp_path, "5", "bad", "not a strategy")
    prior(tmp_path, "6", "forged", "guard")
    (tmp_path / "6/changes.patch").write_text("changed")
    prior(tmp_path, "7", "counterexample", "fallback", success=False)
    search = SimpleNamespace(run_dir=tmp_path / "new", state=dict(workspace="current"), history=dict(learn=True))
    specs = [SimpleNamespace(shape="empty-input")]
    memory = dict(share=True, schema="schema")
    assert repair_evidence.transfer(search, memory, specs) == {"empty-input": {"guard": 1, "fallback": -1}}
    assert repair_evidence.transfer(search, dict(memory, share=False), specs) == {}
    assert repair_evidence.transfer(search, dict(memory, schema="different"), specs) == {}
    search.history["learn"] = False
    assert repair_evidence.transfer(search, memory, specs) == {}


def test_empty_arguments_must_be_observed():
    source = 'def select(a, b):\n    return a[:-len(b)] if a.endswith(b) else a\n'
    def options(observed):
        return list(adaptive_edits.guards("a.py", source, {2: 1}, "assertion", observed))
    assert not options([])
    assert not options([("b.py", 1, 1)])
    items = options([("a.py", 1, 1)])
    assert items[0].edits[0][2].startswith("    if not b:\n        return a\n")
    assert "fallback" in {o.family for o in items}


def test_never_swallow_a_consumed_next_value():
    src = 'def extract(a):\n    item = next(a)\n    return item\n'
    assert not list(adaptive_edits.guards("p.py", src, {2: 1}, "exhaustion", [("p.py", 1, 0)]))


def workspace(tmp_path, monkeypatch, sources):
    root = tmp_path.resolve()
    repo, runs = root / "code", root / "runs"
    repo.mkdir()
    runs.mkdir()
    for name, code in sources.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code)
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Pilot", "-c", "user.email=test@example.org", "commit", "-qm", "baseline")
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(Path, "home", lambda: root)
    monkeypatch.setattr(orchestrator, "mac_resource_snapshot", lambda: ResourceSnapshot(
        free_percent=35, swapout_pages_per_second=0, thermal="nominal"))
    return repo, runs


def run(repo, runs):
    assert orchestrator.main(["--workspace", str(repo), *BASE]) == 0
    state = json.loads(next(runs.glob("*/state.json")).read_bytes())
    assert state["delivery"]["verdict"] == "PASS"
    assert git(repo, "status", "--porcelain") == b""
    return state


def test_nested_package_tests_guard_and_delivery(tmp_path, monkeypatch):
    repo, runs = workspace(tmp_path, monkeypatch, {
        "lib/__init__.py": "",
        "lib/pairs.py": "def rest(values):\n    it = iter(values)\n    next(it)\n    return it\n",
        "lib/tests/test_pairs.py": "from lib.pairs import rest\n"
        "def test_rest():\n    assert list(rest([])) == []\n    assert list(rest([3, 4])) == [4]\n",
    })
    state = run(repo, runs)
    assert state["changed_paths"] == ["lib/pairs.py"]
    assert state["project_intelligence"]["choices"][0]["family"] == "guard"
    assert "except StopIteration:" in Path(state["patch"]).read_text()


CHECKS = """import costs
import invoice


def test_totals():
    assert costs.subtotal(2, 4) == 8
    assert costs.subtotal(4, 5) == 20
    assert costs.subtotal(7, 3) == 21
    assert invoice.total(2, 4, 3) == 11
    assert invoice.total(4, 5, 7) == 27
    assert invoice.total(7, 3, 6) == 27
    assert invoice.total(2, 9, 0) == 18
"""


def test_synthesize_linked_helpers_with_protected_examples(tmp_path, monkeypatch):
    repo, runs = workspace(tmp_path, monkeypatch, {
        "costs.py": "RATE = 2\n", "invoice.py": "TAX = 1\n", "test_order.py": CHECKS,
    })
    state = run(repo, runs)
    assert set(state["changed_paths"]) == {"costs.py", "invoice.py"}
    patch = Path(state["patch"]).read_text()
    assert "def subtotal(" in patch and "def total(" in patch and "from costs import subtotal" in patch
    assert state["project_intelligence"]["choices"][0]["family"] == "synthesis"


@pytest.mark.parametrize("body", ["assert costs.subtotal(1, 2) == 2", "assert costs.subtotal(1, setup()) == 2"])
def test_no_helper_from_unchecked_examples(tmp_path, body):
    (tmp_path / "test_order.py").write_text("import costs\ndef test_totals():\n    " + body + "\n")
    (tmp_path / "costs.py").write_text("RATE = 1\n")
    items = adaptive_edits.helpers(tmp_path.resolve(), "test_order.py::test_totals",
                                   ["missing function", "costs", "subtotal"], {"costs.py"}, lambda: None)
    assert not list(items)


def test_sync_reads_must_be_explicitly_scoped():
    args = [*BASE, "--compact-sync-reads"]
    parser = orchestrator.build_parser()
    with pytest.raises(ValueError, match="sync-reads"):
        validate(parser.parse_args(args))
    from modai.models.compact import MODEL
    args[args.index("cpu")] = "model"
    args.extend(["--model", MODEL, "--compact-checkpoint", "/store", "--compact-grammar",
                 "--compact-quality", "adaptive", "--compact-candidates", "1", "--strata-lab", "/lab"])
    with pytest.raises(ValueError, match="sync-reads"):
        validate(parser.parse_args(args))
    validate(parser.parse_args(args + ["--compact-ssd"]))


def test_rejected_family_gets_lower_priority_before_model_vote(tmp_path, monkeypatch):
    # An exact local choice outranks global popularity. Imported hints can only
    # order the options and cannot supply their replacement code.
    guard = repo_repair.Option("p.py", "guard", ((1, "old", "new"),))
    alternative = repo_repair.Option("p.py", "fallback", ((1, "old", "other"),))
    spec = repo_repair.Failure("test_p.py::test_zero", "assertion", [guard, alternative], "empty-input")
    memory = dict(share=True, schema="schema", attempts=[], choices=[])
    prior(tmp_path, "1", "old", "guard", success=False)
    search = SimpleNamespace(
        run_dir=tmp_path / "new", functions=[spec], solver="cpu", inference=None,
        history=dict(learn=True, trials=[]), persist=lambda: None,
        state=dict(workspace="current", test_baseline={"test_p.py": "test"}, base_commit="a",
                   project_intelligence=memory))
    harness = SimpleNamespace(allow_project_commands=True, workspace=tmp_path,
                              coding_tools=SimpleNamespace(protected=search.state["test_baseline"]),
                              session=SimpleNamespace(aborted=False, pending=lambda: False),
                              deadline=None, _model_calls=1)
    monkeypatch.setattr(repo_repair, "git", lambda root, *args: b"a" if args[0] == "rev-parse" else b"")
    seen = []
    def reject(harness, choices, node):
        seen.append(choices[0])
        return False
    monkeypatch.setattr(repo_repair, "verify", reject)
    assert repo_repair.choose(search, harness) is None
    assert seen == [alternative, guard]
    assert memory["next_step"] == "inspect_unresolved_failure"
    seen.clear()
    key = repair_evidence.digest([spec.node, guard.key])
    monkeypatch.setattr(repo_repair, "recall", lambda *args: ({key}, set()))
    assert repo_repair.choose(search, harness) is None
    assert seen == [guard, alternative]
