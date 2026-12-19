"""Design intelligence for website tasks: current trends, three art directions, and a design system to hand over.

A cloud model can write a tidy page from a one-line request; what makes a page memorable is a deliberate art
direction grounded in what good sites do now, and a system that lets later edits, including by small local models,
stay on it. MODAI supplies both: a dated, sourced trends reference (refreshed with /design trends), three distinct
concepts to choose from before anything is written, and DESIGN.md plus a token check after.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
BUNDLED_TRENDS = ROOT / "resources" / "skills" / "landing-page-design" / "references" / "trends.md"
USER_TRENDS = Path.home() / ".modai" / "design" / "trends.md"

_WEBSITE = re.compile(r"landing|landpage|home ?page|hero|responsive|front-?end|web ?site|web ?page|one-page|"
                      r"single-page|web sitesi|web sayfa|site tasarım|\b\w+\.html?\b", re.I)
_NEW_SITE = re.compile(r"\b(?:create|build|make|design|redesign|new|start|oluştur|yap|tasarla|kur|baştan|sıfırdan)\w*",
                       re.I)


def is_website_task(task: str) -> bool:
    return bool(_WEBSITE.search(str(task)))


def wants_new_design(task: str, workspace: Path) -> bool:
    """A website to create or redesign, in a folder without a design system yet."""
    workspace = Path(workspace)
    if (workspace / "DESIGN.md").is_file() and not re.search(r"redesign|yeniden tasarla|baştan", task, re.I):
        return False
    return is_website_task(task) and bool(_NEW_SITE.search(task))


def _updated(path: Path) -> str:
    try:
        match = re.search(r"^updated:\s*(\d{4}-\d{2}-\d{2})", path.read_text(encoding="utf-8"), re.M)
    except OSError:
        return ""
    return match.group(1) if match else ""


def trends_path() -> Path:
    """The newer of the bundled trends reference and the user's refreshed copy."""
    if USER_TRENDS.is_file() and _updated(USER_TRENDS) >= _updated(BUNDLED_TRENDS):
        return USER_TRENDS
    return BUNDLED_TRENDS


def trends_text(limit: int = 9000) -> str:
    try:
        return trends_path().read_text(encoding="utf-8")[:limit]
    except OSError:
        return ""


STALE_TRENDS_DAYS = 30


def trends_age(today: date | None = None) -> int | None:
    """Days since the trends reference in use was written, or None when it carries no date."""
    stamp = _updated(trends_path())
    try:
        return ((today or date.today()) - date.fromisoformat(stamp)).days
    except ValueError:
        return None


CONCEPT_SYSTEM = (
    "You are an award-winning art director. You turn a short website request into distinct, current, memorable "
    "directions grounded in the trends reference you are given. You never invent facts about the business: names, "
    "prices, hours and addresses stay the user's or are marked as placeholders. Reply with JSON only.")

CONCEPT_PROMPT = """Website request: {task}
{facts}
Current trends reference (dated, sourced):
{trends}

Propose exactly 3 art directions that differ strongly from each other (for example editorial-warm, bold-maximal,
quiet-luxury), each fitting this business. For each give:
- "name": two or three words
- "mood": one sentence
- "palette": {{"bg": hex, "surface": hex, "ink": hex, "accent": hex, "accent2": hex}} with text contrast >= 4.5:1
- "fonts": {{"display": a Google Fonts family, "text": a Google Fonts family}}
- "layout": the layout signature in one sentence (grid, hero composition, section rhythm)
- "signature": one memorable, brand-true moment nobody expects (an interaction, a scroll effect or a visual idea)
- "sections": the sections in order
- "why": one sentence on why it suits this business
Reply as {{"concepts": [...]}} and nothing else."""


def _json_object(text: str) -> dict[str, Any]:
    raw = str(text).strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the reply")
    return json.loads(raw[start:end + 1])


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def valid_concept(concept: Any) -> bool:
    if not isinstance(concept, dict):
        return False
    palette, fonts = concept.get("palette"), concept.get("fonts")
    return (all(isinstance(concept.get(key), str) and concept[key].strip() for key in ("name", "mood", "layout", "signature"))
            and isinstance(palette, dict) and all(_HEX.match(str(palette.get(k, ""))) for k in ("bg", "ink", "accent"))
            and isinstance(fonts, dict) and all(isinstance(fonts.get(k), str) and fonts[k].strip() for k in ("display", "text")))


INTERVIEW = (
    ("products", "What do you sell? A few products, prices if you like"),
    ("tone", "How should it feel? A few words"),
    ("visit", "Where and when? Address, opening hours, contact"),
)


def facts_text(facts: dict[str, str] | None) -> str:
    """The owner's answers as plain lines, or "" when none were given."""
    labels = {"products": "Products", "tone": "Tone", "visit": "Visit"}
    rows = [f"- {labels.get(key, key)}: {value.strip()}" for key, value in (facts or {}).items() if str(value).strip()]
    return ("Facts from the owner (use them; never invent other facts):\n" + "\n".join(rows) + "\n") if rows else ""


FACTS = Path(".modai") / "design" / "facts.json"


def save_facts(workspace: Path, facts: dict[str, str] | None) -> None:
    """Keep the owner's answers with the site, so later edits (often by a local model) use them instead of guessing."""
    if not facts:
        return
    target = Path(workspace) / FACTS
    target.parent.mkdir(parents=True, exist_ok=True)
    known = load_facts(workspace)
    known.update({key: str(value).strip() for key, value in facts.items() if str(value).strip()})
    target.write_text(json.dumps(known, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def load_facts(workspace: Path) -> dict[str, str]:
    try:
        data = json.loads((Path(workspace) / FACTS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(key): str(value) for key, value in data.items()} if isinstance(data, dict) else {}


_COUNT = (r"(?:one|two|three|four|five|six|seven|eight|a few|a couple of|some|several|\d{1,2}|bir|iki|üç|dört|beş|"
          r"altı|birkaç|birkac)")
_ITEMS = (r"(?:bakes?|items?|products?|dishes|specials?|drinks?|cakes?|breads?|pastr(?:y|ies)|cookies|coffees?|"
          r"services?|plans?|packages?|events?|reviews?|testimonials?|quotes?|team members?|people|staff|courses?|"
          r"classes|workshops?|treatments?|menu items?|offers?|deals?|projects?|"
          r"ürün\w*|tatlı\w*|ekmek\w*|pasta\w*|kurabiye\w*|yemek\w*|içecek\w*|hizmet\w*|paket\w*|etkinlik\w*|"
          r"yorum\w*|çalışan\w*|kurs\w*|ders\w*|atölye\w*|kampanya\w*|proje\w*)")
_UNNAMED = re.compile(rf"\b{_COUNT}\s+(?:[\w'’-]+\s+){{0,3}}?{_ITEMS}\b", re.I)
_GIVEN = re.compile(r":\s*\S|[\"“«][^\"”»]{2,}[\"”»]|\b(?:called|named|such as|like|e\.g\.|adlı|isimli|örneğin)\b|"
                    r"\d+[.,]\d{2}|[$€£₺]\s?\d", re.I)


def unnamed_items(task: str) -> str:
    """The phrase in a change task that asks for things without naming them ("three seasonal bakes"), else "".

    Observed (qwen2.5-coder 7B, "add a This week's specials section … with three seasonal bakes"): the model made
    up three bakes and their prices on a page whose every other fact came from the owner.
    """
    match = _UNNAMED.search(str(task))
    if not match or _GIVEN.search(str(task)[match.end():]) or "Facts from the owner" in str(task):
        return ""
    return " ".join(match.group(0).split())


# Prices with two decimals or a currency, clock times and phone numbers: the facts a page must not make up.
_PRICE = re.compile(r"(?<!\w)(?<!\d[.,])(?:\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?\s?(?:TL|₺|€|USD|EUR|GBP|tl)(?!\w)"
                    r"|[$€£₺]\s?\d{1,5}(?:[.,]\d{1,2})?|\d{1,5}[.,]\d{2}(?!\d|[.,]\d)"
                    r"(?:\s?(?:TL|₺|€|\$|£|USD|EUR|GBP|tl))?|\d{1,5}\s?(?:TL|₺|€|USD|EUR|GBP)\b)")
_CLOCK = re.compile(r"(?<!\w)(?<!\d[.:])(?:[01]?\d|2[0-3])[:.][0-5]\d(?!\w|[.:]\d)")
_PHONE = re.compile(r"(?<![\w+])\+?\d[\d ()-]{8,}\d(?!\w)")


def price_digits(text: str) -> set[str]:
    return {re.sub(r"[^\d]", "", price).lstrip("0") or "0" for price in _PRICE.findall(text)}


def _figures(text: str) -> set[str]:
    found = price_digits(text)
    for pattern in (_CLOCK, _PHONE):
        for match in pattern.findall(text):
            found.add(re.sub(r"[^\d]", "", match).lstrip("0") or "0")
    return found


def invented_facts(new_text: str, known: str) -> list[str]:
    """Prices, times and phone numbers in text a run added that appear nowhere the owner gave facts.

    `known` is everything the owner said (the task, the saved interview answers) plus the page before the run.
    Figures are compared by their digits, so "7,50 TL" matches "7.50".
    """
    allowed = _figures(known)
    shown = []
    for pattern in (_PRICE, _CLOCK, _PHONE):
        for match in pattern.findall(new_text):
            if (re.sub(r"[^\d]", "", match).lstrip("0") or "0") not in allowed and match.strip() not in shown:
                shown.append(match.strip())
    return shown


def concepts(chat: Callable[[list[dict[str, Any]]], str], task: str, trends: str | None = None,
             facts: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Three art directions from the cloud model; raises ValueError when none is usable."""
    reply = chat([{"role": "system", "content": CONCEPT_SYSTEM},
                  {"role": "user", "content": CONCEPT_PROMPT.format(task=task[:1500], facts=facts_text(facts),
                                                                    trends=(trends or trends_text())[:8000])}])
    found = [item for item in _json_object(reply).get("concepts", []) if valid_concept(item)]
    if not found:
        raise ValueError("the model proposed no usable art direction")
    return found[:3]


def brief(concept: dict[str, Any], facts: dict[str, str] | None = None) -> str:
    """The chosen direction, as the builder's instructions; it ends with the DESIGN.md hand-over."""
    palette, fonts = concept["palette"], concept["fonts"]
    lines = [facts_text(facts).strip()] if facts_text(facts) else []
    lines += [
        f"ART DIRECTION · {concept['name']} (chosen by the user; follow it exactly)",
        f"Mood: {concept['mood']}",
        "Palette: " + ", ".join(f"{key} {value}" for key, value in palette.items()),
        f"Fonts (Google Fonts, display=swap): display {fonts['display']}, text {fonts['text']}",
        f"Layout signature: {concept['layout']}",
        f"Signature moment: {concept['signature']}",
    ]
    if concept.get("sections"):
        lines.append("Sections: " + " → ".join(str(s) for s in concept["sections"]))
    lines += [
        "Standard: current, award-level work (see the trends reference), not a template. Type is the hero; use the "
        "palette with intent; add one tactile surface; restrained scroll-driven motion with prefers-reduced-motion; "
        "inline SVG instead of stock images; accessible contrast and focus.",
        "Content: use the owner's facts above as written. Where the user gave no facts, write natural sample copy "
        "that reads finished. Do not invent "
        "prices, hours, an address, statistics or reviews; leave them out or show them once as labelled examples, "
        "with one small 'Sample content, replace before publishing' note. Never 'Placeholder:' text, '00' numbers "
        "or '00:00' hours.",
        "Put every colour, font, spacing step and radius in :root custom properties and use only those.",
        "Finish by writing DESIGN.md: the direction name and mood, the tokens (names and values), the type scale, "
        "layout rules, the signature moment and how it works, then '## Components': for each reusable component "
        "(section heading with its accent, card, list or price row, button, note) the exact HTML as used on the page, "
        "in a ```html block of at most six lines, so a small model can copy it, and '## Adding a section': the exact "
        "HTML skeleton of a section with its heading classes. Keep it under 5,000 characters.",
    ]
    return "\n".join(lines)


def components(design_text: str) -> str:
    """The '## Components' and '## Adding a section' parts of DESIGN.md: the snippets a local model should copy."""
    parts = re.split(r"(?m)^(?=## )", str(design_text))
    keep = [part.strip() for part in parts if re.match(r"## (?:Components|Adding a section)\b", part, re.I)]
    return "\n\n".join(keep)[:3500]


def describe(concept: dict[str, Any]) -> str:
    return f"{concept['mood']} · {concept['fonts']['display']} + {concept['fonts']['text']} · {concept['signature']}"


PREVIEW = Path(".modai") / "design" / "directions.html"


def _escape(value: Any) -> str:
    import html
    return html.escape(str(value), quote=True)


def preview_html(options: list[dict[str, Any]], title: str = "") -> str:
    """One page that shows each art direction as a small hero in its own palette and fonts, to choose by sight.

    The text in each card comes from the directions themselves (and the business name, if known); nothing is
    fetched but the Google Fonts the directions name.
    """
    families = sorted({concept["fonts"][key] for concept in options for key in ("display", "text")})
    font_link = ("https://fonts.googleapis.com/css2?" + "&".join(
        "family=" + re.sub(r"\s+", "+", family.strip()) + ":ital,wght@0,400;0,700;1,400" for family in families)
        + "&display=swap")
    name = _escape(title or "Your site")
    cards = []
    for number, concept in enumerate(options, 1):
        palette, fonts = concept["palette"], concept["fonts"]
        bg, ink, accent = palette.get("bg", "#ffffff"), palette.get("ink", "#111111"), palette.get("accent", "#333333")
        surface, accent2 = palette.get("surface", bg), palette.get("accent2", accent)
        swatches = "".join(f'<span class="sw" style="background:{_escape(value)}" title="{_escape(key)} {_escape(value)}">'
                           f'</span>' for key, value in palette.items() if _HEX.match(str(value)))
        sections = " → ".join(_escape(item) for item in (concept.get("sections") or [])[:6])
        cards.append(f"""
<article class="card" style="--bg:{_escape(bg)};--ink:{_escape(ink)};--accent:{_escape(accent)};--surface:{_escape(surface)};
  --accent2:{_escape(accent2)};--display:'{_escape(fonts['display'])}';--text:'{_escape(fonts['text'])}'">
  <p class="num">{number}</p>
  <h2 class="name">{_escape(concept['name'])}</h2>
  <div class="hero">
    <p class="biz">{name}</p>
    <p class="mood">{_escape(concept['mood'])}</p>
    <a class="btn">Visit us</a>
  </div>
  <div class="swatches">{swatches}</div>
  <p class="fonts">{_escape(fonts['display'])} + {_escape(fonts['text'])}</p>
  <dl><dt>Layout</dt><dd>{_escape(concept['layout'])}</dd>
      <dt>Signature moment</dt><dd>{_escape(concept['signature'])}</dd>
      {f'<dt>Sections</dt><dd>{sections}</dd>' if sections else ''}</dl>
</article>""")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} · three art directions</title>
<link rel="stylesheet" href="{_escape(font_link)}">
<style>
*{{box-sizing:border-box}} body{{margin:0;font:15px/1.5 system-ui,sans-serif;background:#f4f2ee;color:#1d1d1d}}
header{{padding:28px 32px 8px}} header h1{{margin:0;font-size:20px}} header p{{margin:4px 0 0;color:#555}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:20px;padding:20px 32px 40px}}
.card{{background:var(--bg);color:var(--ink);border-radius:14px;padding:22px;font-family:var(--text),serif;
  box-shadow:0 1px 2px rgba(0,0,0,.08),0 8px 24px rgba(0,0,0,.06)}}
.num{{margin:0;font:600 12px/1 system-ui;letter-spacing:.12em;color:var(--accent)}}
.name{{margin:6px 0 14px;font:700 15px/1.2 system-ui;text-transform:uppercase;letter-spacing:.08em}}
.hero{{background:var(--surface);border-radius:10px;padding:26px 20px;margin-bottom:14px}}
.biz{{margin:0;font-family:var(--display),serif;font-size:clamp(34px,4vw,48px);line-height:1;font-weight:700}}
.mood{{margin:12px 0 16px;font-size:15px}}
.btn{{display:inline-block;background:var(--accent);color:var(--bg);padding:9px 16px;border-radius:999px;
  font:600 13px/1 system-ui}}
.swatches{{display:flex;gap:6px;margin-bottom:8px}} .sw{{width:28px;height:28px;border-radius:50%;
  border:1px solid rgba(0,0,0,.15)}}
.fonts{{margin:0 0 10px;font:600 13px system-ui}} dl{{margin:0;font-size:13px}} dt{{font:600 11px system-ui;
  text-transform:uppercase;letter-spacing:.08em;margin-top:8px;color:var(--accent)}} dd{{margin:2px 0 0}}
</style></head>
<body><header><h1>{name} · three art directions</h1>
<p>Pick one in the terminal (1, 2 or 3). MODAI made this page from the directions; nothing here is final copy.</p></header>
<main>{''.join(cards)}</main></body></html>
"""


def write_preview(workspace: Path, options: list[dict[str, Any]], title: str = "") -> Path:
    target = Path(workspace) / PREVIEW
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(preview_html(options, title), encoding="utf-8")
    return target


_BUSINESS = re.compile(r"\b(?:for|called|named)\s+(?:my\s+[\w\s]{1,40}?,\s*)?([A-Z][\w'’&-]*(?:\s+[A-Z][\w'’&-]*){0,3})")


def business_name(task: str) -> str:
    """"make me a website for my bakery, Sunrise Bakery" → "Sunrise Bakery"; "" when no proper name is given."""
    match = _BUSINESS.search(str(task))
    return match.group(1).strip() if match else ""


# ----------------------------------------------------------------------------------------------- /design trends --

TRENDS_SYSTEM = (
    "You maintain a design reference for a coding agent. Use only the sources given; cite them. Keep it practical: "
    "what current award-level sites do, what now looks dated, and CSS recipes that work in a static page. Markdown.")

TRENDS_PROMPT = """Today is {today}. Rewrite the trends reference below from these sources. Keep its structure:
front matter with `updated: {today}` and a `sources:` list of the URLs you used, then "What award-level sites do
now", "What now looks dated", "Recipes that work in a static page" (keep working recipes, add new ones only when a
source supports them) and the fonts line. Under 9,000 characters.

Current reference:
{current}

Sources:
{sources}"""


def refresh_trends(chat: Callable[[list[dict[str, Any]]], str], gather: Callable[..., list[Any]],
                   today: date | None = None, target: Path | None = None) -> tuple[Path, list[str]]:
    """Search current sources, let the cloud model rewrite the reference with citations, save the user's copy."""
    today = today or date.today()
    month = today.strftime("%B %Y")
    sources = []
    for query in (f"web design trends {month}", f"award winning website design {month} typography layout",
                  f"new CSS features {today.year} browser support"):
        try:
            sources += gather(query, pages=2, budget=6000)
        except Exception:  # one empty search must not lose the others
            continue
    unique = list({source.url: source for source in sources}.values())
    if len(unique) < 2:
        raise ValueError("too few readable sources to refresh the trends")
    material = "\n\n".join(f"[{i}] {s.title} · {s.url}\n{s.text[:2500]}" for i, s in enumerate(unique[:8], 1))
    text = chat([{"role": "system", "content": TRENDS_SYSTEM},
                 {"role": "user", "content": TRENDS_PROMPT.format(today=today.isoformat(), current=trends_text(),
                                                                  sources=material)}])
    text = text.strip().removeprefix("```markdown").removeprefix("```").removesuffix("```").strip()
    if f"updated: {today.isoformat()}" not in text or "http" not in text:
        raise ValueError("the rewritten reference lacks its date or sources; nothing was saved")
    target = target or USER_TRENDS
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text + "\n", encoding="utf-8")
    return target, [s.url for s in unique[:8]]


# ------------------------------------------------------------------------------------------- visual baseline --

BASELINE = Path(".modai") / "design" / "baseline.json"
SNAPSHOT = Path(".modai") / "browser" / "styles.json"
_RESTYLE = re.compile(r"\b(?:restyle|redesign|re-?theme|new look|change (?:the )?(?:colou?rs?|fonts?|style|look|palette|"
                      r"typography)|make (?:it|the \w+) (?:bigger|smaller|bolder|darker|lighter)|yeniden tasarla|"
                      r"renk\w*|yazı tipi\w*|görünüm\w*)\b", re.I)


def approve_baseline(workspace: Path) -> bool:
    """After a run that passed every check, its page look becomes the reference for later edits (design systems only)."""
    workspace = Path(workspace)
    snapshot, target = workspace / SNAPSHOT, workspace / BASELINE
    if not (workspace / "DESIGN.md").is_file() or not snapshot.is_file():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(snapshot.read_text(encoding="utf-8"), encoding="utf-8")
    return True


def style_drift(workspace: Path, task: str) -> list[str]:
    """Existing elements whose look changed against the approved baseline, unless the task asks for a new look.

    The point is a later edit, often by a small local model, that adds a section and quietly restyles the rest.
    """
    workspace = Path(workspace)
    baseline, current = workspace / BASELINE, workspace / SNAPSHOT
    if _RESTYLE.search(task) or not baseline.is_file() or not current.is_file():
        return []
    try:
        before = json.loads(baseline.read_text(encoding="utf-8"))
        now = json.loads(current.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    drift = []
    for key, old in before.items():
        new = now.get(key)
        if not isinstance(old, dict) or not isinstance(new, dict):
            continue
        changed = [f"{field} {old[field]} → {new.get(field)}" for field in old if new.get(field) != old[field]]
        if changed:
            drift.append(f"{key.rsplit(':', 1)[0]} ({'; '.join(changed[:2])})")
    return drift
