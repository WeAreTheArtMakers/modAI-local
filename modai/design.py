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
        "each component with its class names, layout rules, the signature moment and how it works, and an "
        "'Adding a section' recipe: the exact HTML skeleton of a section with its heading classes, to copy. Keep it "
        "under 3,500 characters.",
    ]
    return "\n".join(lines)


def describe(concept: dict[str, Any]) -> str:
    return f"{concept['mood']} · {concept['fonts']['display']} + {concept['fonts']['text']} · {concept['signature']}"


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
