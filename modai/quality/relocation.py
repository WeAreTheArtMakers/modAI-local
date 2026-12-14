"""Check whether moving a small test workspace changes relative discovery.

Run only while observing an existing read-only pytest call. Never copy file
contents, follow symlinks, or rename the actual fixture.
"""
from __future__ import annotations

import ast
from copy import copy
import inspect
from pathlib import Path
import tempfile
import textwrap


def _parents(fn):
    # Vary ancestor names using simple directory names from the method's
    # exclusion sets. Ignore absolute paths, punctuation and hidden names.
    return sorted({v.value for node in ast.walk(fn) if isinstance(node, ast.Set)
                   for v in node.elts if isinstance(v, ast.Constant)
                   and isinstance(v.value, str) and v.value.isascii() and v.value.isalpha()
                   and len(v.value) <= 32})[:3]


def suspects(fn):
    """Restrict suggestions to filters over a directory iterator's path parts."""
    if fn.name not in {"ls", "find"} or not _parents(fn):
        return
    iterators = {loop.target.id for loop in ast.walk(fn)
                 if isinstance(loop, (ast.For, ast.comprehension)) and isinstance(loop.target, ast.Name)
                 and any(isinstance(n, ast.Attribute) and n.attr in {"glob", "rglob", "iterdir"}
                         for n in ast.walk(loop.iter))}
    filters = [n.iter for n in ast.walk(fn) if isinstance(n, ast.comprehension)]
    filters.extend(n.args[0] for n in ast.walk(fn) if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Attribute) and n.func.attr in {"intersection", "isdisjoint"}
                   and len(n.args) == 1)
    for node in filters:
        if (isinstance(node, ast.Attribute) and node.attr == "parts"
                and isinstance(node.value, ast.Name) and node.value.id in iterators):
            yield node


def check(original, receiver, result, call):
    if not isinstance(result, dict) or result.get("truncated") is not False:
        return None
    rows = result.get("entries", result.get("matches"))
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        return None
    root = receiver.workspace
    temp = Path(tempfile.gettempdir()).resolve()
    if (root.resolve() != root or root == temp or not root.is_relative_to(temp)
            or root.is_relative_to(Path.cwd())):
        return None
    shapes = []
    for row in rows:
        if not isinstance(row, str) or len(row) > 512:
            return None
        rel = Path(row)
        if (not rel.parts or rel.is_absolute() or ".." in rel.parts or len(rel.parts) > 12
                or (root / rel).resolve() != root / rel or not (root / rel).exists()):
            return None
        shapes.append((rel, (root / rel).is_dir()))
    fn = ast.parse(textwrap.dedent(inspect.getsource(original))).body[0]
    parents = _parents(fn)
    if not parents:
        return None
    with tempfile.TemporaryDirectory() as folder:
        def moved(parent, *, inside=False):
            view = copy(receiver)
            if view is receiver:
                raise ValueError("Cannot isolate listing")
            view.workspace = Path(folder).resolve() / parent / "project"
            for rel, directory in shapes:
                path = view.workspace / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                if directory:
                    path.mkdir(exist_ok=True)
                else:
                    path.touch(exist_ok=False)
            if inside:
                # Exclusions must continue to work *inside* the moved workspace.
                for name in parents:
                    hidden = view.workspace / name
                    hidden.mkdir(exist_ok=True)
                    (hidden / "hidden.txt").touch()
            return call(view)

        if moved("control_0") != result or moved("control_1", inside=True) != result:
            return None
        for parent in parents:
            other = moved(parent, inside=True)
            if not isinstance(other, dict) or other.keys() != result.keys():
                return None
            if other != result:
                return False
    return True
