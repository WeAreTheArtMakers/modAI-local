"""Independent edits anchored to the same original bytes. Never splice overlapping changes."""

from __future__ import annotations

import ast
import difflib
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Edit:
    path: str
    start: int
    stop: int
    replacement: bytes


def scopes(data):
    return sorted(
        (
            (min([n.lineno] + [d.lineno for d in n.decorator_list]) - 1, n.end_lineno, n.name)
            for n in ast.walk(ast.parse(data))
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ),
        key=lambda item: item[1] - item[0],
    )


def split_edits(path, before, after, mode):
    if mode == "file":
        return {path: Edit(path, 0, len(before.splitlines()), after)}
    if mode not in ("function", "line"):
        raise ValueError("Expected file, function or line")
    old, new = before.splitlines(True), after.splitlines(True)
    if max(len(old), len(new)) > 8000:
        raise ValueError("Use file mode for large sources")
    functions = scopes(before) if mode == "function" else []
    parts = {}
    for tag, i, j, k, end in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        changes = [(i, j, k, end)]
        if tag == "replace" and j - i == end - k:
            changes = [(i + n, i + n + 1, k + n, k + n + 1) for n in range(j - i)]
        for a, b, c, d in changes:
            where = next(((x, y, s) for x, y, s in functions if x <= a < y and b <= y), (a, b, "line"))
            parts.setdefault(where, []).append((a, b, new[c:d]))
    result = {}
    for (a, b, label), edits in parts.items():
        block = old[a:b]
        for i, j, text in reversed(edits):
            block[i - a : j - a] = text
        result[f"{path}:{label}@{a+1}-{b}"] = Edit(path, a, b, b"".join(block))
    return result


def render(original, edits):
    grouped = {}
    for edit in edits:
        grouped.setdefault(edit.path, []).append(edit)
    results = {}
    for path, hunks in grouped.items():
        lines = original[path].splitlines(True)
        limit = len(lines) + 1
        for h in sorted(hunks, key=lambda h: (h.start, h.stop), reverse=True):
            if h.stop > limit or h.start == limit:
                return None
            lines[h.start : h.stop] = [h.replacement]
            limit = h.start
        result = b"".join(lines)
        try:
            compile(result, path, "exec")
        except (SyntaxError, ValueError, OverflowError, RecursionError):
            return None
        results[path] = result
    return results


OPS = {
    ast.Sub: ("-", ["+", "*"]),
    ast.Add: ("+", ["-", "*"]),
    ast.Mult: ("*", ["+", "/"]),
    ast.Div: ("/", ["//", "*"]),
    ast.FloorDiv: ("//", ["/"]),
    ast.Lt: ("<", ["<=", ">"]),
    ast.LtE: ("<=", ["<", ">="]),
    ast.Gt: (">", [">=", "<"]),
    ast.GtE: (">=", [">", "<="]),
    ast.Eq: ("==", ["!="]),
    ast.NotEq: ("!=", ["=="]),
}


def mutations(path, data, lineno):
    """Never evaluate model text. Generate reversible edits on an executed line."""
    lines = data.splitlines(True)
    raw = lines[lineno - 1]
    for node in ast.walk(ast.parse(data)):
        if getattr(node, "lineno", None) != lineno or node.end_lineno != lineno:
            continue
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, int)
            and not isinstance(node.value, bool)
            and 0 <= node.value < 10**6
        ):
            a, b = node.col_offset, node.end_col_offset
            choices = [str(node.value + 1), str(node.value - 1)]
        elif isinstance(node, (ast.BinOp, ast.Compare)):
            if isinstance(node, ast.Compare) and len(node.ops) != 1:
                continue
            op, right = (
                (node.op, node.right) if isinstance(node, ast.BinOp) else (node.ops[0], node.comparators[0])
            )
            if type(op) not in OPS:
                continue
            symbol, choices = OPS[type(op)]
            a, b = node.left.end_col_offset, right.col_offset
            match = re.fullmatch(rb"[\s)]*(" + re.escape(symbol.encode()) + rb")[\s(]*", raw[a:b])
            if not match:
                continue
            a, b = a + match.start(1), a + match.end(1)
        else:
            continue
        for value in choices:
            yield Edit(path, lineno - 1, lineno, raw[:a] + value.encode() + raw[b:])

    yield from structural_edits(path, data, lineno)


def structural_edits(path, data, lineno):
    """Generate small reversible changes at one executed statement."""
    raw = data.splitlines(True)[lineno - 1]

    def edit(start, end, replacement=b""):
        return Edit(path, lineno - 1, lineno, raw[:start] + replacement + raw[end:])

    for node in ast.walk(ast.parse(data)):
        if getattr(node, "lineno", None) != lineno or node.end_lineno != lineno:
            continue
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and not (node.args or node.keywords)
        ):
            yield edit(node.func.end_col_offset, node.end_col_offset)
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
            yield edit(node.value.end_col_offset, node.end_col_offset)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            yield edit(node.col_offset, node.operand.col_offset)
        elif (
            isinstance(node, ast.Compare)
            and len(node.ops) == 1
            and isinstance(node.ops[0], (ast.Is, ast.IsNot))
        ):
            yield edit(
                node.left.end_col_offset,
                node.comparators[0].col_offset,
                b" is not " if isinstance(node.ops[0], ast.Is) else b" is ",
            )
        elif (
            isinstance(node, ast.Lambda)
            and isinstance(node.body, ast.UnaryOp)
            and isinstance(node.body.op, ast.Not)
        ):
            operand = node.body.operand
            if isinstance(operand, (ast.Name, ast.Attribute)) and node.args.args:
                args = ", ".join(a.arg for a in node.args.args)
                yield edit(operand.end_col_offset, operand.end_col_offset, ("(" + args + ")").encode())
        elif (
            isinstance(node, (ast.Tuple, ast.List))
            and 3 <= len(node.elts) <= 8
            and all(isinstance(e, ast.Constant) for e in node.elts)
        ):
            for i, element in enumerate(node.elts):
                if i:
                    yield edit(node.elts[i - 1].end_col_offset, element.end_col_offset)
                else:
                    yield edit(element.col_offset, node.elts[i + 1].col_offset)
