"""Exercise the real Git/pytest boundary and the two memory modes."""
import json
from pathlib import Path

import pytest

import orchestrator
from modai.core.context import ContextManager, estimated_tokens, focused_definition
from modai.core.continuity import Continuity
from modai.core.decision_evidence import verify
from modai.core.decisions import Decisions, distill
from modai.core.long_memory import LongMemory
from modai.orchestration.durable import git


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    root = tmp_path.resolve() / "checkout"
    root.mkdir()
    (root / "tax.py").write_text("RATE = 2\n")
    (root / "calc.py").write_text("from tax import RATE\nclass Price:\n    def total(self, x):\n        return RATE*x\n")
    (root / "test_calc.py").write_text(
        "from calc import Price\nimport pytest\n"
        "def test_total(): assert Price().total(4) == 8\n"
        "def test_other(): assert 1\n"
        "def test_bad(): assert Price().total(4) == 7\n"
        "def test_skip(): pytest.skip()\n")
    (root / "requirements.txt").write_text("pytest\n")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "-c", "commit.gpgsign=false", "-c", "user.name=Test",
        "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Start")
    rules = Decisions(Continuity(LongMemory(root, "guarded"), root, "guarded"))
    rules.save("baseline", "Keep integers")
    rules.save("pricing", "cost=8", ["calc.py"], ["baseline"])
    rules.save("receipt", "Follow pricing", ["receipt.py"], ["pricing"])
    return rules


SYMBOL = "calc.py:Price.total"
TEST = "test_calc.py::test_total"


def test_real_test_required_and_invalidation_propagates(ledger, monkeypatch):
    b = ledger.book
    root = b.project
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k test_other")
    assert ledger.status("pricing")["status"] == "unverified"
    with pytest.raises(ValueError):
        ledger.for_cloud("pricing@1", root)
    checked = verify(b, "pricing", SYMBOL, TEST, trusted=True)
    assert checked["status"] == "verified" and checked["commit"] == git(root, "rev-parse", "HEAD").decode().strip()
    assert ledger.for_cloud("pricing@1", root) == "pricing@1 cost=8"
    with pytest.raises(ValueError):
        ledger.for_cloud("pricing@2", root)
    assert not git(root, "status", "--porcelain")
    assert "pricing@1 cost=8" in ledger.recall("fix calc.py", root)
    (root / "readme.txt").write_text("no effect")
    assert ledger.status("pricing")["status"] == "verified"
    for name in ("test_calc.py", "calc.py", "tax.py", "requirements.txt"):
        path = root / name
        before = path.read_bytes()
        path.write_bytes(before + b"# changed\n")
        assert ledger.status("pricing")["changed"] == [name]
        assert ledger.status("receipt")["status"] == "blocked"
        assert not ledger.recall("pricing receipt", root)
        assert set(distill(b)["withheld"]) == {"pricing", "receipt"}
        with pytest.raises(ValueError):
            ledger.for_cloud("pricing@1", root)
        path.write_bytes(before)
    (root / "tax.py").write_text("RATE = 3\n")
    assert ledger.status("pricing")["status"] == "stale"
    (root / "tax.py").write_text("RATE = 2\n")
    ledger.save("baseline", "Use decimal")
    assert ledger.status("pricing")["reason"] == "parent_changed"
    ledger.save("pricing", "cost=9")
    assert ledger.status("pricing")["reason"] == "revision_changed"


@pytest.mark.parametrize("case,reason", [("other", "symbol_not_called"), ("bad", "test_not_passed"),
                                          ("skip", "test_not_passed")])
def test_no_credit_for_wrong_failed_or_skipped_test(ledger, case, reason):
    report = verify(ledger.book, "pricing", SYMBOL, "test_calc.py::test_" + case, trusted=True)
    assert report["status"] == "failed" and report["reason"] == reason
    assert not ledger.recall("pricing", ledger.book.project)


def test_decision_cli_is_explicit(ledger, capsys):
    args = ["--workspace", str(ledger.book.project)]
    opts = ["--verify-decision", "pricing", "--symbol", SYMBOL, "--decision-test", TEST]
    assert orchestrator.main(args + opts) == 1
    assert orchestrator.main(args + ["--symbol", SYMBOL]) == 1
    assert orchestrator.main(args + ["--decision-status", "pricing", "--trust-project-commands"]) == 1
    capsys.readouterr()
    assert orchestrator.main(args + opts + ["--trust-project-commands"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "verified"
    assert orchestrator.main(args + ["--decision-status", "pricing"]) == 0
    assert json.loads(capsys.readouterr().out)["symbol"] == SYMBOL
    for name, node in [(SYMBOL, "../test_calc.py::test_total"), ("tax.py:total", TEST), (SYMBOL, "-k")]:
        with pytest.raises(ValueError):
            verify(ledger.book, "pricing", name, node, trusted=True)


def test_context_holds_the_exact_read_and_call_id():
    task = "Fix total(x) in calc.py"
    source = "comment\n" * 400 + "def total(x):\n    return x*2\n\ndef other():\n    pass"
    data = dict(path="calc.py", content=source)
    history = [dict(role="system", content="policy"), dict(role="user", content=task),
               dict(role="assistant", tool_calls=[dict(id="read1")]),
               dict(role="tool", name="read", tool_call_id="read1", content=json.dumps(data))]
    ctx = ContextManager(1024, 512)
    result = ctx.compact(history)
    assert result[-2]["tool_calls"][0]["id"] == result[-1]["tool_call_id"] == "read1"
    assert result[-1]["role"] == "tool"
    assert json.loads(result[-1]["content"])["content"] == "def total(x):\n    return x*2"
    assert estimated_tokens(result) <= 512
    assert ctx.compact(history, changed_paths=["calc.py"])[-1]["role"] != "tool"
    assert not focused_definition(task, dict(data, content=source+"\ndef total(x):\n    return 0"))
    assert not focused_definition("fix other.py", data)


def test_cli_memory_off_is_explicit_and_local(ledger, monkeypatch):
    def run(agent, task, write_allowed, allow_cloud):
        assert agent.auto_mode and agent.no_project_memory and not agent.settings.long_memory
        return "ok"
    monkeypatch.setattr(orchestrator.Orchestrator, "run_task", run)
    flags = ["--workspace", str(ledger.book.project), "--auto-mode", "--model", "demo",
             "--allow-write", "--no-project-memory", "fix calc.py"]
    assert orchestrator.main(flags) == 0
    for conflict in ["--long-memory", "--semantic", "--share-decision=pricing@1"]:
        assert orchestrator.main([conflict, *flags]) == 1
    assert orchestrator.main(["--share-decision", "pricing@1"]) == 1


def test_local_targeted_edit_cannot_replace_the_file(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall
    from modai.models.fake import ScriptedRuntime

    source = tmp_path / "calc.py"
    initial = "def total(x):\n    return x*3\n\nKEEP = 42\n"
    source.write_text(initial)
    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall("w", "write", {"path": "calc.py", "content": "return 0"})]),
        ModelResponse(content="No change"),
    ])
    runtime.model = "llamacpp:sample"
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="Use edit to change only total(x) in calc.py", max_turns=2)
    harness.focus_local = True
    harness.run()
    assert source.read_text() == initial
    first = runtime.requests[0]
    names = {s["function"]["name"] for s in first["tools"]}
    assert "edit" in names and not {"write", "append", "bash"} & names
    assert "return x*3" in first["messages"][-1]["content"]
    assert "KEEP = 42" not in first["messages"][-1]["content"]
    assert "calc.py" in str(first["response_format"])


def test_repeat_check_replaces_success_and_blocks_dependent(ledger):
    b = ledger.book
    assert verify(b, "pricing", SYMBOL, TEST, trusted=True)["status"] == "verified"
    assert verify(b, "pricing", SYMBOL, "test_calc.py::test_bad", trusted=True)["status"] == "failed"
    assert ledger.status("receipt")["status"] == "blocked"
    assert verify(b, "pricing", SYMBOL, TEST, trusted=True)["status"] == "verified"
    assert ledger.status("receipt")["status"] == "unverified"
    (b.project / "tax.py").unlink()
    assert ledger.status("pricing")["status"] == "stale"


def test_focused_retry_targets_the_failed_edit_instead_of_original(tmp_path, monkeypatch):
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall
    from modai.models.fake import ScriptedRuntime
    from modai.quality.project import CheckResult, VerificationReport

    (tmp_path / "calc.py").write_text("def total(x):\n    return x*3\n")
    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall("e", "edit", {"path": "calc.py", "edits": [
            {"old": "return x*3", "new": "return x*4"}]})]),
        ModelResponse(content="Done."),
        ModelResponse(content="Need more information."),
    ])
    runtime.model = "llamacpp:sample"
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="Use edit to change only the return expression of total(x) in calc.py", max_turns=3)
    harness.focus_local = True
    check = CheckResult("pytest_impact", "FAIL", ["expected 8, got 16"], {})
    monkeypatch.setattr(harness, "_verify", lambda: VerificationReport("FAIL", [check], 1, ["calc.py"]))
    harness.run()
    retry = runtime.requests[2]
    assert "return x*4" in retry["messages"][-1]["content"]
    args = retry["response_format"]["anyOf"][0]["properties"]["args"]["properties"]
    assert args["edits"]["items"]["properties"]["old"]["enum"] == ["return x*4"]


def test_explicit_return_scope_checks_actual_diff_before_writing(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall
    from modai.models.fake import ScriptedRuntime

    source = tmp_path / "calc.py"
    original = "def total(x):\n    return x*3\n"
    source.write_text(original)
    wider = "def total(x):\n    part = x*2\n    return part\n"
    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall("e", "edit", {"path": "calc.py", "edits": [
            {"old": original, "new": wider}]})]),
        ModelResponse(content="Stopped."),
    ])
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="Change only the return expression of total(x) in calc.py", max_turns=2)
    harness.focus_local = True
    harness.run()
    assert source.read_text() == original
    assert not harness.coding_tools.mutated_paths
    assert harness.coding_tools.return_scope == ("calc.py", "total")
    for extra in ("return x*2; print(x)", "return x*2\n    pass"):
        with pytest.raises(ValueError, match="only the return"):
            harness.coding_tools.edit("calc.py", [{"old": "return x*3", "new": extra}])
    harness.coding_tools.edit("calc.py", [{"old": original, "new": original.replace("x*3", "x*2")}])
    assert source.read_text() == original.replace("x*3", "x*2")


def test_shared_rule_requires_current_verified_version_and_hides_other_notes(ledger, tmp_path, monkeypatch):
    import providers
    from config import Settings
    from modai.models.cloud_coder import CodingTransport
    root = ledger.book.project
    ledger.save("private", "Unshared symbol policy")
    verify(ledger.book, "pricing", SYMBOL, TEST, trusted=True)
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(orchestrator, "load_settings", lambda: Settings(
        workspace=str(root), cloud_enabled=True, cloud_provider="openai", cloud_model="example",
        visual_review=False))
    monkeypatch.setattr(providers, "api_key_for", lambda provider: "fixture")
    calls = []

    def capture(self, **kw):
        calls.append(json.dumps(kw["messages"]))
        return {"message": {"role": "assistant", "content": "Done."}, "prompt_eval_count": 32, "eval_count": 2}

    monkeypatch.setattr(CodingTransport, "chat", capture)
    flags = ["--workspace", str(root), "--cloud-coder", "--internet", "--allow-cloud", "--auto-mode",
             "--allow-write", "--share-decision", "pricing@1", "Check calc.py"]
    orchestrator.main(flags)
    assert calls and "pricing@1 cost=8" in calls[0] and "Unshared symbol policy" not in calls[0]
    calls.clear()
    ledger.save("pricing", "new policy")
    assert orchestrator.main(flags) == 1
    assert not calls


def test_targeted_generation_constrains_old_text_without_supplying_new_code():
    from modai.core.model_phase import targeted_edit_format
    from modai.core.completion import has_printed_actions
    fields = {"old": {"type": "string"}, "new": {"type": "string"}}
    props = {"path": {"type": "string"}, "edits": {"type": "array", "items": {"properties": fields}}}
    schemas = [{"function": {"name": "edit", "parameters": {"properties": props}}}]
    fmt = targeted_edit_format(schemas, "Change the return expression", ("calc.py", "def calc():\n    return 6"))
    args = fmt["anyOf"][0]["properties"]["args"]["properties"]
    assert args["path"]["enum"] == ["calc.py"]
    assert args["edits"]["maxItems"] == 1
    checked = args["edits"]["items"]["properties"]
    assert checked["old"]["enum"] == ["return 6"] and "enum" not in checked["new"]
    assert "enum" not in fields["old"]
    assert has_printed_actions('{"name":"write","arguments":{}}\nDone.')
    assert not has_printed_actions('{"status":"complete"}')
    assert not has_printed_actions("Review the example below.\n" + '{"name":"read","arguments":{}}')
