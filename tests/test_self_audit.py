import hashlib
import json
import shlex
from unittest.mock import patch

import httpx
import pytest

from modai.core.harness import CodingHarness
from modai.core.work_plan import task_language, work_plan
from modai.models.base import ModelResponse, Usage
from modai.models.fake import ScriptedRuntime
from modai.models.lmstudio import LMStudioClient
from modai.orchestration.patch_search import suite
from modai.quality.input_audit import discover
from modai.quality.locations import locate
from modai.quality.pytest_policy import pytest_seconds, selection, trace_automatically


def test_gemma_optional_reasoning():
    sent = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "models": [
                        dict(
                            key="disk",
                            type="llm",
                            loaded_instances=[dict(id="instance")],
                            capabilities={
                                "reasoning": {"allowed_options": ["off", "on"]}
                            },
                        ),
                        dict(key="fixed", type="llm", capabilities={"reasoning": True}),
                    ]
                },
            )
        sent.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]},
        )

    client = LMStudioClient(
        "http://localhost:1234", 1, transport=httpx.MockTransport(handler)
    )
    client.list()
    for model, think in [("instance", False), ("instance", True), ("fixed", False)]:
        client.chat(model=model, messages=[], options={}, think=think)
    assert [p.get("reasoning_effort") for p in sent] == ["none", None, None]


@pytest.mark.parametrize("prefix", ["", "Everything is done"])
def test_short_retry_discards_incomplete_answers(tmp_path, prefix):
    (tmp_path / "p.py").write_text("a = 1")
    runtime = ScriptedRuntime(
        [
            ModelResponse(
                prefix, truncated=True, stop_reason="length", usage=Usage(4, 8)
            ),
            ModelResponse(
                "partial", truncated=True, stop_reason="max_tokens", usage=Usage(2, 6)
            ),
        ]
    )
    agent = CodingHarness(
        runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run", task="Fix p.py"
    )
    agent.recover_tools = True
    result = agent.run()
    assert result.status == "needs_attention"
    assert len(runtime.requests) == 2 and agent.usage["total_tokens"] == 20
    assert "Output limit" in runtime.requests[1]["messages"][-1]["content"]
    assert not agent.coding_tools.mutated_paths


def test_inspect_large_file_stale_retry(tmp_path):
    target = tmp_path / "large.py"
    target.write_text("a = 1\n" * 70 + "def cart_service():\n    return 12345\n")
    agent = CodingHarness(
        runtime=ScriptedRuntime([]),
        workspace=tmp_path,
        run_dir=tmp_path / ".run",
        task="Fix large.py",
    )
    args = {"path": target.name, "edits": [{"old": "return 12346", "new": "return 42"}]}

    def edit():
        return agent.registry.execute(
            "edit", args, allowed_schemas=agent.registry.schemas()
        )

    assert "return 12345" in edit()["current_text"]
    assert edit()["error_code"] == "STALE_EDIT"
    assert not agent.coding_tools.mutated_paths
    target.write_text("def f():\n    return 12346\n")
    assert edit()["changed"]


def test_shared_pytest_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "520")
    agent = CodingHarness(
        runtime=ScriptedRuntime([]),
        workspace=tmp_path,
        run_dir=tmp_path / ".run",
        task="Check",
    )
    (tmp_path / "test_p.py").touch()
    with patch("modai.tools.coding.subprocess.run") as run:
        run.return_value.returncode = 0
        agent.coding_tools.bash(["python3", "-m", "pytest"])
        agent.verifier._command_checks()
        agent.coding_tools.bash(["pytest"], 30)
        agent.coding_tools.bash(["ls"])
        assert [c.kwargs["timeout"] for c in run.call_args_list] == [520, 520, 30, 120]
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "3000")
    assert pytest_seconds() == 900
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "bad")
    assert pytest_seconds() == 600
    with pytest.raises(ValueError, match="No time"):
        pytest_seconds(0)


def test_focused_trace_and_search_agree(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "checkout"
    root.mkdir()
    (root / "test_p.py").write_text(
        "def test_fast(): assert False\ndef test_other(): assert True\n"
    )
    names = [f"test_{i}.py" for i in range(13)]
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    assert not trace_automatically(names)
    monkeypatch.setenv(
        "PYTEST_ADDOPTS", "-p bad_plugin -k 'fast and not other' --maxfail=1"
    )
    assert shlex.split(selection()) == ["-k", "fast and not other"]
    assert trace_automatically(names)
    trace = locate(root, "guarded")
    result = suite(root)
    assert trace["tests"] == trace["failures"] == len(result.failed) == 1
    assert not result.passed


def test_parser_exception_replay_and_verified_repair(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    root = tmp_path.resolve()
    target = root / "amount.py"
    target.write_text(
        "import re\ndef parse(text: str) -> float | None:\n"
        "    if not re.fullmatch(r'[0-9.]+', text): return None\n"
        "    return float(text)\n"
    )
    (root / "test_amount.py").write_text(
        "from amount import parse\ndef test_money():\n"
        "    assert parse('128') == 128\n    assert parse('bad') is None\n"
    )
    protected = {
        "test_amount.py": hashlib.sha256(
            (root / "test_amount.py").read_bytes()
        ).hexdigest()
    }
    with pytest.raises(PermissionError):
        discover(root, protected, "guarded", trusted=False)
    contract = discover(root, protected, "guarded", trusted=True)
    assert contract["audit_line"] == 4 and contract["target"] == "amount.py:parse"
    runtime = ScriptedRuntime(
        [
            ModelResponse(
                json.dumps(
                    {
                        "lines": [
                            "try:",
                            "    ORIGINAL",
                            "except ValueError:",
                            "    return None",
                        ]
                    }
                )
            )
        ]
    )
    agent = CodingHarness(
        runtime=runtime,
        workspace=root,
        run_dir=root / ".run",
        task="Find and fix a bug",
    )
    agent.coding_tools.protected = protected
    agent.probes = contract
    agent.audit_failure = "ValueError"
    with patch.object(
        agent.verifier, "verify", side_effect=AssertionError("expensive suite")
    ):
        assert agent._verify().verdict == "FAIL"
    result = agent.run()
    assert result.status == "completed" and "except ValueError:" in target.read_text()
    assert discover(root, protected, "guarded", trusted=True) is None


def test_dotted_targets_and_backup_suffix(tmp_path):
    def targets(task):
        return [s["target"] for s in work_plan(task, tmp_path, True) if "target" in s]

    assert targets("Fix src/cart.service.ts") == ["src/cart.service.ts"]
    assert task_language("Fix src/cart.service.ts") == "typescript"
    assert targets("Fix result.py.bak") == []
    assert targets("Fix src/module.v2.py. Keep db.py unchanged.") == [
        "src/module.v2.py"
    ]


def test_cutoff_resumes_with_one_complete_edit(tmp_path):
    from modai.models.base import ToolCall

    target = tmp_path / "total.py"
    target.write_text("total = 1\n")
    runtime = ScriptedRuntime(
        [
            ModelResponse("incomplete", truncated=True, stop_reason="length"),
            ModelResponse(
                tool_calls=[
                    ToolCall(
                        "a",
                        "edit",
                        {
                            "path": "total.py",
                            "edits": [{"old": "total = 1", "new": "total = 2"}],
                        },
                    )
                ]
            ),
            ModelResponse("Changed the total."),
        ]
    )
    agent = CodingHarness(
        runtime=runtime,
        workspace=tmp_path,
        run_dir=tmp_path / ".run",
        task="Fix total.py",
    )
    agent.recover_tools = True
    assert agent.run().status == "completed"
    assert target.read_text() == "total = 2\n"
    assert "incomplete" not in [m.get("content") for m in agent.session.messages()]


def test_writer_read_keeps_source_indentation_separate_from_line_numbers(tmp_path):
    (tmp_path / "total.py").write_text("def total():\n    return 2\n")
    agent = CodingHarness(
        runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run",
        task="Fix total.py",
    )
    result = agent.coding_tools.read("total.py")
    writer_result = json.loads(agent.registry.model_result(result, tool_name="read"))
    assert writer_result["content"] == "def total():\n    return 2"
    assert writer_result["start_line"] == 1 and writer_result["end_line"] == 2
    assert result["content"] == "    1 | def total():\n    2 |     return 2"


def test_probe_rejects_optional_function_without_rejection_examples(tmp_path):
    root = tmp_path.resolve()
    (root / "p.py").write_text("raise RuntimeError('must not import')\n")
    (root / "test_p.py").write_text(
        "from p import parse\ndef test_parser():\n    assert parse('1') == 1\n"
    )
    with patch(
        "modai.quality.input_audit.run_cases",
        side_effect=AssertionError("Unexpected invocation"),
    ):
        assert discover(root, ["test_p.py"], "guarded", trusted=True) is None


@pytest.mark.parametrize("value", ["rgb(1..2,0,0)", "rgb(.,0,0)", "rgba(0,0,0,1..0)"])
def test_malformed_color_components(value):
    from modai.quality.calibration import contrast_ratio

    white = "rgb(255,255,255)"
    assert contrast_ratio(value, white) is None
    assert contrast_ratio(white, value) is None
    assert contrast_ratio("rgb(0,0,0)", white) == 21


def test_optional_trace_reserves_verification_time_without_shortening_explicit_runs(monkeypatch):
    from types import SimpleNamespace
    from modai.quality import pytest_policy as policy

    monkeypatch.setattr(policy, "time", SimpleNamespace(monotonic=lambda: 10))
    large = [f"test_{i}.py" for i in range(13)]
    assert policy.optional_trace_deadline(710, large, low_memory=True) == 55
    assert policy.optional_trace_deadline(50, large, low_memory=True) == 20
    assert policy.optional_trace_deadline(710, large, low_memory=False) == 710
    assert policy.optional_trace_deadline(710, large[:1], low_memory=True) == 710
    assert policy.pytest_seconds(50) == 40
    with pytest.raises(ValueError, match="deadline"):
        policy.optional_trace_deadline(11, large, low_memory=True)
