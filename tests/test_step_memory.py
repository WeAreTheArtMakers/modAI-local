"""A staged repair is a hint only while its independent evidence still matches."""
import hashlib
import json
from pathlib import Path
from shutil import copytree

import pytest

from modai.core.long_memory import LongMemory
from modai.core.neural_memory import promote


@pytest.fixture
def replay(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    root = tmp_path / "project"
    root.mkdir()
    (root / "unit.py").write_text("import dep\ndef twice(x):\n    return dep.twice(x)\n")
    (root / "dep.py").write_text("def twice(x): return 2*x\n")
    (root / "test_unit.py").write_text("from unit import twice\ndef test_two(): assert twice(1)==2\n")
    run = tmp_path / "runs" / "one"
    run.mkdir(parents=True)
    copytree(root, run / "checkout")
    (run / "session.jsonl").write_text("")
    patch = run / "changes.patch"
    patch.write_text("a patch")
    sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    node, target = "test_unit.py::test_two", "unit.py:twice"
    checks = [{"name": name, "verdict": "PASS"} for name in ("pytest", "test_integrity")]
    stage = dict(name="stage_test", verdict="PASS", details=dict(target=target, node=node))
    state = dict(status="completed", isolated=True, offline=True, long_memory=True,
        workspace=str(root.resolve()), base_commit="abc", patch=str(patch),
        verification=dict(verdict="PASS", checks=checks+[stage]),
        delivery=dict(verdict="PASS", checks=checks, base_commit="abc", sha256=sha(patch)),
        staged=dict(accepted={"unit.py": dict(test=node, target=target, sha256=sha(root / "unit.py"))}))
    (run / "state.json").write_text(json.dumps(state))
    assert promote(root, run, state, "guarded")
    return root, run, LongMemory(root, "guarded", runs=run.parent)


def test_verified_step_whole_bounded_and_not_self_recalled(replay):
    root, run, memory = replay
    window = memory.trace("unit.py")["window"]
    hit = window["hits"][0]
    assert hit["via"] == "verified_step" and hit["inputs"] == 3
    assert hit["test"] == "test_unit.py::test_two" and window["bytes"] <= window["limit"]
    assert not memory.window("unit.py", tokens=8)["hits"]
    assert not memory.window("unit.py", current=run.name)["hits"]
    assert not LongMemory(root, "guarded").window("unit.py")["hits"]
    assert not LongMemory(root, "strict", runs=run.parent).window("unit.py")["hits"]


@pytest.mark.parametrize("name", ["unit.py", "dep.py", "test_unit.py", "pytest.ini"])
def test_drift_is_local_to_active_checkout(replay, name):
    root, run, memory = replay
    (run / "checkout" / name).write_text("# edited")
    assert not memory.window("test", root=run / "checkout", targets=["unit.py"])["hits"]
    assert memory.window("unit.py", root=root)["hits"]


@pytest.mark.parametrize("kind", ["demoted", "patch", "state", "cloud", "timed_out", "missing_guard"])
def test_untrusted_receipt_cannot_qualify(replay, kind):
    _, run, memory = replay
    if kind == "demoted":
        memory.sync(run, verified=False)
    elif kind in ("patch", "state"):
        (run / ("changes.patch" if kind == "patch" else "state.json")).write_text("tampered")
    else:
        path = run / "state.json"
        state = json.loads(path.read_text())
        if kind == "cloud":
            state["cloud_allowed"] = True
        if kind == "timed_out":
            state["delivery"]["pytest_timed_out"] = True
        if kind == "missing_guard":
            state["verification"]["checks"].pop()
        path.write_text(json.dumps(state))
    assert not memory.window("unit.py")["hits"]


@pytest.mark.parametrize("target", ["dep.py", "test_unit.py"])
def test_reverse_links_recheck_the_entire_approved_step(replay, target):
    root, run, memory = replay
    lookup = memory.trace(target)
    assert lookup["version"] == 4
    hit, = lookup["window"]["hits"]
    assert hit["via"] == "verified_dependency" and hit["target"] == "unit.py:twice"
    assert len(memory.window("unit.py dep.py")["hits"]) == 1
    (root / "unit.py").write_text("def twice(n): return 4*n")
    assert not memory.window(target)["hits"]


def test_delivery_history_rechecks_code_and_only_includes_known_reasons(replay):
    root, run, memory = replay
    receipt = run / "state.json"
    state = json.loads(receipt.read_text())
    state.pop("staged")
    state.update(changed_paths=["unit.py", "dep.py"], attempt_failures=[
        {"reason": "timeout"}, {"reason": "print('not trusted')"}])
    receipt.write_text(json.dumps(state))
    assert promote(root, run, state, "guarded")
    hit, = memory.window("unit.py")["hits"]
    assert hit["via"] == "delivery_history"
    assert "timeout" in hit["excerpt"] and "trusted" not in hit["excerpt"]
    assert not memory.window("unit.py", tokens=2)["hits"]
    (root / "dep.py").write_text("# drift")
    assert not memory.window("unit.py")["hits"]
