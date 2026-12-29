from __future__ import annotations

import json
import os
import re
from html import unescape
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from modai.core.contracts import acceptance_contract, infer_contract
from modai.security import sensitive_path
from .python_checks import inspect_python
from .test_plan import discover_commands
from .pytest_policy import pytest_seconds


@dataclass(slots=True)
class CheckResult:
    name: str
    verdict: str
    errors: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class VerificationReport:
    verdict: str
    checks: list[CheckResult]
    sequence: int
    changed_paths: list[str]

    @property
    def errors(self) -> list[str]:
        return [f"{check.name}: {error}" for check in self.checks for error in check.errors]

    def as_dict(self) -> dict[str, Any]:
        return {"verdict": self.verdict, "sequence": self.sequence,
                "changed_paths": self.changed_paths,
                "checks": [{"name": item.name, "verdict": item.verdict,
                            "errors": item.errors, "details": item.details} for item in self.checks]}


def is_static_site_task(task: str, workspace: Path) -> bool:
    folded = task.casefold()
    return (workspace / "index.html").exists() or any(marker in folded for marker in (
        "landing page", "landpage", "website", "web site", "web sitesi", "index.html",
        "html", "responsive", "statik site", "web sayfası",
    ))


def requires_artifact_change(task: str) -> bool:
    folded = task.casefold()
    # Observed (qwen2.5-coder 7B): "add a This week's specials section to index.html" ended "completed" with no file
    # changed; "add" was not a change verb here.
    return any(marker in folded for marker in (
        "create", "build", "implement", "fix", "repair", "edit", "write", "refactor", "migrate",
        "oluştur", "yap", "uygula", "düzelt", "onar", "yaz", "geliştir", "ekle", "kaldır",
        "code", "kod", "landing", "website", "uygulama",
    )) or bool(re.search(r"\b(?:add|insert|append|remove|delete|replace|rename|update|change|move|put|style|restyle)\b"
                         r"[^.?!]*\b[\w./-]+\.(?:html?|css|js|mjs|ts|tsx|jsx|py|md|json|txt)\b", folded))


_PAGE = r"`?([\w./-]+\.html?)`?"
_TO_PAGE = re.compile(r"\b(?:add|put|insert|place|append|include|change|update|edit|modify|fix|move|remove|delete)\b"
                      r"[^.?!\n]*?\b(?:to|in|into|inside|on|from)\s+(?:the\s+)?" + _PAGE, re.I)
_PAGE_TR = re.compile(_PAGE + r"(?:['’]?(?:y?[ae]|n?[dt][ae]|n[ae])\w*|\s+(?:dosyas|sayfas)\w*)\b[^.?!\n]*?"
                      r"\b(?:ekle|koy|yerleştir|değiştir|güncelle|düzelt|kaldır|sil|taşı)", re.I)
_SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".modai", ".run", "dist", ".next"}


def target_pages(task: str) -> list[str]:
    """Pages the task asks to change: "add a toggle to index.html", "index.html'e bir düğme ekle"."""
    found = [match.group(1) for pattern in (_TO_PAGE, _PAGE_TR) for match in pattern.finditer(str(task))]
    return list(dict.fromkeys(path.lstrip("./") for path in found))


_ADDS = re.compile(r"\b(?:add|insert|append|include|put|ekle|koy|yerleştir)\w*", re.I)
_TAKES = re.compile(r"\b(?:remove|delete|replace|rewrite|redesign|rename|move|drop|clear|instead|kaldır|sil|"
                    r"değiştir|yerine|taşı|baştan|sıfırdan|temizle)\w*", re.I)
_CONTROL = re.compile(r"\b(?:button|toggle|switch|düğme|buton|anahtar)\w*", re.I)
_HIDDEN = re.compile(r"<(script|style|template)\b.*?</\1>|<!--.*?-->", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")


def _visible(html: str) -> list[str]:
    parts = (" ".join(part.split()) for part in _TAG.split(_HIDDEN.sub(" ", html)))
    return [part for part in parts if len(re.findall(r"[^\W\d_]", part)) >= 3]


def _new_dead_buttons(page: str, original: str, scripts: str) -> list[str]:
    """Buttons this run added that no script refers to (by id or class) and no onclick or form handles."""
    dead = []
    for match in re.finditer(r"<button\b([^>]*)>", page, re.I):
        attrs = match.group(1)
        ident = re.search(r"\bid\s*=\s*[\"']?([\w-]+)", attrs)
        classes = (re.search(r"\bclass\s*=\s*[\"']([^\"']+)", attrs) or [None, ""])[1].split()
        names = ([ident.group(1)] if ident else []) + classes
        label = f"#{ident.group(1)}" if ident else (f".{classes[0]}" if classes else "<button>")
        if (re.search(r"\bonclick\s*=|\btype\s*=\s*[\"']?submit", attrs, re.I)
                or any(name and name in original for name in names) or match.group(0) in original
                or "<form" in page[:match.start()].lower() and "</form>" not in page[:match.start()].lower()
                or any(name and re.search(r"\b" + re.escape(name) + r"\b", scripts) for name in names)):
            continue
        dead.append(label)
    return dead


_PLACEHOLDER_ONLY = re.compile(
    r"<(section|div|ul|ol|main|article|form|aside|footer|header)\b([^>]*)>\s*"
    r"<!--\s*((?:(?!-->).){0,200}?(?:will be|to be|goes? here|go here|placeholder|todo|coming soon|lorem)"
    r"(?:(?!-->).){0,200}?)\s*-->\s*</\1>", re.I | re.S)


def crude_placeholders(page: str) -> list[str]:
    """Labels for the unfinished-looking text a page shows: placeholder labels, 00 figures, "goes here" notes.

    Observed (Claude, "make me a website for my bakery" with no facts given): "Placeholder: …" on every card, "00"
    statistics, "00:00" hours, and in later runs "Map goes here" and "Your street and number".
    """
    if not page:
        return []
    shown = " ".join(" ".join(part.split()) for part in _TAG.split(_HIDDEN.sub(" ", page)))
    return [label for label, found in (
        ("“Placeholder” labels", len(re.findall(r"\bplaceholder\b", shown, re.I)) >= 2),
        ("“00:00” times", bool(re.search(r"\b00[:.]00\b", shown))),
        ("“00” figures", len(re.findall(r"(?<![\w.,:])00(?![\w.,:])", shown)) >= 2),
        # Observed (qwen2.5-coder 7B): "Note to self — Replace with actual notes." under a new section.
        ("“… goes here” notes", bool(re.search(r"\b(?:goes|go|will go) here\b|\badd your [^.]{0,50}? here\b|"
                                               r"\blorem ipsum\b|\byour (?:street|town|city|address)\b|"
                                               r"\breplace (?:this |it )?with (?:actual|real|your)\b|"
                                               r"\b(?:goes|go) in this (?:space|box|spot|pull quote|section)\b|"
                                               r"\b(?:to be|will be) (?:added|written|replaced)\b", shown, re.I))),
        # Observed (qwen2.5-coder 7B): a second "Sample content" note, as a big card, under the page's own note.
        ("repeated “Sample content” notes", len(re.findall(r"\bsample content\b", shown, re.I)) >= 2),
    ) if found]


def placeholder_sections(page: str, scripts: str) -> list[str]:
    """Elements whose only content is a note that content will come later, and that no script fills.

    Observed (qwen2.5-coder 7B, the bakery brief): four sections were "<!-- Bread items will be added here -->" and
    alike, yet requirement coverage passed; Gemma 4 once left "<main><!-- Content will go here --></main>".
    """
    found = []
    for match in _PLACEHOLDER_ONLY.finditer(page):
        tag, attrs, note = match.group(1).lower(), match.group(2), " ".join(match.group(3).split())
        names = re.findall(r"""\b(?:id|class)\s*=\s*["']([^"']+)["']""", attrs)
        words = [word for value in names for word in value.split()]
        if any(re.search(r"\b" + re.escape(word) + r"\b", scripts) for word in words):
            continue  # a script fills it at run time
        label = tag + "".join(("#" if f'id="{w}"' in attrs or f"id='{w}'" in attrs else ".") + w for w in words[:2])
        found.append(f"{label} (“{note[:60]}”)")
    return found


_COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab)\([^)]*\)")
_FONT_FAMILY = re.compile(r"font-family\s*:\s*([^;}{]+)", re.I)
_GENERIC_FONTS = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-serif", "ui-sans-serif",
                  "ui-monospace", "inherit", "initial", "unset", "-apple-system", "blinkmacsystemfont", "segoe ui",
                  "roboto", "helvetica", "helvetica neue", "arial", "georgia", "times new roman", "var"}


def _colours(text: str) -> set[str]:
    found = set()
    for value in _COLOUR.findall(text):
        value = re.sub(r"\s+", "", value.lower())
        if value in {"#fff", "#ffffff", "#000", "#000000"} or re.match(r"rgba?\((0,0,0|255,255,255)[,/]", value):
            continue  # pure neutrals and their shadows are not brand colours
        found.add(value)
    return found


def _fonts(text: str) -> set[str]:
    names = set()
    for declaration in _FONT_FAMILY.findall(text):
        for name in declaration.split(","):
            name = name.strip().strip("'\"").lower()
            if name and not name.startswith("var(") and name not in _GENERIC_FONTS:
                names.add(name)
    return names


_H2 = re.compile(r"<h2\b([^>]*)>(.*?)</h2>", re.I | re.S)
_ACCENTS = ("em", "i", "mark", "strong", "span")


def heading_style(page: str) -> tuple[set[str], str]:
    """The classes every section heading shares and the inline accent tag every one of them uses, if any.

    Needs at least two headings: one heading is not yet a pattern.
    """
    headings = _H2.findall(page or "")
    if len(headings) < 2:
        return set(), ""
    classes = [set(re.findall(r"""class\s*=\s*["']([^"']*)["']""", attrs, re.I)[0].split())
               if re.search(r"""class\s*=\s*["']""", attrs, re.I) else set() for attrs, _ in headings]
    common = set.intersection(*classes) if classes else set()
    def accented(tag: str, inner: str) -> bool:  # a word set apart, not a wrapper around the whole heading
        found = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", inner, re.I | re.S)
        whole = " ".join(_TAG.sub(" ", inner).split())
        return bool(found) and 0 < len(" ".join(_TAG.sub(" ", found.group(1)).split())) < len(whole)
    tag = next((tag for tag in _ACCENTS if all(accented(tag, inner) for _, inner in headings)), "")
    if not tag:
        return common, ""
    # The accent as the page writes it, class included (<span class="out">), when every heading writes it the same.
    opening = {re.search(rf"<{tag}\b[^>]*>", inner, re.I).group(0) for _, inner in headings}
    return common, opening.pop() if len(opening) == 1 else f"<{tag}>"


def _tag_name(opening: str) -> str:
    return re.match(r"<(\w+)", opening).group(1)


def heading_mismatches(page: str, before: str) -> list[str]:
    """New section headings that do not look like the page's own: a missing shared class or the missing accent.

    Observed (qwen2.5-coder 7B on the "Morning Paper" site): every heading set one word in <em> ("Today's
    <em>bakes</em>"); the added "This week's specials" heading had the right class but no accent, so it looked plainer.
    """
    common, accent = heading_style(before)
    if not (common or accent):
        return []
    old = {" ".join(_TAG.sub(" ", inner).split()) for _, inner in _H2.findall(before)}
    problems = []
    for attrs, inner in _H2.findall(page):
        text = " ".join(_TAG.sub(" ", inner).split())
        if text in old:
            continue
        found = re.search(r"""class\s*=\s*["']([^"']*)["']""", attrs, re.I)
        missing = sorted(common - set(found.group(1).split() if found else []))
        if missing:
            problems.append(f"the heading “{text[:50]}” lacks the class {' '.join(missing)} that every other section "
                            "heading uses")
        elif accent and not re.search(rf"<{_tag_name(accent)}\b", inner, re.I):
            close = f"</{_tag_name(accent)}>"
            problems.append(f"every other section heading sets one word in {accent}…{close}; the heading "
                            f"“{text[:50]}” does not (for example: {text.rsplit(' ', 1)[0]} {accent}"
                            f"{text.rsplit(' ', 1)[-1]}{close})")
    return problems


def design_system(workspace: Path, changed_paths, originals=None) -> CheckResult | None:
    """Edits to a site with a DESIGN.md stay on its tokens: no new colours or fonts outside the system.

    The site's design system is written when it is built (often by a cloud model); later edits, often by a small
    local model, must not drift from it. A run that writes DESIGN.md itself is defining the system and is exempt.
    """
    workspace, originals = Path(workspace), originals or {}
    system = workspace / "DESIGN.md"
    changed = [str(path) for path in changed_paths]
    styled = [path for path in changed if path.lower().endswith((".css", ".html", ".htm")) and (workspace / path).is_file()]
    if not system.is_file() or "DESIGN.md" in changed or not styled:
        return None
    known_text = system.read_text(encoding="utf-8", errors="replace")
    known_colours, known_lower = _colours(known_text), known_text.lower()
    errors = []
    for path in styled:
        before = originals.get(path)
        before_text = before.decode("utf-8", errors="replace") if isinstance(before, bytes) else ""
        now = (workspace / path).read_text(encoding="utf-8", errors="replace")
        colours = sorted(_colours(now) - _colours(before_text) - known_colours)
        fonts = sorted(name for name in _fonts(now) - _fonts(before_text) if name not in known_lower)
        if colours:
            errors.append(f"{path} adds colours outside the design system in DESIGN.md: {', '.join(colours[:6])}. "
                          "Use the existing tokens, for example var(--accent), instead.")
        if fonts:
            errors.append(f"{path} adds fonts outside the design system in DESIGN.md: {', '.join(fonts[:4])}. "
                          "Use the font tokens from :root.")
        if path.lower().endswith((".html", ".htm")) and before_text:
            for problem in heading_mismatches(now, before_text)[:3]:
                errors.append(f"{path}: {problem}. Copy the page's own heading pattern.")
    return CheckResult("design_system", "FAIL" if errors else "PASS", errors, {"design": "DESIGN.md"})


def invented_figures(workspace: Path, page: str, before: str, task: str) -> list[str]:
    """Prices, times and phone numbers a run put on a designed site's page that the owner never gave.

    Only for sites MODAI designed (DESIGN.md or saved interview answers), whose rule is to use the owner's facts. A
    page that labels its examples with a 'Sample content' note is honest about them and passes.
    Observed (qwen2.5-coder 7B on the "Morning Paper" site): three made-up specials with prices on a page whose every
    other price came from the owner.
    """
    from modai import design
    workspace = Path(workspace)
    if not ((workspace / "DESIGN.md").is_file() or (workspace / design.FACTS).is_file()):
        return []
    def parts(html: str) -> list[str]:  # every text run, figures included (_visible keeps only wordy ones)
        return [part for part in (" ".join(p.split()) for p in _TAG.split(_HIDDEN.sub(" ", html))) if part]
    shown = " ".join(parts(page))
    if re.search(r"\bsample content\b|\bexample (?:prices|items|content)\b", shown, re.I):
        return []
    earlier = set(parts(before))
    added = " ".join(part for part in parts(page) if part not in earlier)
    known = "\n".join([task, *design.load_facts(workspace).values(), " ".join(earlier)])
    return design.invented_facts(added, known)


_FACT_STOP = {"the", "for", "and", "with", "from", "that", "this", "your", "their", "each", "only",
              "into", "about", "some", "very", "usd", "eur", "gbp"}


def unused_facts(page: str, before: str, task: str) -> list[str]:
    """The owner's facts in the task ("Facts from the owner: …") that the part a run added does not show.

    Observed (qwen2.5-coder 7B, "add a Recent projects section … with three projects" and the owner's three projects):
    the new section copied the page's existing project cards under a new heading and counted as done.
    """
    from modai.design import price_digits
    found = re.search(r"Facts from the owner:\s*(.+)", task, re.S)
    if not found:
        return []
    text = found.group(1).strip()
    items = [item.strip() for item in re.split(r";|\n", text) if item.strip()]
    if len(items) == 1:
        items = [item.strip() for item in re.split(r",(?!\d)(?![^(]*\))", text) if item.strip()]

    def parts(html: str) -> list[str]:
        return [part for part in (" ".join(p.split()) for p in _TAG.split(_HIDDEN.sub(" ", html))) if part]
    def terms(text):
        return set(re.findall(r"[^\W\d_]{3,}", unescape(text).casefold())) - _FACT_STOP

    earlier = set(parts(before))
    added = terms(" ".join(part for part in parts(page) if part not in earlier))
    # A price may come before the title or in a nested span. Keep each list
    # item, article or table row together so a neighbour cannot supply its price.
    cards = []
    for block in re.split(r"</?(?:li|article|tr|section)\b[^>]*>", _HIDDEN.sub(" ", page), flags=re.I):
        shown = parts(block)
        prices = price_digits(unescape(" ".join(shown)))
        if prices:
            cards.append((terms(" ".join(p for p in shown if p not in earlier)), prices))
    missing = []
    for item in items:
        words = terms(item)
        required = min(2, len(words))
        prices = price_digits(item)
        if len(words & added) < required or (prices and not any(
                prices <= amounts and len(words & names) >= required for names, amounts in cards)):
            missing.append(item[:60])
    return missing


_NODE = re.compile(r"""^#!.*\bnode\b|\brequire\(\s*["'](?:node:)?(?:fs|path|vm|assert|child_process|os|util|url)["']\s*\)"""
                   r"""|\bfrom\s+["'](?:node:\w+|fs|path|vm|assert)["']|\bprocess\.(?:exit|argv)\b""")


def runs_in_node(script: str) -> bool:
    """A helper for the command line, which no page can load.

    Observed (Qwen4 35B 4-bit, two single-page apps): the model wrote check.js to test the page with node. This
    check then told it to load check.js in the page, where it failed with "require is not defined".
    """
    code = re.sub(r"/\*.*?\*/|^\s*//[^\n]*", "", script, flags=re.S | re.M)
    if not code.strip():
        return True  # Only comments: nothing a page could load.
    prints_only = "console.log(" in code and not re.search(
        r"\b(?:document|window|globalThis|addEventListener|localStorage|export|customElements|self)\b", code)
    return prints_only or bool(_NODE.search(script))


def page_wiring(workspace: Path, changed_paths, task: str, originals=None) -> CheckResult | None:
    """A static-site change must reach the page: the named page changes, and a new script or stylesheet is loaded.

    Observed (Gemma 4 E2B, "add a dark mode toggle button to index.html"): the full-page write was refused for
    dropping the menu, the model then wrote app.js and styles.css only and declared the toggle done. No page
    loaded app.js and index.html had no button; every other check passed.
    """
    workspace = Path(workspace)
    changed = [str(path) for path in changed_paths]
    targets = [path for path in target_pages(task) if (workspace / path).is_file()]
    assets = [path for path in changed if path.lower().endswith((".js", ".mjs", ".css")) and (workspace / path).is_file()]
    originals = originals or {}
    edited = [path for path in changed if path.lower().endswith((".html", ".htm"))
              and isinstance(originals.get(path), bytes) and (workspace / path).is_file()]
    written = [path for path in changed if path.lower().endswith((".html", ".htm")) and (workspace / path).is_file()]
    if not changed or not (targets or assets or edited or written):
        return None
    errors = [f"{path} is unchanged, but the task asks to change it. Use edit on {path} for the requested change."
              for path in targets if path not in changed]
    texts = {}
    for file in sorted(workspace.rglob("*")):
        if len(texts) >= 200 or any(part in _SKIP_DIRS for part in file.relative_to(workspace).parts):
            continue
        if file.is_file() and file.suffix.lower() in (".html", ".htm", ".js", ".mjs", ".css") and file.stat().st_size < 1_000_000:
            texts[file.relative_to(workspace).as_posix()] = file.read_text(encoding="utf-8", errors="replace")
    pages = [path for path in texts if path.lower().endswith((".html", ".htm"))]
    for path in assets:
        name = Path(path).name
        if path.lower().endswith((".js", ".mjs")) and runs_in_node(texts.get(path, "")):
            continue
        if pages and not any(name in text for other, text in texts.items() if other != path):
            tag = (f'<script src="{path}"></script> before </body>' if not path.lower().endswith(".css")
                   else f'<link rel="stylesheet" href="{path}"> in <head>')
            page = (targets or pages)[0]
            errors.append(f"{path} is not loaded by any page. Use edit on {page} to add {tag}.")
    all_scripts = "\n".join(text for path, text in texts.items() if path.lower().endswith((".js", ".mjs")))
    for path in written:
        page = texts.get(path) or (workspace / path).read_text(encoding="utf-8", errors="replace")
        original = originals.get(path)
        before = original.decode("utf-8", errors="replace") if isinstance(original, bytes) else ""
        inline = "\n".join(re.findall(r"<script\b[^>]*>(.*?)</script>", page, re.S | re.I))
        # Only what this run introduced: a local edit is not blamed for placeholders the page already had.
        empty = [item for item in placeholder_sections(page, all_scripts + "\n" + inline)
                 if item not in placeholder_sections(before, all_scripts)]
        if empty:
            errors.append(f"{path} has sections that only promise content later: {', '.join(empty[:5])}. "
                          "Write their real content now.")
        # Observed (Claude, "make me a website for my bakery" with no facts given): "Placeholder: …" on every card,
        # "00" statistics and "00:00" opening hours. The page looked unfinished.
        crude = [label for label in crude_placeholders(page) if label not in crude_placeholders(before)]
        if crude:
            errors.append(f"{path} shows unfinished placeholder text ({', '.join(crude)}). Write natural sample copy, "
                          "leave out facts you cannot know, and label example facts once in a small 'Sample content' "
                          "note.")
        if before and _ADDS.search(task) and (unused := unused_facts(page, before, task)):
            errors.append(f"{path} does not show the owner's facts the task gives: {'; '.join(unused[:4])}. Put them "
                          "in the new part, as written; do not copy the page's existing items instead.")
        made_up = invented_figures(workspace, page, before, task)
        if made_up:
            errors.append(f"{path} shows prices, times or phone numbers nobody gave: {', '.join(made_up[:6])}. Use "
                          "only the owner's facts (the task and .modai/design/facts.json); leave the rest out, or "
                          "label them once in a small 'Sample content, replace before publishing' note.")
    # Observed (Gemma 4 E2B, "add a dark mode toggle button to index.html"): the edit replaced the page's
    # header, its h1 and tagline, with the button; and no script handled the button. Both passed every check.
    additive = bool(_ADDS.search(task)) and not _TAKES.search(task)
    scripts = "\n".join(text for path, text in texts.items() if path.lower().endswith((".js", ".mjs")))
    for path in edited:
        before = originals[path].decode("utf-8", errors="replace")
        page = texts.get(path) or (workspace / path).read_text(encoding="utf-8", errors="replace")
        if additive and " ".join(page.split()) == " ".join(before.split()):
            # Observed (qwen2.5-coder 7B, "add a Treatments section … with three treatments"): the model added the
            # section, then removed it again; only a line break was left, and the run counted as done.
            errors.append(f"{path} has nothing new: the task asks to add something, and the page is the same as "
                          "before apart from spacing. Add it with one edit before </main>.")
        if additive:
            now = " ".join(_visible(page))
            lost = [part for part in dict.fromkeys(_visible(before)) if part not in now]
            if lost:
                quoted = ", ".join(f"“{part[:60]}”" for part in lost[:4]) + (" …" if len(lost) > 4 else "")
                errors.append(f"{path} lost text the task did not ask to remove: {quoted}. Use edit on {path} to "
                              "put it back where it was, and add the new element next to it.")
        if _CONTROL.search(task):
            inline = "\n".join(re.findall(r"<script\b[^>]*>(.*?)</script>", page, re.S | re.I))
            for label in _new_dead_buttons(page, before, scripts + "\n" + inline):
                errors.append(f"The new button {label} in {path} does nothing yet: no script refers to it. Add the "
                              "script that handles its click, in a .js file the page loads with <script src>.")
    return CheckResult("page_wiring", "FAIL" if errors else "PASS", errors,
                       {"targets": targets, "assets": assets})


def project_snapshot(workspace: Path, limit: int = 160, *, task: str = "", profile: str = "guarded") -> str:
    ignored = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache",
               ".modai", ".benchmark_run", ".run", "dist", ".next"}
    targets = set(re.findall(r"[\w./-]+\.[\w]+", task.casefold()))
    terms = set(re.findall(r"\w{3,}", task.casefold()))
    ranked = []
    for root, dirs, files in os.walk(workspace):
        directory = Path(root)
        dirs[:] = sorted(d for d in dirs if d not in ignored and not (directory / d).is_symlink()
                         and not sensitive_path(directory / d, workspace, profile))
        for name in dirs + sorted(files):
            item = directory / name
            if item.is_symlink() or sensitive_path(item, workspace, profile):
                continue
            relative = item.relative_to(workspace).as_posix()
            explicit = relative.casefold() in targets or name.casefold() in targets
            matches = len(terms.intersection(re.findall(r"\w+", relative.casefold())))
            ranked.append((not explicit, -matches, relative + ("/" if item.is_dir() else "")))
        if len(ranked) >= 5000:
            break
    lines = [row[-1] for row in sorted(ranked)[:limit]]
    if len(ranked) > limit:
        lines.append("…")
    return "\n".join(lines)[:6000] or "(empty directory)"


def project_instructions(workspace: Path) -> str:
    blocks: list[str] = []
    for name in ("AGENTS.md", "MODAI.md", "DESIGN.md"):
        candidate = workspace / name
        if candidate.is_file():
            # DESIGN.md is the site's design system, written when the site was built; later edits stay on it. It
            # now carries copyable component snippets, hence the larger room.
            limit = 6000 if name == "DESIGN.md" else 12000
            blocks.append(f"## {name}\n{candidate.read_text(encoding='utf-8', errors='replace')[:limit]}")
    return "\n\n".join(blocks)


class ProjectVerifier:
    def __init__(self, workspace: Path, task: str, command_runner: Callable[[list[str], int], dict[str, Any]],
                 write_allowed: bool = True, allow_project_commands: bool = True, privacy_profile: str = 'guarded', *, full_suite=False) -> None:
        self.workspace = workspace
        self.task = task
        self.command_runner = command_runner
        self.write_allowed = write_allowed
        self.allow_project_commands = allow_project_commands
        self.privacy_profile = privacy_profile
        self.sequence = 0
        self.full_suite = full_suite
        self.pytest_deadline = None
        self.large_auto_suite = False
        self.originals: dict | None = None  # set by the harness: the files as they were before this run

    def _command_checks(self, *, pytest_node=None, priority=()) -> list[CheckResult]:
        commands = discover_commands(self.workspace, full=True) if self.full_suite else discover_commands(self.workspace)
        if commands and not self.allow_project_commands:
            return [CheckResult("project_commands", "FAIL", [
                "Project scripts/tests were not executed. Explicitly enable trust_project_commands "
                "for this workspace after reviewing them."
            ], {"discovered": [name for name, _ in commands[:4]]})]
        results: list[CheckResult] = []
        for name, command in commands:
            if name == "pytest" and not self.full_suite and priority:
                # These nodes can reject a candidate early, never certify delivery.
                args = [*command, "-x", *priority]
                try:
                    preflight = self.command_runner(args, pytest_seconds(self.pytest_deadline))
                except Exception as exc:
                    preflight = {"exit_code": None, "output": str(exc)}
                code = preflight.get("exit_code")
                if code not in (0, 4, 5):
                    error = preflight.get("output", "")[-4000:] or f"exit {code}"
                    results.append(CheckResult("pytest_impact", "FAIL", [error],
                                               {"nodes": list(priority), "exit_code": code}))
                    return results
                if code == 0:
                    results.append(CheckResult("pytest_impact", "PASS", [], {"nodes": list(priority)}))
                else:
                    # A guessed test identifier may not be collected by configured plugins.
                    # Require normal, unfiltered checks in that case.
                    pytest_node = None
            if name == "pytest" and pytest_node and not self.full_suite:
                command = [*command, pytest_node]
            try:
                timeout = 300
                if name == "pytest":
                    timeout = pytest_seconds(self.pytest_deadline,
                                             large=self.large_auto_suite and not pytest_node)
                result = self.command_runner(command, timeout)
                verdict = "PASS" if result.get("exit_code") == 0 else "FAIL"
                details = {"argv": command, "exit_code": result.get("exit_code"),
                           "output": result.get("output", "")[-4000:]}
                errors = [] if verdict == "PASS" else [details["output"] or f"exit {details['exit_code']}"]
            except Exception as exc:
                verdict, details, errors = "FAIL", {"argv": command}, [str(exc)]
            results.append(CheckResult(name, verdict, errors, details))
        return results

    @staticmethod
    def _static_checks(validate_static_site, validate_browser_quality) -> list[CheckResult]:
        checks = []
        for name, function in (("static_site", validate_static_site),
                               ("browser_quality", validate_browser_quality)):
            try:
                payload = json.loads(function("."))
                verdict = str(payload.get("verdict", "FAIL"))
                errors = [str(item) for item in payload.get("errors", [])]
                errors.extend(f"{view.get('name', 'viewport')}: {error}"
                              for view in payload.get("viewports", [])
                              for error in view.get("errors", [])
                              if not any(str(error) in existing for existing in errors))
                if verdict == "FAIL" and not errors:
                    errors = [f"{name} failed without diagnostic details; inspect validator output"]
                if verdict == "SKIP":
                    verdict, errors = "FAIL", ["required static-site evidence was skipped"]
            except Exception as exc:
                verdict, payload, errors = "FAIL", {}, [f"{type(exc).__name__}: {exc}"]
            checks.append(CheckResult(name, verdict, errors, payload))
        return checks

    def verify(self, changed_paths: list[str], *, pytest_node=None, priority=()) -> VerificationReport:
        self.sequence += 1
        contract = infer_contract(self.task, self.workspace)
        acceptance = acceptance_contract(self.task, self.workspace)
        missing = [path for path in contract.files if not (self.workspace / path).is_file()
                   or (self.workspace / path).stat().st_size == 0]
        checks = [CheckResult("artifact_contract", "FAIL" if missing else "PASS",
                              [f"required file is missing or empty: {path}" for path in missing],
                              contract.as_dict())] if contract.files else []
        if self.write_allowed and requires_artifact_change(self.task) and not changed_paths:
            checks.append(CheckResult('artifact_change', 'FAIL', ['No requested artifact was changed; existing files alone do not prove task completion']))
        if any(path.endswith(".py") for path in changed_paths):
            errors, warnings = inspect_python(self.workspace, changed_paths, self.privacy_profile)
            checks.append(CheckResult("python_quality", "FAIL" if errors else "PASS", errors,
                                      {"warnings": warnings}))
        if contract.files:
            extras = sorted(set(changed_paths) - set(contract.files))
            if extras:
                checks[0].details["warnings"] = ["Check scope of additional changes: " + ", ".join(extras[:10])]
        checks.extend(self._command_checks(pytest_node=pytest_node, priority=priority))
        if is_static_site_task(self.task, self.workspace):
            import runtime_context
            from tools.browser_gate import validate_browser_quality
            from tools.static_site import validate_static_site
            # The validators read the current workspace. Point it here only for them: when MODAI replays the
            # checks on a temporary copy, the session must not be left working in that (deleted) copy.
            token = runtime_context._workspace_context.set(Path(self.workspace).resolve())
            try:
                checks.extend(self._static_checks(validate_static_site, validate_browser_quality))
            finally:
                runtime_context._workspace_context.reset(token)
            wiring = page_wiring(self.workspace, changed_paths, self.task, self.originals)
            if wiring is not None and wiring.errors:  # shown only when something is not wired
                checks.append(wiring)
            system = design_system(self.workspace, changed_paths, self.originals)
            if system is not None:
                checks.append(system)
            from modai.design import style_drift
            drift = style_drift(self.workspace, self.task)
            if drift:
                checks.append(CheckResult("style_drift", "FAIL", [
                    f"The change altered how existing parts of the page look: {', '.join(drift[:5])}. Keep existing "
                    "elements as they were and change only what the task asks; the approved look is in "
                    ".modai/design/baseline.json."], {"drift": drift[:20]}))
        # A bare "responsive/index.html" request already has the historical
        # browser/asset gates. Add this narrower gate when concrete feature
        # requirements or an explicit local acceptance source exist.
        targeted = any(item.source == "README.md" or item.id not in {"responsive", "index_html"}
                       for item in acceptance.requirements)
        if targeted and contract.static_site:
            from .requirements import evaluate_requirements
            coverage = evaluate_requirements(self.workspace, acceptance)
            checks.append(CheckResult("requirement_coverage", coverage["verdict"],
                                      coverage["errors"], coverage))
            checks.append(CheckResult("visual_design", "UNAVAILABLE", [], {
                "reason": "No independent screenshot aesthetics review has been performed; browser runtime is not visual-design certification"
            }))
        verdict = "PASS" if checks and all(item.verdict == "PASS" or
            (item.name == "visual_design" and item.verdict == "UNAVAILABLE") for item in checks) else "FAIL"
        if not checks:
            if not self.write_allowed or not requires_artifact_change(self.task):
                checks.append(CheckResult("read_only_analysis", "PASS"))
            else:
                checks.append(CheckResult("artifact_change", "PASS" if changed_paths else "FAIL",
                                          [] if changed_paths else ["no artifact was changed"]))
            verdict = checks[0].verdict
        return VerificationReport(verdict, checks, self.sequence, sorted(changed_paths))
