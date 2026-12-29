"""The finished lines of a file write that hit the output limit are kept, but only in files the run owns."""
import json

import pytest

from modai.core.cut_write import keep, partial
from modai.models.base import ModelResponse, ToolCall
from modai.models.ollama import OllamaRuntime
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy
from test_harness import call, harness

TEXT = "".join(f'line {i} "q" \\ ü\n' for i in range(60))


def cut(name="write", path="index.html", text=TEXT, off=9):
    raw = json.dumps({"path": path, "content": text})[:-off]
    return ModelResponse(tool_calls=[ToolCall("1", name, {}, "malformed_json", raw)], truncated=True)


@pytest.mark.parametrize("off", range(3, 40))
def test_only_complete_lines_survive_any_cut(off):
    path, content = partial(json.dumps({"path": "a.js", "content": TEXT})[:-off])
    assert path == "a.js" and TEXT.startswith(content) and content.endswith("\n") and len(TEXT) - len(content) < 60


@pytest.mark.parametrize("raw", [
    json.dumps({"path": "a", "content": TEXT}), json.dumps({"content": TEXT, "path": "a"})[:-3], '{"path": "a", "content": "x',
    '{"content": "abc \\"path\\": \\"b\\"' + "y\\n" * 900, '{"path": "a.js"', "",
])
def test_everything_else_is_still_discarded(raw):
    assert partial(raw) is None


def test_existing_files_are_never_touched(tmp_path):
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities(write=True)), tmp_path / ".logs")
    schemas = [{"function": {"name": n}} for n in ("write", "append")]
    assert keep(cut(), schemas, tools) and keep(cut(), [], tools) is None
    assert keep(cut("append"), schemas, tools) is None  # nothing to append to
    assert keep(cut(path="../x"), schemas, tools) is None
    tools.write("index.html", "mine\n")
    assert keep(cut(), schemas, tools) and keep(cut("append"), schemas, tools)
    (tmp_path / "user.html").write_text("keep me")
    assert keep(cut(path="user.html"), schemas, tools) is None


def test_the_raw_text_of_a_cut_call_is_kept():
    raw = '{"path": "a", "content": "x'
    runtime = OllamaRuntime.__new__(OllamaRuntime)
    response = runtime._normalize({"message": {"tool_calls": [{"function": {"name": "write", "arguments": raw}}]}, "done_reason": "length"})
    assert response.truncated and response.tool_calls[0].raw == raw


@pytest.mark.parametrize("window", [8192, 16384])
def test_a_run_continues_the_file(tmp_path, window):
    first = cut()
    done = TEXT[:TEXT.rfind("\n", 0, len(TEXT) - 5) + 1]
    agent = harness(tmp_path, [first, ModelResponse(tool_calls=[call(2, "append", path="index.html", content="end\n")]),
                               ModelResponse(content="Done."), ModelResponse(content="Done."), ModelResponse(content="Done.")], task="Create index.html")
    agent.recover_tools = True
    agent.context.max_tokens = window
    agent.run()
    messages = json.dumps(agent.runtime.requests[1]["messages"])
    if window == 16384:
        text = (tmp_path / "index.html").read_text()
        assert text.startswith(done[:500]) and text.endswith("end\n") and "Continue with append" in messages
    else:
        assert "Continue with append" not in messages


def test_a_twice_cut_edit_gets_a_smaller_step_and_then_ends(tmp_path):
    def cut_edit(n):
        return ModelResponse(tool_calls=[ToolCall(str(n), "edit", {}, "malformed_json", '{"path": "index.html", "edits": [{"old": "a')],
                             truncated=True)

    def run(folder, replies):
        folder.mkdir()
        agent = harness(folder, [ModelResponse(tool_calls=[call(1, "write", path="index.html", content=TEXT)]), *replies,
                                 *[ModelResponse(content="Done.")] * 3], task="Create index.html")
        agent.recover_tools = True
        agent.context.max_tokens = 16384
        result = agent.run()
        return result, getattr(agent, "_small_steps", 0), folder / "index.html"

    fix = ModelResponse(tool_calls=[call(9, "edit", path="index.html", edits=[{"old": "line 5 ", "new": "row 5 "}])])
    result, steps, page = run(tmp_path / "a", [cut_edit(2), cut_edit(3), fix])
    assert steps == 1 and "row 5 " in page.read_text()
    result, steps, page = run(tmp_path / "b", [cut_edit(n) for n in range(2, 12)])
    assert steps == 2 and "Incomplete response discarded" in result.final
