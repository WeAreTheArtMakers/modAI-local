import hashlib
import json
from modai.core.evidence_memory import assemble, failed_nodes, lessons


def test_history_splits_small_context_without_starving_failures():
    text, report = assemble(
        4096, "architecture " * 200, ["decision · " + "İ" * 900, "archive " * 200], ["failed edit · src.py"]
    )
    assert len(text.encode()) <= report["used_bytes"] <= 2048
    assert "failed edit" in text and len(report["layers"]) == 4


def test_memory_ranks_confirmed_failures_and_rechecks_success_bytes(tmp_path):
    repo = tmp_path.resolve()
    runs = repo / "runs"
    folder = runs / "001"
    folder.mkdir(parents=True)
    patch = folder / "changes.patch"
    patch.write_bytes(b"proof")
    state = dict(
        workspace=str(repo),
        engine="coding-harness",
        status="completed",
        isolated=True,
        write_allowed=True,
        changed_paths=["src.py"],
        model="local",
        model_plan=dict(category="repair"),
        base_commit="base",
        patch=str(patch),
        test_baseline={"test_x.py": "signature"},
        delivery=dict(
            base_commit="base", verdict="PASS", sha256=hashlib.sha256(patch.read_bytes()).hexdigest()
        ),
        verification=dict(verdict="PASS", checks=[dict(name="pytest", verdict="PASS")]),
    )
    (folder / "state.json").write_text(json.dumps(state))
    assert "verified edit" in lessons(repo, runs, state, "guarded")[0]
    patch.write_bytes(b"unverified")
    assert not lessons(repo, runs, state, "guarded")
    state.update(
        status="needs_attention",
        delivery={},
        verification=dict(
            verdict="FAIL",
            checks=[
                dict(
                    name="pytest",
                    verdict="FAIL",
                    errors=[
                        "FAILED test_x.py::test_real - AssertionError",
                        "FAILED ../test_escape.py::test_outside",
                    ],
                )
            ],
        ),
    )
    (folder / "state.json").write_text(json.dumps(state))
    assert "failed edit" in lessons(repo, runs, state, "guarded")[0]
    assert failed_nodes(repo, runs, state["test_baseline"], ["src.py"]) == ["test_x.py::test_real"]
    assert failed_nodes(repo, runs, {"test_x.py": "new"}, ["src.py"]) == []
    assert failed_nodes(repo, runs, state["test_baseline"], ["else.py"]) == []
    assert not lessons(repo.parent, runs, state, "guarded")


def test_parameterized_pytest_failures_recall_only_the_stable_parent(tmp_path):
    repo = tmp_path.resolve()
    folder = repo / "runs" / "001"
    folder.mkdir(parents=True)
    baseline = {"tests/test_listing.py": "sig"}
    node = "tests/test_listing.py::TestListing::test_file"
    errors = [f"FAILED {node}[ls-entries]\nFAILED {node}[find-matches] - AssertionError"]
    state = dict(
        workspace=str(repo),
        engine="coding-harness",
        status="needs_attention",
        isolated=True,
        write_allowed=True,
        changed_paths=["tools.py"],
        model="local",
        model_plan={"category": "repair"},
        test_baseline=baseline,
        verification=dict(verdict="FAIL", checks=[dict(name="pytest", verdict="FAIL", errors=errors)]),
    )
    (folder / "state.json").write_text(json.dumps(state))
    assert failed_nodes(repo, folder.parent, baseline, ["tools.py"]) == [node]
    assert not failed_nodes(repo, folder.parent, baseline, ["tools.py"], exclude=[node])
