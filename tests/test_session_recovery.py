"""Safety and usability regressions that require multiple turns in one session."""

import json
from unittest.mock import patch

import pytest

import orchestrator
from config import Settings
from modai.core.harness import CodingHarness
from modai.core.session import SessionStore
from modai.models.base import ModelResponse, ToolCall, Usage
from modai.models.fake import ScriptedRuntime


def write(call_id, path, content):
    return ToolCall(call_id, "write", {"path": path, "content": content})


@pytest.mark.parametrize("retry_fails", [False, True])
def test_later_bad_batch_drops_every_call_after_earlier_recovery(tmp_path, retry_fails):
    partial = ModelResponse(
        tool_calls=[write("cut", "discard.txt", "partial")],
        truncated=True,
        stop_reason="length",
        usage=Usage(2, 3),
    )
    mixed = ModelResponse(
        tool_calls=[
            write("valid-looking", "discard.txt", "unexpected"),
            ToolCall("broken", "edit", {}, "malformed_json"),
        ],
        usage=Usage(3, 4),
    )
    runtime = ScriptedRuntime(
        [
            partial,
            ModelResponse(tool_calls=[write("first", "one.txt", "one")]),
            mixed,
            partial
            if retry_fails
            else ModelResponse(tool_calls=[write("next", "two.txt", "two")]),
            ModelResponse("Done."),
        ]
    )
    run = tmp_path / ".run"
    harness = CodingHarness(
        runtime=runtime,
        workspace=tmp_path,
        run_dir=run,
        task="Create one.txt and two.txt",
        max_auto_skills=0,
    )
    harness.recover_tools = True
    result = harness.run()
    assert not (tmp_path / "discard.txt").exists()
    assert (tmp_path / "one.txt").read_text() == "one"
    records = SessionStore(run).records()
    assert records[-1]["kind"] == "harness_finished"
    assert [
        r["data"]["turn"]
        for r in records
        if r.get("kind") == "invalid_tool_regenerated"
    ] == [1, 2]
    if retry_fails:
        assert (
            result.status == "needs_attention" and not (tmp_path / "two.txt").exists()
        )
        assert len(runtime.requests) == 4 and result.usage["total_tokens"] == 17
    else:
        assert (
            result.status == "completed" and (tmp_path / "two.txt").read_text() == "two"
        )
        assert len(runtime.requests) == 5 and result.usage["total_tokens"] == 12


def test_cached_source_retains_coordinates_and_marks_short_excerpt(tmp_path):
    text = "flag = a | b\n" + "    return value\n" * 45
    (tmp_path / "logic.py").write_text(text)
    agent = CodingHarness(
        runtime=ScriptedRuntime([]),
        workspace=tmp_path,
        run_dir=tmp_path / ".run",
        task="Read logic.py",
    )
    args = {"path": "logic.py", "start_line": 1, "end_line": 28}
    agent.registry.execute("read", args)
    repeat = agent.registry.execute("read", args)
    view = json.loads(agent.registry.model_result(repeat, tool_name="read"))
    assert view["cached"] and view["truncated"]
    assert view["start_line"] == 1 and view["end_line"] < 28
    assert view["content"] == "\n".join(text.splitlines()[: view["end_line"]])
    assert view["content"].startswith("flag = a | b\n    return value")


@pytest.mark.parametrize("shell", [True, False])
def test_interactive_start_modes_and_dashboard_eof(tmp_path, shell):
    with (
        patch.object(
            orchestrator,
            "load_settings",
            return_value=Settings(workspace=str(tmp_path)),
        ),
        patch.object(orchestrator, "interactive_terminal", return_value=True),
        patch.object(orchestrator, "Orchestrator"),
        patch.object(orchestrator, "dashboard_loop", side_effect=EOFError) as dashboard,
        patch.object(orchestrator.Dashboard, "clear") as clear,
        patch.object(orchestrator, "command_shell") as prompt,
    ):
        assert orchestrator.main(["--shell"] if shell else []) == 0
        assert prompt.call_count == int(shell)
        assert dashboard.call_count == clear.call_count == int(not shell)


def test_malformed_batch_is_rejected_even_without_regeneration(tmp_path):
    runtime = ScriptedRuntime(
        [
            ModelResponse(
                tool_calls=[
                    write("first", "discard.txt", "unexpected"),
                    ToolCall("second", "edit", {}, "malformed_json"),
                ]
            )
        ]
    )
    harness = CodingHarness(
        runtime=runtime,
        workspace=tmp_path,
        run_dir=tmp_path / ".run",
        task="Create notes.txt",
        max_auto_skills=0,
    )
    assert harness.run().status == "needs_attention"
    assert len(runtime.requests) == 1 and not (tmp_path / "discard.txt").exists()


def test_mixed_failure_types_share_one_recovery_budget(tmp_path):
    (tmp_path / "work.py").write_text("value = 1\n")
    runtime = ScriptedRuntime(
        [
            ModelResponse(truncated=True, stop_reason="length"),
            ModelResponse(
                tool_calls=[ToolCall("broken", "edit", {}, "malformed_json")]
            ),
            ModelResponse(tool_calls=[write("excess", "work.py", "value = 2\n")]),
        ]
    )
    harness = CodingHarness(
        runtime=runtime,
        workspace=tmp_path,
        run_dir=tmp_path / ".run",
        task="Fix work.py",
        max_auto_skills=0,
    )
    harness.recover_tools = True
    assert harness.run().status == "needs_attention"
    assert (
        len(runtime.requests) == 2
        and (tmp_path / "work.py").read_text() == "value = 1\n"
    )


def test_connection_timeout_does_not_spend_tool_retry_or_nest_messages(tmp_path):
    runtime = ScriptedRuntime(
        [
            TimeoutError("timed out"),
            ModelResponse(tool_calls=[ToolCall("bad", "write", {}, "malformed_json")]),
            ModelResponse(tool_calls=[write("ok", "notes.txt", "done")]),
            ModelResponse("Done."),
        ]
    )
    agent = CodingHarness(
        runtime=runtime,
        workspace=tmp_path,
        run_dir=tmp_path / ".run",
        task="Create notes.txt",
        model_retries=1,
        retry_backoff_seconds=0,
    )
    agent.recover_tools = True
    result = agent.run()
    assert result.status == "completed"
    assert (tmp_path / "notes.txt").read_text() == "done"
    assert len(runtime.requests) == 4
    assert all(
        not isinstance(m.get("content"), dict)
        for req in runtime.requests
        for m in req["messages"]
    )


@pytest.mark.parametrize("second_invalid", [False, True])
def test_llamacpp_displayed_example_is_discarded_before_constrained_retry(tmp_path, second_invalid):
    from modai.models.ollama import OllamaRuntime

    requests = []
    example = '{"name":"write","arguments":{"path":"discard.txt","content":"do not run"}}'
    replacement = '{"tool":"write","args":{"path":"notes.txt","content":"ok"}}'

    class Local:
        def chat(self, **kwargs):
            requests.append(kwargs)
            result = ["```json\n" + example + "\n```", example if second_invalid else replacement, "Done."]
            return {"message": {"content": result[len(requests)-1]}, "done": True}

    harness = CodingHarness(
        runtime=OllamaRuntime(Local(), "llamacpp:local.gguf", stream=False),
        workspace=tmp_path,
        run_dir=tmp_path / ".run",
        task="Create notes.txt",
        max_auto_skills=0,
    )
    harness.recover_tools = True
    harness.live_routing = type("Live", (), {"mode": "active", "guidance": lambda self: ""})()
    result = harness.run()
    assert requests[0]["tools"] and not requests[1].get("tools")
    assert "anyOf" in requests[1]["format"]
    assert "discard.txt" not in str(requests[1]["messages"])
    assert not (tmp_path / "discard.txt").exists()
    if second_invalid:
        assert len(requests) == 2 and result.status == "needs_attention"
        assert not (tmp_path / "notes.txt").exists()
    else:
        assert (tmp_path / "notes.txt").read_text() == "ok"
