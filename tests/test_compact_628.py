"""End-to-end tests use a fake transport. Live Metal measurements are separate."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modai.core import compact_functions, compact_search, function_synthesis as synth
from modai.core.compact_create import validate
from modai.models import compact, grammar
from modai.models.base import ModelResponse
from modai.orchestration.durable import git
from modai.orchestration.governor import MemoryGovernor
from modai.orchestration.scheduler import InferencePaused, ResourceSnapshot
from modai.quality.independent import digest


EXAMPLES = """from step import advance
from total import scale

def test_advance():
    assert advance(x=-1) == 0
    assert advance(x=0) == 1
    assert advance(x=4) == 5

def test_scale():
    assert scale(x=1, rate=5) == 10
    assert scale(rate=3, x=5) == 18
    assert scale(x=-2, rate=4) == -4
"""
SOURCE = """def advance(x):
    return x+1

def scale(x, rate):
    return advance(x)*rate
"""


def baseline(root, text=EXAMPLES):
    file = root / "test_values.py"
    file.write_text(text)
    return {file.name: digest(file)}


def discover(root):
    return synth.discover(root, baseline(root))


def test_synthesis_uses_checked_dependencies(tmp_path):
    specs = discover(tmp_path)
    records = []
    output = synth.build(specs, lambda: None, records, ranks=[["add"], ["multiply"]])
    assert output == synth.build(specs, lambda: None, [], draft=SOURCE)
    assert list(output) == ["step.py", "total.py"]
    assert "from step import advance" in output["total.py"]
    assert [r["dependencies"] for r in records] == [0, 1]
    assert all(r["checked"] and r["ranked"] for r in records)


def test_tie_break_depends_on_model():
    # Both operations fit these measurements. The model actually affects the chosen AST.
    spec = synth.Contract("choice", "sample", ("a", "b", "c"), (((2, 2, 0), 4), ((0, 0, 3), 0), ((2, 2, 5), 4)))
    def pick(op):
        return synth.build([spec], lambda: None, [], ranks=[[op]])["choice.py"]
    assert "+" in pick("add") and "*" in pick("multiply")


@pytest.mark.parametrize("bad", ["1.0", "True", "3 ** 7", "unknown()", '"a"', "x", "1 / 2", "-True"])
def test_literal_contracts_only(tmp_path, bad):
    with pytest.raises(ValueError):
        synth.discover(tmp_path, baseline(tmp_path, EXAMPLES.replace("== 0", "== " + bad)))


@pytest.mark.parametrize("change", [("from total", "from step"), ("from total", "from json"),
                                     ("x=0", "x=-1"), ("x=4", "x=0"), ("x=1,", "amount=1,"),
                                     ("x=4", "4"), ("step import", "step.sub import")])
def test_ambiguous_or_incomplete_contract(tmp_path, change):
    with pytest.raises(ValueError):
        synth.discover(tmp_path, baseline(tmp_path, EXAMPLES.replace(*change)))


def test_fresh_and_intact(tmp_path):
    protected = baseline(tmp_path)
    target = tmp_path / "total.py"
    target.symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError):
        synth.discover(tmp_path, protected)
    target.unlink()
    (tmp_path / "test_values.py").write_text(EXAMPLES + "\n")
    with pytest.raises(ValueError, match="intact"):
        synth.discover(tmp_path, protected)


@pytest.mark.parametrize("code", ["@bad\n" + SOURCE, SOURCE + "print(3)", SOURCE.replace("x+1", "x-1"),
                                   SOURCE.replace("x+1", "x//0"), SOURCE.replace("x+1", "x.__class__"),
                                   SOURCE.replace("advance(x)*rate", "eval('1')"),
                                   SOURCE.replace("advance(x)*rate", "advance(rate)*x"),
                                   SOURCE.replace("advance(x)*rate", "scale(x, rate)"),
                                   SOURCE.split("def scale")[0], SOURCE.replace("rate):", "rate=0):")])
def test_never_execute_draft_statements(tmp_path, code):
    with pytest.raises((ValueError, ArithmeticError)):
        synth.build(discover(tmp_path), lambda: None, [], draft=code)


def test_budget_and_cancellation(tmp_path, monkeypatch):
    specs = discover(tmp_path)
    monkeypatch.setattr(synth, "MAX_STEPS", 0)
    with pytest.raises(ValueError, match="bounded"):
        synth.build(specs, lambda: None, [], ranks=[[], []])
    with pytest.raises(InferencePaused):
        synth.build(specs, Mock(side_effect=InferencePaused("cancelled")), [], ranks=[[], []])


def test_rejects_wrong_header_before_decode_loop(tmp_path):
    p = compact_functions.FunctionProgress("test", set(), discover(tmp_path))
    p.reset([])
    assert not p.observe(1, "def ad")
    assert p.observe(2, "def add(") == "format"
    assert len(p.ids) == 2


BASE = ["--auto-mode", "--mode", "solo", "--allow-write", "--no-internet", "--compact-learn",
        "--low-memory", "--trust-project-commands", "--model", compact.MODEL, "--compact-functions",
        "--compact-grammar", "--compact-candidates", "2", "--compact-checkpoint", "/store",
        "--strata-lab", "/test", "Build a scaled successor"]


def test_flags():
    from orchestrator import build_parser
    parser = build_parser()
    validate(parser.parse_args(BASE))
    with pytest.raises(SystemExit):
        parser.parse_args(BASE + ["--internet"])
    for extra in (["--compact-create", "step.py"], ["--compact-synthesize"], ["--compact-repair"],
                  ["--compact-candidates", "3"], ["--compact-handoff", "/other.gguf"],
                  ["--allow-cloud"], ["--no-project-memory"]):
        with pytest.raises(ValueError):
            validate(parser.parse_args(BASE + extra))


def test_partial_and_unconfirmed_responses_cannot_write(tmp_path, monkeypatch):
    specs = discover(tmp_path)
    engine = Mock(candidate_error=None, store=SimpleNamespace(path=tmp_path / "slot"))
    search = SimpleNamespace(functions=specs, engine=engine, history={"trials": []}, plan=["functions"],
                             persist=Mock())
    harness = SimpleNamespace(workspace=tmp_path, compact_targets=[s.path for s in specs], task="task",
                              session=SimpleNamespace(pending=lambda: False, aborted=False), deadline=None,
                              coding_tools=SimpleNamespace(protected=baseline(tmp_path)), runtime=Mock(),
                              _record_usage=Mock())
    monkeypatch.setattr(compact_functions, "evaluate", lambda *a: pytest.fail("unconfirmed candidate"))
    harness.runtime.generate.return_value = ModelResponse(content="AB")
    assert compact_functions.choose(search, harness, 8) is None
    for response in [ModelResponse(content="AB", truncated=True), ModelResponse(content="A", stop_reason="limit")]:
        harness.runtime.generate.return_value = response
        with pytest.raises(InferencePaused):
            compact_functions.choose(search, harness, 8)
    assert engine.store.path == tmp_path / "slot"
    assert not (tmp_path / "step.py").exists()


def test_protected_project_replay_and_scoped_prevention(tmp_path, monkeypatch):
    import orchestrator
    root = tmp_path.resolve()
    runs, repo = root / "runs", root / "repo"
    runs.mkdir()
    repo.mkdir()
    baseline(repo)
    git(repo, "init", "-q")
    git(repo, "add", "test_values.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "checks")
    def snapshot():
        return ResourceSnapshot(free_percent=35, swapout_pages_per_second=0, thermal="nominal")
    monkeypatch.setattr(Path, "home", lambda: root)
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(orchestrator, "mac_resource_snapshot", snapshot)
    monkeypatch.setattr(compact_search, "identity", lambda *a: "build")
    monkeypatch.setattr(grammar, "Guide", lambda *a: SimpleNamespace(version="1", token=[b"A", b"C"].__getitem__))
    from modai.orchestration import continuity, telemetry
    held = []
    def wait(reason, deadline, probe, report):
        import time
        assert 0 < deadline - time.monotonic() <= 300
        held.append(reason)
        return None
    monkeypatch.setattr(continuity, "wait_for_host", wait)
    monkeypatch.setattr(telemetry, "host_overload", lambda: None if held else "busy")
    for index, expected in enumerate(["format", "duplicate", "format", "format"]):
        if index == 3:
            # An extra behavioral test outside the example grammar remains authoritative.
            baseline(repo, EXAMPLES + "\ndef test_other():\n    assert advance(7) > 100\n")
            git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qam", "extra")
        engine = Mock(process=None, guide=None, governor=MemoryGovernor({}, snapshot))
        engine.scope = {}
        engine.store.path = root / "slot"
        engine.active.is_set.return_value = False
        def generate(*args, **kwargs):
            if engine.candidate == "synthesis":
                assert engine.guide.choose([0, 1]) == 0
                assert engine.guide.choose([1, 0]) == 0
                assert engine.guide.complete([0, 1])
                return "AC", {}
            if engine.candidate == "direct":
                assert expected != "duplicate"
                return "incomplete", {}
            return ("result = 7" if engine.quality_probe is True else "OK"), {}
        engine.candidate = None
        engine.generate.side_effect = generate
        monkeypatch.setattr(compact, "CompactEngine", lambda *a: engine)
        args = BASE[:-1] + ["--compact-quality", "strict", BASE[-1] + (" again" if index == 2 else "")]
        exit_code = orchestrator.main(["--workspace", str(repo), *args])
        state = json.loads(sorted(runs.glob("*/state.json"))[-1].read_bytes())
        if index == 3:
            assert state["compact_experience"]["trials"][-1]["result"] == "tests"
            assert not state.get("patch") and state["status"] != "completed"
            assert not (repo / "step.py").exists() and not (repo / "total.py").exists()
            continue
        assert exit_code == 0 and state["status"] == "completed"
        assert state["delivery"]["verdict"] == "PASS"
        assert [t["result"] for t in state["compact_experience"]["trials"]] == [expected, "passed"]
        assert not (repo / "step.py").exists() and not (repo / "total.py").exists()
        git(repo, "apply", "--check", state["patch"])
    assert held == ["busy"]
    monkeypatch.setattr(telemetry, "host_overload", lambda: "busy")
    monkeypatch.setattr(continuity, "wait_for_host", lambda *a: "busy")
    orchestrator.main(["--workspace", str(repo), *BASE])
    state = json.loads(sorted(runs.glob("*/state.json"))[-1].read_bytes())
    assert state["status"] == "paused" and "--resume" not in state["final"]
    assert not state.get("patch")


def test_candidate_requires_every_authorized_module(tmp_path, monkeypatch):
    protected = baseline(tmp_path)
    harness = SimpleNamespace(workspace=tmp_path, coding_tools=SimpleNamespace(protected=protected),
                              compact_targets=["step.py", "total.py"], compact_create="step.py",
                              session=SimpleNamespace(pending=lambda: False, aborted=False),
                              allow_project_commands=True, deadline=None)
    monkeypatch.setattr(compact_search, "isolated_copy", lambda *args: tmp_path)
    for source in [SOURCE, {"step.py": SOURCE}, {"step.py": SOURCE, "other.py": SOURCE}]:
        with pytest.raises(InferencePaused, match="Incomplete"):
            compact_search.evaluate(harness, source)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["test_values.py"]
