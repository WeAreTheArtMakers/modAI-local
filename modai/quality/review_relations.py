"""Check equivalent uses of read-only tools during existing pytest calls.

No imports from the target during planning. No fixture values leave pytest.
"""
from __future__ import annotations

import ast
import inspect
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch


if __package__:
    from . import counterexamples, line_boundaries, relocation
else:
    import counterexamples
    import line_boundaries
    import relocation


ERRORS = {**counterexamples.ERRORS, **line_boundaries.ERRORS, "relocation": "RelocationError",
          "negative_limit": "NegativeLimitError",
          "directory_input": "DirectoryInputError",
          "regex_option": "PatternOptionError", "page_boundary": "PageBoundaryError"}


def sites(cls):
    """Recognize narrow API shapes, including indirect calls through tool dispatch."""
    for fn in cls.body:
        if not isinstance(fn, ast.FunctionDef) or fn.decorator_list:
            continue
        args = {a.arg for a in fn.args.args + fn.args.kwonlyargs}
        yield from counterexamples.sites(fn, args)
        yield from line_boundaries.sites(fn, args)
        for node in relocation.suspects(fn):
            yield "relocation", fn.name, node.lineno
        if fn.name == "grep" and "pattern" in args:
            vectors = {n.targets[0].id for n in fn.body if isinstance(n, ast.Assign)
                       and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.List)
                       and n.value.elts and isinstance(n.value.elts[0], ast.Constant)
                       and n.value.elts[0].value == "rg"}
            for n in fn.body:
                if (isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                        and isinstance(n.value.func, ast.Attribute) and n.value.func.attr == "extend"
                        and isinstance(n.value.func.value, ast.Name) and n.value.func.value.id in vectors
                        and n.value.args and isinstance(n.value.args[0], ast.List)):
                    items = n.value.args[0].elts
                    if items and isinstance(items[0], ast.Name) and items[0].id == "pattern":
                        yield "regex_option", fn.name, n.lineno
        if fn.name in {"find", "ls"} and "limit" in args and any(
                isinstance(n, ast.Attribute) and n.attr == "rglob" for n in ast.walk(fn)):
            if ("path" in args and "limit" in {n.id for n in ast.walk(fn)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
                    and not any(isinstance(n, ast.Name) and n.id == "NotADirectoryError" for n in ast.walk(fn))):
                yield "directory_input", fn.name, fn.lineno
            if ("path" in args and fn.body[0].lineno == fn.lineno + 1
                    and any(isinstance(s, ast.Slice) and isinstance(s.upper, ast.Name)
                            and s.upper.id == "limit" for s in ast.walk(fn))
                    and not any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
                                and n.id == "limit" for n in ast.walk(fn))):
                yield "negative_limit", fn.name, fn.lineno
            for n in fn.body:
                if not isinstance(n, ast.Return) or not isinstance(n.value, ast.Dict):
                    continue
                for k, v in zip(n.value.keys, n.value.values):
                    if (isinstance(k, ast.Constant) and k.value == "truncated"
                            and isinstance(v, ast.Compare) and isinstance(v.ops[0], ast.GtE)
                            and isinstance(v.comparators[0], ast.Name) and v.comparators[0].id == "limit"):
                        yield "page_boundary", fn.name, n.lineno


def valid(relation):
    return (isinstance(relation, list) and len(relation) == 3
            and all(isinstance(v, str) and v.isidentifier() and len(v) <= 80 for v in relation)
            and not relation[1].startswith("_")
            and ((relation[0] in {"relocation", "negative_limit", "directory_input"} and relation[2] in {"find", "ls"}) or
                 line_boundaries.METHODS.get(relation[0]) == relation[2] or
                 counterexamples.METHODS.get(relation[0]) == relation[2] or
                 (relation[0], relation[2]) in {("regex_option", "grep"), ("page_boundary", "find"),
                                               ("page_boundary", "ls")}))


def compare(kind, result, args, repeat):
    """Return None for insufficient evidence, never treat an unobserved call as green."""
    if not isinstance(result, dict) or result.get("truncated") is not False:
        return None
    if kind == "regex_option":
        pattern = args.get("pattern")
        if (not isinstance(pattern, str) or not pattern.isascii() or not pattern.isalnum()
                or not result.get("matches")):
            return None
        # Both prefixes consume zero characters. Only the second starts with '-'.
        if repeat(pattern="[-]{0}" + pattern)["matches"] != result["matches"]:
            return None
        try:
            other = repeat(pattern="-{0}" + pattern)
        except RuntimeError as exc:
            if "unrecognized flag" in str(exc) or "unexpected argument" in str(exc):
                return False
            return None
        return other["matches"] == result["matches"]
    key = "entries" if "entries" in result else "matches"
    rows = result.get(key)
    if not isinstance(rows, list) or not 2 <= len(rows) <= 500:
        return None
    n = len(rows)
    wider = repeat(limit=n + 1)
    if wider.get(key) != rows or wider.get("truncated") is not False:
        return None
    exact, shorter = repeat(limit=n), repeat(limit=n - 1)
    if exact.get(key) != rows or shorter.get(key) != rows[:-1] or shorter.get("truncated") is not True:
        return None
    if not isinstance(exact.get("truncated"), bool):
        return None
    return not exact["truncated"]


def limit_check(method, receiver, result, call, *, directory=False):
    """Empty and nonempty pages must agree with a zero count for a negative budget."""
    import tempfile
    from copy import copy

    key = "entries" if method == "ls" else "matches"
    if not isinstance(result, dict) or not isinstance(result.get(key), list):
        return None
    view = copy(receiver)
    if view is receiver:
        return None
    with tempfile.TemporaryDirectory() as folder:
        view.workspace = Path(folder).resolve()
        options = {"pattern": "*"} if method == "find" else {"depth": 1}
        if directory:
            sample = view.workspace / "sample.txt"
            sample.touch()
            if call(view, path=".", limit=5, **options).get(key) != [sample.name]:
                return None
            try:
                child = call(view, path=sample.name, limit=5, **options)
            except NotADirectoryError:
                return True
            if child.get(key) == [] and child.get("truncated") is False:
                return False
            return None
        valid_limits = []
        for count in (0, 6):
            names = [f"row{i}" for i in range(count)]
            for name in names:
                (view.workspace / name).touch()
            for limit in (0, 1, count, count + 1, -1, -2, -8):
                page = call(view, path=".", limit=limit, **options)
                size = max(0, limit)
                ok = page.get(key) == names[:size] and page.get("truncated") is (count > size)
                if limit >= 0 and not ok:
                    return None
                valid_limits.append(ok)
        return all(valid_limits)


@contextmanager
def observe(root, spec, results):
    """Wrap a method already imported by the selected test for its call phase only."""
    kind, owner, method = spec["relation"]
    source = root / spec["path"]
    for module in tuple(sys.modules.values()):
        if getattr(module, "__file__", None) != str(source):
            continue
        cls = vars(module).get(owner)
        original = vars(cls).get(method) if isinstance(cls, type) else None
        if not inspect.isfunction(original) or Path(original.__code__.co_filename) != source:
            continue
        signature = inspect.signature(original)

        def wrapped(*args, **kwargs):
            result = original(*args, **kwargs)
            if not results:
                try:
                    bound = signature.bind(*args, **kwargs)

                    def rerun(receiver, **changes):
                        call = signature.bind(*args, **kwargs)
                        call.arguments[next(iter(signature.parameters))] = receiver
                        call.arguments.update(changes)
                        return original(*call.args, **call.kwargs)

                    if kind == "relocation":
                        same = relocation.check(original, args[0], result, rerun)
                    elif kind in {"negative_limit", "directory_input"}:
                        same = limit_check(method, args[0], result, rerun, directory=kind == "directory_input")
                    elif kind in line_boundaries.METHODS:
                        same = line_boundaries.check(kind, result, args[0], rerun)
                    elif kind in counterexamples.METHODS:
                        same = counterexamples.check(kind, result, args[0], rerun)
                    else:
                        same = compare(kind, result, bound.arguments, lambda **kw: rerun(args[0], **kw))
                    if same is not None:
                        results.append(same)
                except Exception:
                    pass  # An unsupported API or unstable fixture gives no evidence.
            return result

        with patch.object(cls, method, wrapped):
            yield
        return
    yield
