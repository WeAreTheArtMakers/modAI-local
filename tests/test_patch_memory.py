"""Replay protected negative evidence across isolated Git runs."""
from types import SimpleNamespace
from unittest.mock import Mock
import sqlite3
import subprocess
import time

import pytest

from modai.core.long_memory import LongMemory
from modai.core.patch_memory import PatchMemory, TTL
from modai.core.ssd_edit import alternative, propose
from modai.models.base import ModelResponse
from modai.quality.independent import snapshot
from modai.quality.project import CheckResult, VerificationReport


def git(root, *args):
    subprocess.run(["git", "-c", "user.email=fixture@example.invalid", "-c", "user.name=Fixture",
                    *args], cwd=root, check=True, capture_output=True)


SOURCE = "def classify(x):\n    return x + 1\n"
TEST = "from item import classify\ndef test_item(): assert classify(True) == 0\n"
BAD = "if not isinstance(x, int):\n    return 0"
PLAN = ("item.py", SOURCE.rstrip(), 1)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for key in ("PYTEST_ADDOPTS", "MODAI_TEST_LEARNING", "MODAI_REVIEW_MAX_TESTS"):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path / "work"
    root.mkdir()
    git(root, "init", "-q")
    for name, content in (("item.py", SOURCE), ("peer.py", "rate = 0\n"), ("test_item.py", TEST)):
        (root / name).write_text(content)
    git(root, "add", ".")
    git(root, "commit", "-qm", "initial")
    archive = LongMemory(root, "guarded")
    return PatchMemory(archive, root, snapshot(root, "guarded"), {})


def failure(kind="pytest", text="E       assert 2 == 0", status=1, integrity="PASS"):
    details = {"exit_code": status, "nodes": ["test_item.py::test_item"]}
    check = CheckResult(kind, "FAIL", [text + "\nFAILED test_item.py::test_item[True] - AssertionError\n1 failed in 0.02s"], details)
    return VerificationReport("FAIL", [check, CheckResult("test_integrity", integrity)], 1, ["item.py"])


def generation(content):
    return SimpleNamespace(generate=Mock(return_value=ModelResponse(content=content)))


def apply_bad(mem):
    call = propose(generation(BAD), "guard", PLAN)[0].tool_calls[0]
    (mem.root / "item.py").write_text(call.arguments["edits"][0]["new"] + "\n")
    return call, mem.signature(["item.py"])


def test_exact_output_recalled_across_runs_and_expires(project, monkeypatch):
    mem = project
    call, key = apply_bad(mem)
    assert key
    mem.observe(key, ["item.py"], failure())
    assert mem.counters == {"learned": 1}
    with sqlite3.connect(mem.path) as db:
        sig, test, seen = db.execute("SELECT * FROM failed_patches").fetchone()
        assert sig == key and len(test) == len(sig) == 32
    other = mem.root.parent / "second"
    git(mem.root.parent, "clone", "-q", str(mem.root), str(other))
    archive = LongMemory(mem.root, "guarded")
    assert archive.trace("item.py")["failed_patches"]["active"] == 1
    fresh = PatchMemory(archive, other, snapshot(other, "guarded"), {})
    assert fresh.repeated_insertion(call) and fresh.counters["blocked"] == 1
    assert (other / "item.py").read_text() == SOURCE
    assert not PatchMemory(LongMemory(other, "guarded"), other, mem.baseline, {}).repeated_insertion(call)
    assert not PatchMemory(LongMemory(mem.root, "strict"), other, mem.baseline, {}).repeated_insertion(call)
    monkeypatch.setattr(time, "time", lambda: seen + TTL + 1)
    assert not fresh.repeated_insertion(call)


@pytest.mark.parametrize("name", ["peer.py", "test_item.py", "item.py", "pytest.ini"])
def test_different_tree_test_or_candidate_is_eligible(project, name):
    call, key = apply_bad(project)
    project.observe(key, ["item.py"], failure("pytest_impact"))
    assert project.rejected(key)
    (project.root / "item.py").write_text(SOURCE)
    (project.root / name).write_text("# revision\n" + (SOURCE if name == "item.py" else ""))
    assert not project.repeated_insertion(call)
    git(project.root, "add", name)
    git(project.root, "commit", "-qm", "new revision")
    assert not project.repeated_insertion(call)


def test_multifile_patch_never_rejects_its_parts(project):
    _, key = apply_bad(project)
    (project.root / "peer.py").write_text("rate = 1\n")
    both = ["item.py", "peer.py"]
    pair = project.signature(both)
    assert pair and pair != key
    project.observe(pair, both, failure())
    assert project.rejected(project.signature(both[::-1]))
    assert not project.rejected(key)
    (project.root / "item.py").write_text("def classify(x): return 0\n")
    assert not project.rejected(project.signature(both))


@pytest.mark.parametrize("report", [
    failure(status=2), failure(text="TimeoutError: timed out"), failure(kind="npm test"),
    failure(text="E  ModuleNotFoundError: missing"), failure(integrity="FAIL"),
    failure(text="E  TypeError: bad\npeer.py:1: TypeError"),
    failure(text="E  AssertionError: TimeoutError"), failure(text="E  assertion missing"),
])
def test_inconclusive_failures_do_not_poison_memory(project, report):
    _, key = apply_bad(project)
    project.observe(key, ["item.py"], report)
    assert not project.rejected(key)


def test_runtime_error_requires_changed_frame_and_stable_candidate(project, monkeypatch):
    _, key = apply_bad(project)
    report = failure(text="E  TypeError: bad\nitem.py:1: TypeError")
    (project.root / "item.py").write_text("other = True")
    project.observe(key, ["item.py"], report)
    assert not project.rejected(key)
    apply_bad(project)
    project.observe(key, ["item.py"], report)
    assert project.rejected(key)
    for env, value in (("MODAI_TEST_LEARNING", "0"), ("PYTEST_ADDOPTS", "-k other")):
        monkeypatch.setenv(env, value)
        assert project.signature(["item.py"]) is None
        monkeypatch.delenv(env)


def test_retry_is_an_expression_with_no_new_statements():
    first, ok = propose(generation(BAD), "guard", PLAN)
    assert ok
    alt = alternative(first.tool_calls[0], PLAN)
    assert "type(x) is not int" in alt[0]
    runtime = generation("type(x) is not int")
    response, ok = propose(runtime, "guard", PLAN, redirect=alt)
    assert ok and "if type(x) is not int:" in response.tool_calls[0].arguments["edits"][0]["new"]
    assert "CONDITION" in runtime.generate.call_args.args[0][1]["content"]
    for content in ["if x:", "x; pass", "x:\n    return 9", "x\npass"]:
        assert not propose(generation(content), "guard", PLAN, redirect=alt)[1]


def test_response_with_error_is_not_an_edit():
    runtime = generation(BAD)
    runtime.generate.return_value.error_code = "timed_out"
    assert not propose(runtime, "guard", PLAN)[1]


@pytest.mark.parametrize("correct", [False, True])
def test_repeated_guard_is_never_written_or_tested(project, correct):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    call, key = apply_bad(project)
    project.observe(key, ["item.py"], failure())
    (project.root / "item.py").write_text(SOURCE)
    runtime = ScriptedRuntime([])
    runtime.model = "llamacpp:sample"
    retry = "type(x) is not int" if correct else "not isinstance(x, int)"
    runtime.generate = Mock(side_effect=[ModelResponse(content=BAD), ModelResponse(content=retry)])
    h = CodingHarness(runtime=runtime, workspace=project.root, run_dir=project.root.parent / "run",
                      context_size=2048, compaction_reserve_tokens=800, allow_project_commands=True,
                      task="Edit only item.py. Fix classify(x). Insert before line 2 to check the input.",
                      write_allowed=True)
    h.coding_tools.protected = project.baseline
    h.focus_local = h.ssd_focused = True
    h.patch_memory = project
    if correct:
        h.verifier.verify = Mock(wraps=h.verifier.verify)
        result = h.run()
        assert result.status == "completed" and result.verification["verdict"] == "PASS"
        assert runtime.generate.call_count == 2 and project.counters["blocked"] == 1
        assert h.verifier.verify.call_count == 1
        assert "if type(x) is not int:" in (project.root / "item.py").read_text()
        return
    h.verifier.verify = Mock(side_effect=AssertionError("must not retest rejected edit"))
    result = h.run()
    assert result.status == "needs_attention" and "blocked" in result.final
    assert runtime.generate.call_count == 2 and project.counters["blocked"] == 2
    assert not h.coding_tools.mutated_paths and (project.root / "item.py").read_text() == SOURCE


def test_standard_verification_blocks_only_the_whole_failed_patch(project):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    apply_bad(project)
    (project.root / "peer.py").write_text("rate = 1\n")
    changed = ["item.py", "peer.py"]
    project.observe(project.signature(changed), changed, failure())
    h = CodingHarness(runtime=ScriptedRuntime([]), workspace=project.root, run_dir=project.root.parent / "run",
                      task="Fix the regression", write_allowed=True, allow_project_commands=True)
    h.coding_tools.protected = project.baseline
    h.coding_tools.mutated_paths.update(changed)
    h.patch_memory = project
    h.verifier.verify = Mock(side_effect=AssertionError("must not retest rejected edit"))
    report = h._verify()
    assert report.verdict == "FAIL" and report.checks[0].name == "repeated_patch"
    assert project.counters["blocked"] == 1


def documented_repair(project):
    from hashlib import sha256
    mem = project
    call, failed = apply_bad(mem)
    mem.observe(failed, ["item.py"], failure())
    (mem.root / "item.py").write_text(SOURCE)
    assert mem.repeated_insertion(call)
    (mem.root / "item.py").write_text(SOURCE.replace("    return x + 1",
        "    if type(x) is not int:\n        return 0\n    return x + 1"))
    checks = [CheckResult("pytest", "PASS", [], {"exit_code": 0}), CheckResult("test_integrity", "PASS")]
    mem.observe(mem.signature(["item.py"]), ["item.py"], VerificationReport("PASS", checks, 1, ["item.py"]))
    run = mem.root.parent / "run"
    run.mkdir()
    patch = run / "changes.patch"
    patch.write_bytes(subprocess.check_output(["git", "diff", "--binary", "HEAD"], cwd=mem.root))
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=mem.root, text=True).strip()
    source = mem.root
    git(run, "clone", "-q", str(source), "checkout")
    git(run / "checkout", "apply", str(patch))
    (source / "item.py").write_text(SOURCE)
    verification = {"verdict": "PASS", "checks": [{"name": "pytest", "verdict": "PASS"}]}
    state = dict(workspace=str(source), isolated=True, long_memory=True, auto_mode=True, status="completed",
                 patch=str(patch), patch_memory=mem.counters, base_commit=base, changed_paths=["item.py"],
                 verification=verification, delivery={**verification, "pytest_counts": {"passed": 1},
                     "base_commit": base, "sha256": sha256(patch.read_bytes()).hexdigest()})
    return run, state, call


def test_repair_only_guides_after_delivery_and_across_runs(project):
    from modai.core.neural_memory import promote
    run, state, call = documented_repair(project)
    archive = LongMemory(project.root, "guarded")
    assert archive.trace("item.py")["repairs"]["verified"] == 0
    assert promote(project.root, run, state, "guarded")
    assert archive.trace("item.py")["repairs"]["verified"] == 1
    fresh = PatchMemory(archive, project.root, project.baseline, {})
    assert fresh.repeated_insertion(call)
    recovered = fresh.reconstruct(call, PLAN)
    assert "type(x) is not int" in recovered.arguments["edits"][0]["new"]
    assert "not isinstance" in call.arguments["edits"][0]["new"]
    different = PatchMemory(archive, project.root, project.baseline, {}, "different task")
    assert different.repeated_insertion(call) and different.reconstruct(call, PLAN) is None
    fresh.exact = b"x" * 32
    assert fresh.reconstruct(call, PLAN) is None
    hint, branch = fresh.redirect(("retry", None))
    assert "assertion" in hint and "exact type" in hint and fresh.counters["guided"] == 1
    assert (project.root / "item.py").read_text() == SOURCE
    with sqlite3.connect(archive.path) as db:
        db.execute("UPDATE outcomes_v4 SET strategy='unsafe text'")
    assert fresh.repeated_insertion(call)
    assert fresh.redirect(("retry", None)) == ("retry", None)


@pytest.mark.parametrize("fault", ["timeout", "no_tests", "edited", "patch", "no_memory", "digest", "changed_tree"])
def test_v4_rejects_incomplete_or_changed_evidence(project, fault):
    from modai.core.neural_memory import promote
    run, state, _ = documented_repair(project)
    if fault == "timeout":
        state["delivery"]["pytest_timed_out"] = True
    elif fault == "no_tests":
        state["delivery"]["pytest_counts"] = {"passed": 0}
    elif fault == "edited":
        (run / "checkout/item.py").write_text("x = 1")
    elif fault == "patch":
        (run / "changes.patch").write_text("fake")
    elif fault == "digest":
        state["patch_memory"]["candidate_pair"][1] = "f" * 64
    elif fault == "changed_tree":
        (run / "checkout/peer.py").write_text("rate = 2")
    else:
        state["no_project_memory"] = True
    promote(project.root, run, state, "guarded")
    assert LongMemory(project.root, "guarded").trace("item.py")["repairs"]["verified"] == 0


@pytest.mark.parametrize(("predicate", "remaining", "op"), [
    ("not isinstance(x, int) or x <= 0", "x <= 0", "or"),
    ("isinstance(x, int) and x > 1", "x > 1", "and"),
])
def test_retry_keeps_other_checks_without_echoing_the_failed_guard(predicate, remaining, op):
    response, valid = propose(generation(f"if {predicate}:\n    return 0"), "guard", PLAN)
    assert valid
    hint, branch = alternative(response.tool_calls[0], PLAN)
    assert "isinstance" not in hint and "type(x) is " in hint
    assert remaining in hint and f"Combine with {op}" in hint
    assert branch == "return 0"


@pytest.mark.parametrize("drift", ["none", "test", "source", "dependency", "expiry", "disabled",
                                   "unconfirmed", "contradiction", "different_guard", "test_import"])
def test_structural_guidance_never_transfers_code(project, monkeypatch, drift):
    from modai.core.neural_memory import promote
    run, state, _ = documented_repair(project)
    root = project.root
    archive = LongMemory(root, "guarded")
    if drift != "unconfirmed":
        assert promote(root, run, state, "guarded")
        assert archive.trace("item")["repairs"]["patterns"] == 1
    source = "def label(count):\n    return count + 1\n"
    test = TEST.replace("classify", "label")
    if drift == "source":
        source = source.replace("+ 1", "+ 2")
    if drift == "test":
        test = test.replace("True", "False")
    if drift == "test_import":
        test = test.replace("from item", "from other")
    if drift == "dependency":
        (root / "peer.py").write_text("rate = 2\n")
    if drift == "disabled":
        monkeypatch.setenv("MODAI_TEST_LEARNING", "0")
    with sqlite3.connect(archive.path) as db:
        if drift == "expiry":
            db.execute("UPDATE failed_patches SET seen=0")
        if drift == "contradiction":
            db.execute("INSERT INTO failed_patches SELECT success,scope,? FROM outcomes_v4", (int(time.time()),))
    (root / "item.py").write_text(source)
    (root / "test_item.py").write_text(test)
    git(root, "commit", "-qam", "rename")
    fresh = PatchMemory(archive, root, snapshot(root, "guarded"), {}, "new task")
    plan = ("item.py", source.rstrip(), 1)
    guard = BAD.replace("(x,", "(count,")
    if drift == "different_guard":
        guard = guard.replace("return 0", "return 1")
    call = propose(generation(guard), "guard", plan)[0].tool_calls[0]
    assert not fresh.repeated_insertion(call)
    assert fresh.analogous(call) == (drift == "none")
    assert fresh.reconstruct(call, plan) is None
    assert (root / "item.py").read_text() == source
