"""Verified multi-module and validation hints never replay archived source."""
import hashlib
from shutil import copytree
import sqlite3
import subprocess

import pytest

from modai.core.guard_memory import recall
from modai.core.long_memory import LongMemory
from modai.core.neural_memory import promote
from modai.core.patch_memory import PatchMemory
from modai.quality.independent import snapshot


def git(path, *args):
    return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                                    *args], cwd=path)


def evidence(tmp_path, monkeypatch, *, predicate="value < 1", linked=True, both=True, task=None):
    monkeypatch.setenv("HOME", str(tmp_path))
    for key in ("MODAI_TEST_LEARNING", "PYTEST_ADDOPTS", "MODAI_REVIEW_MAX_TESTS"):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-q")
    (root / "normalize.py").write_text("def norm(value):\n    return value\n")
    (root / "rate.py").write_text(("from normalize import norm\n" if linked else "") +
                                  "def compute(value):\n    return norm(value)\n")
    (root / "test_rate.py").write_text("from rate import compute\ndef test_rate(): assert compute(3) == 3\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "before")
    run = tmp_path / "runs" / "example"
    run.mkdir(parents=True)
    checkout = run / "checkout"
    copytree(root, checkout)
    (run / "session.jsonl").write_text("")
    names = ["rate.py", "normalize.py"] if both else ["normalize.py"]
    for name in names:
        target = checkout / name
        target.write_text(target.read_text().replace("    return ", f"    if {predicate}:\n        return 0\n    return "))
    patch = run / "changes.patch"
    patch.write_bytes(git(checkout, "diff", "--binary", "HEAD"))
    base = git(checkout, "rev-parse", "HEAD").decode().strip()
    checks = [dict(name=name, verdict="PASS") for name in ("test_integrity", "pytest")]
    state = dict(status="completed", isolated=True, auto_mode=True, offline=True, write_allowed=True,
                 long_memory=True, workspace=str(root.resolve()), patch=str(patch), base_commit=base,
                 verification=dict(verdict="PASS", checks=checks),
                 delivery=dict(verdict="PASS", base_commit=base, checks=checks, pytest_counts=dict(passed=1),
                               sha256=hashlib.sha256(patch.read_bytes()).hexdigest()), changed_paths=names,
                 task=task or "Fix bounds in " + " and ".join(names))
    archive = LongMemory(root, "guarded", runs=tmp_path / "runs")
    memory = PatchMemory(archive, root, snapshot(root, "guarded"), {})
    return root, run, state, archive, memory


@pytest.mark.parametrize("fault", ["none", "no_import", "bad_digest", "drift", "disabled", "new_test",
                                   "expired", "offline", "other_family", "conflict", "missing_integrity"])
def test_group_hints_are_conservative(tmp_path, monkeypatch, fault):
    root, run, state, archive, memory = evidence(tmp_path, monkeypatch, linked=fault!="no_import")
    if fault == "bad_digest":
        (run / "changes.patch").write_bytes(b"different")
    if fault == "offline":
        state["offline"] = False
    if fault == "missing_integrity":
        state["verification"]["checks"] = [dict(name="pytest", verdict="PASS")]
    promote(root, run, state, "guarded")
    task = "Check the limit in normalize.py and rate.py"
    if fault == "drift":
        (root / "rate.py").write_text("# different\n")
    if fault == "new_test":
        (root / "test_rate.py").write_text("# different\n")
        git(root, "commit", "-qam", "new test")
    if fault == "disabled":
        monkeypatch.setenv("MODAI_TEST_LEARNING", "0")
    if fault == "other_family":
        task = "Fix missing key in normalize.py and rate.py"
    with sqlite3.connect(archive.path) as db:
        if fault == "expired":
            db.execute("UPDATE groups_v6 SET seen=0")
        if fault == "conflict":
            db.execute("INSERT INTO failed_patches SELECT success,fingerprint,seen FROM groups_v6")
    before = git(root, "diff", "HEAD", "--binary")
    status = git(root, "status", "--porcelain")
    hint = recall(memory, task)
    if fault == "none":
        assert "endpoints" in hint and "connected module" in hint
        assert archive.trace("rate")["repairs"]["multi_file"] == 1
        assert memory.counters == {"guard_guidance": 1}
    else:
        assert hint is None
    assert git(root, "diff", "HEAD", "--binary") == before
    assert git(root, "status", "--porcelain") == status


@pytest.mark.parametrize(("task","predicate","expected"), [
    ("Validate input in normalize.py", "not isinstance(value, int)", "boolean"),
    ("Missing key in normalize.py", "'cost' not in value", "falsy"),
    ("Fix bounds in normalize.py", "value <= 0", "endpoints"),
])
def test_single_validation_guard(tmp_path, monkeypatch, task, predicate, expected):
    root, run, state, archive, memory = evidence(tmp_path, monkeypatch, predicate=predicate, both=False, task=task)
    assert promote(root, run, state, "guarded")
    hint = recall(memory, task)
    assert expected in hint and predicate not in hint
    assert archive.trace("rate")["repairs"]["guards"] == 1
