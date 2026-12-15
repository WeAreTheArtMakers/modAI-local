"""Discovery learns finite, independently verified choices within one project."""
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

import pytest

from modai.core import repair_experience as experience
from modai.core.harness import CodingHarness
from modai.core.long_memory import LongMemory
from modai.core.neural_memory import promote
from modai.core.staged_repair import _replay, execute
from modai.models.base import ModelResponse
from modai.models.fake import ScriptedRuntime
from modai.orchestration.durable import isolated_copy
from modai.quality.independent import snapshot
from modai.tools.coding import _outside_return


def reply(text):
    return ModelResponse(content=json.dumps({"expression": text}))


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(Path, "home", lambda: root)
    source = root / "app"
    source.mkdir()
    (source / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    pkg = source / "demo"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "text.py").write_text("def render(data, delimiter=' '):\n    return ' '.join(data)\n")
    (source / "test_demo.py").write_text(
        "from demo import text as helpers\n"
        "def test_delimiter():\n"
        "    assert helpers.render(['x', 'y'], delimiter=':') == 'x:y'\n")
    archive = LongMemory(source, "guarded")

    def start(name, task, *replies, memory=True):
        if not (source / ".git").exists():
            for cmd in (["init", "-q"], ["add", "."], ["-c", "commit.gpgsign=false", "-c", "user.name=Test",
                                                       "-c", "user.email=test@example.org", "commit", "-qm", "base"]):
                subprocess.run(["git", *cmd], check=True, cwd=source)
        run = root / name
        run.mkdir()
        state = dict(workspace=str(source), isolated=True, offline=True, long_memory=memory,
                     discovery={}, staged=dict(targets=[], accepted={}, failures=[]))
        h = CodingHarness(runtime=ScriptedRuntime(replies), workspace=isolated_copy(source, run, state),
                          run_dir=run, task=task)
        h.archive = archive
        h.coding_tools.protected = state["test_baseline"] = snapshot(source, "guarded")
        report = execute(h, state, lambda: None)
        return report, state, h

    return source, archive, start


def test_preserve_passing_sibling_when_empty_input_raises(project):
    src, _, start = project
    (src / "demo/__init__.py").write_text(
        "def first(value, whole):\n    if whole:\n        return value\n    return value[0].lower()\n")
    (src / "test_demo.py").write_text(
        "import pytest\nimport demo\n"
        "def test_letters():\n    assert 'a' == demo.first('ABC', False)\n"
        "@pytest.mark.parametrize('full', [True, False])\n"
        "def test_empty(full):\n    assert demo.first('', full) == ''\n")
    report, state, h = start("branch", "Fix empty input", reply("rest"))
    assert report.status == "completed", report.final
    rec = state["staged"]["accepted"]["demo/__init__.py"]
    assert rec["test"].endswith("[False]") and rec["guard_tests"] == ["test_demo.py::test_letters"]
    assert rec["replay_cases"] == 1 and len(h.runtime.requests) == 1
    assert rec["via"] == "bounded_search"
    assert "test_letters" in state["staged"]["failures"][0]["reason"]
    assert "value[:1].lower()" in (h.workspace / "demo/__init__.py").read_text()


def test_branch_guard_never_permits_other_returns():
    src = "def f(x):\n    if x:\n        return x\n    return x[0]\n"
    assert _outside_return(src, "f", 4) != _outside_return(src.replace("return x\n", "return y\n"), "f", 4)
    with pytest.raises(ValueError):
        _outside_return(src, "f")


def test_literal_keyword_replay_excludes_unpacking_and_computed_inputs():
    assert _replay(["f(1, x=2)", "f(1, x=g())", "f(**opts)", "f(x=1, x=2)"], "f") == [
        (["1"], "truth", "True", {"x": "2"})]


def test_run_confirmed_replay_and_no_cross_project_use(project):
    src, archive, start = project
    report, state, h = start("original", "Fix delimiter", reply("delimiter"))
    assert report.status == "completed", report.final
    target = "demo/text.py:render"
    assert state["experience_replay"][target]["status"] == "miss"
    patch = h.run_dir / "changes.patch"
    patch.write_bytes(subprocess.check_output(["git", "diff"], cwd=h.workspace))
    state.update(status="completed", verification=report.verification, patch=str(patch))
    state["delivery"] = dict(verdict="PASS", base_commit=state["base_commit"],
                             sha256=hashlib.sha256(patch.read_bytes()).hexdigest(),
                             checks=[dict(name=k, verdict="PASS") for k in ("pytest", "test_integrity")])
    (h.run_dir / "state.json").write_text(json.dumps(state))
    assert promote(src, h.run_dir, state, "guarded")
    report, second, h2 = start("next", "Repair delimiter regression")
    assert report.status == "completed", report.final
    assert second["experience_replay"][target]["status"] == "trial_passed"
    assert not h2.runtime.requests and second["staged"]["accepted"]["demo/text.py"]["replayed_from"] == "original"
    report, off, h3 = start("off", "Fix delimiter", reply("delimiter"), memory=False)
    assert report.status == "completed" and h3.runtime.requests and "experience_replay" not in off
    key = state["staged"]["accepted"]["demo/text.py"]["experience_key"]
    assert experience.lookup(archive, h2.run_dir, str(src), target, "changed")["status"] == "stale"
    assert experience.lookup(archive, h2.run_dir, str(src.parent), target, key)["status"] == "unavailable"
    patch.write_text("tampered")
    assert experience.lookup(archive, h2.run_dir, str(src), target, key)["status"] == "unavailable"


@pytest.fixture
def receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    archive = LongMemory(tmp_path, "guarded")
    run = tmp_path / "previous"
    run.mkdir()
    patch = run / "changes.patch"
    patch.write_text("patch")
    target, test = "src.py:f", "test_src.py::test_call"
    checks = [dict(name=k, verdict="PASS") for k in ("pytest", "test_integrity")]
    state = dict(status="completed", isolated=True, offline=True, long_memory=True,
                 workspace=str(tmp_path), patch=str(patch), base_commit="head",
                 delivery=dict(sha256=hashlib.sha256(patch.read_bytes()).hexdigest(), base_commit="head",
                               verdict="PASS", checks=checks),
                 verification=dict(verdict="PASS", checks=[*checks, dict(name="stage_test", verdict="PASS",
                                                                        details=dict(target=target, node=test))]),
                 staged=dict(accepted={"src.py":dict(target=target, test=test, sha256="result",
                                                     experience_key="key", replay_cases=1)}),
                 discovery=dict(witnesses={target:dict(test=test)}))
    (run / "session.jsonl").write_text("")
    (run / "state.json").write_text(json.dumps(state))
    archive.sync(run, verified=True)
    return archive, run, target, state


@pytest.mark.parametrize("invalid", ["paused", "timeout", "opt_out", "cloud", "stage", "delivery",
                                     "test_changed", "replay", "no_cases", "unverified", "conflict"])
def test_invalid_sources_cannot_select_an_edit(receipt, invalid):
    archive, run, target, state = receipt
    entry = state["staged"]["accepted"]["src.py"]
    if invalid == "paused":
        state["status"] = "paused"
    elif invalid == "timeout":
        state["delivery"]["pytest_timed_out"] = True
    elif invalid == "opt_out":
        state["no_project_memory"] = True
    elif invalid == "cloud":
        state["cloud_coder"] = True
    elif invalid == "stage":
        state["verification"]["checks"].pop()
    elif invalid == "delivery":
        state["delivery"]["checks"][0]["verdict"] = "FAIL"
    elif invalid == "test_changed":
        entry["test"] = "other.py::test_other"
    elif invalid == "replay":
        entry["replayed_from"] = "older"
    elif invalid == "no_cases":
        entry["replay_cases"] = 0
    experience.remember(archive, run, state)
    if invalid == "unverified":
        archive.sync(run, verified=False)
    if invalid == "conflict":
        with sqlite3.connect(archive.path) as db:
            db.execute("INSERT INTO repair_experience SELECT scope, inputs, 'conflicting', 'other' "
                       "FROM repair_experience")
    result = experience.lookup(archive, run.parent / "next", state["workspace"], target, "key")
    assert result["status"] == ("conflict" if invalid == "conflict" else
                                "unavailable" if invalid == "unverified" else "miss")


def test_closure_expires_without_discarding_unrelated_changes(tmp_path):
    target = "main.py:f"
    (tmp_path / "main.py").write_text("from dep import arg\ndef f(): return arg\n")
    (tmp_path / "dep.py").write_text("arg = 0\n")
    (tmp_path / "test_main.py").write_text("from main import f\ndef test_f(): assert f() == 1\n")
    state = dict(workspace=str(tmp_path), staged=dict(accepted={}), test_baseline={})

    def key():
        return experience.fingerprint(tmp_path, "guarded", target, "test_main.py::test_f", state)

    previous = key()
    (tmp_path / "other.py").write_text("value=2")
    assert key() == previous
    (tmp_path / "dep.py").write_text("arg=1")
    assert key() != previous


@pytest.mark.parametrize("estimate,targets,cap,quiet", [(480, 1, 2048, 5), (930, 1, 4096, 3),
                                                       (420, 2, 4096, 3), (0, 1, 4096, 3)])
def test_pressure_recovery_requires_room_for_one_discovery_prompt(monkeypatch, estimate, targets, cap, quiet):
    from modai.models.calibration import recover_pressure
    from modai.orchestration.scheduler import ResourceSnapshot
    monkeypatch.setattr("modai.orchestration.telemetry.host_overload", lambda: None)
    state = dict(model="llamacpp:tiny", low_memory=True, effective_context=4096, resume_automatically=True,
                 discovery=dict(witnesses=dict.fromkeys(range(targets)), prompt_estimate=estimate))
    now = [0]
    values = iter([0, 5000] + [0] * quiet)
    assert recover_pressure(state, None, True, 100,
                            lambda: ResourceSnapshot(free_percent=50, swapout_pages_per_second=next(values)),
                            clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    assert state["context_cap"] == cap
    assert state["pressure_recovery"]["samples"] == 2 + quiet
    assert state["model"] == "llamacpp:tiny" and state["pressure_recovery"]["retried_same"]


def test_bad_memory_candidate_does_not_spend_a_model_attempt(project, monkeypatch):
    src, _, start = project
    raw = (src / "demo/text.py").read_bytes()
    invalid = raw.replace(b"' '.join", b"data.join")
    monkeypatch.setattr(experience, "lookup", lambda *a: dict(
        status="candidate", run="previous", digest=hashlib.sha256(invalid).hexdigest()))
    report, state, h = start("fallback", "Fix delimiter", reply("not-an-argument"), reply("delimiter"))
    assert report.status == "completed", report.final
    assert state["experience_replay"]["demo/text.py:render"]["status"] == "rejected"
    assert state["staged"]["failures"][0]["via"] == "experience"
    assert "replayed_from" not in state["staged"]["accepted"]["demo/text.py"]
    assert len(h.runtime.requests) == 2


def test_no_index_repair_for_exception_raised_by_a_helper(project):
    src, _, start = project
    (src / "demo/__init__.py").write_text(
        "def sub(value): return value[5]\n"
        "def first(value):\n    if value:\n        return value[0]\n    return sub(value)\n")
    (src / "test_demo.py").write_text(
        "import demo\ndef test_empty():\n    assert demo.first('') == ''\n")
    report, state, h = start("nested", "Fix empty input", reply("first"))
    assert report.status == "paused" and not h.runtime.requests
    assert not state["staged"]["accepted"]


def test_equally_passing_slices_cannot_win_by_order(monkeypatch):
    from types import SimpleNamespace
    from modai.core import staged_repair as repair
    monkeypatch.setattr(repair, "_trial", lambda *args: None)
    state = {"staged": {}}
    old = "return x[0]"
    raw = ("def head(x):\n    " + old + "\n").encode()
    h = SimpleNamespace(control=None, session=SimpleNamespace(pending=lambda: False, aborted=False),
                        deadline=None)
    result = repair._search_slices(h, state, "app.py:head", raw, old, repair._slots("", old, 2),
                                   2, {"whole"}, [("app.py:head", "test.py::test_head")])
    assert result is None
    assert len(state["staged"]["bounded_search"]["app.py:head"]) == 2
