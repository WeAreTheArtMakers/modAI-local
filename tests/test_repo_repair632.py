import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import orchestrator
from modai.core import compact_search, repair_evidence, repo_repair
from modai.core.compact_create import validate
from modai.models import compact, grammar, ssd_residency
from modai.orchestration.durable import git
from modai.orchestration.governor import MemoryGovernor
from modai.orchestration.scheduler import ResourceSnapshot

BASE = ["--auto-mode", "--mode", "solo", "--allow-write", "--no-internet", "--compact-learn",
        "--low-memory", "--trust-project-commands", "--repair-repo", "Find and fix failing behavior"]
LAB = ["--model", compact.MODEL, "--compact-grammar", "--compact-candidates", "1", "--compact-ssd",
       "--compact-checkpoint", "/store", "--strata-lab", "/test", "--compact-quality", "adaptive"]


def test_cli_requires_trusted_local_route():
    parse = orchestrator.build_parser().parse_args
    args = BASE + ["--adaptive-solver", "cpu"]
    validate(parse(args))
    validate(parse(BASE + LAB + ["--adaptive-solver", "model"]))
    for flag in ("--allow-write", "--no-internet", "--trust-project-commands", "--compact-learn", "--auto-mode"):
        with pytest.raises(ValueError):
            validate(parse([a for a in args if a != flag]))
    for extra in (["--compact-contracts", "test.py"], ["--compact-functions"], ["--compact-create", "new.py"],
                  ["--no-project-memory"], ["--model", compact.MODEL], ["--allow-cloud"]):
        with pytest.raises(ValueError):
            validate(parse(args + extra))


def snapshot():
    return ResourceSnapshot(free_percent=35, swapout_pages_per_second=0, thermal="nominal")


def project(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    runs, repo = root / "runs", root / "repo"
    runs.mkdir()
    repo.mkdir()
    (repo / "limit.py").write_text("def ok(n):\n    return n <= 10\n")
    (repo / "formatting.py").write_text("def clean(text):\n    return text.strrip()\n")
    (repo / "test_usage.py").write_text(
        "from limit import ok\nfrom formatting import clean\n"
        "def test_value():\n    assert ok(9) and not ok(10)\n"
        "def test_cleanup():\n    assert clean(' x ') == 'x'\n")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "checks")
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(Path, "home", lambda: root)
    monkeypatch.setattr(orchestrator, "mac_resource_snapshot", snapshot)
    return repo, runs


@pytest.mark.parametrize("mode", ["cpu", "auto", "model"])
def test_repair_from_no_names(tmp_path, monkeypatch, mode):
    repo, runs = project(tmp_path, monkeypatch)
    engine = Mock(process=None, guide=None, governor=MemoryGovernor({}, snapshot), candidate=None, log_start=None)
    engine.scope = {}
    engine.lab = tmp_path
    engine.store.path = tmp_path / "slot"
    engine.active.is_set.return_value = False
    def generate(messages, *args, **kwargs):
        if engine.candidate == "synthesis":
            prompt = messages[0]["content"]
            assert all(k not in prompt for k in ("strrip", "test_usage", "ok(", "clean(", "limit.py"))
            assert engine.guide.choose([0, 1]) == 0
            assert engine.guide.choose([1, 0]) == 0
            assert engine.guide.complete([0, 1])
            return "AB", {}
        return "OK", {}
    engine.generate.side_effect = generate
    monkeypatch.setattr(compact_search, "identity", lambda *a: "build")
    monkeypatch.setattr(grammar, "Guide", lambda *a: SimpleNamespace(version="1", token=[b"A", b"B"].__getitem__))
    monkeypatch.setattr(compact, "CompactEngine", lambda *a: engine)
    for expected in (0, 2):
        args = [*BASE, *LAB, "--adaptive-solver", mode] if mode != "cpu" else [*BASE, "--adaptive-solver", "cpu"]
        assert orchestrator.main(["--workspace", str(repo), *args]) == 0
        state = json.loads(sorted(runs.glob("*/state.json"))[-1].read_bytes())
        assert state["delivery"]["verdict"] == "PASS"
        assert state["project_intelligence"]["next_step"] == "review_patch"
        assert state["compact_experience"]["trials"][0]["reused"] == expected
        assert state["repo_repair"]["combined"]["passed"] == 2
        assert set(state["changed_paths"]) == {"limit.py", "formatting.py"}
        assert git(repo, "status", "--porcelain") == b""
        assert engine.start.call_count == (1 + int(bool(expected)) if mode == "model" else 0)
        if mode == "auto":
            assert state["metrics"]["model_calls"] == 0
            assert state["project_intelligence"]["router"]["route"] == ("skills" if expected else "cpu")
        if mode == "model":
            assert state["inference_readiness"]["ranking_probe"]["status"] == "verified"


@pytest.mark.parametrize("raw", ["0:4194304,0:4194304,", "0:9999999,", "x:4194304,", "\n", None, 2, "0:4194304," * 65])
def test_invalid_residency(raw):
    assert not ssd_residency.valid(raw)


def test_log_is_scoped_to_worker(tmp_path):
    engine = SimpleNamespace(lab=tmp_path, log_start=8, residency={"learn": True})
    (tmp_path / "native.log").write_text(
        "ignored\nMODAI residency: seeded=2\nMODAI dense: bytes=44 max=10 hits=3 saved=52 peak=8\n"
        "MODAI compact: rows=1 reads=1 bytes=80 hits=1 saved=74\nMODAI residency: hot=400:4194304,\n")
    ssd_residency.finish(engine)
    assert engine.residency["hot_blocks"] == "400:4194304,"
    assert engine.residency["dense"]["saved_bytes"] == 52
    assert engine.residency["compact"]["hits"] == 1
    engine.residency = {"learn": False}
    ssd_residency.finish(engine)
    assert "hot_blocks" not in engine.residency


def test_scope_and_tamper_checks(tmp_path):
    record = tmp_path / "prior"
    record.mkdir()
    patch = record / "changes.patch"
    patch.write_bytes(b"patch")
    row = dict(status="completed", workspace="test", base_commit="a",
               compact_experience=dict(learn=True, project_key="engine"),
               verification=dict(verdict="PASS"), delivery=dict(verdict="PASS", base_commit="a",
               sha256=hashlib.sha256(patch.read_bytes()).hexdigest()), ssd_residency=dict(hot_blocks="0:4194304,"))
    (record / "state.json").write_text(json.dumps(row))
    search = SimpleNamespace(history=dict(learn=True, project_key="other"), run_dir=tmp_path / "new",
                             state=dict(workspace="test"), engine=SimpleNamespace())
    ssd_residency.prepare(search)
    assert not search.engine.hot_blocks
    search.history["project_key"] = "engine"
    ssd_residency.prepare(search)
    assert search.engine.hot_blocks == "0:4194304,"
    patch.write_bytes(b"changed")
    ssd_residency.prepare(search)
    assert not search.engine.hot_blocks
    assert list(repair_evidence.verified(search)) == []


def test_dependency_revalidation(tmp_path):
    a, b = tmp_path / "module.py", tmp_path / "cost.py"
    a.write_text("from cost import tax\n")
    b.write_text("tax = 1\n")
    def key():
        return repair_evidence.fingerprint(tmp_path.resolve(), a.name, {a.name, b.name}, {"test": "abc"})
    before = key()
    assert before["dependencies"] == [b.name]
    b.write_text("tax = 0\n")
    assert before["key"] != key()["key"]


def test_refuse_ambiguous_and_protected_edits():
    assert not list(repo_repair.derive("p.py", "x = a < b\nx = a < b\n", {1: 1}, ["assertion"]))
    assert not list(repo_repair.derive("p.py", "x = a < b\n", {2: 1}, ["assertion"]))
    items = list(repo_repair.derive("p.py", "ö = a < b\n", {1: 1}, ["assertion"]))
    assert items[0].edits[0][-1] == "ö = a <= b\n"


def test_insights_redacts_hints_and_rechecks_patch(tmp_path, capsys):
    patch = tmp_path / "changes.patch"
    patch.write_bytes(b"patch")
    path = tmp_path / "state.json"
    path.write_text(json.dumps(dict(
        status="completed", verification=dict(verdict="PASS"), base_commit="a",
        delivery=dict(base_commit="a", verdict="PASS", sha256=hashlib.sha256(b"patch").hexdigest()),
        project_intelligence=dict(modules=[], attempts=[dict(result="passed", reused=True)]),
        repo_repair=dict(collected=1, failures=[]), ssd_residency=dict(hot_blocks="private"))))
    assert repair_evidence.insights(["--state", str(path)]) == 0
    output = capsys.readouterr().out
    assert "private" not in output and json.loads(output)["recalled"] == 1
    patch.write_bytes(b"changed")
    assert repair_evidence.insights(["--state", str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["verified"] is False


def test_truncated_ranking_never_yields_edits(tmp_path):
    from modai.models.base import ModelResponse
    from modai.orchestration.scheduler import InferencePaused

    probe = dict(status="pending", expected=1)
    initial = object()
    engine = SimpleNamespace(guide=initial, store=SimpleNamespace(path=tmp_path / "slot"))
    search = SimpleNamespace(engine=engine, functions=[SimpleNamespace(signature="assertion")],
                             state=dict(inference_readiness=dict(ranking_probe=probe)), inference=Mock())
    runtime = Mock()
    runtime.generate.return_value = ModelResponse(content="A", truncated=True)
    harness = SimpleNamespace(task="Repair", deadline=None, runtime=runtime,
                              session=SimpleNamespace(aborted=False, pending=lambda: False))
    with pytest.raises(InferencePaused, match="Incomplete"):
        repo_repair.rank(search, harness)
    assert probe["status"] == "rejected"
    assert engine.guide is initial and engine.store.path == tmp_path / "slot"


def test_repair_rejects_conflicting_edits():
    from modai.orchestration.scheduler import InferencePaused

    one = repo_repair.Option("a.py", "boundary", ((12, "old", "first"),))
    two = repo_repair.Option("a.py", "boundary", ((12, "old", "second"),))
    assert len(repo_repair.merge([one, one])["a.py"]) == 1
    with pytest.raises(InferencePaused, match="Conflicting"):
        repo_repair.merge([one, two])
