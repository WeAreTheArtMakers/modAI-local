"""Check a generated single-file web app. Parsing only, no page code runs here."""
from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
import re
import subprocess
import tempfile

JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
STRICT = {"html", "head", "body", "main", "header", "footer", "section", "div", "form", "table", "ul", "ol",
          "script", "style", "button", "select", "dialog", "nav", "article", "canvas"}
WORDS = {"if", "for", "while", "switch", "return", "function", "new", "typeof", "catch", "void", "await", "delete",
         "alert", "confirm", "prompt", "print", "parseInt", "parseFloat", "Number", "String", "scrollTo", "open"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids, self.scripts, self.handlers, self.remote, self.problems = [], [], [], [], []
        self.tags, self.stack, self.text = set(), [], None

    def handle_starttag(self, tag, attrs):
        attrs = {k: v or "" for k, v in attrs}
        self.tags.add(tag)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag in STRICT and tag not in VOID:
            self.stack.append(tag)
        for name in ("src", "href", "poster"):
            if tag in ("script", "link", "img", "iframe", "source", "video", "audio") and name in attrs:
                if not attrs[name].startswith(("data:", "#", "blob:")):
                    self.remote.append(attrs[name][:120])
        self.handlers += [v for k, v in attrs.items() if k.startswith("on") and v]
        if tag == "script" and attrs.get("type", "text/javascript") in ("text/javascript", "module", ""):
            self.text = []

    def handle_endtag(self, tag):
        if tag == "script" and self.text is not None:
            self.scripts.append("".join(self.text))
            self.text = None
        if tag in STRICT:
            if tag in self.stack:
                while self.stack.pop() != tag:
                    pass
            else:
                self.problems.append(f"</{tag}> closes nothing")

    def handle_data(self, data):
        if self.text is not None:
            self.text.append(data)


def syntax_error(script):
    """Parse with the JavaScript engine of macOS. None means valid or not checkable."""
    if not JSC.is_file():
        return None
    with tempfile.TemporaryDirectory(prefix="modai-js-") as tmp:
        path = Path(tmp) / "page.js"
        path.write_text(script, encoding="utf-8")
        code = 'try{new Function(readFile(arguments[0]));print("ok")}catch(e){print("line "+(e.line||"?")+": "+e.message)}'
        try:
            result = subprocess.run([str(JSC), "-e", code, "--", str(path)], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return None
    line = result.stdout.strip().splitlines()[-1:] or [""]
    return None if line[0] in ("ok", "") else line[0][:300]


def inspect(source):
    """Return the parsed page and plain-language problems that would break it."""
    page = Page()
    page.feed(source)
    page.close()
    problems = list(page.problems)
    if not re.match(r"\s*<!doctype html>", source, re.I):
        problems.append("The document must start with <!DOCTYPE html>")
    if page.text is not None or not re.search(r"</html>\s*$", source, re.I):
        problems.append("The document is cut off before </html>")
    problems += [f"Element id {i!r} is used more than once" for i in sorted({i for i in page.ids if page.ids.count(i) > 1})]
    problems += [f"External file {url!r} is not allowed. Inline it" for url in page.remote[:3]]
    script = "\n".join(page.scripts)
    if error := syntax_error(script):
        problems.append("JavaScript syntax error, " + error)
    dynamic = script + " ".join(re.findall(r"`[^`]*`", script))
    for name in dict.fromkeys(re.findall(r"getElementById\(\s*['\"]([\w-]+)['\"]\s*\)", script)
                              + re.findall(r"querySelector\(\s*['\"]#([\w-]+)['\"]\s*\)", script)):
        if name not in page.ids and not re.search(rf"id\s*=\s*\\?['\"`]?{re.escape(name)}\b", dynamic):
            problems.append(f"The script uses #{name}, but no element has that id")
    for call in dict.fromkeys(m for h in page.handlers for m in re.findall(r"(?<![\w.$])([A-Za-z_$][\w$]*)\s*\(", h)):
        if call not in WORDS and not re.search(rf"\b(?:function\s+{re.escape(call)}\b|{re.escape(call)}\s*=)", script):
            problems.append(f"A button calls {call}(), but the script does not define it")
    return page, problems[:8]
