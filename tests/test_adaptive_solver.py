"""Keep live model measurements separate from deterministic routing tests."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import orchestrator
from modai.core import adaptive_solver as solver, compact_search, function_synthesis as synth
from modai.core.compact_create import validate
from modai.models import compact, grammar
from modai.orchestration.durable import git
from modai.orchestration.governor import MemoryGovernor
from modai.orchestration.scheduler import ResourceSnapshot

EXAMPLES = """from grow import advance
from price import charge

def test_advance():
    assert advance(x=-1) == 0
    assert advance(x=0) == 1
    assert advance(x=4) == 5

def test_charge():
    assert charge(x=1, rate=1) == 2
    assert charge(x=0, rate=1) == 1
    assert charge(x=2, rate=1) == 3
    assert charge(x=1, rate=5) == 10
    assert charge(x=5, rate=3) == 18
    assert charge(x=-2, rate=4) == -4
"""

BASE = ["--auto-mode", "--mode", "solo", "--allow-write", "--no-internet", "--compact-learn",
        "--low-memory", "--trust-project-commands", "--compact-functions", "Compute two prices"]
LAB = ["--model", compact.MODEL, "--compact-grammar", "--compact-candidates", "1",
       "--compact-checkpoint", "/store", "--strata-lab", "/test"]


def specs(root):
    (root / "test_rates.py").write_text(EXAMPLES)
    return synth.discover(root, {"test_rates.py": hashlib.sha256(EXAMPLES.encode()).hexdigest()})


def run(contracts, memory=None):
    records, recipes = [], {}
    output = synth.build(contracts, lambda: None, records, ranks=[list(synth.OPS)] * len(contracts),
                         hints=memory or {}, recipes=recipes)
    return output, records, recipes


def test_refines_and_rechecks_changed_examples(tmp_path):
    first, second = specs(tmp_path)
    files, records, recipes = run([first, second])
    assert records[1]["counterexamples"] >= 1
    assert records[1]["dependencies"] == 1
    hints = {k: [v] for k, v in recipes.items()}
    assert "advance" not in json.dumps(hints) and "rate" not in json.dumps(hints)
    cold, warm, _ = run([first, second], hints)
    assert cold == files and all(r["reused"] and r["steps"] == 0 for r in warm)
    changed = replace(second, examples=tuple((inputs, inputs[0]-inputs[1]) for inputs, _ in second.examples))
    new, rec, _ = run([first, changed], hints)
    assert new["price.py"] != files["price.py"]
    assert rec[0]["reused"] and rec[1]["rejected_hints"] == 1


def test_division_by_zero_refutes_candidate():
    spec = synth.Contract("quotient", "q", ("n", "d"), (((4, 2), 2), ((9, 3), 3), ((0, 0), 0)))
    import ast
    assert solver.mismatch(ast.parse("n // d", mode="eval").body, spec, {}) == 2


@pytest.mark.parametrize("poison", ["eval(x)", None, 3, {}, ["add"], ["bad", "x", "y"],
                                    ["floor", "a", "b"], "x" * 64])
def test_library_data_is_never_executable(tmp_path, poison):
    contracts = specs(tmp_path)
    name = solver.key(contracts[0])
    files, rows, _ = run(contracts, {name: [poison]})
    assert rows[0]["rejected_hints"] == 1 and files == run(contracts)[0]


def test_memory_requires_real_patch_evidence(tmp_path):
    contracts = specs(tmp_path)
    _, _, recipes = run(contracts)
    old = tmp_path / "previous"
    old.mkdir()
    patch = old / "changes.patch"
    patch.write_bytes(b"trial")
    data = dict(status="completed", workspace="project", patch=str(patch), verification={"verdict": "PASS"},
                delivery=dict(verdict="PASS", sha256=hashlib.sha256(patch.read_bytes()).hexdigest()),
                compact_experience={"learn": True}, function_library=recipes)
    def save():
        (old / "state.json").write_text(json.dumps(data))
    save()
    search = SimpleNamespace(run_dir=tmp_path / "now", state={"workspace": "project"}, functions=contracts,
                             history={"learn": True})
    assert len(solver.library(search)) == 2
    search.history["learn"] = False
    assert solver.library(search) == {}
    search.history["learn"] = True
    for name, value in (("workspace", "another"), ("status", "interrupted"), ("patch", None),
                        ("verification", {"verdict": "FAIL"}), ("compact_experience", {"learn": False})):
        prev = data[name]
        data[name] = value
        save()
        assert solver.library(search) == {}
        data[name] = prev
    save()
    patch.write_text("tampered")
    assert solver.library(search) == {}


def test_cpu_flags_preserve_authorization():
    parser = orchestrator.build_parser()
    args = BASE + ["--adaptive-solver", "cpu"]
    validate(parser.parse_args(args))
    validate(parser.parse_args(BASE + LAB + ["--adaptive-solver", "auto"]))
    for flag in ("--allow-write", "--no-internet", "--trust-project-commands", "--compact-functions",
                 "--compact-learn", "--auto-mode"):
        with pytest.raises(ValueError):
            validate(parser.parse_args([a for a in args if a != flag]))
    for extra in (["--strata-lab", "/tmp"], ["--model", compact.MODEL], ["--compact-ssd"],
                  ["--compact-quality", "strict"], ["--compact-checkpoint", "/tmp"]):
        with pytest.raises(ValueError):
            validate(parser.parse_args(args + extra))


def repo_for_run(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    runs, repo = root / "runs", root / "repo"
    runs.mkdir()
    repo.mkdir()
    specs(repo)
    git(repo, "init", "-q")
    git(repo, "add", "test_rates.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "checks")
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(Path, "home", lambda: root)
    monkeypatch.setattr(orchestrator, "mac_resource_snapshot", snapshot)
    return repo, runs


def snapshot():
    return ResourceSnapshot(free_percent=35, swapout_pages_per_second=0, thermal="nominal")


def test_cpu_cold_and_warm_without_model(tmp_path, monkeypatch):
    repo, runs = repo_for_run(tmp_path, monkeypatch)
    monkeypatch.setattr(compact, "CompactEngine", lambda *a: pytest.fail("CPU must not open a model"))
    for expected in (0, 2):
        assert orchestrator.main(["--workspace", str(repo), *BASE, "--adaptive-solver", "cpu"]) == 0
        state = json.loads(sorted(runs.glob("*/state.json"))[-1].read_bytes())
        assert state["delivery"]["verdict"] == "PASS"
        assert state["metrics"]["model_calls"] == state["usage"]["total_tokens"] == 0
        assert state["compact_experience"]["trials"][0]["reused"] == expected
        assert len(state["function_library"]) == 2
        assert git(repo, "status", "--porcelain") == b""


@pytest.mark.parametrize("mode", ["auto", "strict", "model", "miss", "adaptive"])
def test_adaptive_routes_and_mandatory_probe(tmp_path, monkeypatch, mode):
    repo, runs = repo_for_run(tmp_path, monkeypatch)
    monkeypatch.setattr(compact_search, "identity", lambda *a: "build")
    monkeypatch.setattr(grammar, "Guide", lambda *a: SimpleNamespace(version="1", token=[b"A", b"C"].__getitem__))
    engine = Mock(process=None, guide=None, governor=MemoryGovernor({}, snapshot), candidate=None)
    engine.scope = {}
    engine.store.path = tmp_path / "slot"
    engine.active.is_set.return_value = False
    def generate(*args, **kwargs):
        assert mode != "auto"
        if engine.candidate == "synthesis":
            assert engine.guide.choose([0, 1]) == 0
            assert engine.guide.choose([1, 0]) == 0
            assert engine.guide.complete([0, 1])
            return "AC", {}
        return ("result = 7" if engine.quality_probe is True else "OK"), {}
    engine.generate.side_effect = generate
    monkeypatch.setattr(compact, "CompactEngine", lambda *a: engine)
    if mode == "miss":
        real = synth.build
        def no_cpu(*args, **kwargs):
            if not any(kwargs["ranks"]):
                raise ValueError("bounded miss")
            return real(*args, **kwargs)
        monkeypatch.setattr(synth, "build", no_cpu)
    args = [*BASE, *LAB, "--adaptive-solver", "model" if mode in ("model", "adaptive") else "auto"]
    if mode in ("strict", "adaptive"):
        args.extend(["--compact-quality", mode])
    assert orchestrator.main(["--workspace", str(repo), *args]) == 0
    state = json.loads(next(runs.glob("*/state.json")).read_bytes())
    assert state["delivery"]["verdict"] == "PASS"
    assert engine.start.call_count == (0 if mode == "auto" else 1)
    assert [t["strategy"] for t in state["compact_experience"]["trials"]] == {
        "auto": ["cpu"], "model": ["functions"], "strict": ["functions"], "miss": ["cpu", "functions"],
        "adaptive": ["functions"]}[mode]
    if mode == "adaptive":
        gate = state["inference_readiness"]
        assert gate["code_quality"]["status"] == "not_applicable" and gate["quality_seconds"] == 0
        assert gate["ranking_probe"] == dict(status="verified", echoed=2, expected=2)
        assert engine.generate.call_count == 2


def test_shipped_storage_kit(tmp_path):
    import subprocess
    import sys
    kit = Path(__file__).resolve().parents[1] / "scripts" / "compact"
    cli = [sys.executable, "-B", str(kit / "space_plan.py"), str(tmp_path)]
    proc = subprocess.run(cli + ["--image-bytes", "67915964"], capture_output=True, text=True, timeout=10)
    row = json.loads(proc.stdout)
    assert row["image_mib"] == 65 and row["reserve_mib"] == 195
    assert row["remaining_mib"] == row["free_mib"] - 195
    assert row["fits"] is (proc.returncode == 0)
    for args in (["--copies", "0"], ["--image-bytes", "-1"]):
        assert subprocess.run(cli + args, capture_output=True, timeout=10).returncode == 2
    assert not list(tmp_path.iterdir())
