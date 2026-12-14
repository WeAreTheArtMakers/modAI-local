"""Use real protected tests in separate checkouts, plus negative controls."""
import hashlib
import json
from pathlib import Path

import pytest

from modai.quality import counterexamples, delivery_history
from modai.quality.independent import snapshot
from modai.quality.regression_memory import recall
from modai.quality.review import replay
from modai.quality.delivery import replay as deliver
from modai.orchestration.durable import build_patch, git, isolated_copy


@pytest.fixture
def reader(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "project"
    root.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.delenv("MODAI_PYTEST_TIMEOUT", raising=False)
    git(root, "init", "-q")
    source = root / "reader.py"
    source.write_text(
        'class Pager:\n'
        '    max_output_chars = 500\n'
        '    def read(self, path, start_line=1, end_line=400):\n'
        '        lines = path.read_text(encoding="utf-8").splitlines()\n'
        '        visible = lines[start_line - 1:end_line]\n'
        '        full = "\\n".join(visible)\n'
        '        return dict(content=full[:self.max_output_chars], total_lines=len(lines),\n'
        '                    end_line=min(end_line, len(lines)), truncated=len(full) > self.max_output_chars)\n',
        encoding="utf-8")
    (root / "test_reader.py").write_text(
        'from reader import Pager\n'
        'def test_view(tmp_path):\n'
        '    path = tmp_path / "data"\n'
        '    path.write_text("first\\nlast row", encoding="utf-8")\n'
        '    assert Pager().read(path)["content"] == "first\\nlast row"\n', encoding="utf-8")
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "base")
    baseline = snapshot(root, "guarded")
    case = dict(path="reader.py", node="test_reader.py::test_view", line=8,
                exception="PartialRowError", relation=["partial_row", "Pager", "read"])
    runs = root.parent / "runs"
    monkeypatch.setattr(delivery_history, "RUNS", runs)
    archive = runs / "archived"
    archive.mkdir(parents=True)
    patch = archive / "changes.patch"
    patch.write_bytes(b"old verified diff")
    state = dict(workspace=str(root), engine="coding-harness", status="completed", isolated=True,
                 handoff={"profile": "guarded"}, verification={"verdict": "PASS"},
                 test_baseline=baseline, base_commit="old", changed_paths=["reader.py"],
                 patch=str(patch), review_case=case, delivery=dict(
                     base_commit="old", sha256=hashlib.sha256(patch.read_bytes()).hexdigest(), verdict="PASS",
                     checks=[dict(name=n, verdict="PASS") for n in ("pytest", "pytest_replay", "test_integrity")]))
    (archive / "state.json").write_text(json.dumps(state), encoding="utf-8")
    return root, runs, baseline, case


def test_recall_requires_verified_matching_artifact_and_same_protected_case(reader):
    root, runs, baseline, case = reader

    def lookup(profile="guarded", changed=("reader.py",), current=None):
        return recall(root, runs, root, baseline, changed, profile, current)
    assert len(lookup()) == 1
    assert not lookup(profile="strict")
    assert not lookup(changed=["other.py"])
    assert not lookup(current=case)
    baseline["test_reader.py"] = "changed"
    assert not lookup()
    baseline.update(snapshot(root, "guarded"))
    (runs / "archived" / "changes.patch").write_bytes(b"modified")
    assert not lookup()


def test_regression_blocks_delivery_even_when_normal_test_still_passes(reader):
    root, runs, baseline, case = reader
    assert replay(root, baseline, case, trusted=True).verdict == "PASS"
    state = dict(status="completed", task="Edit reader.py", changed_paths=["reader.py"],
                 verification={"verdict": "PASS"}, test_baseline=baseline)
    work = isolated_copy(root, root.parent / "work", state)
    source = work / "reader.py"
    source.write_text(source.read_text(encoding="utf-8").replace(
        "truncated=len(full) > self.max_output_chars", "truncated=False"), encoding="utf-8")
    assert replay(work, baseline, case, trusted=True).verdict == "FAIL"
    patch = build_patch(work, state, "guarded")
    report = deliver(root, patch, state, "guarded", trusted=True)
    assert report["verdict"] == "FAIL"
    assert report["recalled_diagnostics"] == ["partial_row"]
    assert report["checks"][-1]["name"] == "regression_replay"
    assert not git(root, "status", "--porcelain")


def test_incomplete_counterexamples_and_ambiguous_strategies_are_rejected():
    assert counterexamples.check("partial_row", {}, None, None) is None
    assert counterexamples.check("exact_width", {"total_lines": 0, "truncated": False}, None, None) is None
    assert counterexamples.edits("search_rows", "assume_full", "x", "x") is None
    assert counterexamples.edits("partial_row", "report_clipping", "unknown", "unknown") is None
    assert counterexamples.edits("exact_width", "count_once", "if x:", "if x:") is None


def _pin(reader, *, ordinary=False):
    from modai.quality.regression_memory import remember, _index

    root, runs, baseline, case = reader
    directory = runs / "20261214-050000-000001"
    (runs / "archived").rename(directory)
    record = directory / "state.json"
    state = json.loads(record.read_text(encoding="utf-8"))
    state["patch"] = str(directory / "changes.patch")
    if ordinary:
        state["review_case"].pop("relation")
        state["review_case"]["exception"] = "ValueError"
    record.write_text(json.dumps(state), encoding="utf-8")
    assert remember(root, directory, "guarded")
    index = _index(root, "guarded") / directory.name
    assert index.stat().st_size == 128 and index.stat().st_mode & 0o777 == 0o600
    assert case["node"] not in index.read_text(encoding="ascii")
    return directory, index


def test_project_pins_keep_verified_checks_after_other_projects_fill_global_history(reader):
    from modai.quality.regression_memory import remembered_tests

    root, runs, baseline, case = reader
    directory, index = _pin(reader)
    for i in range(251):
        (runs / f"later-{i}").mkdir()
    changed = ["reader.py"]
    args = root, runs, baseline, changed, "guarded"
    assert remembered_tests(*args) == [case["node"]]
    assert remembered_tests(*args, exclude=[case["node"]]) == []
    assert len(recall(root, runs, root, baseline, changed, "guarded")) == 1
    assert not remembered_tests(root, runs, baseline, ["other.py"], "guarded")
    assert not remembered_tests(root, runs, baseline, changed, "strict")
    record = directory / "state.json"
    record.write_bytes(record.read_bytes() + b" ")
    assert not remembered_tests(*args)
    assert not recall(root, runs, root, baseline, changed, "guarded")


def test_ordinary_reproductions_can_rank_tests_but_cannot_claim_a_diagnostic(reader):
    from modai.quality.regression_memory import remembered_tests

    root, runs, baseline, case = reader
    directory, _ = _pin(reader, ordinary=True)
    args = root, runs, baseline, ["reader.py"], "guarded"
    assert remembered_tests(*args) == [case["node"]]
    assert not recall(root, runs, root, baseline, ["reader.py"], "guarded")
    baseline["test_reader.py"] = "other"
    assert not remembered_tests(*args)
    baseline.update(snapshot(root, "guarded"))
    (directory / "changes.patch").write_bytes(b"changed")
    assert not remembered_tests(*args)


def test_unverified_or_corrupt_pins_cannot_supply_test_names(reader):
    from modai.quality.regression_memory import remember, remembered_tests

    root, runs, baseline, _ = reader
    directory, index = _pin(reader)
    index.write_text("0" * 128, encoding="utf-8")
    assert not remembered_tests(root, runs, baseline, ["reader.py"], "guarded")
    record = directory / "state.json"
    state = json.loads(record.read_text(encoding="utf-8"))
    state["delivery"]["verdict"] = "FAIL"
    record.write_text(json.dumps(state), encoding="utf-8")
    assert not remember(root, directory, "guarded")
    assert not remembered_tests(root, runs, baseline, ["reader.py"], "guarded")


def test_index_bound_prunes_references_only(reader, monkeypatch):
    from modai.quality import regression_memory as memory

    root, runs, baseline, _ = reader
    directory, index = _pin(reader)
    monkeypatch.setattr(memory, "MAX_RUNS", 1)
    later = runs / "20261214-060000-000002"
    later.mkdir()
    state = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    state["patch"] = str(later / "changes.patch")
    (later / "state.json").write_text(json.dumps(state), encoding="utf-8")
    (later / "changes.patch").write_bytes((directory / "changes.patch").read_bytes())
    assert memory.remember(root, later, "guarded")
    assert not index.exists() and (index.parent / later.name).is_file()
    assert (directory / "state.json").is_file() and (directory / "changes.patch").is_file()


def test_remembered_test_can_reject_a_candidate_before_the_full_suite(reader, monkeypatch):
    from unittest.mock import Mock
    from modai.core.harness import CodingHarness

    root, runs, baseline, case = reader
    _pin(reader, ordinary=True)
    monkeypatch.delenv("MODAI_REVIEW_MAX_TESTS", raising=False)
    agent = CodingHarness(runtime=Mock(), workspace=root, run_dir=runs / "current",
                          task="Fix reader.py", allow_project_commands=True)
    agent.review_project = root
    agent.coding_tools.protected = baseline
    agent.coding_tools.mutated_paths.add("reader.py")
    execute = Mock(return_value={"exit_code": 1, "output": "assertion failed"})
    agent.verifier.command_runner = execute
    report = agent._verify()
    assert report.verdict == "FAIL"
    execute.assert_called_once()
    assert execute.call_args.args[0][-2:] == ["-x", case["node"]]
    checks = {check.name: check for check in report.checks}
    assert checks["pytest_impact"].verdict == "FAIL"
    assert checks["pytest_impact"].details["remembered"] == [case["node"]]
    assert checks["test_integrity"].verdict == "PASS"
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k some_filter")
    execute.reset_mock()
    assert agent._verify().verdict == "FAIL"
    assert "-x" not in execute.call_args.args[0]
