"""Bounded, advisory ordering of protected tests in the candidate checkout."""
from __future__ import annotations

import ast
from collections import deque
from pathlib import Path
import re
import subprocess

from modai.core.decisions import test_file
from modai.core.graph import project_graph
from modai.orchestration.durable import git
from modai.quality.review_plan import _calls, _definitions, _test_calls


def changed_symbols(root, path, profile):
    definitions = _definitions(root, path, profile)
    if not definitions or not (root / ".git").exists():
        return set()
    diff = git(root, "--literal-pathspecs", "diff", "--no-textconv", "--no-ext-diff", "-U0", "HEAD", "--", path)
    hunks = [(int(pos), max(1, int(count or 1)))
             for pos, count in re.findall(rb"^@@ -[0-9,]+ \+(\d+)(?:,(\d+))? @@", diff, re.M)[:256]]
    result = set()

    def visit(node, parent=""):
        name = parent
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = f"{parent}.{node.name}" if parent else node.name
            if not isinstance(node, ast.ClassDef) and any(
                start <= node.end_lineno and start + size > node.lineno for start, size in hunks
            ):
                result.add(name)
        for child in ast.iter_child_nodes(node):
            visit(child, name)

    for definition in definitions:
        visit(definition)
    return result


def _changed_functions(root, path, profile):
    return {name.rsplit(".", 1)[-1] for name in changed_symbols(root, path, profile)}


def prioritize(root: Path, changed, baseline, profile, exclude=(), limit=4):
    """Follow imports backwards, propagating names of callers up to three hops."""
    if not baseline or limit < 1:
        return []
    try:
        sources = sorted(p for p in set(changed) if p.endswith(".py") and p not in baseline)[:8]
        if not sources:
            return []
        affected = {p: _changed_functions(root, p, profile) for p in sources}
        if not any(affected.values()):
            return []
        graph = project_graph(root, "", profile, limit=600, full_edges=True)
        edges = {row["path"]: row["used_by"] for row in graph["matches"]}
        todo = deque((path, symbols, 0) for path, symbols in affected.items() if symbols)
        seen, ranked, definitions = set(), {}, {}
        while todo and len(seen) < 80:
            path, symbols, depth = todo.popleft()
            key = (path, frozenset(symbols))
            if key in seen or depth >= 3:
                continue
            seen.add(key)
            for target in sorted(edges.get(path, [])):
                if len(definitions) >= 80 and target not in definitions:
                    continue
                if test_file(target):
                    if target not in baseline or not (Path(target).match("test*.py") or target.endswith("_test.py")):
                        continue
                    if target not in definitions:
                        definitions[target] = list(_test_calls(root, target, profile))
                    for node, calls, strings in definitions[target]:
                        hits = symbols & calls
                        indirect = symbols & strings
                        if node in exclude or not (hits or indirect):
                            continue
                        score = (depth + 1, not bool(hits), -len(hits), len(calls), node)
                        ranked[node] = min(score, ranked.get(node, score))
                elif target not in baseline and depth < 2:
                    if target not in definitions:
                        definitions[target] = _definitions(root, target, profile)
                    callers = {fn.name for obj in definitions[target] for fn in ast.walk(obj)
                               if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                               and any(name in symbols for _, name in _calls(fn))}
                    if callers:
                        todo.append((target, callers, depth + 1))
        return [row[-1] for row in sorted(ranked.values())[:limit]]
    except (OSError, ValueError, RecursionError, RuntimeError, subprocess.SubprocessError):
        # Partial or unreadable indexes cannot change the normal verification path.
        return []
