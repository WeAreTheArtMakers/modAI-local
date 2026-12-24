"""Typed decisions are evidence, never a substitute for delivery tests."""
from collections import Counter
import hashlib
import itertools
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modai.core import compact_program as program, compact_repair as repair, compact_search
from modai.core.compact_create import validate
from modai.core.compact_skills import environment, verified_skills
from modai.models import compact
from modai.models.base import ModelResponse
from modai.models.operation_guide import OperationGuide
from modai.orchestration import recovery  # noqa: F401  loaded before a test replaces diagnose, or it keeps the replacement
from modai.orchestration.durable import git
from modai.orchestration.governor import MemoryGovernor
from modai.orchestration.scheduler import InferencePaused, ResourceSnapshot


def test_flags_are_opt_in():
    from orchestrator import build_parser
    parser = build_parser()
    base = ["--model", compact.MODEL, "--auto-mode", "--mode", "solo", "--trust-project-commands",
            "--no-internet", "--allow-write", "--low-memory", "--strata-lab", "/lab",
            "--compact-create", "Example.applescript", "--no-project-memory", "write it"]
    args = ["--compact-checkpoint", "/store", "--compact-candidates", "1"]
    for extra in (["--compact-repair"], args + ["--compact-synthesize"],
                  args + ["--compact-synthesize", "--compact-grammar", "--compact-create", "wrong.js"]):
        with pytest.raises(ValueError):
            validate(parser.parse_args(base + extra))
    validate(parser.parse_args(base + args + ["--compact-synthesize", "--compact-grammar"]))


@pytest.mark.parametrize("reply", ["", "  ", "val\nother", "val\n\n", "val\x00", "val\u2028more",
                                   "<|", "```code", "a" * 513, "pass"])
def test_line_replacement_is_bounded(reply):
    assert repair.splice("a\n    pass\nc\n", 2, reply) is None


def test_repair_location_and_context():
    source = "unrelated\nbefore\n    if ok\nafter\nsecret\n"
    for number in (0, -1, True, 6, 7):
        assert not repair.line_request(source, ".py", {"line": number}, "task")
    text = repair.line_request(source, ".py", {"line": 3, "kind": "missing colon"}, "task")[0]["content"]
    assert "missing colon" in text and "secret" not in text and "unrelated" not in text
    assert repair.splice(source, 3, "if ok:\n") == source.replace("if ok", "if ok:")
    assert repair.category("untrusted compiler path") == "syntax"


def test_live_python_repair_through_delivery(tmp_path, monkeypatch):
    import orchestrator
    from modai.orchestration import patch_search
    monkeypatch.setattr(patch_search, "diagnose", lambda *a, **k: pytest.fail("no source to trace"))
    def snapshot():
        return ResourceSnapshot(free_percent=35, swapout_pages_per_second=0, thermal="nominal")
    root = tmp_path.resolve()
    runs, repo = root / "runs", root / "repo"
    runs.mkdir()
    repo.mkdir()
    monkeypatch.setattr(Path, "home", lambda: root)
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(orchestrator, "mac_resource_snapshot", snapshot)
    monkeypatch.setattr(compact_search, "identity", lambda *a: "build")
    (repo / "test_check.py").write_text("def test_value():\n    import calc\n    assert calc.twice(7) == 14\n")
    git(repo, "init", "-q")
    git(repo, "add", "test_check.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "checks")
    engine = Mock(process=None, guide=None, governor=MemoryGovernor({}, snapshot))
    engine.store.path = root / "slot"
    engine.scope = {}
    engine.active.is_set.return_value = False
    engine.generate.side_effect = [("OK", {}), ("result = 7", {}), ("def twice(n)\n    return n*2", {}),
                                   ("def twice(n):", {})]
    monkeypatch.setattr(compact, "CompactEngine", lambda *a: engine)
    exit_code = orchestrator.main(["--workspace", str(repo), "--auto-mode", "--allow-write", "--mode", "solo",
        "--model", compact.MODEL, "--low-memory", "--no-internet", "--compact-learn", "--trust-project-commands",
        "--strata-lab", "/test", "--compact-checkpoint", str(root / "store"), "--compact-candidates", "1",
        "--compact-repair", "--compact-quality", "strict", "--compact-create", "calc.py", "Build twice"])
    state = json.loads(next(runs.glob("*/state.json")).read_text())
    trial, = state["compact_experience"]["trials"]
    assert trial["repair"]["line"] == 1 and trial["repair"]["kind"] == "missing colon"
    assert trial["digest"] != trial["original_digest"] and trial["repair"]["result"] == "passed"
    assert exit_code == 0 and state["delivery"]["verdict"] == "PASS"
    assert not (repo / "calc.py").exists()
    git(repo, "apply", "--check", state["patch"])


def vocab():
    return SimpleNamespace(token=[b"A", b" b", b"3", b"CC", b"word", b"C", b"2", b"B"].__getitem__)


def ranked():
    guide = OperationGuide(vocab(), program.MENUS)
    for _ in range(4):
        assert guide.choose([3, 0, 1, 2]) == 1
    return guide


def test_classification_needs_echo_and_valid_checkpoint():
    guide = ranked()
    assert not guide.confirmed and not guide.complete([0] * 3) and not guide.complete([0, 1, 0, 0])
    assert guide.complete([0] * 4)
    assert guide.choose([0]) == -1
    guide.reset([0], False)
    assert not guide.confirmed and guide.ranks == [{"argument": None}]
    assert guide.choose([3]) == -1 and guide.choose([4]) == 0
    with pytest.raises(InferencePaused):
        guide.reset([3], False)
    with pytest.raises(InferencePaused):
        guide.reset([0]*4, False)


def test_program_space_is_closed_and_distinct():
    assert len({program.render(ops) for ops in itertools.product(*program.MENUS)}) == 54
    with pytest.raises(ValueError):
        program.render(["argument", "character", "last", "anything else"])
    with pytest.raises(ValueError):
        program.render(["argument"])


def test_ranked_search_changes_only_supported_operations():
    guide = ranked()
    wanted = program.requirements("Use argument, last paragraph, log")
    plans = list(program.plans(guide, wanted, Counter()))
    assert plans == [tuple(guide.choices), ("argument", "paragraph", "last", "log")]
    guide.ranks[1].pop("paragraph")
    assert list(program.plans(guide, wanted, Counter())) == plans[:1]
    assert list(program.plans(ranked(), [set()]*4, Counter({(3, "log"): 1})))[1][-1] == "log"


def harness(tmp_path):
    return SimpleNamespace(session=SimpleNamespace(pending=lambda: False, aborted=False),
                           deadline=None, workspace=tmp_path, task="Return the last character of the argument",
                           compact_create="Example.applescript", runtime=Mock(), _model_calls=1)


def test_passing_test_alone_cannot_override_declared_requirement(tmp_path, monkeypatch):
    search = SimpleNamespace(history=dict(project_key="p", learn=False), engine=Mock(), rejected=set())
    reply = ModelResponse(content="AAAA")
    trial = {}
    check = Mock(return_value=("passed", []))
    monkeypatch.setattr(program, "evaluate", check)
    assert program.check_program(search, harness(tmp_path), ranked(), trial, reply)
    assert [c["result"] for c in trial["checks"]] == ["requirements", "passed"]
    assert check.call_count == 2 and "last item" in reply.tool_calls[0].arguments["content"]
    assert not (tmp_path / "Example.applescript").exists()


def test_exhaustion_is_bounded_and_never_projects(tmp_path, monkeypatch):
    search = SimpleNamespace(history=dict(project_key="p", learn=False), engine=Mock(), rejected=set())
    reply = ModelResponse(content="AAAA")
    h = harness(tmp_path)
    h.task = "Transform text"
    check = Mock(return_value=("tests", ["test_red"]))
    monkeypatch.setattr(program, "evaluate", check)
    assert not program.check_program(search, h, ranked(), {}, reply)
    assert check.call_count == program.MAX_CHECKS and not reply.tool_calls


def test_interrupted_operation_transport_restores_writer(tmp_path):
    engine = SimpleNamespace(guide=vocab(), store=SimpleNamespace(path=tmp_path / "window.bin"), event=Mock())
    h = harness(tmp_path)
    h.runtime.generate.return_value = ModelResponse(content="AAA", truncated=True)
    original = engine.guide
    with pytest.raises(InferencePaused):
        program.synthesize(SimpleNamespace(engine=engine), h, 0, 64)
    assert engine.guide is original and engine.candidate is None and engine.store.path.name == "window.bin"


@pytest.mark.parametrize("bad", ["verdict", "digest", "patch", "scope", "learn", "symlink", "status", "choice", None])
def test_skill_requires_same_environment_and_matching_export(tmp_path, bad):
    run = tmp_path / "a"
    run.mkdir()
    ops = ["argument", "paragraph", "last", "return"]
    code = program.render(ops)
    patch = run / "changes.patch"
    patch.write_text("+++ b/Example.applescript\n" + "".join("+" + line for line in code.splitlines(True)))
    scope = environment("key")
    trial = dict(strategy="synthesis", result="passed", operations=ops, environment=scope,
                 digest=hashlib.sha256(code.encode()).hexdigest())
    state = dict(status="completed", delivery=dict(verdict="PASS", sha256=hashlib.sha256(patch.read_bytes()).hexdigest()),
                 patch=str(patch), compact_experience=dict(learn=True, trials=[trial]))
    if bad == "patch":
        patch.write_text("changed")
    elif bad == "scope":
        scope = environment("different")
    elif bad == "verdict":
        state["delivery"]["verdict"] = "FAIL"
    elif bad == "status":
        state["status"] = "pending"
    elif bad == "learn":
        state["compact_experience"]["learn"] = False
    elif bad == "digest":
        trial["digest"] = "wrong"
    elif bad == "choice":
        ops[0] = "other"
    elif bad == "symlink":
        patch.rename(run / "linked")
        patch.symlink_to("linked")
    (run / "state.json").write_text(json.dumps(state))
    assert verified_skills(tmp_path / "now", scope) == (Counter() if bad else Counter(enumerate(ops)))


@pytest.mark.parametrize("mode", ["direct", "repair", "synthesis"])
def test_only_discrete_choices_finish_without_source_eos(monkeypatch, mode):
    from modai.models import window_store
    monkeypatch.setattr(window_store, "identity", lambda *args: "key")
    engine = object.__new__(compact.CompactEngine)
    engine.candidate = mode
    engine.scope = {}
    engine.guide = OperationGuide(vocab(), program.MENUS)
    engine.store = Mock()
    engine.store.load.return_value = ([], None)
    engine.restart_after = None
    engine.stopped = Mock()
    engine.stopped.is_set.return_value = False

    def segment(verb, ids, count):
        assert engine.guide.choose([0, 1, 2]) == 0
        for _ in range(count - 1):
            engine.guide.choose([0, 1, 2])
        return [0] * count, dict(saved=True, prefill_ms=0, decode_ms=0)
    engine._segment = segment
    engine.receipt = {"saves": 0}
    engine.event = Mock()
    engine.governor = Mock()
    outputs, receipt = engine._durable([3, 4], 4)
    if mode == "synthesis":
        assert engine.guide.confirmed and outputs == [0] * 4 and receipt["classification_only"]
    else:
        assert not engine.guide.confirmed and not outputs and receipt["rejected"] == "limit"


def test_compiler_retry_truncated_cannot_be_spliced(tmp_path):
    engine = SimpleNamespace(language=".py", guide=None, store=SimpleNamespace(path=tmp_path / "s"), event=Mock())
    h = harness(tmp_path)
    h.compact_diagnostic = {"line": 1}
    h.runtime.generate.return_value = ModelResponse(content="x = 2", truncated=True)
    with pytest.raises(InferencePaused):
        repair.repair(SimpleNamespace(engine=engine), h, "x =\n", {}, 256)
    assert engine.store.path.name == "s" and engine.candidate is None
