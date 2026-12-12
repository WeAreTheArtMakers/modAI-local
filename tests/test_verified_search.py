from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from modai.core.harness import CodingHarness
from modai.core.insights import estimate, patterns
from modai.models.base import ModelResponse, ToolCall, Usage
from modai.models.fake import ScriptedRuntime
from modai.models.ollama import OllamaRuntime
from modai.orchestration.durable import git, isolated_copy
from modai.orchestration.patch_search import combine, regression
from modai.quality.independent import snapshot
from modai.quality.probes import compile_contract, run_cases
from modai.quality.search import Evidence, search


def evidence(*failed):
    return Evidence(frozenset({"a", "b", "c"} - set(failed)), frozenset(failed))


def test_partial_reuse_rejects_new_failures_and_missing_tests():
    def assess(pick):
        if pick.get("a") == "lost":
            return Evidence(frozenset({"a"}), frozenset())
        if pick.get("a") == "bad":
            return evidence("c")
        return evidence(*({"a", "b"} - set(pick)))
    result = search({"a": ["lost", "bad", "ok"], "b": ["ok"]}, assess)
    assert result["selected"] == {"a": "ok", "b": "ok"} and result["passed"]
    assert [t["accepted"] for t in result["trials"]] == [False, True, False, True]
    assert not search({"b": ["ok"], "a": ["ok"]}, assess, 1)["passed"]


def test_interacting_pair_and_unstable_replay():
    def assess(pick):
        return evidence() if len(pick) == 2 else evidence("a")
    assert search({"a": ["1"], "b": ["2"]}, assess)["passed"]
    cases = iter([evidence("a"), evidence(), evidence("a")])
    unstable = search({"a": ["1"]}, lambda pick: next(cases))
    assert not unstable["passed"] and not unstable["selected"]


@pytest.fixture
def project(tmp_path):
    source, runs = tmp_path.resolve() / "src", tmp_path.resolve() / "runs"
    source.mkdir()
    runs.mkdir()
    git(source, "init", "-q")
    for name in ("a", "b"):
        (source / (name+".py")).write_text("def value(): return 0\n")
    (source / "test_values.py").write_text(
        "import a, b\ndef test_a(): assert a.value() == 1\ndef test_b(): assert b.value() == 1\n")
    git(source, "add", ".")
    git(source, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "base")
    for key in ("a", "b"):
        folder = runs / key
        folder.mkdir()
        state = dict(workspace=str(source), engine="coding-harness", task="fix both", status="needs_attention",
                     changed_paths=[key+".py"], test_baseline=snapshot(source, "guarded"))
        root = isolated_copy(source, folder, state)
        (root / (key+".py")).write_text("def value(): return 1\n")
        (folder / "state.json").write_text(json.dumps(state))
    return source, runs


def test_combines_two_incomplete_runs_without_touching_source(project):
    source, runs = project
    result = combine(source, runs, ["a", "b"], "guarded")
    assert len(result["initial"]) == 2 and result["passed"]
    assert result["selected"] == {"a.py": "a", "b.py": "b"}
    git(source, "apply", "--check", result["patch"])
    assert not git(source, "status", "--porcelain")
    partial = combine(source, runs, ["a", "b"], "guarded", budget=1)
    assert partial["stable"] and "patch" not in partial


@pytest.mark.parametrize("field,value", [("changed_paths", ["test_values.py"]), ("changed_paths", ["../other.py"]),
                                          ("task", "different"), ("base_commit", "different")])
def test_rejects_unrelated_candidates(project, field, value):
    source, runs = project
    file = runs / "b/state.json"
    data = json.loads(file.read_text())
    data[field] = value
    file.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        combine(source, runs, ["a", "b"], "guarded")


def test_only_exports_red_green_tests(project):
    source, runs = project
    folder = runs / "a"
    path = folder / "state.json"
    state = json.loads(path.read_text())
    probes = compile_contract(source, "a.py:value", "value() == 1", "guarded")
    initial = run_cases(source, probes, "guarded", True)
    state.update(status="completed", verification=dict(verdict="PASS"), probes=probes,
                 initial_acceptance=dict(details=initial.details))
    path.write_text(json.dumps(state))
    patch = folder / "changes.patch"
    patch.write_bytes(git(folder / "checkout", "diff"))
    result = regression(source, runs, "a", "guarded")
    assert result["tests"] == 1 and Path(result["file"]).is_file()
    patch.write_bytes(git(runs / "b/checkout", "diff"))
    with pytest.raises(ValueError, match="red then green"):
        regression(source, runs, "a", "guarded")


@pytest.mark.parametrize("truncated", [True, False])
def test_regeneration_discards_entire_batch(tmp_path, truncated):
    old = ToolCall("x", "write", {"path": "discard.txt", "content": "bad"},
                   None if truncated else "malformed_json")
    new = ToolCall("y", "write", {"path": "notes.txt", "content": "ok"})
    runtime = ScriptedRuntime([ModelResponse(tool_calls=[old], truncated=truncated, usage=Usage(7, 8)),
                               ModelResponse(tool_calls=[new]), ModelResponse(content="Done.")])
    agent = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path/".run", task="Create notes.txt")
    agent.recover_tools = True
    result = agent.run()
    assert result.status == "completed" and not (tmp_path/"discard.txt").exists()
    assert (tmp_path/"notes.txt").read_text() == "ok"
    assert "from scratch" in runtime.requests[1]["messages"][-1]["content"]
    assert runtime.requests[0]["tools"] == runtime.requests[1]["tools"]


def test_json_recovery_is_bounded(tmp_path):
    class Client:
        count = 0
        def show(self, model):
            return {"capabilities": []}
        def chat(self, **kwargs):
            self.count += 1
            return {"message": {"content": '{"tool":"write",'}}
    client = Client()
    agent = CodingHarness(runtime=OllamaRuntime(client, "test"), workspace=tmp_path, run_dir=tmp_path/".run",
                          task="Create notes.txt")
    agent.recover_tools = True
    assert agent.run().status == "needs_attention" and client.count == 2
    assert not (tmp_path / "notes.txt").exists()


def test_patterns_ignore_stale_or_unverified_fixes():
    row = dict(failure="TypeError 22", paths=["a.py"], score=90, observed=1, remedy="fix", day="2026-12-12")
    assert not patterns({"repairs": [dict(row, valid=x) for x in (True, False, None)]})
    result = patterns({"repairs": [dict(row, valid=True, observed=2)]})
    assert result[0]["observations"] == 2 and result[0]["language"] == "python"


def test_estimate_is_scoped_and_explicit_about_missing_history(tmp_path):
    plan = dict(primary="model", category="repair", language="python")
    resources = SimpleNamespace(total_bytes=16*2**30, free_percent=30)
    assert estimate(tmp_path, tmp_path, plan, resources, None, 2048)["median_seconds"] is None
    for i in range(3):
        folder = tmp_path / str(i)
        folder.mkdir()
        state = dict(workspace=str(tmp_path.resolve()), engine="coding-harness", status="completed",
                     model_plan=plan, model="model", write_allowed=True, cloud_allowed=i==2,
                     changed_paths=["x.py"], elapsed_seconds=i+1, usage=dict(local_tokens=100+i*10),
                     verification=dict(verdict="PASS", checks=[dict(name="pytest", verdict="PASS")]))
        (folder/"state.json").write_text(json.dumps(state))
    result = estimate(tmp_path, tmp_path, plan, resources, 5*2**30, 2048)
    assert result["samples"] == 2 and result["median_seconds"] == 1.5 and result["median_tokens"] == 105
    assert result["planning_ram_gib"] == 6.5 and result["scope"] == "python"


def test_same_file_better_candidate_and_replay():
    def assess(selection):
        if not selection:
            return evidence("a", "b")
        return evidence("b") if selection["x"] == "partial" else evidence()
    assert search({"x": ["partial", "full"]}, assess)["selected"] == {"x": "full"}


def test_repeated_malformed_native_batch_never_writes(tmp_path):
    calls = [ToolCall("1", "write", {"path": "notes.txt", "content": "bad"}),
             ToolCall("2", "write", {}, "malformed_json")]
    runtime = ScriptedRuntime([ModelResponse(tool_calls=calls), ModelResponse(tool_calls=calls)])
    agent = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path/".run", task="Create notes.txt")
    agent.recover_tools = True
    assert agent.run().status == "needs_attention" and len(runtime.requests) == 2
    assert not (tmp_path/"notes.txt").exists()
