"""A site Claude designed stays honest and consistent when a local model continues it: the owner's facts are kept,
unnamed items are asked for instead of invented, new headings follow the page's own pattern, and text a visitor
cannot read is caught in the browser without a vision model."""

import json
from datetime import date
from types import SimpleNamespace

import pytest

from modai import design, interactive
from modai.core.harness import elide_stale_bodies, insertion_recipe
from modai.quality.project import design_system, heading_mismatches, page_wiring

PAGE = """<!doctype html><html lang="en"><head><title>Morning Paper</title></head><body><main>
<section class="section" id="bakes"><h2 class="section__title">Today's <em>bakes</em></h2>
<ul><li>Country sourdough <span>7.50</span></li><li>Cardamom buns <span>4.20</span></li></ul></section>
<section class="section" id="visit"><h2 class="section__title">Visit: Moda, <em>Kadıköy</em></h2>
<p>Tue–Sun 7:00–14:00</p></section>
</main><footer><p>hello@sunrise.example</p></footer></body></html>"""


@pytest.mark.parametrize("task, phrase", [
    ("add a This week's specials section to index.html with three seasonal bakes, following DESIGN.md",
     "three seasonal bakes"),
    ("index.html'e üç mevsimlik ürün ekle", "üç mevsimlik ürün"),
    ("add some reviews to index.html", "some reviews"),
    ("add three bakes to index.html: plum galette 5.80, seeded rye 8.00", ""),
    ('add two specials called "Fig tart" and "Rye loaf" to index.html', ""),
    ("add a dark mode toggle button to index.html", ""),
    ("add three seasonal bakes to index.html\nFacts from the owner: fig tart 6.00", ""),
])
def test_a_request_for_unnamed_items_is_recognised(task, phrase):
    assert design.unnamed_items(task) == phrase


def test_invented_figures_are_compared_by_their_digits():
    known = "Products: Country sourdough 7.50, seeded rye 8.00. Tue-Sun 7:00-14:00."
    assert design.invented_facts("Sourdough 7,50 TL · rye €8.00 · open 7:00 to 14:00", known) == []
    assert design.invented_facts("Fig tart 6.20 · call +90 216 555 01 23 · until 15:30", known) == [
        "6.20", "15:30", "+90 216 555 01 23"]
    assert design.invented_facts("Updated 18.12.2026 · MODAI 6.9.0 · contrast 4.5:1 · since 1998", "") == []


def _site(tmp_path, facts=None):
    (tmp_path / "DESIGN.md").write_text("# Morning Paper\n--accent: #b03f1c\n", encoding="utf-8")
    if facts:
        design.save_facts(tmp_path, facts)


def test_a_designed_site_refuses_prices_nobody_gave(tmp_path):
    """Observed (qwen2.5-coder 7B on the "Morning Paper" site): three made-up specials with prices."""
    _site(tmp_path, {"products": "Country sourdough 7.50, cardamom buns 4.20", "visit": "Tue-Sun 7:00-14:00"})
    task = "add a This week's specials section to index.html with three seasonal bakes"
    made_up = PAGE.replace("</main>", '<section class="section" id="specials"><h2 class="section__title">This '
                           "week's <em>specials</em></h2><ul><li>Fig tart <span>6.20</span></li>"
                           "<li>Pumpkin loaf <span>5.40</span></li></ul></section></main>")
    (tmp_path / "index.html").write_text(made_up, encoding="utf-8")
    check = page_wiring(tmp_path, ["index.html"], task, {"index.html": PAGE.encode()})
    assert check.verdict == "FAIL" and "nobody gave: 6.20, 5.40" in check.errors[0]
    # Prices the owner gave in the task pass, and so do examples the page labels honestly.
    given = task + "\nFacts from the owner: fig tart 6.20, pumpkin loaf 5.40"
    assert page_wiring(tmp_path, ["index.html"], given, {"index.html": PAGE.encode()}).verdict == "PASS"
    labelled = made_up.replace("</ul></section></main>",
                               "</ul><p><small>Sample content, replace before publishing</small></p></section></main>")
    (tmp_path / "index.html").write_text(labelled, encoding="utf-8")
    assert page_wiring(tmp_path, ["index.html"], task, {"index.html": PAGE.encode()}).verdict == "PASS"
    # The page's own prices were there before the run and are never counted.
    (tmp_path / "index.html").write_text(PAGE.replace("</main>", "<p>Fresh daily.</p></main>"), encoding="utf-8")
    assert page_wiring(tmp_path, ["index.html"], "add a line to index.html", {"index.html": PAGE.encode()}).verdict == "PASS"


def test_a_site_without_a_design_system_is_not_checked_for_figures(tmp_path):
    page = PAGE.replace("</main>", "<p>Pro plan $29</p></main>")
    (tmp_path / "index.html").write_text(page, encoding="utf-8")
    assert page_wiring(tmp_path, ["index.html"], "add a pricing line to index.html",
                       {"index.html": PAGE.encode()}).verdict == "PASS"


def test_new_headings_follow_the_pages_own_pattern(tmp_path):
    """Observed: the local model's "This week's specials" heading had the class but not the italic accent."""
    plain = PAGE.replace("</main>", '<section class="section" id="specials"><h2 class="section__title">This '
                         "week's specials</h2></section></main>")
    problems = heading_mismatches(plain, PAGE)
    assert len(problems) == 1 and "<em>" in problems[0] and "This week's <em>specials</em>" in problems[0]
    unclassed = plain.replace('<h2 class="section__title">This', "<h2>This")
    assert "lacks the class section__title" in heading_mismatches(unclassed, PAGE)[0]
    good = plain.replace("This week's specials</h2>", "This week's <em>specials</em></h2>")
    assert heading_mismatches(good, PAGE) == []
    # One heading is not yet a pattern.
    assert heading_mismatches(plain, PAGE.split('<section class="section" id="visit">')[0]) == []
    _site(tmp_path)
    (tmp_path / "index.html").write_text(plain, encoding="utf-8")
    check = design_system(tmp_path, ["index.html"], {"index.html": PAGE.encode()})
    assert check.verdict == "FAIL" and "Copy the page's own heading pattern" in check.errors[0]


def test_the_insertion_recipe_names_the_heading_accent():
    recipe = insertion_recipe("add a specials section to index.html", "index.html", PAGE)
    assert 'old is exactly the line "</main>' in recipe and "one word in <em>…</em>" in recipe


def test_a_later_run_gets_the_owners_facts_and_the_rule_for_unnamed_items(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    _site(tmp_path, {"products": "Country sourdough 7.50"})
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="add a specials section to index.html with three seasonal bakes")
    note = harness._facts_note()
    assert "Country sourdough 7.50" in note and "three seasonal bakes without naming them" in note
    harness.design_brief = "ART DIRECTION · Morning Paper"
    assert harness._facts_note() == ""  # the first build has the facts in its brief


class UI:
    language = "en"

    def __init__(self):
        self.events = []

    def t(self, tr, en):
        return en

    def event(self, kind, text):
        self.events.append((kind, text))


class Asking:
    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def edit_task(self, prompt="", **kwargs):
        self.prompts.append(prompt)
        return self.answer


@pytest.fixture
def site(monkeypatch, tmp_path):
    monkeypatch.setattr(interactive, "get_workspace", lambda: tmp_path)
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: True)
    _site(tmp_path)
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    return tmp_path


def test_unnamed_items_are_asked_for_before_the_run(site):
    task = "add a This week's specials section to index.html with three seasonal bakes"
    asked = Asking("fig tart 6.20, pumpkin loaf 5.40, plum cake 5.80")
    assert interactive.fact_question(None, UI(), asked, task) == (
        task + "\nFacts from the owner: fig tart 6.20, pumpkin loaf 5.40, plum cake 5.80")
    assert asked.prompts == ["Which ones? Names, prices › "]
    assert interactive.fact_question(None, UI(), Asking(""), task) == task  # Enter: sample items, no prices
    assert interactive.fact_question(None, UI(), Asking(None), task) is None  # Esc
    named = "add three bakes to index.html: fig tart 6.20, rye 8.00, plum cake 5.80"
    assert interactive.fact_question(None, UI(), Asking("x"), named) == named
    (site / "DESIGN.md").unlink()
    assert interactive.fact_question(None, UI(), Asking("x"), task) == task  # not a site MODAI designed


def test_the_interview_answers_stay_with_the_site(monkeypatch, tmp_path):
    from tests.test_design_intelligence import CONCEPTS, Dashboard
    monkeypatch.setattr(interactive, "claude_active", lambda agent: True)
    monkeypatch.setattr(interactive, "get_workspace", lambda: tmp_path)
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: True)
    monkeypatch.setattr(interactive, "claude_chat", lambda agent, ui, label="", **k: lambda m: json.dumps(CONCEPTS))
    answers = iter(["Country sourdough 7.50", "", "Moda, Kadıköy · Tue-Sun 7:00-14:00"])

    class Interview(Dashboard):
        def edit_task(self, prompt="", **kwargs):
            return next(answers)

    agent = SimpleNamespace(settings=SimpleNamespace(cloud_model="sonnet"))
    ui = UI()
    interactive.art_direction(agent, ui, Interview(0), "make me a website for my bakery, Sunrise Bakery")
    assert design.load_facts(tmp_path) == {"products": "Country sourdough 7.50",
                                           "visit": "Moda, Kadıköy · Tue-Sun 7:00-14:00"}
    preview = (tmp_path / design.PREVIEW).read_text(encoding="utf-8")
    assert preview.count('<article class="card"') == 2 and "Sunrise Bakery" in preview and "Fraunces" in preview
    assert ("hint", "Preview · .modai/design/directions.html") in ui.events


def test_an_old_trends_reference_is_offered_a_refresh(monkeypatch):
    monkeypatch.setattr(design, "trends_age", lambda today=None: 45)
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: True)
    monkeypatch.setattr(interactive, "internet_enabled", lambda: True)
    refreshed = []
    monkeypatch.setattr(interactive, "design_command", lambda agent, ui, value: refreshed.append(value))

    class Choosing:
        def __init__(self, choice):
            self.choice = choice

        def choose(self, title, rows, **kwargs):
            self.title = title
            return self.choice

        def clear(self):
            pass

    online = SimpleNamespace(settings=SimpleNamespace(internet_enabled=True))
    dashboard = Choosing(0)
    assert interactive.refresh_stale_trends(online, UI(), dashboard) is True and refreshed == ["trends"]
    assert dashboard.title == "TRENDS REFERENCE IS 45 DAYS OLD"
    assert interactive.refresh_stale_trends(online, UI(), Choosing(1)) is False and refreshed == ["trends"]
    ui = UI()
    offline = SimpleNamespace(settings=SimpleNamespace(internet_enabled=False))
    assert interactive.refresh_stale_trends(offline, ui, Choosing(0)) is False
    assert ("hint", "The trends reference is 45 days old · /design trends refreshes it") in ui.events
    monkeypatch.setattr(design, "trends_age", lambda today=None: 3)
    assert interactive.refresh_stale_trends(online, UI(), Choosing(0)) is False


def test_trends_age_counts_days_from_the_reference_date(monkeypatch, tmp_path):
    reference = tmp_path / "trends.md"
    reference.write_text("---\nupdated: 2026-11-01\n---\n", encoding="utf-8")
    monkeypatch.setattr(design, "trends_path", lambda: reference)
    assert design.trends_age(date(2026, 12, 18)) == 47
    reference.write_text("no date\n", encoding="utf-8")
    assert design.trends_age(date(2026, 12, 18)) is None


def test_the_design_hand_over_asks_for_copyable_components():
    brief = design.brief(json.loads(json.dumps({
        "name": "Morning Paper", "mood": "Warm", "palette": {"bg": "#fbf3e6", "ink": "#2a1a12", "accent": "#b03f1c"},
        "fonts": {"display": "Fraunces", "text": "Source Serif 4"}, "layout": "Editorial", "signature": "Dateline"})))
    assert "## Components" in brief and "```html block" in brief and "under 5,000 characters" in brief
    text = "# Morning Paper\n## Tokens\n--a\n## Components\n```html\n<h2 class=\"t\">A <em>b</em></h2>\n```\n" \
           "## Adding a section\n<section>…</section>\n## Motion\nnone\n"
    assert design.components(text).startswith("## Components") and "## Motion" not in design.components(text)


def test_cloud_requests_leave_out_file_bodies_from_earlier_turns():
    """Measured: Claude's input grew 15,000-23,000 tokens a turn, mostly pages written in the first turns."""
    body = "x" * 5000

    def turn(n, name, **args):
        return [{"role": "assistant", "content": "", "tool_calls": [{"id": str(n), "function": {"name": name, "arguments": args}}]},
                {"role": "tool", "name": name, "tool_call_id": str(n), "content": body if name == "read" else "ok"}]
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "build"},
                *turn(1, "write", path="styles.css", content=body), *turn(2, "read", path="index.html"),
                *turn(3, "write", path="app.js", content=body), *turn(4, "write", path="a.js", content=body)]
    messages[8]["tool_calls"][0]["function"]["arguments"] = json.dumps({"path": "app.js", "content": body})
    shown = elide_stale_bodies(messages)
    stub = shown[2]["tool_calls"][0]["function"]["arguments"]["content"]
    assert stub.startswith("[5,000 characters written to styles.css") and "read it if you need it" in stub
    # Read results stay (MODAI's read cache refers back to them); the last three turns stay whole.
    assert shown[5]["content"] == body
    assert json.loads(shown[8]["tool_calls"][0]["function"]["arguments"])["content"] == body
    assert messages[2]["tool_calls"][0]["function"]["arguments"]["content"] == body  # the record keeps everything
    assert elide_stale_bodies(messages[:6]) == messages[:6]


def test_the_first_jury_review_is_opus_and_later_ones_the_session_model(tmp_path, monkeypatch):
    import providers
    from modai.quality.visual import review
    browser = tmp_path / ".modai" / "browser"
    browser.mkdir(parents=True)
    for name in ("mobile", "desktop"):
        (browser / f"{name}.png").write_bytes(b"\x89PNG")
    used = []

    class Fake:
        def __init__(self, provider, model, timeout=600.0):
            self.provider, self.model = provider, model

        def chat(self, **kwargs):
            used.append(self.model)
            return {"message": {"content": '{"score":8,"defects":[],"elevations":[]}'}}

    monkeypatch.setattr(providers, "CloudClient", Fake)
    writer = SimpleNamespace(provider="cloud", client=Fake("claude-code", "sonnet"))
    review(writer, tmp_path, "make me a website for my bakery", attempt=0)
    review(writer, tmp_path, "make me a website for my bakery", attempt=1)
    assert used == ["opus", "sonnet"]


def test_a_polish_round_that_changes_nothing_visible_is_delivered_without_a_review(tmp_path, monkeypatch):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    from modai.quality import visual
    from modai.quality.project import CheckResult, VerificationReport
    calls = []
    monkeypatch.setattr(visual, "review", lambda runtime, workspace, task, **k: calls.append(k) or (
        {"verdict": "PASS", "score": 6, "blocking_changes": [], "elevations": ["Scale the masthead up"]}, None))
    runtime = ScriptedRuntime([])
    runtime.provider = "cloud"
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="make me a website for my bakery", visual_review_enabled=True, retry_backoff_seconds=0)
    harness.verifier.verify = lambda _: VerificationReport("PASS", [CheckResult("browser_quality", "PASS")], 1, [])
    folder = tmp_path / ".modai/browser"
    folder.mkdir(parents=True)
    (folder / "mobile.png").write_bytes(b"m")
    (folder / "desktop.png").write_bytes(b"1")
    assert harness._verify().verdict == "FAIL"  # polish round asked
    monkeypatch.setattr(harness, "_looks_unchanged", lambda tolerance=0.005: True)
    (folder / "desktop.png").write_bytes(b"1 with a pixel moved")
    report = harness._verify()
    assert report.verdict == "PASS" and len(calls) == 1
    assert report.checks[-1].details["notes"] == ["Scale the masthead up"]
    assert "changed nothing visible" in report.checks[-1].details["reason"]


CLIPPED = """<!doctype html><html><head><style>
body{margin:0;font:16px/1.4 sans-serif} .card{width:200px;height:40px;overflow:hidden;border:1px solid}
.lede{margin-top:-60px} .ticker{overflow:hidden;width:200px} .track{white-space:nowrap;animation:go 9s linear infinite}
@keyframes go{to{transform:translateX(-50%)}} .badge{position:absolute;top:0;left:0}
</style></head><body><main>
<div class="card"><p>This card holds a long sentence that cannot fit in forty pixels of height at all.</p></div>
<h1 class="title">Sunrise Bakery</h1><p class="lede">Bread since dawn, every day of the week.</p>
<div class="ticker"><p class="track">Sourdough · Rye · Buns · Galette · Sourdough · Rye · Buns · Galette</p></div>
<p class="badge">New</p><h2>Visit</h2><p class="price" style="margin-left:-40px">4,500 TL</p>
</main></body></html>"""


def test_the_browser_finds_clipped_and_overlapping_text_without_a_vision_model(tmp_path):
    pytest.importorskip("playwright")
    import runtime_context
    from tools.browser_gate import validate_browser_quality
    (tmp_path / "index.html").write_text(CLIPPED, encoding="utf-8")
    token = runtime_context._workspace_context.set(tmp_path.resolve())
    try:
        report = json.loads(validate_browser_quality("."))
    finally:
        runtime_context._workspace_context.reset(token)
    errors = [e for e in report["errors"] if e.startswith("desktop")]
    if any("Chromium unavailable" in e for e in report["errors"]):
        pytest.skip("Chromium is not installed")
    assert any("text cut off: p is clipped by div.card" in e for e in errors), errors
    assert any("text overlaps:" in e and "h1.title" in e and "p.lede" in e for e in errors), errors
    assert any("p.price is clipped by the left edge of the window" in e for e in errors), errors
    assert not any("ticker" in e or "track" in e or "badge" in e for e in errors), errors
    (tmp_path / "index.html").write_text(CLIPPED.replace("height:40px;", "").replace("margin-top:-60px", "margin-top:0")
                                         .replace(' style="margin-left:-40px"', ""), encoding="utf-8")
    token = runtime_context._workspace_context.set(tmp_path.resolve())
    try:
        clean = json.loads(validate_browser_quality("."))
    finally:
        runtime_context._workspace_context.reset(token)
    assert not any("cut off" in e or "overlaps" in e for e in clean["errors"]), clean["errors"]


SKIP_LINK = """<!doctype html><html><head><style>
body{margin:0;font:16px sans-serif} .skip{position:absolute;left:0;top:0;width:1px;height:1px;overflow:hidden;z-index:10}
.skip:focus{width:auto;height:auto;padding:12px 40px;left:8px;top:8px;background:#000;color:#fff}
.bar{position:sticky;top:0;z-index:5;background:#fff} .bar nav{display:flex;gap:12px;padding:8px 60px}
section{min-height:600px}
</style></head><body><a class="skip" href="#main">Skip to content</a>
<header class="bar"><nav><a href="#menu">Menu</a><a href="#visit">Visit</a></nav></header>
<main id="main"><section id="menu"><h2>Menu</h2></section><section id="visit"><h2>Visit</h2></section></main>
</body></html>"""


def test_a_hidden_skip_link_does_not_block_the_menu_clicks(tmp_path):
    """Observed (Claude's "Morning Paper" site): after the check clicked the skip link, the focused link covered the
    menu, "Menu" and "Moda" timed out, and Claude spent nine repair turns on a site that worked."""
    pytest.importorskip("playwright")
    import runtime_context
    from tools.browser_gate import validate_browser_quality
    (tmp_path / "index.html").write_text(SKIP_LINK, encoding="utf-8")
    token = runtime_context._workspace_context.set(tmp_path.resolve())
    try:
        report = json.loads(validate_browser_quality("."))
    finally:
        runtime_context._workspace_context.reset(token)
    if any("Chromium unavailable" in e for e in report["errors"]):
        pytest.skip("Chromium is not installed")
    assert not any("navigation click failed" in e for e in report["errors"]), report["errors"]
    parked = SKIP_LINK.replace("left:0;top:0;width:1px;height:1px;overflow:hidden;", "left:16px;top:-6rem;padding:12px;")
    (tmp_path / "index.html").write_text(parked, encoding="utf-8")
    token = runtime_context._workspace_context.set(tmp_path.resolve())
    try:
        report = json.loads(validate_browser_quality("."))
    finally:
        runtime_context._workspace_context.reset(token)
    assert not any("navigation click failed" in e for e in report["errors"]), report["errors"]


def test_a_defect_must_name_breakage_or_it_is_taste():
    """Observed (Sonnet as a later juror): the "defects" were the elevations word for word, and taste blocked."""
    from modai.quality.visual import _jury
    taste = "Desktop hero hugs the left 60%: make it a 12-col grid with a teal arch on the right"
    result = _jury(json.dumps({"score": 7, "defects": [taste, "Mobile: the email address breaks mid-word"],
                               "elevations": [taste]}))
    assert result["blocking_changes"] == ["Mobile: the email address breaks mid-word"] and result["verdict"] == "FAIL"
    assert result["elevations"] == [taste]
    calm = _jury(json.dumps({"score": 6, "defects": ["The treatments card feels like a generic pricing list"],
                             "elevations": []}))
    assert calm["verdict"] == "PASS" and calm["elevations"] == ["The treatments card feels like a generic pricing list"]
    real = _jury(json.dumps({"score": 5, "defects": ["The 4,500 TL price is clipped off the left edge"], "elevations": []}))
    assert real["verdict"] == "FAIL"


def test_the_recipe_names_taken_ids_and_a_similar_section():
    """Observed (qwen2.5-coder 7B, "add a Treatments section" on a page with "Treatments & prices"): the copy kept
    id="treatments", the ids clashed and the repairs went in circles."""
    from modai.core.harness import section_neighbours, section_pattern
    page = ('<main><section class="hero"><h1>Harbour Smile</h1></section>\n'
            '<section id="treatments" class="grid"><h2 class="h2">Simple care, <em>clearly</em> priced.</h2>'
            '<p class="eyebrow">Treatments &amp; prices</p></section>\n'
            '<section id="visit" class="grid"><h2 class="h2">Find <em>us</em></h2></section>\n</main>')
    note = section_neighbours("add a Treatments section to index.html with three treatments", page)
    assert "Ids already used by the page's sections: treatments, visit" in note
    assert 'similar section: <section id="treatments" class="grid">' in note
    assert "similar section" not in section_neighbours("add a Recent projects section to index.html", page)
    # A hero without an h2 never lends the next section's heading to the pattern.
    assert section_pattern(page).startswith('<section id="treatments" class="grid">')


def test_a_wrapper_around_the_whole_heading_is_not_an_accent():
    page = ('<section><h2 class="sec"><span>Today\'s menu</span></h2></section>'
            '<section><h2 class="sec"><span>Visit us</span></h2></section>')
    assert heading_mismatches(page.replace("</section>", "<h2 class=\"sec\">Specials</h2></section>", 1)
                              .replace("<section><h2 class=\"sec\"><span>Visit", "<section><h2 class=\"sec\"><span>Visit"),
                              page) == []


def test_a_polish_round_that_runs_out_of_turns_still_delivers_a_checked_page(tmp_path, monkeypatch):
    """Observed (Claude, a restaurant site): no defects, one polish request, and the polish edits used up the repair
    turns before any check ran again; a finished page ended as NEEDS ATTENTION."""
    from modai.core.harness import CodingHarness
    from modai.models.base import ModelResponse, ToolCall, Usage
    from modai.models.fake import ScriptedRuntime
    from modai.quality import visual
    from modai.quality.project import CheckResult, VerificationReport
    reviews = []
    monkeypatch.setattr(visual, "review", lambda runtime, workspace, task, **k: reviews.append(1) or (
        {"verdict": "PASS", "score": 6, "blocking_changes": [], "elevations": ["Fill the empty right column"]}, None))
    steps = [ModelResponse(tool_calls=[ToolCall("c0", "write", {"path": "index.html", "content": "<p>v0</p>"})],
                           usage=Usage(1, 1)),
             ModelResponse(content="Done.", usage=Usage(1, 1))]
    # The polish turns go on reading and editing without ever ending a turn for a new check.
    steps += [ModelResponse(tool_calls=[ToolCall(f"c{n}", "read", {"path": "index.html", "start_line": n})],
                            usage=Usage(1, 1)) for n in range(1, 12)]
    runtime = ScriptedRuntime(steps)
    runtime.provider = "cloud"
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="make me a website for my restaurant", visual_review_enabled=True,
                            retry_backoff_seconds=0)
    harness.verifier.verify = lambda _: VerificationReport("PASS", [CheckResult("browser_quality", "PASS")], 1, [])
    folder = tmp_path / ".modai/browser"
    folder.mkdir(parents=True)
    for name in ("mobile.png", "desktop.png"):
        (folder / name).write_bytes(name.encode())
    result = harness.run()
    assert result.status == "completed", result.final
    assert reviews == [1] and "polish notes are listed" in result.final
    visual_check = next(c for c in result.verification["checks"] if c["name"] == "visual_design")
    assert visual_check["details"]["notes"] == ["Fill the empty right column"]


def test_a_section_written_on_its_own_is_shown_the_edit_and_then_inserted(tmp_path):
    """Observed (qwen2.5-coder 7B, "add a Treatments section"): five writes of just the new <section>, each refused
    because it would replace the page; the run ended with nothing changed."""
    from modai.tools.coding import CodingTools
    from modai.tools.policy import Capabilities, ToolPolicy
    big = PAGE.replace("</main>", "".join(f'<section class="section" id="s{n}"><h2 class="section__title">Part '
                                          f'<em>{n}</em></h2>\n<p>Line {n} of the bakery story.</p></section>\n'
                                          for n in range(30)) + "</main>")
    page = tmp_path / "index.html"
    page.write_text(big, encoding="utf-8")
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities(read=True, write=True)), tmp_path / "logs")
    tools.originals = {"index.html": big.encode()}
    tools.additive = True
    part = '<section class="section" id="team"><h2 class="section__title">Our <em>team</em></h2></section>'
    with pytest.raises(PermissionError) as refused:
        tools.write("index.html", part)
    assert 'call edit instead: {"path": "index.html", "edits": [{"old": "</main>"' in str(refused.value)
    assert page.read_text(encoding="utf-8") == big
    result = tools.write("index.html", part + "\n")
    assert result["changed"] and "inserted this part before </main>" in result["summary"]
    now = page.read_text(encoding="utf-8")
    assert now.replace(part + "\n", "") == big and now.index(part) < now.index("</main>")
    with pytest.raises(ValueError):
        tools.write("index.html", part)
    # A copy of an existing section is told about its ids, and inserted once it has its own.
    copy = '<section class="section" id="s3"><h2 class="section__title">More <em>bakes</em></h2></section>'
    with pytest.raises(PermissionError) as refused:
        tools.write("index.html", copy)
    assert "reuses id s3" in str(refused.value) and "s3-2" in str(refused.value)
    with pytest.raises(PermissionError):
        tools.write("index.html", copy)
    assert tools.write("index.html", copy.replace('id="s3"', 'id="s3-2"'))["changed"]
    # A task that does not add keeps the plain refusal.
    page.write_text(big, encoding="utf-8")
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities(read=True, write=True)), tmp_path / "logs")
    tools.originals = {"index.html": big.encode()}
    for _ in range(2):
        with pytest.raises(PermissionError) as refused:
            tools.write("index.html", part)
        assert "Use edit for a targeted change" in str(refused.value)


def test_an_add_task_that_leaves_the_page_as_it_was_is_not_done(tmp_path):
    """Observed (qwen2.5-coder 7B): the new section was added and removed again; a line break was all that changed."""
    (tmp_path / "index.html").write_text(PAGE + "\n", encoding="utf-8")
    check = page_wiring(tmp_path, ["index.html"], "add a Treatments section to index.html", {"index.html": PAGE.encode()})
    assert check.verdict == "FAIL" and "has nothing new" in check.errors[0]
    (tmp_path / "index.html").write_text(PAGE.replace("</main>", "<p>Gum care, gently.</p></main>"), encoding="utf-8")
    assert page_wiring(tmp_path, ["index.html"], "add a Treatments section to index.html",
                       {"index.html": PAGE.encode()}).verdict == "PASS"


def test_the_owners_facts_must_show_in_the_added_part(tmp_path):
    """Observed (qwen2.5-coder 7B): a "Recent projects" section that copied the page's existing project cards and
    ignored the three projects the owner named."""
    from modai.quality.project import unused_facts
    before = PAGE.replace("</main>", "<section><h2>Selected <em>work</em></h2><figure><figcaption>Tea house menus"
                          "</figcaption></figure></section></main>")
    task = ("add a Recent projects section to index.html with three projects\nFacts from the owner: The Night Ferry, "
            "a picture book; Harbour Jazz Nights poster series; menu drawings for a tea house")
    copied = before.replace("</main>", "<section><h2>Recent <em>projects</em></h2><figure><figcaption>Tea house menus"
                            "</figcaption></figure></section></main>")
    assert len(unused_facts(copied, before, task)) == 3
    used = before.replace("</main>", "<section><h2>Recent <em>projects</em></h2><p>The Night Ferry</p>"
                          "<p>Harbour Jazz Nights</p><p>Tea house menu drawings</p></section></main>")
    assert unused_facts(used, before, task) == []
    (tmp_path / "index.html").write_text(copied, encoding="utf-8")
    check = page_wiring(tmp_path, ["index.html"], task, {"index.html": before.encode()})
    assert check.verdict == "FAIL" and "does not show the owner's facts" in " ".join(check.errors)


def test_a_rotated_box_is_named_as_the_overflow_cause():
    """Observed (Claude, a rotated bakery "stamp"): three repairs set max-width and box-sizing; the turned box stayed
    26px wider than the phone."""
    from tools.browser_gate import overflow_fix
    hint = overflow_fix({"selector": "p.stamp", "width": 441, "overflow": 26, "row": None, "box": None,
                         "turned": "matrix(0.994522, -0.104528, 0.104528, 0.9"})
    assert "Cause: .stamp is transformed" in hint and "width: min(100%, 16rem)" in hint
    assert "max-width:100%" in overflow_fix({"selector": "p.wide", "row": None, "box": None, "turned": None})


def test_the_design_command_never_prints_a_full_path(monkeypatch, tmp_path):
    """Observed while recording the video: /design printed /Users/…/mod-agent/resources/…/trends.md on screen."""
    ui = UI()
    interactive.design_command(SimpleNamespace(), ui, "")
    assert ui.events[0][1].endswith("· bundled with MODAI") and "/Users/" not in str(ui.events)
    copy = tmp_path / ".modai" / "design" / "trends.md"
    copy.parent.mkdir(parents=True)
    copy.write_text("---\nupdated: 2099-01-01\n---\n", encoding="utf-8")
    monkeypatch.setattr(design, "USER_TRENDS", copy)
    monkeypatch.setattr(interactive.Path, "home", lambda: tmp_path)
    ui = UI()
    interactive.design_command(SimpleNamespace(), ui, "")
    assert ui.events[0][1].endswith("· ~/.modai/design/trends.md")


@pytest.mark.parametrize("text, crude", [
    ("<p>Note to self — Replace with actual notes.</p>", True),
    ("<p>Your own words about Moda go in this pull quote.</p>", True),
    ("<p>Opening hours to be added.</p>", True),
    ("<small>Sample content, replace before publishing</small>", False),
    ("<p>Replace your old kettle with a real one.</p>", False),
])
def test_owner_fill_in_notes_count_as_placeholders(text, crude):
    """Observed (qwen2.5-coder 7B in the video take): "Note to self — Replace with actual notes." passed the checks."""
    from modai.quality.project import crude_placeholders
    assert bool(crude_placeholders(text)) is crude


def test_prices_stay_with_their_named_item_even_when_both_numbers_are_known():
    from modai.quality.project import unused_facts
    task = "add specials\nFacts from the owner: fig tart 6,20, pear tart 5.40"
    swapped = "<li>Fig tart 5.40</li><li>Pear tart 6.20</li>"
    assert len(unused_facts(swapped, "", task)) == 2
    assert unused_facts("<li>Fig tart 6.20</li><li>Pear tart</li>", "", task) == ["pear tart 5.40"]
    assert not unused_facts("<li>Fig tart €6.20</li><li>Pear tart 5,40</li>", "", task)
    assert unused_facts("<li>Pear tart 5.40</li>", "", task) == ["fig tart 6,20"]


def test_grouped_prices_and_short_names_are_checked_in_new_cards():
    from modai.quality.project import unused_facts
    task = "add treatments\nFacts from the owner: gum care 1,500 TL, night guard 2,800 TL"
    shown = ("<li><span>1.500 <small>TL</small></span>Gum care</li>"
             "<li><strong>Night guard</strong> 2800 TL</li>")
    assert not unused_facts(shown, "", task)
    assert unused_facts(shown.replace("Gum care", "Home care"), "", task) == ["gum care 1,500 TL"]
    assert design.invented_facts("Night guard 2,900 TL", task) == ["2,900 TL"]
    assert not design.invented_facts("Night guard 2800 TL", task)
