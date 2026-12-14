"""Rank source/test relationships for a bounded, read-only investigation.

Static signals only decide which existing tests to execute. A hypothesis is
never a failure, and no project code is imported into the planner.
"""
from __future__ import annotations

import ast
from pathlib import Path

from modai.core.decisions import test_file
from modai.core.graph import project_graph
from modai.quality.review_relations import sites, valid
from modai.security import redact, sensitive_path


def _definitions(root, path, profile):
    source = root / path
    try:
        if (not source.is_relative_to(root) or source.resolve() != source or source.suffix != ".py"
                or source.stat().st_size > 256000 or sensitive_path(source, root, profile)
                or not path.isprintable() or redact(path) != path):
            return []
        tree = ast.parse(source.read_text(encoding="utf-8"))
        return [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    except (OSError, ValueError, SyntaxError, RecursionError, RuntimeError):
        return []


def _calls(fn):
    for call in ast.walk(fn):
        if isinstance(call, ast.Call):
            yield call, getattr(call.func, "attr", None) or getattr(call.func, "id", "")


def _signals(fn):
    # A locale-sensitive file read feeding a source or structured text parser
    # has an additional, independently runnable Python diagnostic.
    readers = {}
    supported = set()
    for stmt in ast.walk(fn):
        if isinstance(stmt, (ast.Assign, ast.Return, ast.Expr)) and stmt.lineno == stmt.end_lineno:
            supported.add(stmt.lineno)
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            readers[stmt.targets[0].id] = stmt.value
    for call, symbol in _calls(fn):
        if symbol in {"parse", "loads"} and call.args and isinstance(call.func, ast.Attribute):
            owner = call.func.value
            if not isinstance(owner, ast.Name) or (owner.id, symbol) not in {
                    ("ast", "parse"), ("json", "loads"), ("tomllib", "loads")}:
                continue
            arg = call.args[0]
            read = readers.get(arg.id) if isinstance(arg, ast.Name) else arg
            if (isinstance(read, ast.Call) and not read.args and not read.keywords
                    and isinstance(read.func, ast.Attribute) and read.func.attr == "read_text"
                    and read.lineno in supported and read.lineno == read.end_lineno):
                yield 0, "implicit_text_encoding", read.lineno
        if symbol in {"int", "float", "loads", "fromisoformat"} and call.args:
            if not isinstance(call.args[0], ast.Constant):
                yield 2, "input_conversion", call.lineno
    # pathlib overloads /. Only demote likely joins, leaving the ordinary
    # test suite and numeric // and % diagnostics untouched.
    path_values = {
        node.value for node in ast.walk(fn) if isinstance(node, ast.Attribute)
        and node.attr in {"is_file", "is_dir", "is_symlink", "resolve", "read_bytes", "read_text",
                          "write_text", "write_bytes", "relative_to", "exists", "rglob", "mkdir"}
    }
    path_names = {node.id for node in path_values if isinstance(node, ast.Name)}
    path_names.update(arg.arg for arg in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)
                      if isinstance(arg.annotation, ast.Name) and arg.annotation.id == "Path")
    joins = {value for name, value in readers.items() if name in path_names}
    # A direct path method call or a chained join is also evidence about
    # its leftmost operand. Do not propagate across a different operator.
    for expr in path_values | joins:
        while isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Div):
            expr = expr.left
        if isinstance(expr, ast.Name):
            path_names.add(expr.id)
    for op in ast.walk(fn):
        if (isinstance(op, ast.BinOp) and isinstance(op.op, (ast.Div, ast.FloorDiv, ast.Mod))
                and not isinstance(op.right, ast.Constant)):
            left = op.left
            while isinstance(left, ast.BinOp) and isinstance(left.op, ast.Div):
                left = left.left
            if isinstance(op.op, ast.Div) and (
                op in joins or op in path_values or isinstance(op.right, ast.JoinedStr)
                or (isinstance(left, ast.Name) and left.id in path_names)
                or (isinstance(left, ast.Call) and isinstance(left.func, ast.Name) and left.func.id == "Path")
            ):
                yield 3, "path_join", op.lineno
            else:
                yield 1, "variable_divisor", op.lineno


def _test_calls(root, path, profile):
    for function in _definitions(root, path, profile):
        if isinstance(function, ast.ClassDef) or not function.name.startswith("test_") or function.decorator_list:
            continue
        node = f"{path}::{function.name}"
        if len(node) > 320 or redact(node) != node or node.startswith(("-", "@")):
            continue
        calls, arguments = set(), set()
        for call, name in _calls(function):
            calls.add(name)
            arguments.update(arg.value for arg in call.args
                             if isinstance(arg, ast.Constant) and isinstance(arg.value, str))
        yield node, calls, arguments


def hypotheses(root: Path, baseline, profile, *, limit=4):
    """Favor direct calls in protected tests, then diversify across modules."""
    rows = project_graph(root, "", profile, limit=600, full_edges=True)["matches"]
    tests = {}
    ranked = []
    relations = []
    for row in rows:
        name = row["path"]
        if name in baseline or test_file(name) or not name.endswith(".py"):
            continue
        linked = [t for t in row["used_by"] if t in baseline and test_file(t) and t.endswith(".py")]
        if not linked:
            continue
        for path in linked:
            if path not in tests:
                tests[path] = list(_test_calls(root, path, profile))
        linked_calls = [item for path in linked for item in tests[path]]
        for fn in _definitions(root, name, profile):
            if isinstance(fn, ast.ClassDef):
                for kind, method, line in sites(fn):
                    relation = [kind, fn.name, method]
                    if not valid(relation) or redact(fn.name) != fn.name:
                        continue
                    for node, calls, strings in linked_calls:
                        if method in calls or method in strings:
                            relations.append((method not in calls, -len(calls & {"ls", "find", "grep"}),
                                              len(calls), name, line, node, kind, relation))
                continue
            signals = list(_signals(fn))
            if not signals:
                continue
            rank, signal, line = min(signals)
            lines = tuple(sorted({pos for _, reason, pos in signals if reason == signal}))[:8]
            for node, calls, _ in linked_calls:
                if fn.name in calls:
                    ranked.append((rank, len(calls), name, line, node, signal, lines))
    ranked.sort()
    seen = set()
    plan = []
    for _, _, _, path, line, node, kind, relation in sorted(relations):
        if (path, line) in seen:
            continue
        seen.add((path, line))
        plan.append(dict(path=path, line=line, node=node, hypothesis=kind, relation=relation))
        if len(plan) >= limit:
            return plan
    for _, _, path, line, node, signal, lines in ranked:
        if path in seen or node in seen:
            continue
        # Include sibling tests for the same call site. A short happy path
        # can leave a restart or recovery branch completely unexercised.
        nodes = list(dict.fromkeys(other[4] for other in ranked if other[4] not in seen
                                  and other[2:4] == (path, line) and other[5] == signal))[:3]
        seen.update([path, *nodes])
        item = dict(path=path, line=line, node=node, nodes=nodes, hypothesis=signal)
        if signal == "implicit_text_encoding":
            item["warning_lines"] = list(lines)
        plan.append(item)
        if len(plan) >= limit:
            break
    return plan
