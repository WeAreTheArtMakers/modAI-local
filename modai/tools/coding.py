from __future__ import annotations

import ast
import difflib
import hashlib
import os
import re
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .policy import ToolPolicy
from modai.quality.pytest_policy import pytest_seconds
from modai.core.continuity import change_example, fingerprint
from modai.core.checkpoints import Checkpoints, replace_bytes
from modai.security import redact_code, restore_masked, sensitive_path, writes_mask


# v4.1.3: canonical model-facing write-chunk size. Model-generated write/append
# content larger than this is rejected at the ToolRegistry boundary
# (CONTENT_TOO_LARGE) so large files are built as staged bounded mutations.
# Internal Python code and fixtures may still handle bigger files directly.
MODEL_WRITE_MAX_CHARS = 4000
# v4.1.4: preferred size for the bootstrap-rescue first artifact. Guidance
# only — runtime enforcement stays at MODEL_WRITE_MAX_CHARS, so a valid ~3K
# rescue write is accepted.
BOOTSTRAP_WRITE_TARGET_CHARS = 2500
# v4.1.4: deterministic evidence budget for the rescue micro-context.
RESCUE_EVIDENCE_MAX_CHARS = 2500

# A task that asks for a fresh or much shorter file may replace one wholesale.
REWRITE = re.compile(r"\b(?:baştan|sıfırdan|yeniden\s+yaz|komple|tamamen\s+(?:değiştir|yeniden|sil)|"
                     r"sadeleştir|kısalt|temizle|boşalt|içeriğini\s+sil|rewrite|from\s+scratch|start\s+over|"
                     r"replace\s+the\s+(?:whole|entire)|simplify|shorten|minimi[sz]e|clear|empty)\w*", re.I)


def closest_lines(text: str, old: str, context: int = 2) -> str:
    """The file's lines nearest to a mismatched edit, numbered, so a small model can copy the real text.

    Observed: Gemma 4 E2B tried three times to edit a CSS rule with text that was not in styles.css; the
    hint "read the target lines" was not enough, the run ended after its repair limit."""
    lines = text.split("\n")
    wanted = [line.strip() for line in old.split("\n") if line.strip()]
    if not wanted or not lines:
        return ""
    best, score = None, 0.0
    for number, line in enumerate(lines):
        if not line.strip():
            continue
        ratio = difflib.SequenceMatcher(None, wanted[0], line.strip()).ratio()
        if ratio > score:
            best, score = number, ratio
    if best is None or score < 0.5:
        return ""
    start, end = max(0, best - context), min(len(lines), best + len(wanted) + context)
    excerpt = "\n".join(f"{n + 1}: {lines[n]}" for n in range(start, end))
    return f". Closest lines in the file now (copy old from here, without the numbers):\n{excerpt}"


def asks_rewrite(task: str) -> bool:
    return bool(REWRITE.search(str(task)))


_WORDS = re.compile(r"[^\W\d_]{4,}")
_MARKUP = re.compile(r"<(script|style)\b.*?</\1>|<[^>]+>", re.S | re.I)
MARKUP_SUFFIXES = (".html", ".htm", ".xhtml", ".svg", ".xml", ".md", ".txt")


def _words(text: str, markup: bool) -> set[str]:
    return {word.lower() for word in _WORDS.findall(_MARKUP.sub(" ", text) if markup else text)}


def destroys_content(before: str, after: str, markup: bool = False) -> tuple[int, int] | None:
    """(old lines, kept lines) when `after` keeps almost nothing of a substantial `before`, else None.

    Observed: after a question, a 1.5B model replaced a user's whole index.html with a single line.
    Observed with Gemma 4 E2B, asked to add a dark mode toggle to a bakery page: once it wrote a page of
    the same size about something else ("Code Virtuoso"), once it replaced the bread menu with
    "<!-- Content will go here -->" (a third of the lines kept). Both passed every other check, so the
    words a reader sees count too: for markup, the text outside tags.
    """
    old = {line.strip() for line in before.splitlines() if line.strip()}
    if len(old) < 20 and len(before) < 1500:
        return None  # small files are cheap to rewrite and easy to review
    new = {line.strip() for line in after.splitlines() if line.strip()}
    kept = len(old & new)
    if len(after) < 0.5 * len(before) and kept < 0.3 * len(old):
        return len(old), kept
    words = _words(before, markup)
    if len(words) >= 12 and (markup or kept < 0.5 * len(old)):
        # Markup keeps its tag lines while the text changes, so there the reader's words alone decide.
        still = len(words & _words(after, markup)) / len(words)
        if still < (0.7 if markup else 0.5):
            return len(old), kept
    return None


_LINE_NUMBER = re.compile(r"^ {0,8}\d{1,6} ?[:|] ?")


def repair_edit_text(text: str, old: str, new: str) -> tuple[str, str]:
    """Undo two ways a small model garbles an edit, only when the result then matches exactly once.

    Observed (Gemma 4 E2B, styles.css): old was "  47: .bread-item {\\n  48:     flex: 1;..." - line numbers
    copied with the text and newlines written as the two characters backslash and n. Three attempts failed and
    the run ended at its repair limit.
    """
    def unescape(value: str) -> str:
        return value.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"')

    def unnumber(value: str) -> str:
        lines = value.split("\n")
        if not all(_LINE_NUMBER.match(line) for line in lines if line.strip()):
            return value
        return "\n".join(_LINE_NUMBER.sub("", line, count=1) for line in lines)

    def first_number(value: str) -> int | None:
        match = _LINE_NUMBER.match(value.lstrip("\n"))
        return int(match.group(0).strip(" :|")) if match else None

    escaped = "\\n" in old and "\n" not in old.strip("\n")
    for repair in ((unescape,) if escaped else ()) + (unnumber,) + (((lambda v: unnumber(unescape(v))),)
                                                                     if escaped else ()):
        candidate = repair(old)
        if candidate == old or not candidate or text.count(candidate) != 1:
            continue
        # Copied line numbers must be the real ones: a model citing other lines is confused, not garbled.
        number = first_number(unescape(old) if escaped else old)
        if number is not None and candidate != unescape(old) and text[:text.index(candidate)].count("\n") + 1 != number:
            continue
        return candidate, repair(new)
    # Only whitespace differs: "<body >" for "<body>", other indentation. Observed with Gemma 4 E2B six times in a
    # row on "<body >". Tokens keep their order; a match must be unique.
    tokens = (unescape(old) if escaped else old).split()
    if 1 < len(tokens) <= 400:
        pattern = re.escape(tokens[0])
        for before, token in zip(tokens, tokens[1:]):  # never join two words: "a b" does not become "ab"
            pattern += (r"\s+" if before[-1].isalnum() and token[0].isalnum() else r"\s*") + re.escape(token)
        matches = [m for m in re.finditer(pattern, text)][:2]
        if len(matches) == 1 and matches[0].group(0).strip():
            return matches[0].group(0), (unescape(new) if escaped else new)
    return old, new


def unnumber_edit(text, old, new):
    """Recognize an exact, complete read() rendering on both sides of an edit."""
    before, after = old.split("\n"), new.split("\n")
    number = before[0].partition(" | ")[0].strip()
    if not number.isascii() or not number.isdigit() or len(number) > 7 or len(before) != len(after):
        return old, new
    start = int(number)
    if start < 1:
        return old, new
    source = text.split("\n")[start-1:start-1+len(before)]
    if len(source) != len(before):
        return old, new
    stripped = []
    for n, line, old_line, new_line in zip(range(start, start+len(before)), source, before, after):
        prefix = f"{n:>5} | "
        if old_line != prefix + line or not new_line.startswith(prefix):
            return old, new
        stripped.append(new_line[len(prefix):])
    return "\n".join(source), "\n".join(stripped)


def _outside_return(text, name, line=None):
    """Keep all bytes except one unambiguous Python return statement."""
    try:
        functions = [n for n in ast.walk(ast.parse(text))
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
        if len(functions) == 1:
            returns = [n for n in ast.walk(functions[0]) if isinstance(n, ast.Return)]
            if line is not None:
                returns = [n for n in returns if n.lineno == n.end_lineno == line]
            if len(returns) == 1 and returns[0].value is not None:
                node = returns[0]
                lines = text.encode("utf-8").split(b"\n")
                return (lines[:node.lineno - 1], lines[node.lineno - 1][:node.col_offset],
                        lines[node.end_lineno - 1][node.end_col_offset:], lines[node.end_lineno:])
    except (SyntaxError, RecursionError, ValueError):
        pass
    raise ValueError("Expected a unique Python function and one return expression")


def scripts_only(page: str) -> str:
    """The classic inline scripts of a page with everything else blank, so that line numbers stay the same."""
    blank = re.compile(r"[^\n]")
    result, end = [], 0
    for found in re.finditer(r"<script\b([^>]*)>(.*?)</script\s*>", page, re.S | re.I):
        kind = re.search(r"""\btype\s*=\s*["']?([^"'\s>]*)""", found[1], re.I)
        if re.search(r"\bsrc\s*=", found[1], re.I) or (kind and kind[1].lower() not in ("", "text/javascript", "application/javascript")):
            continue
        result += [blank.sub(" ", page[end:found.start(2)]), found[2], ";"]
        end = found.end(2)
    return "".join(result)


class CodingTools:
    def __init__(self, workspace: Path, policy: ToolPolicy, log_dir: Path,
                 max_output_chars: int = 12000, privacy_profile: str = "guarded") -> None:
        self.workspace = workspace.resolve()
        self.policy = policy
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.max_output_chars = max_output_chars
        self.privacy_profile = privacy_profile
        self.mutated_paths: set[str] = set()
        self.return_scope: tuple[str, str] | tuple[str, str, int] | None = None
        self.checkpoints: Checkpoints | None = None
        self.undo: Checkpoints | None = None  # whole-run undo journal, see UndoJournal
        self.protected = None
        # Reading material named by the task (README.md, data.json …). A small
        # model must not replace the brief with its own output.
        self.sources: frozenset[str] = frozenset()
        # Set from the task: only an explicit "rewrite"/"from scratch" may discard most of a user's file.
        self.rewrite_allowed = False
        self.additive = False  # the task only adds to the page (set by the harness)
        self._refused_fragments: dict[str, str] = {}
        # Each written file as it was before this run's first write (None: it did not exist; False: too
        # large to keep). Lets MODAI replay the checks on the project as it was, to tell which failures
        # this run caused.
        self.originals: dict[str, bytes | None | bool] = {}
        # When the task names exactly one file and its text, only that file may be written. Observed: asked for
        # hello.txt, an Ollama Qwen 1.5B replaced the folder's small index.html with "<h1>Hello from MODAI</h1>".
        self.only_paths: set[str] | None = None
        self.experience = None
        self.repair_examples = None
        self.warm_large_suite = False
        self.delivery_plan = None
        self.pytest_runtime = "cold"

    def _path(self, value: str = ".", *, must_exist: bool = False) -> Path:
        candidate = (self.workspace / value).resolve()
        try:
            candidate.relative_to(self.workspace)
        except ValueError as exc:
            raise PermissionError("path escapes the working directory") from exc
        if sensitive_path(candidate, self.workspace, self.privacy_profile):
            raise PermissionError("model-facing access to a sensitive path is denied")
        if must_exist and not candidate.exists():
            raise FileNotFoundError(value)
        return candidate

    def _relative(self, path: Path) -> str:
        return str(path.relative_to(self.workspace)) or "."

    def read(self, path: str, start_line: int = 1, end_line: int = 400) -> dict[str, Any]:
        target = self._path(path, must_exist=True)
        if not target.is_file():
            raise IsADirectoryError(path)
        if target.stat().st_size > 4_000_000:
            raise ValueError("targeted text reads are limited to 4 MB")
        with target.open(encoding="utf-8", errors="replace") as stream:
            lines = [row.removesuffix("\n") for row in stream]
        start = max(1, int(start_line))
        end = min(len(lines), max(start, int(end_line)))
        rendered: list[str] = []
        rendered_chars = 0
        returned_end = start - 1
        output_limit = min(self.max_output_chars, 8_000)
        for number in range(start, end + 1):
            line = f"{number:>5} | {lines[number - 1]}"
            if rendered and rendered_chars + len(line) > output_limit:
                break
            rendered.append(line[:output_limit])
            rendered_chars += len(rendered[-1]) + 1
            returned_end = number
        numbered = "\n".join(rendered)
        return {"path": self._relative(target), "start_line": start, "end_line": returned_end,
                "total_lines": len(lines), "content": numbered,
                "truncated": returned_end < len(lines) or returned_end < end
                             or (bool(rendered) and len(line) > output_limit)}

    def ls(self, path: str = ".", depth: int = 2, limit: int = 300) -> dict[str, Any]:
        limit = max(0, limit)
        target = self._path(path, must_exist=True)
        if not target.is_dir():
            raise NotADirectoryError(path)
        base_parts = len(target.parts)
        entries: list[str] = []
        for item in sorted(target.rglob("*")):
            if len(item.parts) - base_parts > max(1, min(int(depth), 6)):
                continue
            # v4.1: harness-internal paths stay out of model-facing discovery.
            if sensitive_path(item, self.workspace, self.privacy_profile):
                continue
            if any(part in {".git", "node_modules", ".venv", "__pycache__", ".pytest_cache",
                            ".modai", ".benchmark_run", ".run",
                            "dist", "build", "coverage"} for part in item.relative_to(self.workspace).parts):
                continue
            entries.append(self._relative(item) + ("/" if item.is_dir() else ""))
            if len(entries) > limit:
                break
        return {"path": self._relative(target), "entries": entries[:limit], "truncated": len(entries) > limit}

    def find(self, pattern: str = "*", path: str = ".", limit: int = 200) -> dict[str, Any]:
        limit = max(0, limit)
        target = self._path(path, must_exist=True)
        if not target.is_dir():
            raise NotADirectoryError(path)
        # v4.1: harness-internal paths stay out of model-facing discovery.
        ignored = {".git", "node_modules", ".venv", "__pycache__", ".pytest_cache",
                   ".modai", ".benchmark_run", ".run", "dist", "build", "coverage"}
        matches = [self._relative(item) for item in sorted(target.rglob(pattern))
                   if not ignored.intersection(item.relative_to(self.workspace).parts)
                   and not sensitive_path(item, self.workspace, self.privacy_profile)][:limit + 1]
        return {"pattern": pattern, "matches": matches[:limit], "truncated": len(matches) > limit}

    def grep(self, pattern: str, path: str = ".", glob: str | None = None,
             limit: int = 200) -> dict[str, Any]:
        target = self._path(path, must_exist=True)
        limit = max(0, limit)
        argv = ["rg", "--line-number", "--no-heading", "--color", "never", "--max-count", str(limit + 1)]
        if glob:
            argv.extend(["--glob", glob])
        if self.privacy_profile != "legacy":
            for exclusion in ("!.env", "!.env.*", "!*.env", "!*.pem", "!*.key", "!*.p12", "!*.pfx", "!*.p8", "!*.kdbx",
                              "!.npmrc", "!.pypirc", "!.netrc", "!id_rsa", "!id_ed25519",
                              "!credentials.json", "!service-account.json", "!.ssh/**",
                              "!.aws/**", "!.gnupg/**", "!.codex/**", "!.modai/**", "!.run/**"):
                argv.extend(["--glob", exclusion])
        argv.extend(["--", pattern, str(target)])
        process = subprocess.run(argv, cwd=self.workspace, encoding="utf-8", capture_output=True, timeout=30)
        from io import StringIO
        rows = list(StringIO(process.stdout))
        output = "".join(rows[:limit])
        if process.returncode not in {0, 1}:
            raise RuntimeError(process.stderr.strip() or "rg failed")
        return {"pattern": pattern, "matches": redact_code(output[:self.max_output_chars]),
                "truncated": len(rows) > limit or len(output) > self.max_output_chars}

    def _atomic_write(self, target: Path, data: bytes) -> None:
        if self.protected is not None and self._relative(target) in self.protected:
            raise PermissionError("Protected test or configuration. Repair the implementation.")
        if self._relative(target) in self.sources:
            raise PermissionError(f"{self._relative(target)} is reference material for this task. Keep it "
                                  "unchanged and write the requested deliverable file instead.")
        name = self._relative(target)
        if self.only_paths is not None and name not in self.only_paths:
            wanted = ", ".join(sorted(self.only_paths))
            raise PermissionError(f"This task asks only for {wanted}. Write {wanted}; {name} stays unchanged.")
        if name not in self.originals:
            self.originals[name] = (None if not target.exists() else
                                    target.read_bytes() if target.is_file() and target.stat().st_size <= 2_000_000
                                    else False)
        if self.checkpoints:
            self.checkpoints.before_write(target, data)
        if self.undo:
            self.undo.before_write(target, data)
        example = ""
        if self.repair_examples is not None and target.is_file() and target.stat().st_size <= 64000:
            example = change_example(target.read_text(encoding="utf-8", errors="replace"), data.decode("utf-8", "replace"))
        replace_bytes(target, data, target.stat().st_mode if target.exists() else 0o600)
        if example:
            self.repair_examples[self._relative(target)] = example

    def write(self, path: str, content: str) -> dict[str, Any]:
        if len(content.encode("utf-8")) > 2_000_000:
            raise ValueError("one atomic write is limited to 2 MB")
        target = self._path(path)
        before = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
        if before == content:
            return {"path": path, "changed": False, "reason": "content is unchanged",
                    "hint": "The edit repeats existing code. Derive a different replacement from the failing "
                            "test or expected behavior before trying again."}
        # Judged against the file as the user had it before this run, so two writes cannot wipe it in steps;
        # a file this run created (original None) is the model's own draft.
        name = self._relative(target)
        original = self.originals.get(name, before.encode("utf-8") if before else None)
        base = original.decode("utf-8", errors="replace") if isinstance(original, bytes) else ""
        lost = (destroys_content(base, content, markup=name.lower().endswith(MARKUP_SUFFIXES))
                if base and not self.rewrite_allowed else None)
        if lost and (inserted := self._fragment_insertion(name, target, before, content)):
            return inserted
        if lost:
            markup = name.lower().endswith(MARKUP_SUFFIXES)
            gone = _words(content, markup)
            missing = list(dict.fromkeys(word for word in _WORDS.findall(_MARKUP.sub(" ", base) if markup else base)
                                         if word.lower() not in gone))[:10]
            raise PermissionError(
                f"Refused: this write would replace the existing {name} ({lost[0]} distinct lines) and keep only "
                f"{lost[1]} of them" + (f"; it drops {', '.join(missing)}" if missing else "") + ". The user's "
                "content stays unchanged. Use edit for a targeted change, or write the complete file including "
                "the existing content you keep.")
        self._atomic_write(target, content.encode("utf-8"))
        self.mutated_paths.add(self._relative(target))
        return {"path": self._relative(target), "changed": True,
                "bytes": len(content.encode("utf-8")),
                "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "summary": "atomic replacement completed"}

    def _fragment_insertion(self, name: str, target: Path, before: str, content: str) -> dict[str, Any] | None:
        """A refused write that is only the new section of a page, for a task that adds to it.

        Observed (qwen2.5-coder 7B, "add a Treatments section to index.html"): five writes of just the new <section>,
        each refused because it would replace the page, and the run ended with nothing changed. The first refusal
        now shows the edit call to use; the same fragment sent again is inserted before the page's anchor line.
        """
        if not (self.additive and name.lower().endswith((".html", ".htm"))):
            return None
        fragment = content.strip()
        if re.search(r"<!doctype|<html\b|<body\b|<head\b", fragment, re.I) or not re.match(r"<(?:section|article|div|aside)\b", fragment, re.I):
            return None
        anchor = next((marker for marker in ("</main>", "<footer", "</body>") if before.count(marker) == 1), None)
        if anchor is None:
            return None
        # The same part with renamed ids counts as the same part.
        key = " ".join(re.sub(r'\s(?:id|aria-labelledby|for)\s*=\s*["\'][^"\']*["\']', "", fragment).split())
        taken = sorted(set(re.findall(r'\bid\s*=\s*["\']([^"\']+)', fragment))
                       & set(re.findall(r'\bid\s*=\s*["\']([^"\']+)', before)))
        clash = (f" It also reuses id {', '.join(taken)}, which the page already has: give the new part its own "
                 f"ids (for example {taken[0]}-2).") if taken else ""
        if self._refused_fragments.get(name) != key:
            self._refused_fragments[name] = key
            raise PermissionError(
                f"Refused: this write holds only a new part, and writing it would replace all of {name}. To add it, "
                f'call edit instead: {{"path": "{name}", "edits": [{{"old": "{anchor}", "new": "<your new part>\\n'
                f'{anchor}"}}]}}. If you send the same part as a write again, MODAI inserts it before {anchor} for '
                f"you.{clash}")
        if " ".join(fragment.split()) in " ".join(before.split()):
            raise ValueError(f"this part is already in {name}; return your final summary.")
        if taken:
            raise PermissionError(f"Refused: the new part reuses id {', '.join(taken)}, which {name} already has. "
                                  f"Give it its own ids (for example {taken[0]}-2) and send it again.")
        at = before.index(anchor)
        updated = before[:at] + fragment + "\n" + before[at:]
        self._atomic_write(target, updated.encode("utf-8"))
        self.mutated_paths.add(name)
        return {"path": name, "changed": True, "bytes": len(updated.encode("utf-8")),
                "summary": f"MODAI inserted this part before {anchor} instead of replacing the page, because the "
                           "task adds to it. The rest of the page is unchanged."}

    def make_directory(self, path: str) -> dict[str, Any]:
        target = self._path(path)
        existed = target.exists()
        target.mkdir(parents=True, exist_ok=True)
        return {"path": self._relative(target), "changed": not existed}

    def append(self, path: str, content: str) -> dict[str, Any]:
        """Append a bounded text chunk to the end of an existing text file.

        Never creates a missing file. Existing bytes are preserved exactly;
        the concatenation is written back atomically.
        """
        target = self._path(path, must_exist=True)
        if not target.is_file():
            raise IsADirectoryError(path)
        if not content:
            return {"path": self._relative(target), "changed": False,
                    "reason": "empty append is a no-op"}
        existing = target.read_bytes()
        if (self._relative(target).lower().endswith((".html", ".htm"))
                and existing.rstrip().lower().endswith(b"</html>")):
            # Observed (Gemma 4 E2B): a button and a copy of the menu appended after </html>, twice.
            raise PermissionError(f"{self._relative(target)} already ends with </html>; appended text would be "
                                  "outside the page. Use edit to insert it before </body>, next to related content.")
        self._atomic_write(target, existing + content.encode("utf-8"))
        self.mutated_paths.add(self._relative(target))
        return {"path": self._relative(target), "changed": True,
                "bytes_added": len(content.encode("utf-8")),
                "bytes": len(existing) + len(content.encode("utf-8"))}

    def edit(self, path: str, edits: list[dict[str, str]]) -> dict[str, Any]:
        target = self._path(path, must_exist=True)
        raw = target.read_bytes()
        name = self._relative(target)
        key = fingerprint(name, raw, edits) if self.experience else ""
        if self.experience:
            try:
                if self.experience.rejected(key):
                    raise ValueError("Repeated failed edit with identical file and arguments. Read current lines and choose a different exact match.")
            except sqlite3.Error:
                self.experience = None
        try:
            return self._edit_text(path, target, raw, edits)
        except ValueError as exc:
            if self.experience and ("old text" in str(exc) or "edits overlap" in str(exc)):
                try:
                    self.experience.reject(key, name, str(exc))
                except sqlite3.Error:
                    self.experience = None
            raise

    def _removed_here(self, target, text: str, old: str) -> str:
        """Explain an edit aimed at text this run already removed, and show where the file now ends.

        Observed (Gemma 4 E2B): its first edit dropped the page's footer; MODAI asked for it back, and three repairs
        tried to edit that footer, which was no longer there. The error said only "found 0".
        """
        original = self.originals.get(self._relative(target))
        if not isinstance(original, bytes):
            return ""
        before = original.decode("utf-8", errors="replace").replace("\r\n", "\n")
        wanted = [line.strip() for line in old.split("\n") if line.strip()]
        if not wanted or not any(line in before and line not in text for line in wanted):
            return ""
        lines = text.split("\n")
        while lines and not lines[-1].strip():
            lines.pop()
        tail = "\n".join(f"{n + 1}: {lines[n]}" for n in range(max(0, len(lines) - 6), len(lines)))
        return (". That text was in the file before this run, and an earlier change in this run removed it. To put it "
                "back, insert it with edit next to text that is in the file now. The file now ends with (copy old "
                "from here, without the numbers):\n" + tail)

    def _edit_text(self, path, target, raw, edits):
        bom = raw.startswith(b"\xef\xbb\xbf")
        text = raw[3:].decode("utf-8") if bom else raw.decode("utf-8")
        newline = "\r\n" if "\r\n" in text else "\n"
        normalized = text.replace("\r\n", "\n")
        ranges: list[tuple[int, int, str]] = []
        for index, edit in enumerate(edits):
            old = str(edit.get("old", "")).replace("\r\n", "\n")
            new = str(edit.get("new", "")).replace("\r\n", "\n")
            if " | " in old and " | " in new and old not in normalized:
                old, new = unnumber_edit(normalized, old, new)
            old, new = restore_masked(normalized, old, new)
            if "[REDACTED" not in old and writes_mask(normalized, new):
                raise ValueError(f"edit {index}: [REDACTED] stands for a hidden value and cannot be written. "
                                 "Leave that line out of the edit.")
            if old and old not in normalized:
                old, new = repair_edit_text(normalized, old, new)
            if not old:
                raise ValueError(f"edit {index}: old text must not be empty")
            inserted = (new[:-len(old)] if new.endswith(old) else new[len(old):] if new.startswith(old) else "").strip()
            if len(inserted) >= 40 and inserted in normalized:
                # Observed (qwen2.5-coder 7B, "add a … section to index.html"): the anchor line stays after an
                # insertion, so the same edit kept succeeding and the section was added 16 times in 30 minutes.
                raise ValueError(f"edit {index}: this insertion is already in {self._relative(target)}; an earlier "
                                 "edit added it. Nothing is left to insert: return your final summary.")
            count = normalized.count(old)
            if count != 1:
                raise ValueError(f"edit {index}: old text must match exactly once (found {count})"
                                 + ((closest_lines(normalized, old) or self._removed_here(target, normalized, old))
                                    if count == 0 else ""))
            start = normalized.index(old)
            ranges.append((start, start + len(old), new))
        ordered = sorted(ranges)
        for previous, current in zip(ordered, ordered[1:]):
            if current[0] < previous[1]:
                raise ValueError("edits overlap; no changes were applied")
        updated = normalized
        for start, end, replacement in reversed(ordered):
            updated = updated[:start] + replacement + updated[end:]
        if self.return_scope:
            filename, function, *line = self.return_scope
            if (self._relative(target) != filename
                    or _outside_return(normalized, function, *line) != _outside_return(updated, function, *line)):
                raise ValueError(f"Change only the return expression of {function} in {filename}. "
                                 "No extra statements or edits to other lines are allowed.")
        if updated == normalized:
            return {"path": path, "changed": False, "reason": "content is unchanged",
                    "hint": "The edit repeats existing code. Derive a different replacement from the failing "
                            "test or expected behavior before trying again."}
        if target.suffix == ".py" and re.search(r"(?m)^ *\t", updated):
            # Do not expand tabs in strings or rewrite indentation on the model's behalf.
            try:
                ast.parse(updated)
            except IndentationError as exc:
                try:
                    ast.parse(normalized)
                except (SyntaxError, ValueError, RecursionError):
                    pass  # Existing broken files can still be repaired in steps.
                else:
                    raise ValueError(f"Invalid Python indentation near line {exc.lineno}. "
                                     "Match the surrounding indentation. No edits applied.") from exc
            except (SyntaxError, ValueError, RecursionError):
                pass  # Other syntax diagnostics belong to the normal verifier.
        serialized = updated.replace("\n", newline).encode("utf-8")
        if bom:
            serialized = b"\xef\xbb\xbf" + serialized
        self._atomic_write(target, serialized)
        self.mutated_paths.add(self._relative(target))
        return {"path": self._relative(target), "changed": True, "edits": len(edits),
                "diff": self._diff(normalized, updated, path)}

    def bash(self, argv: list[str], timeout: int | None = None, *, clean_env: bool = False) -> dict[str, Any]:
        if argv and argv[0] == sys.executable:
            argv = ["python3", *argv[1:]]
        self.policy.validate_command(argv)
        if self.privacy_profile != "legacy" and any(
            sensitive_path(self.workspace / arg, self.workspace, self.privacy_profile)
            for arg in argv[1:] if not arg.startswith("-") and (self.workspace / arg).exists()
        ):
            raise PermissionError("model-facing command references a sensitive path")
        if argv[0] in {"python", "python3"}:
            argv = [sys.executable, *argv[1:]]
        log_path = self.log_dir / f"command-{len(list(self.log_dir.glob('command-*.log'))) + 1:04d}.log"
        env = None
        is_pytest = argv[:3] == [sys.executable, "-m", "pytest"] or argv[0] == "pytest"
        if timeout is None:
            timeout = pytest_seconds() if is_pytest else 120
        if is_pytest:
            # Python's timestamp cache can accept same-size edits within one second.
            # Isolate imports without deleting user caches or writing new bytecode.
            prefix = log_path.with_suffix(".cache").resolve()
            self.pytest_runtime = "cold"
            if clean_env and (self.warm_large_suite or "-n" in argv) and timeout >= 15:
                from modai.quality.pytest_policy import warm_pytest_runtime

                started = time.monotonic()
                if warm_pytest_runtime(prefix):
                    self.pytest_runtime = "checked_hash"
                else:
                    prefix = log_path.with_suffix(".cold").resolve()
                timeout -= time.monotonic() - started
            env = dict(os.environ, PYTHONPYCACHEPREFIX=str(prefix), PYTHONDONTWRITEBYTECODE="1")
        if clean_env:
            env = dict(env or os.environ, PYTEST_ADDOPTS="", PYTHONPATH="")
            for key in list(env):
                if key.startswith("GIT_"):
                    env.pop(key)
        page_script, shown_argv = None, argv
        if len(argv) == 3 and argv[:2] in (["node", "--check"], ["node", "-c"]) and argv[2].lower().endswith((".html", ".htm")):
            # node refuses a page, so models wrote a helper script into the project only to check the page's own.
            page = self._path(argv[2])
            if page.is_file():
                page_script = tempfile.TemporaryFile()
                page_script.write(scripts_only(page.read_text(encoding="utf-8", errors="replace")).encode())
                page_script.seek(0)
                argv = ["node", "--check", "-"]
        descriptor = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as log:
                limit = max(1, min(int(timeout), 900))
                options = dict(cwd=self.workspace, env=env, stdout=log, stderr=subprocess.STDOUT)
                if page_script is not None:
                    options["stdin"] = page_script
                if clean_env and is_pytest and os.name == "posix":
                    # A timed-out pytest controller must not leave workers running
                    # against the temporary checkout while it is removed.
                    command = argv
                    if self.delivery_plan is not None:
                        if argv[:4] != [sys.executable, "-m", "pytest", "-q"] or "-n" not in argv:
                            raise ValueError("A delivery plan requires full parallel pytest")
                        controller = Path(__file__).resolve().parents[1] / "quality" / "worker_controller.py"
                        command = [sys.executable, str(controller), str(self.delivery_plan), *argv[3:]]
                    with subprocess.Popen(command, start_new_session=True, **options) as process:
                        try:
                            process.wait(timeout=limit)
                        except BaseException:
                            try:
                                os.killpg(process.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                            raise
                else:
                    process = subprocess.run(argv, timeout=limit, check=False, **options)
        finally:
            # Also scrub timeout/failure logs; keep auxiliary output bounded.
            size = log_path.stat().st_size
            with log_path.open("rb") as log:
                clean = redact_code(log.read(2_000_001).decode("utf-8", errors="replace"))
            if page_script is not None:
                page_script.close()
                clean = clean.replace("[stdin]", shown_argv[2])
            if size > 2_000_000:
                clean = clean[:2_000_000] + "\n... log truncated at 2 MB ...\n"
            log_path.write_text(clean, encoding="utf-8")
        with log_path.open("rb") as log:
            size = log_path.stat().st_size
            if size <= self.max_output_chars:
                raw = log.read()
            else:
                half = self.max_output_chars // 2
                first = log.read(half)
                log.seek(max(0, size - half))
                raw = first + b"\n... output clipped; see full_output ...\n" + log.read(half)
        output = raw.decode("utf-8", errors="replace")
        return {"argv": shown_argv, "exit_code": process.returncode,
                "output": output, "truncated": size > self.max_output_chars,
                "full_output": str(log_path)}

    @staticmethod
    def _diff(before: str, after: str, path: str) -> str:
        value = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                             fromfile=f"a/{path}", tofile=f"b/{path}", n=3))
        return value[:4000]
