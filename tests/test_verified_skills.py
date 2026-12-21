"""Safety, generalization, and revalidation of text-only Compact APIs."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import orchestrator
from modai.core import adaptive_solver, compact_functions, function_synthesis as synth
from modai.core import transform_solver as transforms
from modai.core.compact_create import validate
from modai.models.base import ModelResponse
from modai.orchestration.scheduler import InferencePaused

KIT = Path(__file__).resolve().parents[1] / "scripts" / "compact"
TEST = "tests/test_report.py"


def contracts(root):
    path = root / TEST
    path.parent.mkdir(exist_ok=True)
    path.write_bytes((KIT / TEST).read_bytes())
    other = root / "tests/test_other.py"
    other.write_bytes((KIT / "tests/test_storage.py").read_bytes())
    protected = {str(f.relative_to(root)): hashlib.sha256(f.read_bytes()).hexdigest() for f in (path, other)}
    return synth.discover(root, protected, TEST), protected


def build(specs, history=None, order=()):
    stats, recipes = [], {}
    files = synth.build(specs, lambda: None, stats, hints=history or {}, ranks=[order] * len(specs), recipes=recipes)
    return files, stats, recipes


def test_text_skills_dependencies_and_witnesses(tmp_path):
    specs, protected = contracts(tmp_path)
    files, rows, skills = build(specs)
    assert files == {s.path: (KIT / s.path).read_text() for s in specs}
    assert [r["dependencies"] for r in rows] == [0, 1, 1]
    assert all(r["counterexamples"] and r["checked"] for r in rows)
    assert all(h["witnesses"] for h in skills.values())
    for sensitive in ("Stra", "status", "model", "record", "completed", "label"):
        assert sensitive not in json.dumps(skills)
    hints = {k: [v] for k, v in skills.items()}
    warm, rows, _ = build(specs, hints)
    assert warm == files and all(r["reused"] and not r["steps"] for r in rows)
    # Only a helper changed. Both callers must re-search, even though their examples didn't change.
    first = specs[0]
    upper = replace(first, examples=tuple((args, v.upper()) for args, v in first.examples))
    changed, rows, _ = build([upper, *specs[1:]], hints)
    assert all(r["rejected_hints"] == 1 and not r["reused"] for r in rows)
    assert rows[0]["prior_constraints"] and "upper" in changed[first.path]
    assert all("normalize_label" not in changed[s.path] for s in specs[1:])
    (tmp_path / "tests/test_other.py").write_text("")
    with pytest.raises(ValueError, match="intact"):
        synth.discover(tmp_path, protected, TEST)


def test_discovery_does_not_escape_protected_set(tmp_path):
    _, protected = contracts(tmp_path)
    for selector in ("../tests/test_report.py", "test_unknown.py", str(tmp_path / TEST)):
        with pytest.raises(ValueError):
            synth.discover(tmp_path, protected, selector)


@pytest.mark.parametrize("bad", ["True", "0", "'x'*3", "open('x')", repr("é"*513)])
def test_text_literals_are_bounded_and_uniform(tmp_path, bad):
    _, protected = contracts(tmp_path)
    p = tmp_path / TEST
    p.write_text(p.read_text().replace('"Completed"', bad))
    protected[TEST] = hashlib.sha256(p.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        synth.discover(tmp_path, protected, TEST)


def test_hunk_binding_and_replay_safety(tmp_path):
    specs, _ = contracts(tmp_path)
    files, _, recipes = build(specs)
    first = specs[0]
    item = recipes[adaptive_solver.key(first)]
    src = files[first.path].splitlines()
    patch = (f"diff --git a/{first.path} b/{first.path}\nnew file mode 100644\nindex 0000000..1234567\n"
             f"--- /dev/null\n+++ b/{first.path}\n@@ -0,0 +1,{len(src)} @@\n"
             + "".join(f"+{line}\n" for line in src)).encode()
    assert transforms.delivered(first, item, patch)
    for bad in (patch + patch, patch.replace(b"lower", b"upper"), patch.replace(b"100644", b"100755"), b""):
        assert not transforms.delivered(first, item, bad)
    assert not transforms.delivered(specs[1], item, patch)
    for bad in (None, "source", {"schema": "unknown"}, dict(item, steps=["eval()"]),
                dict(item, source="incorrect"), dict(item, steps=[{}]), dict(item, steps=item["steps"] * 5)):
        clean, rows, _ = build(specs, {adaptive_solver.key(first): [bad]})
        assert files == clean and rows[0]["rejected_hints"] == 1


def contract(rows):
    return synth.Contract("example", "change", ("s",), tuple(((a,), b) for a, b in rows))


def test_general_data_transforms_and_rank_order():
    lines = contract([("z\nx\nz", "x\nz"), ("x\nx", "x"), ("c\na", "a\nc")])
    assert "sorted" in build([lines])[0]["example.py"]
    obj = contract([('{"z": 0, "a": 2}', '{"a":2,"z":0}'), ('[1, 2]', '[1,2]'), ('{ "x":1}', '{"x":1}')])
    assert "sort_keys=True" in build([obj])[0]["example.py"]
    tie = contract([(" B ", "b"), ("  X ", "x"), ("Foo ", "foo")])
    assert ".lower().strip()" in build([tie], order=["lower"])[0]["example.py"]
    assert ".strip().lower()" in build([tie], order=["clean"])[0]["example.py"]


def test_no_untrusted_field_name_or_example_lookup(monkeypatch):
    bad = contract([(json.dumps({"x'] + eval('s')": k}), k) for k in ["a", "b", "c"]])
    invalid = contract([("not json", "x"), ("{}", "y"), ("[]", "z")])
    for spec in (bad, invalid):
        with pytest.raises(ValueError, match="bounded"):
            build([spec])
    monkeypatch.setattr(transforms, "MAX_STEPS", 1)
    with pytest.raises(ValueError, match="bounded"):
        build([contract([("x", "X"), ("y", "Y"), ("z", "Z")])])


@pytest.mark.parametrize("extra", [[], ["--adaptive-solver", "cpu"], ["--adaptive-solver", "auto", "--compact-candidates", "2"],
                                   ["--adaptive-solver", "model", "--compact-restart-after", "1"]])
def test_reject_misrouted_adaptive_checks(extra):
    parser = orchestrator.build_parser()
    flags = ["--compact-functions", "--compact-quality", "adaptive", "--compact-candidates", "1", *extra]
    with pytest.raises(ValueError, match="Adaptive readiness"):
        validate(parser.parse_args(flags))


def test_unconfirmed_ranks_never_admit_a_candidate(tmp_path):
    specs, protected = contracts(tmp_path)
    engine = Mock(quality="adaptive", candidate_error=None, store=SimpleNamespace(path=tmp_path / "slot"))
    state = dict(compact_contracts=TEST, inference_readiness={})
    search = SimpleNamespace(functions=specs, engine=engine, history={"trials": []}, plan=["functions"],
                             persist=Mock(), state=state, solver="model")
    harness = SimpleNamespace(workspace=tmp_path, compact_targets=[s.path for s in specs], task="task",
                              session=SimpleNamespace(pending=lambda: False, aborted=False), deadline=None,
                              coding_tools=SimpleNamespace(protected=protected), runtime=Mock(), _record_usage=Mock())
    with pytest.raises(InferencePaused, match="admission"):
        compact_functions.choose(search, harness, 8)
    assert not harness.runtime.generate.called and engine.store.path == tmp_path / "slot"
    probe = state["inference_readiness"]["ranking_probe"] = dict(status="pending", expected=3)
    harness.runtime.generate.return_value = ModelResponse(content="ABC")
    assert compact_functions.choose(search, harness, 8) is None and probe["status"] == "rejected"
    prompt = harness.runtime.generate.call_args.args[0][0]["content"]
    assert "completed" not in prompt and "def " not in prompt and "Straße" not in prompt
    assert all(not (tmp_path / s.path).exists() for s in specs)


def test_report_cli_only_exposes_selected_fields(tmp_path):
    state = tmp_path / "run.json"
    state.write_text(json.dumps({"model": "  X  4 ", "status": "Done", "task": "secret"}))
    link = tmp_path / "link"
    link.symlink_to(state)
    p = subprocess.run([sys.executable, "-B", str(KIT / "run_report.py"), str(link), str(state)],
                       capture_output=True, timeout=10)
    assert p.returncode == 1 and b"secret" not in p.stderr
    assert json.loads(p.stdout) == {"model": "x 4", "status": "done"}


@pytest.mark.parametrize("candidate", ["direct", "synthesis", None])
def test_adaptive_worker_refuses_raw_generation(candidate):
    from modai.models.compact import CompactEngine
    engine = object.__new__(CompactEngine)
    engine.quality, engine.writer, engine.candidate, engine.store = "adaptive", True, candidate, Mock()
    with pytest.raises(InferencePaused, match="rankings"):
        engine.generate([{"role": "user", "content": "test"}], 3)
