"""A small model must not wipe the user's file while doing something else.

Observed: asked a question in a lesson folder, qwen2.5-coder 1.5B replaced a whole
index.html with one line. The write was atomic and undoable, but nothing
stopped it.
"""

import json

import pytest

from modai.tools.coding import CodingTools, asks_rewrite, destroys_content
from modai.tools.policy import Capabilities, ToolPolicy

PAGE = "<!doctype html>\n<html>\n<body>\n" + "".join(f"<p>Bölüm {n}: anlatım metni</p>\n" for n in range(40)) + "</body>\n</html>\n"


def _tools(tmp_path):
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    return CodingTools(tmp_path, ToolPolicy(Capabilities(read=True, write=True)), tmp_path / "logs")


def test_replacing_a_page_with_a_fragment_is_refused_and_the_file_stays(tmp_path):
    tools = _tools(tmp_path)
    with pytest.raises(PermissionError, match=r"replace the existing index.html \(45 distinct lines\) and keep only 0"):
        tools.write("index.html", "<h1>Merhaba</h1>")
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == PAGE and not tools.mutated_paths


def test_a_complete_rewrite_that_keeps_the_content_is_allowed(tmp_path):
    tools = _tools(tmp_path)
    tools.write("index.html", PAGE.replace("<body>", "<body class=\"koyu\">") + "<!-- son -->\n")
    assert "koyu" in (tmp_path / "index.html").read_text(encoding="utf-8")


def test_an_explicit_rewrite_request_may_replace_the_file(tmp_path):
    tools = _tools(tmp_path)
    tools.rewrite_allowed = asks_rewrite("index.html sayfasını sıfırdan yeniden yaz")
    tools.write("index.html", "<h1>Yeni</h1>")
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == "<h1>Yeni</h1>"


def test_the_model_may_rewrite_what_it_wrote_in_this_run(tmp_path):
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities(read=True, write=True)), tmp_path / "logs")
    tools.write("index.html", PAGE)
    tools.write("index.html", "<h1>Kısa</h1>")
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == "<h1>Kısa</h1>"


@pytest.mark.parametrize("before, after, expected", [
    ("a\nb\nc\n", "x\n", None),  # small files are cheap to review
    (PAGE, PAGE[: len(PAGE) // 3], None),  # a third of the lines kept
    (PAGE, "\n".join(f"<li>{n}</li>" for n in range(200)), None),  # not shorter: a real replacement
    (PAGE, "<h1>Merhaba</h1>", (45, 0)),
])
def test_what_counts_as_destroying(before, after, expected):
    assert destroys_content(before, after) == expected


@pytest.mark.parametrize("task, expected", [
    ("index.html'deki başlığı düzelt", False),
    ("sayfayı baştan yaz", True),
    ("rewrite app.py from scratch", True),
    ("README'yi sadeleştir", True),
])
def test_only_an_explicit_request_allows_a_rewrite(task, expected):
    assert asks_rewrite(task) is expected


def test_in_a_run_the_model_is_told_and_its_targeted_edit_goes_through(tmp_path):
    """Model → refused write → error in the transcript → the model's next, targeted edit keeps the page."""
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall, Usage
    from modai.models.fake import ScriptedRuntime

    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall("c1", "write", {"path": "index.html", "content": "<h1>Merhaba</h1>"})],
                      usage=Usage(10, 3)),
        ModelResponse(tool_calls=[ToolCall("c2", "edit", {"path": "index.html", "edits": [
            {"old": "<body>", "new": "<body>\n<h1>Merhaba</h1>"}]})], usage=Usage(10, 3)),
        ModelResponse(content="Başlık eklendi.", usage=Usage(10, 3)),
    ])
    agent = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                          task="index.html sayfasına Merhaba başlığı ekle")
    agent.run()
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "<h1>Merhaba</h1>" in page and "Bölüm 39" in page
    told = json.dumps(runtime.requests[1]["messages"], ensure_ascii=False)
    assert "Refused: this write would replace the existing index.html" in told
