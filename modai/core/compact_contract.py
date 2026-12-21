"""Small positive text requirements from previously failing, protected tests."""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import re


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if re.fullmatch(r"[A-Za-z][A-Za-z _-]{0,23}", node.value) and len(node.value.split()) <= 3:
            return node.value
    return None


def requirements(tree, names):
    """Read simple containment and exact counts. Ignore fixtures, calls and expected programs."""
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or fn.name not in names:
            continue
        for stmt in fn.body:
            if not isinstance(stmt, ast.Assert):
                continue
            expr = stmt.test
            args = expr.values if isinstance(expr, ast.BoolOp) and isinstance(expr.op, ast.And) else [expr]
            for test in args:
                if not isinstance(test, ast.Compare) or len(test.ops) != 1:
                    continue
                left, op, right = test.left, test.ops[0], test.comparators[0]
                if isinstance(op, ast.In) and isinstance(right, ast.Name) and literal(left):
                    yield literal(left), None
                if (isinstance(op, ast.Eq) and isinstance(left, ast.Call)
                        and isinstance(left.func, ast.Attribute) and left.func.attr == "count"
                        and isinstance(left.func.value, ast.Name) and len(left.args) == 1
                        and not left.keywords and literal(left.args[0])
                        and isinstance(right, ast.Constant) and type(right.value) is int and 1 <= right.value <= 9):
                    yield literal(left.args[0]), right.value


def collect(root, baseline, failures):
    if not failures or not isinstance(baseline, dict):
        return []
    root = Path(root).resolve()
    facts = []
    for name, expected in list(baseline.items())[:32]:
        path = root / name
        try:
            if (path.suffix != ".py" or not path.resolve().is_relative_to(root) or path.is_symlink()
                    or not path.is_file() or path.stat().st_size > 65536):
                continue
            blob = path.read_bytes()
            if hashlib.sha256(blob).hexdigest() != expected:
                continue
            for fact in requirements(ast.parse(blob), failures):
                if fact not in facts:
                    facts.append(fact)
                if len(facts) == 6:
                    return facts
        except (SyntaxError, ValueError, OSError, RecursionError, RuntimeError, UnicodeError):
            continue
    return facts
