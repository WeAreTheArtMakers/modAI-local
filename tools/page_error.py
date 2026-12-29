"""Say where in the project a script error of a page happened, not only what it was.

Observed (Qwen4 35B 4-bit, a puzzle game): the page check said "Maximum call stack size exceeded" and
nothing else. The model read its 180 lines about 30 times and never found line 171,
`window.loadLevel=function(text){loadLevel(text,true);}`.

Two sources are needed. For endless recursion the debugging channel and Playwright's error have no stack,
only the page's own error event has. For a syntax error the script never runs, so only the channel has it.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

SHOWN = 160
REPORT = """addEventListener('error', e => { try {
  if (e.error && e.error.stack) window.__modaiPageError(String(e.error.stack).slice(0, 4000));
} catch (_) {} }, true)"""


def _source(url: str, line: int, root: Path) -> tuple[str, list[str]] | None:
    """The project file behind a page address and its lines; None for anything outside the project."""
    path = unquote(urlsplit(url).path)
    root = root.resolve()
    for candidate in (Path(path), root / path.lstrip("/")):
        try:
            file = candidate.resolve()
            if file.is_file() and file.is_relative_to(root):
                lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
                return (file.relative_to(root).as_posix(), lines) if 0 < line <= len(lines) else None
        except (OSError, ValueError):
            continue
    return None


def locate(details: dict[str, Any], root: Path) -> str:
    """" at index.html:171: `code`" for the exceptionDetails of the browser, or an empty text."""
    frames = [(f.get("url", ""), f.get("lineNumber", -1) + 1)
              for f in (details.get("stackTrace") or {}).get("callFrames", [])]
    description = str((details.get("exception") or {}).get("description", ""))
    if not frames:
        frames = [(m[1], int(m[2])) for m in re.finditer(r"((?:https?|file)://[^\s()]+?):(\d+):\d+", description)]
    if not frames:
        frames = [(details.get("url", ""), details.get("lineNumber", -1) + 1)]
    for url, line in frames:
        found = _source(url, line, root)
        if not found:
            continue
        name, lines = found
        code = lines[line - 1].strip()
        text = f" at {name}:{line}: `{code[:SHOWN]}{'…' if len(code) > SHOWN else ''}`"
        if "Maximum call stack" in description:
            text += _loop(frames, name, lines, line, root)
        return text
    return ""


def _loop(frames: list, name: str, lines: list[str], line: int, root: Path) -> str:
    """The lines that call each other without end, and the usual reason when a global name was replaced."""
    ring = list(dict.fromkeys(number for url, number in frames
                              if (found := _source(url, number, root)) and found[0] == name))
    if len(ring) > 1:
        return f" (lines {', '.join(map(str, ring[:5]))} call each other without end)"
    text = " (this line calls itself without end)"
    given = re.search(r"\bwindow\.(\w+)\s*=(?!=)", lines[line - 1])
    if given and any(re.search(rf"\bfunction\s+{re.escape(given[1])}\s*\(", item) for item in lines):
        text += (f". window.{given[1]} replaces function {given[1]} of the same script, so the call inside it "
                 f"reaches itself. Give the inner function another name and use that name in every call")
    return text


def watch(page: Any, root: Path) -> list[str]:
    """Collect the script errors of a page, each with its place in the project when the browser knows it."""
    errors: list[str] = []
    places: list[tuple[str, str]] = []

    def place(words: str, where: str) -> None:
        if not where:
            return
        for index, item in enumerate(errors):
            if item in words:  # Not placed yet: a placed error has more text than the browser's words.
                errors[index] = item + where
                return
        if (words, where) not in places and not any(item.endswith(where) for item in errors):
            places.append((words, where))

    def thrown(event: dict[str, Any]) -> None:
        details = event.get("exceptionDetails") or {}
        words = str((details.get("exception") or {}).get("description") or details.get("text", ""))
        if "Maximum call stack" not in words:  # There the line is only the start of the script.
            place(words, locate(details, root))

    def reported(_source: Any, stack: str) -> None:
        place(str(stack), locate({"exception": {"description": str(stack)}}, root))

    def failed(exc: Any) -> None:
        message = str(exc).splitlines()[0][:200] if str(exc) else "unknown error"
        for index, (words, where) in enumerate(places):
            if message in words:
                places.pop(index)
                errors.append(message + where)
                return
        errors.append(message)

    page.on("pageerror", failed)
    page.expose_binding("__modaiPageError", reported)
    page.add_init_script(REPORT)
    try:
        session = page.context.new_cdp_session(page)
        session.on("Runtime.exceptionThrown", thrown)
        session.send("Runtime.enable")
    except Exception:  # Not Chromium: syntax errors are reported without a place.
        pass
    return errors
