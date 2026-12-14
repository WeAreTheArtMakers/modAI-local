"""Test if embedded separators alter physical row counts in read-only tools."""
from __future__ import annotations

import ast
from copy import copy
from pathlib import Path
import tempfile

METHODS = {"file_rows": "read", "match_rows": "grep"}
ERRORS = {"file_rows": "FileRowError", "match_rows": "MatchRowError"}


def sites(fn, args):
    if fn.name not in METHODS.values():
        return
    for stmt in fn.body:
        if not isinstance(stmt, ast.Assign) or not isinstance(stmt.value, ast.Call):
            continue
        op = stmt.value.func
        if not isinstance(op, ast.Attribute) or op.attr != "splitlines":
            continue
        if (fn.name == "read" and {"start_line", "end_line", "path"} <= args
                and isinstance(op.value, ast.Call) and isinstance(op.value.func, ast.Attribute)
                and op.value.func.attr == "read_text"):
            yield "file_rows", fn.name, stmt.lineno
        if (fn.name == "grep" and {"path", "pattern", "limit", "glob"} <= args
                and isinstance(op.value, ast.Attribute) and op.value.attr == "stdout"):
            yield "match_rows", fn.name, stmt.lineno


def check(kind, result, receiver, call):
    """Keep the original fixture intact. No project text goes into the synthetic file."""
    if not isinstance(result, dict) or not isinstance(result.get("truncated"), bool):
        return None
    if not result.get("content" if kind == "file_rows" else "matches"):
        return None
    view = copy(receiver)
    if view is receiver:
        return None
    with tempfile.TemporaryDirectory() as folder:
        view.workspace = Path(folder).resolve()
        sample = view.workspace / "sample.txt"

        def observe(separator):
            first = "alpha" + separator + "beta"
            sample.write_text(first + "\nsecond\n", encoding="utf-8", newline="")
            if kind == "file_rows":
                answer = call(view, path=sample.name, start_line=1, end_line=2)
                return (answer.get("total_lines") == 2 and answer.get("end_line") == 2
                        and answer.get("content") == f"    1 | {first}\n    2 | second"
                        and answer.get("truncated") is False)
            answer = call(view, path=sample.name, pattern="alpha", glob=None, limit=1)
            return answer.get("matches") == "1:" + first + "\n" and answer.get("truncated") is False

        if not observe(" "):
            return None
        return all(observe(sep) for sep in ("\f", "\u2028", "\v"))


def edit(kind, strategy, old):
    """Normalized text already has universal newlines. Preserve other characters."""
    if strategy != "physical_lines":
        return None
    indent = old[:len(old) - len(old.lstrip())]
    if kind == "file_rows" and old.strip() == 'lines = target.read_text(encoding="utf-8", errors="replace").splitlines()':
        new = ('with target.open(encoding="utf-8", errors="replace") as stream:\n'
               + indent + '    lines = [row.removesuffix("\\n") for row in stream]')
    elif kind == "match_rows" and old.strip() == "rows = process.stdout.splitlines(keepends=True)":
        new = 'from io import StringIO\n' + indent + 'rows = list(StringIO(process.stdout))'
    else:
        return None
    return {"old": old, "new": indent + new}
