"""Design intelligence for website tasks: sourced trends, three art directions, a design jury and a design system
that later (local) edits must stay on."""

import json
from datetime import date
from types import SimpleNamespace

import pytest

from modai import design, interactive
from modai.quality.project import design_system

CONCEPTS = {"concepts": [
    {"name": "Dawn Editorial", "mood": "Warm, printed, unhurried.", "palette": {"bg": "#f6efe4", "surface": "#fffaf2",
     "ink": "#2b1d14", "accent": "#c4512a", "accent2": "#e8b04b"}, "fonts": {"display": "Fraunces", "text": "Inter"},
     "layout": "Asymmetric editorial grid with a giant serif headline.", "signature": "A sunrise gradient that brightens on scroll.",
     "sections": ["Hero", "Today's bakes", "Story", "Visit", "Order"], "why": "Feels handmade."},
    {"name": "Crust Maximal", "mood": "Loud and joyful.", "palette": {"bg": "#fff3d6", "surface": "#ffffff",
     "ink": "#1a1a1a", "accent": "#ff4d2e", "accent2": "#2e5bff"}, "fonts": {"display": "Unbounded", "text": "DM Sans"},
     "layout": "Bento tiles of breads.", "signature": "A marquee of today's loaves.", "sections": ["Hero"], "why": "Fun."},
    {"name": "broken", "palette": {}, "fonts": {}},
]}


def test_trends_reference_is_dated_and_sourced():
    text = design.BUNDLED_TRENDS.read_text(encoding="utf-8")
    assert design._updated(design.BUNDLED_TRENDS) >= "2026-12-01" and text.count("https://") >= 5
    assert "animation-timeline: view()" in text and "prefers-reduced-motion" in text


def test_the_users_refreshed_trends_win_when_newer(tmp_path, monkeypatch):
    user = tmp_path / "trends.md"
    user.write_text("---\nupdated: 2099-01-01\n---\n# new\n", encoding="utf-8")
    monkeypatch.setattr(design, "USER_TRENDS", user)
    assert design.trends_path() == user
    user.write_text("---\nupdated: 2001-01-01\n---\n", encoding="utf-8")
    assert design.trends_path() == design.BUNDLED_TRENDS


@pytest.mark.parametrize("task, existing, expected", [
    ("make me a website for my bakery", False, True),
    ("create index.html: a one-page website for Sunrise Bakery", False, True),
    ("add a dark mode toggle button to index.html", False, False),
    ("make me a website for my bakery", True, False),  # a design system already exists
    ("redesign the website", True, True),
    ("fix the bug in app.py", False, False),
])
def test_when_an_art_direction_is_offered(tmp_path, task, existing, expected):
    if existing:
        (tmp_path / "DESIGN.md").write_text("# Design\n", encoding="utf-8")
    assert design.wants_new_design(task, tmp_path) is expected


def test_concepts_keep_only_complete_directions_and_the_brief_hands_over_a_system():
    sent = []
    found = design.concepts(lambda messages: sent.append(messages) or "Sure:\n" + json.dumps(CONCEPTS), "a bakery site",
                            trends="TRENDS")
    assert [c["name"] for c in found] == ["Dawn Editorial", "Crust Maximal"]
    assert "TRENDS" in sent[0][1]["content"] and "exactly 3 art directions" in sent[0][1]["content"]
    brief = design.brief(found[0])
    assert brief.startswith("ART DIRECTION · Dawn Editorial") and "Fraunces" in brief and "#c4512a" in brief
    assert "DESIGN.md" in brief and ":root custom properties" in brief
    with pytest.raises(ValueError):
        design.concepts(lambda messages: '{"concepts": []}', "a site", trends="")


class UI:
    language = "en"

    def __init__(self):
        self.events = []

    def t(self, tr, en):
        return en

    def event(self, kind, text):
        self.events.append((kind, text))


class Dashboard:
    def __init__(self, choice):
        self.choice, self.rows = choice, None

    def choose(self, title, rows, **kwargs):
        self.title, self.rows = title, rows
        return self.choice

    def edit_task(self, prompt="", **kwargs):
        return ""  # Enter: skip the brand question

    def clear(self):
        pass


@pytest.fixture
def claude(monkeypatch, tmp_path):
    monkeypatch.setattr(interactive, "claude_active", lambda agent: True)
    monkeypatch.setattr(interactive, "get_workspace", lambda: tmp_path)
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: True)
    monkeypatch.setattr(interactive, "claude_chat", lambda agent, ui, label="", **k: lambda messages: json.dumps(CONCEPTS))
    return SimpleNamespace(settings=SimpleNamespace(cloud_model="sonnet"))


def test_the_user_picks_a_direction_and_it_reaches_the_task(claude):
    ui, dashboard = UI(), Dashboard(1)
    chosen = interactive.art_direction(claude, ui, dashboard, "make me a website for my bakery")
    assert chosen["name"] == "Crust Maximal" and claude.design_brief.startswith("ART DIRECTION · Crust Maximal")
    assert dashboard.title == "ART DIRECTION · pick one" and len(dashboard.rows) == 2
    assert ("ok", "Art direction · Crust Maximal · Unbounded + DM Sans") in ui.events
    assert interactive.art_direction(claude, UI(), Dashboard(None), "make me a website") is False
    assert interactive.art_direction(claude, UI(), Dashboard(0), "add a footer to index.html") is None


def test_the_design_jury_judges_websites_and_a_second_good_review_delivers(tmp_path):
    from modai.quality.visual import review
    browser = tmp_path / ".modai" / "browser"
    browser.mkdir(parents=True)
    for name in ("mobile", "desktop"):
        (browser / f"{name}.png").write_bytes(b"\x89PNG")
    sent = []

    class Transport:
        provider, model = "claude-code", "opus"  # already the design model: no separate juror call

        def chat(self, **kwargs):
            sent.append(kwargs["messages"][1]["content"])
            if "award jury" in kwargs["messages"][1]["content"]:
                return {"message": {"content": '{"score":6,"defects":[],"elevations":["Make the headline 9rem"]}'},
                        "prompt_eval_count": 10, "eval_count": 10}
            return {"message": {"content": '{"verdict":"PASS","score":9,"blocking_changes":[]}'},
                    "prompt_eval_count": 10, "eval_count": 10}

    result, _ = review(SimpleNamespace(provider="cloud", client=Transport()), tmp_path, "make me a website for my bakery")
    assert result == {"verdict": "PASS", "score": 6, "blocking_changes": [], "elevations": ["Make the headline 9rem"]}
    assert "award jury" in sent[0] and "generic template" in sent[0] and '"defects"' in sent[0]
    other, _ = review(SimpleNamespace(provider="cloud", client=Transport()), tmp_path, "create hello.txt with hi")
    assert "award jury" not in sent[1] and other["verdict"] == "PASS"


def test_the_jury_separates_defects_from_taste():
    """Observed: four 6/10 reviews of a working site ended the task "needs attention" after 380k tokens."""
    from modai.quality.visual import _jury
    assert _jury('{"score":6,"defects":["The sticker is clipped"],"elevations":["Fill the empty right half"]}') == {
        "verdict": "FAIL", "score": 6, "blocking_changes": ["The sticker is clipped"],
        "elevations": ["Fill the empty right half"]}
    assert _jury('Sure. {"score":9,"defects":[],"elevations":[]}')["verdict"] == "PASS"
    assert _jury('{"score":6.5,"elevations":"Fill the hero"}') == {
        "verdict": "PASS", "score": 6, "blocking_changes": [], "elevations": ["Fill the hero"]}
    with pytest.raises(ValueError):
        _jury('{"verdict":"PASS"}')


def test_local_edits_stay_on_the_design_system(tmp_path):
    (tmp_path / "DESIGN.md").write_text("Tokens: --accent #c4512a, --ink #2b1d14. Fonts: Fraunces, Inter.\n", encoding="utf-8")
    css = ":root{--accent:#c4512a;--ink:#2b1d14}\nh1{font-family:'Fraunces',serif;color:var(--ink)}\n"
    (tmp_path / "styles.css").write_text(css + ".special{background:#ff00aa;font-family:'Comic Neue';"
                                         "box-shadow:0 2px 4px rgba(0,0,0,.1)}\n", encoding="utf-8")
    check = design_system(tmp_path, ["styles.css"], {"styles.css": css.encode()})
    assert check.verdict == "FAIL"
    assert check.errors[0].startswith("styles.css adds colours outside the design system in DESIGN.md: #ff00aa.")
    assert "comic neue" in check.errors[1]
    (tmp_path / "styles.css").write_text(css + ".special{background:var(--accent);color:#fff}\n", encoding="utf-8")
    assert design_system(tmp_path, ["styles.css"], {"styles.css": css.encode()}).verdict == "PASS"
    assert design_system(tmp_path, ["styles.css", "DESIGN.md"], {}) is None  # the run defines the system
    (tmp_path / "DESIGN.md").unlink()
    assert design_system(tmp_path, ["styles.css"], {}) is None


def test_refreshing_trends_needs_a_dated_sourced_rewrite(tmp_path):
    source = SimpleNamespace(title="Trends", url="https://example.org/trends", text="Type as hero.")
    other = SimpleNamespace(title="CSS", url="https://example.org/css", text="View transitions everywhere.")
    gathered = iter([[source], [other], []])
    target = tmp_path / "trends.md"
    path, urls = design.refresh_trends(
        lambda messages: "---\nupdated: 2026-12-18\nsources:\n  - https://example.org/trends\n---\n# Trends\n",
        lambda query, **k: next(gathered), today=date(2026, 12, 18), target=target)
    assert path == target and urls == ["https://example.org/trends", "https://example.org/css"]
    assert target.read_text().startswith("---\nupdated: 2026-12-18")
    with pytest.raises(ValueError, match="lacks its date"):
        design.refresh_trends(lambda messages: "# undated", lambda query, **k: [source, other],
                              today=date(2026, 12, 18), target=tmp_path / "x.md")


def test_unfinished_placeholder_text_fails_and_natural_sample_copy_passes(tmp_path):
    """Observed (Claude, no facts given): "Placeholder: …" on every card, "00" statistics and "00:00" hours."""
    from modai.quality.project import page_wiring
    crude = ("<!doctype html><html><head><title>Bakery</title></head><body><h1>Sunrise Bakery</h1>"
             "<p>Placeholder: slow-risen loaves.</p><p>Placeholder: flaky pastry.</p>"
             "<div><b>00</b> loaves a morning</div><div><b>00</b> flavours</div><p>Mon–Fri 00:00–00:00</p></body></html>")
    (tmp_path / "index.html").write_text(crude, encoding="utf-8")
    check = page_wiring(tmp_path, ["index.html"], "make me a website for my bakery")
    assert check.verdict == "FAIL" and "“Placeholder” labels, “00:00” times, “00” figures" in check.errors[0]
    natural = crude.replace("Placeholder: ", "").replace("<b>00</b> loaves a morning", "Baked before sunrise").replace(
        "<b>00</b> flavours", "Seasonal flavours").replace("Mon–Fri 00:00–00:00",
                                                           "Hours below are examples. Sample content, replace before publishing.")
    (tmp_path / "index.html").write_text(natural, encoding="utf-8")
    assert page_wiring(tmp_path, ["index.html"], "make me a website for my bakery").verdict == "PASS"
    for crude_note in ("Map goes here", "Add your opening hours and address here.", "Your street and number"):
        (tmp_path / "index.html").write_text(natural.replace("</body>", f"<p>{crude_note}</p></body>"), encoding="utf-8")
        assert "“… goes here” notes" in page_wiring(tmp_path, ["index.html"], "make me a website").errors[0], crude_note


def test_a_cloud_run_gets_more_polish_rounds_than_a_local_one(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    import inspect
    source = inspect.getsource(CodingHarness)
    assert '_MAX_REPAIR_TURNS: int = 8 if getattr(self.runtime, "provider", "") == "cloud" else 3' in source
    runtime = ScriptedRuntime([])
    assert getattr(runtime, "provider", "") != "cloud"


def test_polish_rounds_are_capped_and_a_working_site_is_delivered_with_notes(tmp_path, monkeypatch):
    """Two polish rounds for taste, then delivery with the jury's notes; a defect still blocks."""
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    from modai.quality import visual
    from modai.quality.project import CheckResult, VerificationReport

    verdicts = iter([
        {"verdict": "PASS", "score": 6, "blocking_changes": [], "elevations": ["Fill the empty right half"]},
        {"verdict": "PASS", "score": 6, "blocking_changes": [], "elevations": ["Scale the pretzel up"]},
        {"verdict": "PASS", "score": 7, "blocking_changes": [], "elevations": ["Tighten the tracking"]},
    ])
    monkeypatch.setattr(visual, "review", lambda runtime, workspace, task, **k: (next(verdicts), None))
    runtime = ScriptedRuntime([])
    runtime.provider = "cloud"
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="make me a website for my bakery", visual_review_enabled=True, retry_backoff_seconds=0)
    harness.verifier.verify = lambda _: VerificationReport("PASS", [CheckResult("browser_quality", "PASS")], 1, [])
    folder = tmp_path / ".modai/browser"
    folder.mkdir(parents=True)
    (folder / "mobile.png").write_bytes(b"m")
    desktop = folder / "desktop.png"
    reports = []
    for version in (b"1", b"2", b"3"):
        desktop.write_bytes(version)
        reports.append(harness._verify())
    assert [r.verdict for r in reports] == ["FAIL", "FAIL", "PASS"]
    assert "Fill the empty right half" in harness._build_repair_context(reports[0])
    assert reports[2].checks[-1].details["notes"] == ["Tighten the tracking"]


def test_a_later_edit_is_not_blamed_for_placeholders_the_page_already_had(tmp_path):
    """Observed (qwen2.5-coder 7B adding a section to Claude's page): failed for Claude's "Your street and number"."""
    from modai.quality.project import page_wiring
    before = "<!doctype html><html><body><h1>Bakery</h1><p>Your street and number</p></body></html>"
    after = before.replace("</body>", "<section><h2>This week's specials</h2><p>Plum galette</p></section></body>")
    (tmp_path / "index.html").write_text(after, encoding="utf-8")
    assert page_wiring(tmp_path, ["index.html"], "add a specials section to index.html",
                       {"index.html": before.encode()}).verdict == "PASS"
    worse = after.replace("Plum galette", "Map goes here")
    (tmp_path / "index.html").write_text(worse, encoding="utf-8")
    clean = before.replace("Your street and number", "12 Mill Lane")
    (tmp_path / "index.html").write_text(worse.replace("Your street and number", "12 Mill Lane"), encoding="utf-8")
    assert "“… goes here” notes" in page_wiring(tmp_path, ["index.html"], "add a specials section to index.html",
                                                {"index.html": clean.encode()}).errors[0]


def test_the_jury_sits_on_opus_and_falls_back_to_the_writer(tmp_path, monkeypatch):
    """Sonnet's design judgement varied run to run; Opus judges, the session model is the fallback."""
    import providers
    from modai.quality.visual import review
    browser = tmp_path / ".modai" / "browser"
    browser.mkdir(parents=True)
    for name in ("mobile", "desktop"):
        (browser / f"{name}.png").write_bytes(b"\x89PNG")
    used = []

    class Fake:
        fail = False

        def __init__(self, provider, model, timeout=600.0):
            self.provider, self.model = provider, model

        def chat(self, **kwargs):
            used.append(self.model)
            if Fake.fail:
                raise providers.CloudRequestError("claude-code", "usage_limit")
            return {"message": {"content": '{"score":9,"defects":[],"elevations":[]}'}, "prompt_eval_count": 1,
                    "eval_count": 1}

    monkeypatch.setattr(providers, "CloudClient", Fake)
    writer = Fake("claude-code", "sonnet")
    result, _ = review(SimpleNamespace(provider="cloud", client=writer), tmp_path, "make me a website for my bakery")
    assert result["verdict"] == "PASS" and used == ["opus"]
    Fake.fail, used[:] = True, []
    review(SimpleNamespace(provider="cloud", client=writer), tmp_path, "make me a website for my bakery")
    assert used == ["opus", "sonnet"]


def test_the_brand_interview_feeds_the_directions_and_the_brief(claude, monkeypatch):
    answers = iter(["Sourdough, cardamom buns, plum galette", "warm, quietly confident", "12 Mill Lane, 7–14"])

    class Asking(Dashboard):
        def edit_task(self, prompt="", **kwargs):
            self.prompts = getattr(self, "prompts", []) + [prompt]
            return next(answers)

    seen = []
    monkeypatch.setattr(interactive, "claude_chat",
                        lambda agent, ui, label="", **k: seen.append(k) or (lambda messages: seen.append(messages) or json.dumps(CONCEPTS)))
    dashboard = Asking(0)
    chosen = interactive.art_direction(claude, UI(), dashboard, "make me a website for my bakery")
    assert chosen["name"] == "Dawn Editorial" and seen[0] == {"design": True}
    assert "cardamom buns" in seen[1][1]["content"] and "Facts from the owner" in seen[1][1]["content"]
    assert claude.design_brief.startswith("Facts from the owner") and "12 Mill Lane, 7–14" in claude.design_brief
    assert [p.split(" ›")[0] for p in dashboard.prompts] == [q for _, q in design.INTERVIEW]

    class Escaping(Dashboard):
        def edit_task(self, prompt="", **kwargs):
            return None
    assert interactive.art_direction(claude, UI(), Escaping(0), "make me a website for my bakery") is False


def test_past_the_review_limit_a_cloud_site_with_passing_checks_is_delivered(tmp_path, monkeypatch):
    """Observed: an elegant site was held for 8 repair turns because the jury kept calling taste a defect."""
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    from modai.quality import visual
    from modai.quality.project import CheckResult, VerificationReport

    monkeypatch.setattr(visual, "review", lambda runtime, workspace, task, **k: (
        {"verdict": "FAIL", "score": 7, "blocking_changes": ["The footer's right side is empty"], "elevations": []}, None))
    runtime = ScriptedRuntime([])
    runtime.provider = "cloud"
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="make me a website for my bakery", visual_review_enabled=True, retry_backoff_seconds=0)
    harness.verifier.verify = lambda _: VerificationReport("PASS", [CheckResult("browser_quality", "PASS")], 1, [])
    folder = tmp_path / ".modai/browser"
    folder.mkdir(parents=True)
    (folder / "mobile.png").write_bytes(b"m")
    verdicts = []
    for version in range(6):
        (folder / "desktop.png").write_bytes(str(version).encode())
        verdicts.append(harness._verify().verdict)
    # The fourth review is the last one a cloud run may have: the page is delivered on it, with the notes.
    assert verdicts[:3] == ["FAIL"] * 3 and verdicts[3] == "PASS"
    assert "The footer's right side is empty" in harness._verify().checks[-1].details["notes"]


def test_design_steps_use_opus_and_fall_back_to_the_session_model(monkeypatch):
    import providers
    used = []

    class Fake:
        def __init__(self, provider, model, timeout=600.0):
            self.model = model

        def chat(self, **kwargs):
            used.append(self.model)
            if self.model == "opus":
                raise providers.CloudRequestError("claude-code", "usage_limit")
            return {"message": {"content": "ok"}}

    monkeypatch.setattr(providers, "CloudClient", Fake)
    agent = SimpleNamespace(settings=SimpleNamespace(cloud_provider="claude-code", cloud_model="sonnet",
                                                     model_timeout_seconds=60))
    assert interactive.claude_chat(agent, UI(), design=True)([{"role": "user", "content": "x"}]) == "ok"
    assert used == ["opus", "sonnet"]
    used.clear()
    interactive.claude_chat(agent, UI())([{"role": "user", "content": "x"}])
    assert used == ["sonnet"]
