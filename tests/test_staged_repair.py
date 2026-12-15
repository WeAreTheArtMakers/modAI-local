import json
from pathlib import Path
import subprocess

import pytest

from modai.core.harness import CodingHarness
from modai.core.staged_repair import _edit, _replay, execute, targets
from modai.core.work_plan import work_plan
from modai.models.base import ModelResponse
from modai.models.fake import ScriptedRuntime
from modai.orchestration.durable import isolated_copy
from modai.quality.independent import snapshot


TASK = "Fix app.py:price to double the amount\nFix core.py:amount to increment the input"


def answer(text):
    return ModelResponse(content=json.dumps({"expression": text}))


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(Path, "home", lambda: root)
    src, run = root / "source", root / "run"
    src.mkdir()
    run.mkdir()
    (src / "core.py").write_text("def amount(x):\n    return x - 1\n")
    (src / "app.py").write_text("from core import amount\n\ndef price(x):\n    return amount(x) - 2\n")
    (src / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    (src / "test_prices.py").write_text(
        "from app import price\nfrom core import amount\n\n"
        "def test_amount():\n    assert amount(2) == 3\n    assert amount(-1) == 0\n\n"
        "def test_price():\n    assert price(2) == 6\n    assert price(1) == 4\n")
    for cmd in (["init", "-q"], ["add", "."],
                ["-c", "user.name=Tester", "-c", "user.email=test@example.org", "commit", "-qm", "base"]):
        subprocess.run(["git", *cmd], cwd=src, check=True)
    state = dict(workspace=str(src), isolated=True, offline=True)
    checkout = isolated_copy(src, run, state)
    plan = work_plan(TASK, src, True)
    state["test_baseline"] = snapshot(src, "guarded")
    state["staged"] = dict(targets=targets(TASK, plan), accepted={}, failures=[])

    def make(*responses):
        h = CodingHarness(runtime=ScriptedRuntime(responses), workspace=checkout, run_dir=run, task=TASK)
        h.coding_tools.protected = state["test_baseline"]
        h.work_plan = plan
        return h
    return state, make


def test_reject_retry_and_resume_only_after_replaying_prefix(project):
    state, make = project
    book = state["staged"]
    assert book["targets"] == ["core.py:amount", "app.py:price"]
    h = make(answer("x + 1"), answer("amount(x) + 1"), ModelResponse(content='{"expression":', truncated=True))
    result = execute(h, state, lambda: None)
    assert result.status == "paused", result.final
    assert list(book["accepted"]) == ["core.py"]
    assert len(book["failures"]) == 2 and "test_price" in book["failures"][0]["reason"]
    assert (h.workspace / "app.py").read_bytes() == (Path(state["workspace"]) / "app.py").read_bytes()
    assert book["accepted"]["core.py"]["replay_cases"] == 2
    assert "amount(-1) == 0" in h.runtime.requests[0]["messages"][-1]["content"]
    # Simulate interruption after atomic replacement, before saving acceptance.
    book["pending"] = book["accepted"].pop("core.py")
    state["changed_paths"] = []
    h = make(answer("amount(x) * 2"))
    result = execute(h, state, lambda: None)
    assert result.status == "completed", result.final
    assert set(result.changed_paths) == {"app.py", "core.py"}
    assert book["accepted"]["app.py"]["checks"] == 2 and len(h.runtime.requests) == 1
    assert [c["verdict"] for c in result.verification["checks"] if c["name"] == "stage_test"] == ["PASS"] * 2
    assert "x - 1" in (Path(state["workspace"]) / "core.py").read_text()
    (h.workspace / "core.py").write_text("def amount(x):\n    return 3\n")
    h = make()
    result = execute(h, state, lambda: None)
    assert result.status == "paused" and not h.runtime.requests and "changed" in result.final


@pytest.mark.parametrize("mutation", ["index", "source", "tests", "prefix", "network"])
def test_drift_cannot_start_a_stage(project, mutation):
    state, make = project
    h = make()
    if mutation == "index":
        (h.workspace / "new").touch()
        subprocess.run(["git", "add", "new"], cwd=h.workspace, check=True)
    elif mutation == "source":
        (Path(state["workspace"]) / "other").touch()
    elif mutation == "tests":
        (h.workspace / "test_prices.py").write_text("")
    elif mutation == "prefix":
        state["staged"]["accepted"]["app.py"] = {}
    else:
        state["offline"] = False
    result = execute(h, state, lambda: None)
    assert result.status == "paused" and not h.runtime.requests


@pytest.mark.parametrize("text", ["x - 1", "x + 1\nx", "(x := 1)", "unknown(x)", "x.unknown()", "lambda: x"])
def test_reject_scope_and_invalid_expressions(text):
    with pytest.raises(ValueError):
        _edit(b"def f(x):\n    return x - 1\n", "return x - 1", answer(text), "f")


def test_single_method_retains_quoting():
    raw = b'def f(x):\n    return set(re.findall(r"\\w+", x.upper()))\n'
    _, data = _edit(raw, raw.decode().splitlines()[1].strip(), answer("casefold"), "f")
    assert data == raw.replace(b".upper()", b".casefold()")


def test_cycle_or_duplicate_rejected():
    plans = [{"target": "app.py", "together": ["core.py"]}, {"target": "core.py"}]
    with pytest.raises(ValueError, match="Cyclic"):
        targets(TASK, plans)
    with pytest.raises(ValueError, match="distinct"):
        targets(TASK + "\nFix core.py:other", plans)


def test_replay_mines_only_literal_arguments_and_expected_values():
    cases = _replay(["f('one') == {'two'}", "not f({'k': 'v'})", "f(value)", "f(g())", "f(2) == g()"], "f")
    assert cases == [(["'one'"], "equal", "{'two'}"), (["{'k': 'v'}"], "truth", "False")]


def test_no_observed_failure_cannot_request_or_commit_a_change(project, monkeypatch):
    state, make = project
    h = make()
    monkeypatch.setattr("modai.core.staged_repair._nodes", lambda *a: [])
    result = execute(h, state, lambda: None)
    assert result.status == "paused" and "No protected failing" in result.final
    assert not h.runtime.requests and not result.changed_paths


def test_combined_failure_retains_stages_without_claiming_delivery(project, monkeypatch):
    from modai.quality.project import CheckResult, VerificationReport

    state, make = project
    h = make(answer("x + 1"), answer("amount(x) * 2"))
    report = VerificationReport("FAIL", [CheckResult("pytest", "FAIL")], 1, ["core.py", "app.py"])
    monkeypatch.setattr(h, "_verify", lambda: report)
    result = execute(h, state, lambda: None)
    assert result.status == "paused" and result.verification["verdict"] == "FAIL"
    assert set(state["staged"]["accepted"]) == {"core.py", "app.py"}


@pytest.mark.parametrize("flags", [[], ["--allow-cloud"], ["--skill", "review"], ["--probe-inputs"],
                                   ["--model", "cloud:example"], ["--mode", "orchestra"]])
def test_staged_requires_fresh_local_solo_writes(flags):
    import orchestrator

    start = ["--staged", "--allow-write", "--trust-project-commands", "--no-internet"]
    if flags:
        start += ["--auto-mode"]
    assert orchestrator.main([*start, *flags, TASK]) != 0
