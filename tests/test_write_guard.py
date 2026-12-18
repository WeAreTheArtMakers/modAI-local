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


def test_a_call_printed_as_markdown_says_how_to_recover():
    """Observed: `modai "Create hello.txt …"` with Qwen2.5-Coder 1.5B returned a valid call inside ```json."""
    from modai.models.base import ModelResponse
    from modai.models.ollama import OllamaRuntime, ToolCompatibilityError

    fenced = '```json\n{"tool": "write", "args": {"path": "hello.txt", "content": "Hello"}}\n```'
    with pytest.raises(ToolCompatibilityError, match="--no-recover-tools"):
        OllamaRuntime._classify(ModelResponse(content=fenced), fallback=True)


@pytest.mark.parametrize("task, goal", [
    ("Create hello.txt containing the line: Hello from MODAI", ("hello.txt", "Hello from MODAI")),
    ('write notes.md with the text "Buy milk"', ("notes.md", "Buy milk")),
    ("hello.txt dosyası oluştur ve içine şu satırı yaz: Merhaba MODAI", ("hello.txt", "Merhaba MODAI")),
    ('içeriği "Merhaba" olan selam.txt dosyası oluştur', ("selam.txt", "Merhaba")),
    ("create app.py containing a flask server and tests for it", None),  # a description, not a text
    ("add index.html with a hero section", None),
    ("hello.txt dosyası oluştur ve içine bir hesap makinesi yaz", None),
])
def test_only_an_explicit_text_becomes_a_checkable_goal(task, goal):
    from modai.core.contracts import literal_goal
    assert literal_goal(task) == goal


def test_a_met_goal_ends_the_run_before_the_model_wanders(tmp_path):
    """Observed: after a correct hello.txt the 1.5B model rewrote it twice and then tried index.html."""
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall, Usage
    from modai.models.fake import ScriptedRuntime

    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall("c1", "write", {"path": "hello.txt", "content": "Hello from MODAI\n"})],
                      usage=Usage(10, 3)),
        ModelResponse(tool_calls=[ToolCall("c2", "write", {"path": "index.html", "content": "<p>x</p>"})],
                      usage=Usage(10, 3)),
    ])
    agent = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                          task="Create hello.txt containing the line: Hello from MODAI")
    result = agent.run()
    # The page fails the static-site checks on its own (no viewport, no title). Replaying the checks on
    # the folder as it was shows the same failure, so it is reported and never handed to the model.
    assert result.status == "completed" and len(runtime.requests) == 1
    assert result.final.startswith("hello.txt contains the requested text")
    assert "already failed before this run still fail and were left as they were: static_site" in result.final
    assert result.verification["checks"][[c["name"] for c in result.verification["checks"]].index(
        "static_site")]["verdict"] == "PRE_EXISTING"
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == PAGE


def test_a_met_goal_in_a_clean_folder_is_completed(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall, Usage
    from modai.models.fake import ScriptedRuntime

    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall("c1", "write", {"path": "hello.txt", "content": "Hello from MODAI\n"})],
                      usage=Usage(10, 3)),
    ])
    result = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                           task="Create hello.txt containing the line: Hello from MODAI").run()
    assert result.status == "completed" and len(runtime.requests) == 1


def _done_after(tmp_path, task, calls):
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall, Usage
    from modai.models.fake import ScriptedRuntime

    responses = [ModelResponse(tool_calls=[ToolCall(f"c{i}", name, args)], usage=Usage(10, 3))
                 for i, (name, args) in enumerate(calls)]
    responses += [ModelResponse(content="Done.", usage=Usage(10, 3))] * 4
    runtime = ScriptedRuntime(responses)
    agent = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run", task=task, repair_rounds=1)
    return agent.run(), runtime


def test_a_failure_that_was_there_before_does_not_block_an_unrelated_task(tmp_path):
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")  # fails static checks on its own
    result, _runtime = _done_after(tmp_path, "Add notes.md with a short summary of the project",
                                   [("write", {"path": "notes.md", "content": "# Notes\nA lesson page.\n"})])
    assert result.status == "completed"
    assert "already failed before this run" in result.final


def test_a_failure_this_run_introduced_still_blocks(tmp_path):
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    result, _runtime = _done_after(tmp_path, "Add about.html with a short about page",
                                   [("write", {"path": "about.html", "content": "<p>About</p>\n"})])
    assert result.status != "completed" and "already failed before this run" not in result.final


def test_a_repair_task_never_treats_old_failures_as_acceptable(tmp_path):
    from modai.core.scope import applies
    from types import SimpleNamespace
    assert not applies(SimpleNamespace(task="Fix the failing tests", review_case=None, probes=None))
    assert not applies(SimpleNamespace(task="index.html'deki hatayı düzelt", review_case=None, probes=None))
    assert applies(SimpleNamespace(task="Add notes.md with a summary", review_case=None, probes=None))
    assert not applies(SimpleNamespace(task="Add notes.md", review_case=None, probes=None, ran_commands=True))


@pytest.mark.parametrize("arguments, expected", [
    ({"argv": ["ls", "-la"]}, True), ({"argv": ["git", "status"]}, True), ({"argv": ["git", "checkout", "x"]}, False),
    ({"argv": ["python3", "build.py"]}, False), ({"command": "cat README.md"}, True), ({"argv": ["rm", "-rf", "x"]}, False),
])
def test_only_reading_commands_keep_the_scope_check(arguments, expected):
    from modai.core.scope import read_only_command
    assert read_only_command(arguments) is expected


def test_replaying_checks_on_a_copy_leaves_the_session_in_its_folder(tmp_path):
    """Observed: after the replay, the receipt said "files: unchanged" because the session's workspace
    had been switched to the deleted temporary copy by the static-site checks."""
    from runtime_context import get_workspace, set_workspace
    import runtime_context
    token = runtime_context._workspace_context.set(get_workspace())
    try:
        set_workspace(tmp_path)
        (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
        result, _runtime = _done_after(tmp_path, "Add notes.md with a short summary of the project",
                                       [("write", {"path": "notes.md", "content": "# Notes\n"})])
        assert "already failed before this run" in result.final
        assert get_workspace() == tmp_path.resolve()
    finally:
        runtime_context._workspace_context.reset(token)


def test_a_named_file_task_may_not_touch_any_other_file(tmp_path):
    """Observed: asked for hello.txt, an Ollama Qwen 1.5B replaced a small index.html instead."""
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall, Usage
    from modai.models.fake import ScriptedRuntime

    small = "<!doctype html>\n<h1>Shop</h1>\n"
    (tmp_path / "index.html").write_text(small, encoding="utf-8")
    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall("c1", "write", {"path": "index.html", "content": "<h1>Hello from MODAI</h1>"})],
                      usage=Usage(10, 3)),
        ModelResponse(tool_calls=[ToolCall("c2", "write", {"path": "hello.txt", "content": "Hello from MODAI\n"})],
                      usage=Usage(10, 3)),
    ])
    result = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                           task="Create hello.txt containing the line: Hello from MODAI").run()
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == small
    assert "This task asks only for hello.txt" in json.dumps(runtime.requests[1]["messages"])
    assert result.status == "completed"


def test_saying_done_without_the_named_file_is_not_completion(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, Usage
    from modai.models.fake import ScriptedRuntime

    runtime = ScriptedRuntime([ModelResponse(content="Done.", usage=Usage(10, 3))] * 6)
    result = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run", repair_rounds=1,
                           task="Create hello.txt containing the line: Hello from MODAI").run()
    assert result.status != "completed" and not (tmp_path / "hello.txt").exists()
    assert "hello.txt does not contain the requested text yet" in json.dumps(runtime.requests[-1]["messages"])


def test_a_mismatched_edit_shows_the_real_lines_to_copy(tmp_path):
    """Observed: Gemma 4 E2B edited `.bread-item { width: 100%; }` three times; the file said `width: 352px`."""
    from modai.tools.coding import CodingTools
    from modai.tools.policy import Capabilities, ToolPolicy

    (tmp_path / "styles.css").write_text("body { margin: 0; }\n.bread-item {\n  width: 352px;\n  padding: 1rem;\n}\n",
                                         encoding="utf-8")
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities(read=True, write=True)), tmp_path / "logs")
    with pytest.raises(ValueError) as caught:
        tools.edit("styles.css", [{"old": ".bread-item {\n  width: 100%;", "new": ".bread-item {\n  max-width: 100%;"}])
    message = str(caught.value)
    assert "Closest lines in the file now" in message and "3:   width: 352px;" in message and "2: .bread-item {" in message
    with pytest.raises(ValueError) as unrelated:
        tools.edit("styles.css", [{"old": "nothing like this at all", "new": "x"}])
    assert "Closest lines" not in str(unrelated.value)


BAKERY = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Sunrise Bakery</title>
    <link rel="stylesheet" href="styles.css">
</head>
<body>
    <header class="hero">
        <h1>Welcome to Sunrise Bakery</h1>
        <p>Freshly baked goodness, made with love.</p>
    </header>
    <main>
        <section class="menu">
            <h2>Our Breads</h2>
            <div class="bread-item"><h3>Sourdough Loaf</h3><p>$6.50</p></div>
            <div class="bread-item"><h3>Cranberry Walnut</h3><p>$7.00</p></div>
            <div class="bread-item"><h3>Classic White</h3><p>$5.50</p></div>
        </section>
        <section class="info">
            <h2>Opening Hours</h2>
            <p>Monday to Saturday, seven until three</p>
        </section>
        <section class="contact">
            <p>Call us or visit the corner shop on Harbour Street</p>
        </section>
    </main>
</body>
</html>
"""


def _bakery(tmp_path):
    (tmp_path / "index.html").write_text(BAKERY, encoding="utf-8")
    return CodingTools(tmp_path, ToolPolicy(Capabilities(read=True, write=True)), tmp_path / "logs")


def test_a_page_about_something_else_is_refused_even_at_the_same_size(tmp_path):
    """Observed (Gemma 4 E2B, "add a dark mode toggle"): a same-size page titled "Code Virtuoso" replaced the bakery."""
    other = BAKERY.replace("Sunrise Bakery", "Code Virtuoso")
    for words in (("Sourdough Loaf", "Semantic HTML"), ("Cranberry Walnut", "Responsive Design"),
                  ("Classic White", "Frontend Engineering"), ("Opening Hours", "About Us"),
                  ("Freshly baked goodness, made with love.", "Cutting-edge coding solutions."),
                  ("Monday to Saturday, seven until three", "A team building software"),
                  ("Call us or visit the corner shop on Harbour Street", "We are a team of engineers"),
                  ("Our Breads", "Key Features"), ("$6.50", ""), ("$7.00", ""), ("$5.50", "")):
        other = other.replace(*words)
    tools = _bakery(tmp_path)
    with pytest.raises(PermissionError, match=r"it drops Sunrise, Bakery") as refused:
        tools.write("index.html", other.replace("<html", "<html data-x=\"1\""))
    assert "Sourdough" in str(refused.value)
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == BAKERY


def test_replacing_the_menu_with_a_placeholder_is_refused(tmp_path):
    """Observed (same task, second take): the bread menu became "<!-- Content will go here -->"."""
    start, end = BAKERY.index("    <main>"), BAKERY.index("    </main>")
    placeholder = BAKERY[:start] + "    <main>\n        <!-- Content will go here -->\n" + BAKERY[end:]
    placeholder = placeholder.replace("</body>", "<button id=\"darkModeToggle\">Toggle Dark Mode</button>\n</body>")
    with pytest.raises(PermissionError, match="Sourdough"):
        _bakery(tmp_path).write("index.html", placeholder)


def test_adding_a_toggle_by_rewriting_the_whole_page_is_allowed(tmp_path):
    tools = _bakery(tmp_path)
    page = BAKERY.replace("<body>", "<body>\n    <button id=\"darkModeToggle\">🌙</button>").replace(
        "</body>", "    <script src=\"app.js\"></script>\n</body>")
    tools.write("index.html", page)
    assert "darkModeToggle" in (tmp_path / "index.html").read_text(encoding="utf-8")


def test_two_writes_in_one_run_cannot_wipe_the_users_page_in_steps(tmp_path):
    tools = _bakery(tmp_path)
    tools.write("index.html", BAKERY.replace("<body>", "<body class=\"dark\">"))
    with pytest.raises(PermissionError, match="Refused"):
        tools.write("index.html", "<!DOCTYPE html>\n<html><body class=\"dark\"><main></main></body></html>\n")
    assert "Sourdough" in (tmp_path / "index.html").read_text(encoding="utf-8")


def test_a_restyle_that_keeps_the_selectors_is_allowed_but_a_wiped_stylesheet_is_not(tmp_path):
    css = "".join(f".{name} {{\n  color: #333;\n  padding: {n}px;\n  margin: 0 auto;\n  border-radius: 4px;\n}}\n"
                  for n, name in enumerate(["hero", "menu", "bread-item", "info", "contact", "header", "footer",
                                            "price", "title", "subtitle", "button", "toggle"]))
    (tmp_path / "styles.css").write_text(css, encoding="utf-8")
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities(read=True, write=True)), tmp_path / "logs")
    tools.write("styles.css", css.replace("#333", "var(--text)").replace("4px", "8px").replace("margin: 0 auto",
                                                                                          "margin: 1rem auto"))
    other = CodingTools(tmp_path, ToolPolicy(Capabilities(read=True, write=True)), tmp_path / "logs2")
    with pytest.raises(PermissionError, match="Refused"):
        other.write("styles.css", "body.dark {\n  background: #111;\n  color: #eee;\n}\n" * 3)
