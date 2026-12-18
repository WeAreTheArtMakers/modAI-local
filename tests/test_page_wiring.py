"""A static-site change has to reach the page.

Observed (Gemma 4 E2B, "add a dark mode toggle button to index.html"): the full-page write was refused for
dropping the bread menu; the model then wrote app.js and styles.css only and declared the toggle done.
index.html had no button and no page loaded app.js, yet every other check passed.
"""

import json

import pytest

from modai.quality.project import page_wiring, target_pages

PAGE = ('<!DOCTYPE html>\n<html><head><title>Bakery</title><link rel="stylesheet" href="styles.css"></head>\n'
        "<body><h1>Sunrise Bakery</h1></body></html>\n")


@pytest.mark.parametrize("task, pages", [
    ("add a dark mode toggle button to index.html", ["index.html"]),
    ("index.html'e bir karanlık mod düğmesi ekle", ["index.html"]),
    ("index.html dosyasındaki başlığı değiştir", ["index.html"]),
    ("about.html'deki menüyü kaldır", ["about.html"]),
    ("create index.html: a one-page website", []),
    ("what is in index.html?", []),
])
def test_target_pages(task, pages):
    assert target_pages(task) == pages


def _site(tmp_path, page=PAGE):
    (tmp_path / "index.html").write_text(page, encoding="utf-8")
    (tmp_path / "styles.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    (tmp_path / "app.js").write_text("document.body.dataset.ready = '1';\n", encoding="utf-8")
    return tmp_path


def test_the_observed_run_fails_with_both_repairs_named(tmp_path):
    check = page_wiring(_site(tmp_path), ["styles.css", "app.js"], "add a dark mode toggle button to index.html")
    assert check.verdict == "FAIL"
    assert check.errors == [
        "index.html is unchanged, but the task asks to change it. Use edit on index.html for the requested change.",
        'app.js is not loaded by any page. Use edit on index.html to add <script src="app.js"></script> before </body>.',
    ]


def test_a_wired_change_passes(tmp_path):
    page = PAGE.replace("</body>", '<button id="darkModeToggle">🌙</button><script src="app.js"></script></body>')
    check = page_wiring(_site(tmp_path, page), ["index.html", "styles.css", "app.js"],
                        "add a dark mode toggle button to index.html")
    assert check.verdict == "PASS" and not check.errors


def test_a_module_imported_by_another_script_counts_as_loaded(tmp_path):
    page = PAGE.replace("</body>", '<script type="module" src="main.js"></script></body>')
    _site(tmp_path, page)
    (tmp_path / "main.js").write_text("import './app.js';\n", encoding="utf-8")
    assert page_wiring(tmp_path, ["main.js", "app.js", "index.html"], "build the page").verdict == "PASS"


def test_nothing_to_say_without_pages_or_assets(tmp_path):
    (tmp_path / "app.py").write_text("print(1)\n", encoding="utf-8")
    assert page_wiring(tmp_path, ["app.py"], "fix app.py") is None
    assert page_wiring(_site(tmp_path), [], "add a toggle to index.html") is None


def test_the_harness_repairs_an_unwired_toggle_before_it_reports_done(tmp_path):
    """The observed run, replayed: scripts and styles only, then "done". MODAI sends the wiring errors back."""
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall, Usage
    from modai.models.fake import ScriptedRuntime

    page = ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'><title>Sunrise Bakery</title>"
            "<link rel='stylesheet' href='styles.css'></head><body><main><h1>Sunrise Bakery</h1>"
            "<p>Fresh bread every morning.</p></main></body></html>")
    (tmp_path / "index.html").write_text(page, encoding="utf-8")
    (tmp_path / "styles.css").write_text("body{margin:0;font-family:sans-serif}\n", encoding="utf-8")
    script = "document.getElementById('darkModeToggle')?.addEventListener('click',()=>document.body.classList.toggle('dark'));\n"
    call = lambda n, name, **args: ToolCall(f"c{n}", name, args)  # noqa: E731
    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[call(1, "write", path="styles.css",
                                       content="body{margin:0;font-family:sans-serif}\nbody.dark{background:#111;color:#eee}\n")],
                      usage=Usage(100, 20)),
        ModelResponse(tool_calls=[call(2, "write", path="app.js", content=script)], usage=Usage(100, 20)),
        ModelResponse(content="The dark mode toggle is done.", usage=Usage(80, 15)),
        ModelResponse(tool_calls=[call(3, "edit", path="index.html", edits=[{
            "old": "</main></body>",
            "new": "</main><button id='darkModeToggle' type='button'>Dark mode</button>"
                   "<script src='app.js'></script></body>"}])], usage=Usage(100, 20)),
        ModelResponse(content="Added the button and loaded app.js.", usage=Usage(80, 15)),
    ])
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="add a dark mode toggle button to index.html", retry_backoff_seconds=0)
    result = harness.run()
    sent = json.dumps(runtime.requests, ensure_ascii=False)
    assert "app.js is not loaded by any page" in sent and "index.html is unchanged" in sent
    assert result.status == "completed", result.final
    assert "src='app.js'" in (tmp_path / "index.html").read_text(encoding="utf-8")


HERO = ('<!DOCTYPE html>\n<html><head><title>Sunrise Bakery</title><link rel="stylesheet" href="styles.css"></head>\n'
        "<body>\n<header class=\"hero\">\n<h1>Welcome to Sunrise Bakery</h1>\n<p>Freshly baked goodness, made with love.</p>\n"
        "</header>\n<main><h2>Our Breads</h2><p>Sourdough Loaf</p></main>\n</body></html>\n")
TOGGLE = '<button id="darkModeToggle" aria-label="Toggle dark mode"><span id="toggleIcon">🌙</span></button>'
TASK = "add a dark mode toggle button to index.html"


def _edited(tmp_path, page, scripts=None):
    (tmp_path / "index.html").write_text(page, encoding="utf-8")
    (tmp_path / "styles.css").write_text("html.dark-mode { background: #121212; }\n", encoding="utf-8")
    for name, text in (scripts or {}).items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return {"index.html": HERO.encode(), "styles.css": b"body { margin: 0; }\n", **{name: None for name in scripts or {}}}


def test_the_observed_edit_that_swapped_the_header_for_a_dead_button_fails(tmp_path):
    """Observed (take 5): the hero header became the button, and nothing handled the button."""
    start, end = HERO.index('<header class="hero">'), HERO.index("</header>") + len("</header>")
    originals = _edited(tmp_path, HERO[:start] + TOGGLE + HERO[end:])
    check = page_wiring(tmp_path, ["index.html", "styles.css"], TASK, originals)
    assert check.verdict == "FAIL"
    assert check.errors[0].startswith("index.html lost text the task did not ask to remove: “Welcome to Sunrise Bakery”, "
                                      "“Freshly baked goodness, made with love.”")
    assert check.errors[1].startswith("The new button #darkModeToggle in index.html does nothing yet")


def test_a_kept_header_and_a_handled_button_pass(tmp_path):
    page = HERO.replace("</header>", TOGGLE + "\n</header>").replace("</body>", '<script src="app.js"></script></body>')
    script = "document.getElementById('darkModeToggle').addEventListener('click', () => {});\n"
    originals = _edited(tmp_path, page, {"app.js": script})
    assert page_wiring(tmp_path, ["index.html", "styles.css", "app.js"], TASK, originals).verdict == "PASS"


def test_inline_handlers_and_removal_tasks_are_respected(tmp_path):
    inline = HERO.replace("</header>", TOGGLE + "</header>").replace(
        "</body>", "<script>darkModeToggle.onclick = () => document.documentElement.classList.toggle('dark-mode');</script></body>")
    originals = _edited(tmp_path, inline)
    assert page_wiring(tmp_path, ["index.html"], TASK, originals).verdict == "PASS"
    without = HERO.replace("<p>Freshly baked goodness, made with love.</p>\n", "")
    originals = _edited(tmp_path, without)
    assert page_wiring(tmp_path, ["index.html"], "remove the tagline from index.html", originals).verdict == "PASS"
    assert page_wiring(tmp_path, ["index.html"], "add a footer to index.html", originals).errors == [
        "index.html lost text the task did not ask to remove: “Freshly baked goodness, made with love.”. Use edit on "
        "index.html to put it back where it was, and add the new element next to it."]


def test_buttons_the_user_already_had_are_not_this_runs_business(tmp_path):
    had = HERO.replace("</main>", '<button id="order">Order</button></main>')
    page = had.replace("</header>", TOGGLE + "</header>").replace("</body>", '<script src="app.js"></script></body>')
    (tmp_path / "app.js").write_text("darkModeToggle.addEventListener('click', () => {});\n", encoding="utf-8")
    originals = _edited(tmp_path, page)
    originals["index.html"] = had.encode()
    assert page_wiring(tmp_path, ["index.html", "app.js"], TASK, originals).verdict == "PASS"


def test_the_harness_hands_the_verifier_its_originals(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime

    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run", task=TASK,
                            retry_backoff_seconds=0)
    assert harness.verifier.originals is harness.coding_tools.originals


def test_the_model_sees_the_page_it_must_change_and_keeps_role_names_out(tmp_path):
    """Observed (take 6): without reading index.html, Gemma edited a "<h1>Code Virtuoso</h1>" header that never existed."""
    from modai.core.harness import SYSTEM_PROMPT, CodingHarness
    from modai.models.fake import ScriptedRuntime

    (tmp_path / "index.html").write_text(HERO, encoding="utf-8")
    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run", task=TASK,
                            retry_backoff_seconds=0)
    shown = "\n".join(str(message["content"]) for message in harness._initial_messages())
    assert "Current content of the files this task changes" in shown and "<h1>Welcome to Sunrise Bakery</h1>" in shown
    assert "never write them into the user's files" in SYSTEM_PROMPT
    big = tmp_path / "big"
    big.mkdir()
    (big / "index.html").write_text(HERO + "<!--" + "x" * 13000 + "-->", encoding="utf-8")
    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=big, run_dir=big / ".run", task=TASK,
                            retry_backoff_seconds=0)
    assert "Current content of the files" not in "\n".join(str(m["content"]) for m in harness._initial_messages())


def test_an_edit_without_a_path_goes_to_the_one_file_the_task_names(tmp_path):
    """Observed (take 10): Gemma sent two edits without "path"; the run ended as malformed and nothing changed."""
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime

    (tmp_path / "index.html").write_text(HERO, encoding="utf-8")
    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run", task=TASK,
                            retry_backoff_seconds=0)
    schemas = harness.registry.schemas()
    result = harness.registry.execute("edit", {"edits": [{"old": "</header>", "new": TOGGLE + "\n</header>"}]},
                                      allowed_schemas=schemas)
    assert result["path"] == "index.html" and result["changed"] is True
    assert TOGGLE in (tmp_path / "index.html").read_text(encoding="utf-8")
    missing = harness.registry.execute("edit", {"edits": [{"old": "not in the page", "new": "x"}]},
                                       allowed_schemas=schemas)
    assert "error" in missing and "Closest" not in str(missing.get("missing_required", ""))
    other = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run2",
                          task="make the page nicer", retry_backoff_seconds=0)
    refused = other.registry.execute("edit", {"edits": [{"old": "</main>", "new": "</main>"}]},
                                     allowed_schemas=other.registry.schemas())
    assert refused["error_code"] == "INVALID_TOOL_ARGUMENTS" and refused["missing_required"] == ["path"]


def test_an_empty_edit_object_is_dropped_not_fatal(tmp_path):
    """Observed (take 11): edits were [{old, new}, {}]; the empty object made both calls malformed and ended the run."""
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime

    (tmp_path / "index.html").write_text(HERO, encoding="utf-8")
    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run", task=TASK,
                            retry_backoff_seconds=0)
    schemas = harness.registry.schemas()
    result = harness.registry.execute("edit", {"path": "index.html", "edits": [
        {"old": "</header>", "new": TOGGLE + "\n</header>"}, {}]}, allowed_schemas=schemas)
    assert result["changed"] is True and result["edits"] == 1
    only_empty = harness.registry.execute("edit", {"path": "index.html", "edits": [{}]}, allowed_schemas=schemas)
    assert only_empty["error_code"] == "INVALID_TOOL_ARGUMENTS"


def test_sections_that_only_promise_content_fail(tmp_path):
    """Observed (qwen2.5-coder 7B): four sections were "<!-- Bread items will be added here -->" and alike."""
    page = PAGE.replace("<h1>Sunrise Bakery</h1>", "<h1>Sunrise Bakery</h1>\n<section class=\"breads\">\n"
                        "  <!-- Bread items will be added here -->\n</section>\n<main><!-- Content will go here --></main>")
    (tmp_path / "index.html").write_text(page, encoding="utf-8")
    check = page_wiring(tmp_path, ["index.html"], "create a one-page website for a bakery")
    assert check.verdict == "FAIL" and check.errors == [
        "index.html has sections that only promise content later: section.breads (“Bread items will be added here”), "
        "main (“Content will go here”). Write their real content now."]


def test_a_container_a_script_fills_is_not_a_placeholder(tmp_path):
    page = PAGE.replace("</body>", '<ul id="menu"><!-- items will be added here --></ul>'
                        "<script>document.getElementById('menu').innerHTML = '<li>Sourdough</li>';</script></body>")
    (tmp_path / "index.html").write_text(page, encoding="utf-8")
    assert page_wiring(tmp_path, ["index.html"], "create a page").verdict == "PASS"
    real = PAGE.replace("</body>", "<section class=\"story\"><!-- story --><p>Baked since 1998.</p></section></body>")
    (tmp_path / "index.html").write_text(real, encoding="utf-8")
    assert page_wiring(tmp_path, ["index.html"], "create a page").verdict == "PASS"


def test_printed_code_is_never_taken_as_the_change(tmp_path):
    """Observed (qwen2.5-coder 7B): a new index.html printed in a code block; the run ended "completed", nothing changed."""
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall, Usage
    from modai.models.fake import ScriptedRuntime
    from modai.quality.project import requires_artifact_change

    assert requires_artifact_change("add a This week's specials section to index.html")
    assert not requires_artifact_change("what does index.html do?")
    (tmp_path / "index.html").write_text(HERO, encoding="utf-8")
    runtime = ScriptedRuntime([
        ModelResponse(content="Here is the updated page:\n```html\n<!DOCTYPE html><h1>Something else</h1>\n```",
                      usage=Usage(50, 50)),
        ModelResponse(tool_calls=[ToolCall("c1", "edit", {"path": "index.html", "edits": [
            {"old": "</main>", "new": "<section id=\"specials\"><h2>This week's specials</h2></section></main>"}]})],
            usage=Usage(50, 20)),
        ModelResponse(content="Added the specials section.", usage=Usage(30, 10)),
    ])
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="add a This week's specials section to index.html", retry_backoff_seconds=0)
    result = harness.run()
    assert "never copies printed code into files" in json.dumps(runtime.requests)
    assert "This week's specials" in (tmp_path / "index.html").read_text(encoding="utf-8")
    assert result.changed_paths == ["index.html"]


def test_an_add_task_gets_one_exact_anchor_to_insert_before():
    """Observed (qwen2.5-coder 7B): shown the page, it reprinted all of it and the reply was cut off."""
    from modai.core.harness import insertion_recipe
    recipe = insertion_recipe("add a This week's specials section to index.html", "index.html", HERO)
    assert 'old is exactly the line "</main>\\n</body></html>"' not in recipe
    assert "ONE edit call" in recipe and "Do not reprint" in recipe
    assert insertion_recipe("remove the tagline from index.html", "index.html", HERO) == ""
    assert insertion_recipe("add a rule to styles.css", "styles.css", "body{}") == ""


def test_a_closing_plan_for_finished_work_is_replaced_by_modais_summary():
    """Observed (qwen2.5-coder 7B): the work was done and checked, the closing note was a plan with a printed call."""
    from modai.core.harness import closing_summary
    from modai.quality.project import CheckResult, VerificationReport
    report = VerificationReport("PASS", [CheckResult("static_site", "PASS"), CheckResult("design_system", "PASS")], 1, [])
    plan = ("I will follow these steps:\n1. Read DESIGN.md\nLet's start by reading DESIGN.md:\n```bash\n"
            '["read", {"path": "DESIGN.md"}]\n```')
    assert closing_summary(plan, {"index.html"}, report) == (
        "Changed index.html. MODAI's checks passed (static_site, design_system). The model's closing note described "
        "steps it had already finished, so MODAI wrote this summary.")
    assert closing_summary("Added the specials section.", {"index.html"}, report) == "Added the specials section."
    assert closing_summary("", set(), report) == "Objective completed and verified."


def test_the_recipe_shows_the_pages_own_section_pattern_and_one_sample_note():
    """Observed (qwen2.5-coder 7B): the new heading ignored the page's heading style; a second sample note appeared."""
    from modai.core.harness import insertion_recipe
    page = ('<html><body><main>\n<section id="bakes" class="sec" aria-labelledby="bakes-h">\n'
            '<h2 id="bakes-h" class="sec-title">Signature <span class="out">bakes</span></h2>\n<p>…</p>\n</section>\n'
            '<p class="sample">Sample content, replace before publishing.</p>\n</main>\n</body></html>\n')
    recipe = insertion_recipe("add a specials section to index.html", "index.html", page)
    assert '<section id="bakes" class="sec" aria-labelledby="bakes-h">' in recipe
    assert '<h2 id="bakes-h" class="sec-title">Signature <span class="out">bakes</span></h2>' in recipe
    assert "do not add another" in recipe


def test_a_second_sample_note_is_flagged(tmp_path):
    before = "<!doctype html><html><body><h1>Bakery</h1><p>Sample content, replace before publishing.</p></body></html>"
    after = before.replace("</body>", "<div class='tile'><p>Sample content, replace before publishing.</p></div></body>")
    (tmp_path / "index.html").write_text(after, encoding="utf-8")
    check = page_wiring(tmp_path, ["index.html"], "add a specials section to index.html", {"index.html": before.encode()})
    assert "repeated “Sample content” notes" in check.errors[0]
