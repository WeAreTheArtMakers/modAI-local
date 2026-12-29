"""Choose the parts of a project that a task is about and show them with line numbers.

A model that runs from the SSD reads about 100 to 200 tokens per second. A few well chosen functions are
read in under a minute, a whole repository is not."""
from __future__ import annotations

import ast
from collections import Counter, defaultdict
import math
import os
from pathlib import Path
import re

from modai.security import redact_code, sensitive_path
from .decisions import test_file

SUFFIXES = (".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx")
IGNORED = {".git", ".venv", "venv", "node_modules", "__pycache__", ".modai", ".run", "dist", "build", ".next", "site-packages"}
FILE_LIMIT, TOTAL_LIMIT = 500_000, 12_000_000
CHUNK = 60  # lines. Longer functions are ranked in parts
STOP = frozenset("the and for with from that this into when only are not its was one per add adds use uses make makes "
                 "keep keeps let more before after than then each all any can does has have out new old while without "
                 "again also but file files code self none true false return def class import str int".split())
SCRIPT = re.compile(r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?\s+(\w+)|class\s+(\w+)|"
                    r"(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:function|\(|\w+\s*=>))")


def words(text):
    """Lower-case stems, with camelCase and snake_case names split."""
    out = []
    for word in re.findall(r"[^\W_]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)):
        word = word.casefold()
        if len(word) < 3 or word in STOP or word.isdigit():
            continue
        for end in ("ings", "ing", "ies", "ed", "es", "s"):
            if word.endswith(end) and len(word) - len(end) >= 4:
                word = word[:-len(end)]
                break
        out.append(word.rstrip("e") if len(word) > 4 else word)
    return out


def blocks(name, text):
    """(first line, last line, symbol) for functions, methods and the code between them."""
    lines = text.splitlines()
    spans = []
    if name.endswith(".py"):
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            tree = None

        def visit(body, prefix):
            for node in body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
                    spans.append((first, node.end_lineno, prefix + node.name))
                elif isinstance(node, ast.ClassDef):
                    visit(node.body, node.name + ".")
        if tree is not None:
            visit(tree.body, "")
    else:
        starts = [(i, next(filter(None, m.groups()))) for i, line in enumerate(lines, 1) if (m := SCRIPT.match(line))]
        for (first, symbol), after in zip(starts, [s for s, _ in starts[1:]] + [len(lines) + 1]):
            spans.append((first, after - 1, symbol))
    out, at = [], 1
    for first, last, symbol in sorted(spans):
        if first > at:
            out.append((at, first - 1, ""))
        if first >= at:
            out.append((first, last, symbol))
            at = last + 1
    if at <= len(lines):
        out.append((at, len(lines), ""))
    parts = []
    for first, last, symbol in out:
        while first <= last:
            end = last if last - first < CHUNK * 1.5 else first + CHUNK - 1
            if any(line.strip() for line in lines[first-1:end]):
                parts.append((first, end, symbol))
            first = end + 1
    return parts


def select(files, task, room, sites=()):
    """{path: text} -> [(path, first, last)] that fit in room characters, the best ones first.

    sites are (path, line) pairs from a failing test. Their functions come first."""
    wanted = Counter(words(task))
    named = set(re.findall(r"[\w./-]+\.\w{1,5}\b", task))
    rows, spread = [], Counter()
    for path, text in files.items():
        lines = text.splitlines()
        head = words(path.rsplit(".", 1)[0])
        for first, last, symbol in blocks(path, text):
            body = "\n".join(lines[first-1:last])
            count = Counter(words(body))
            for word in words(symbol):
                count[word] += 3
            for word in head:
                count[word] += 2
            rows.append((path, first, last, symbol, count, sum(count.values()), len(body) + 6 * (last - first + 1)))
            spread.update(count.keys())
    if not rows:
        return []
    mean = sum(r[5] for r in rows) / len(rows)
    scores = []
    for path, first, last, symbol, count, size, _ in rows:
        score = 0
        for word, times in wanted.items():
            if n := count.get(word, 0):
                rare = math.log(1 + (len(rows) - spread[word] + .5) / (spread[word] + .5))
                score += min(times, 2) * rare * n * 2.2 / (n + 1.2 * (.25 + .75 * size / mean))
        if path in named or path.rsplit("/", 1)[-1] in named:
            score = score * 1.5 + 2
        if symbol and re.search(rf"\b{re.escape(symbol.rsplit('.', 1)[-1])}\b", task) and len(symbol) > 3:
            score += 6
        if any(p == path and first <= line <= last for p, line in sites):
            score += 100
        scores.append(score)
    # A file with several matching parts is more likely the right one.
    per_file = defaultdict(list)
    for row, score in zip(rows, scores):
        per_file[row[0]].append(score)
    boost = {p: sum(sorted(s, reverse=True)[:3]) / 3 for p, s in per_file.items()}
    order = sorted(range(len(rows)), key=lambda i: (-(scores[i] + .5 * boost[rows[i][0]]), rows[i][0], rows[i][1]))
    chosen = []
    for i in order:
        path, first, last, _, _, _, size = rows[i]
        if not scores[i]:
            continue
        if size <= room:
            chosen.append((path, first, last))
            room -= size
        if room < 400:
            break
    return chosen


def render(files, chosen):
    """Numbered lines, files in the order of their best part, touching parts joined."""
    grouped = defaultdict(list)
    for path, first, last in chosen:
        grouped[path].append((first, last))
    out = []
    for path, spans in grouped.items():
        lines = files[path].splitlines()
        out.append(f"--- {path} ({len(lines)} lines) ---")
        at = None
        for first, last in sorted(spans):
            if at is not None and first > at + 1:
                out.append("…")
            out.extend(f"{n:>4} {lines[n-1]}" for n in range(first, last + 1))
            at = last
    return "\n".join(out)


def gather(root, profile, *, tests=False, skip=()):
    """Readable source files of a project. No links, no private files, no tests unless wanted."""
    files, total = {}, 0
    for base, dirs, names in os.walk(root):
        folder = Path(base)
        dirs[:] = sorted(d for d in dirs if d not in IGNORED and not (folder / d).is_symlink()
                         and not sensitive_path(folder / d, root, profile))
        for name in sorted(names):
            path = folder / name
            relative = path.relative_to(root).as_posix()
            if (not name.endswith(SUFFIXES) or name.endswith(".min.js") or relative in skip or path.is_symlink()
                    or not tests and test_file(relative) or sensitive_path(path, root, profile)):
                continue
            try:
                size = path.stat().st_size
                if not 0 < size <= FILE_LIMIT or total + size > TOTAL_LIMIT:
                    continue
                files[relative] = path.read_text(encoding="utf-8")
                total += size
            except (OSError, UnicodeError):
                continue
    return files


def brief(root, task, room, profile, *, sites=(), skip=()):
    """The text for the model and what it contains, or ("", [])."""
    files = gather(root, profile, tests=bool(re.search(r"\btests?\b", task, re.I)), skip=skip)
    chosen = select(files, task, room, sites)
    return (redact_code(render(files, chosen)), chosen) if chosen else ("", [])
