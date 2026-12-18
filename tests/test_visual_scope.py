"""A page is reviewed for looks only when the run changed something that can change how it looks.

Observed: "Create hello.txt …" in a folder with a website printed "VISUAL UNAVAILABLE · Model advertises
no vision capability" for a page the task never touched.
"""

from modai.core.harness import CodingHarness
from modai.models.base import ModelResponse, ToolCall, Usage
from modai.models.fake import ScriptedRuntime
from modai.selftest import SAMPLE


def _run(tmp_path, task, path, content):
    for name, text in SAMPLE.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    events = []
    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall("c1", "write", {"path": path, "content": content})], usage=Usage(10, 3)),
        ModelResponse(content="Done.", usage=Usage(10, 3)),
    ])
    agent = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run", task=task,
                          event=events.append)
    agent.visual_review_enabled = True
    result = agent.run()
    checks = [check["name"] for check in result.verification["checks"]]
    return result, checks, [event.kind for event in events]


def test_a_text_file_does_not_trigger_a_visual_review(tmp_path):
    result, checks, kinds = _run(tmp_path, "Add notes.md with a short summary", "notes.md", "# Notes\nShort.\n")
    assert result.status == "completed"
    assert "visual_design" not in checks and "visual_review_started" not in kinds


def test_a_changed_page_is_still_reviewed(tmp_path):
    page = SAMPLE["index.html"].replace("Open Monday to Saturday.", "Open every day.")
    _result, checks, _kinds = _run(tmp_path, "Update index.html to say the shop opens every day", "index.html", page)
    assert "visual_design" in checks
