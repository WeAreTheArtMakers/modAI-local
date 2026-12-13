"""Opt-in boundary checks derived from direct assertions in protected Python tests."""

from __future__ import annotations

import ast
from itertools import islice
import re
import time

from modai.core.decisions import test_file
from modai.quality import case_probe
from modai.quality.probes import run_cases, validate_target
from modai.security import redact, sensitive_path


CRASHES = {"ValueError", "IndexError", "OverflowError", "ZeroDivisionError"}


def examples(tree):
    imports = {
        item.asname or item.name: node.module.replace(".", "/") + ".py:" + item.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module and not node.level
        for item in node.names
    }
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith("test"):
            continue
        for stmt in fn.body:
            if not isinstance(stmt, ast.Assert) or not isinstance(
                stmt.test, ast.Compare
            ):
                continue
            expr = stmt.test
            call = expr.left
            if (
                len(expr.ops) != 1
                or not isinstance(expr.ops[0], (ast.Is, ast.Eq))
                or not isinstance(call, ast.Call)
                or not isinstance(call.func, ast.Name)
                or call.func.id not in imports
                or call.keywords
                or not 1 <= len(call.args) <= 4
                or not isinstance(expr.comparators[0], ast.Constant)
            ):
                continue
            expected = expr.comparators[0].value
            if expected is not None and type(expected) not in (int, float, bool):
                continue
            if all(
                isinstance(a, ast.Constant)
                and isinstance(a.value, str)
                and len(a.value) <= 96
                and redact(a.value) == a.value
                for a in call.args
            ):
                yield (
                    imports[call.func.id],
                    dict(
                        args=[a.value for a in call.args],
                        expected=expected,
                        source="test",
                    ),
                )


def mutations(rows):
    seen = {tuple(row["args"]) for row in rows}
    for row in rows:
        for i, value in enumerate(row["args"]):
            for change in ("", ".", r"\g<0>..0", r"--\g<0>", " ", "−1"):
                args = row["args"].copy()
                args[i] = re.sub(r"\d+(?:\.\d+)?", change, value, count=1)
                if tuple(args) not in seen:
                    seen.add(tuple(args))
                    yield dict(args=args, expected=None, source="boundary")


def discover(root, baseline, profile, *, trusted, deadline=None):
    """Reproduce a parser crash or a documented spelling mismatch before proposing edits."""
    if not trusted:
        raise PermissionError("Input probes require trusted project commands")
    ends = min(
        time.monotonic() + 20, deadline if deadline is not None else float("inf")
    )
    words = case_probe.documented_words(root)
    variants = []
    groups = {}
    for name in sorted(baseline)[:200]:
        path = root / name
        if (
            not test_file(name)
            or not name.endswith(".py")
            or not path.is_relative_to(root)
            or path.resolve() != path
            or not path.is_file()
            or path.stat().st_size > 256000
            or sensitive_path(path, root, profile)
        ):
            continue
        if time.monotonic() >= ends:
            return None
        try:
            tree = ast.parse(path.read_bytes())
            if words and len(variants) < 12:
                variants.extend(islice(case_probe.labels(tree, words), 12 - len(variants)))
            for target, row in examples(tree):
                groups.setdefault(target, []).append(row)
        except (SyntaxError, ValueError, RecursionError):
            continue
    for target, rows in groups.items():
        if (
            len(rows) > 12
            or not any(r["expected"] is None for r in rows)
            or not any(r["expected"] is not None for r in rows)
        ):
            continue
        try:
            path, symbol = validate_target(root, target, profile)
            if (
                test_file(target.split(":")[0])
                or not path.is_file()
                or path.stat().st_size > 128000
            ):
                continue
            definitions = [
                f
                for f in ast.parse(path.read_bytes()).body
                if isinstance(f, ast.FunctionDef) and f.name == symbol
            ]
            if len(definitions) != 1 or definitions[0].decorator_list:
                continue
            fn = definitions[0]
            if not fn.returns or "None" not in ast.unparse(fn.returns):
                continue
            if any(
                isinstance(node, (ast.Raise, ast.Yield, ast.YieldFrom))
                for node in ast.walk(fn)
            ):
                continue
        except (ValueError, SyntaxError, RecursionError):
            continue
        contract = dict(target=target, oracle=None, discover=False)

        def check(cases, trace=False):
            return run_cases(
                root,
                dict(contract, cases=cases),
                profile,
                True,
                trace=trace,
                timeout=max(0.01, min(3, ends - time.monotonic())),
            )

        if time.monotonic() >= ends:
            break
        if "float" in ast.unparse(fn.returns):
            for row in rows:
                if (
                    isinstance(row["expected"], int)
                    and not isinstance(row["expected"], bool)
                    and abs(row["expected"]) <= 2**53
                ):
                    row["expected"] = float(row["expected"])
        if check(rows).verdict != "PASS":
            continue
        probe = check(list(mutations(rows))[:24])
        failures = [
            r for r in probe.details.get("failures", []) if r["actual"] in CRASHES
        ]
        if not failures or time.monotonic() >= ends:
            continue
        errors = [
            dict(args=r["args"], expected=None, source="boundary") for r in failures[:8]
        ]
        replay = check(errors[:1], trace=True)
        if (
            replay.details.get("line")
            and replay.details.get("failures")
            and replay.details["failures"][0]["actual"] == failures[0]["actual"]
        ):
            return dict(
                contract, cases=rows + errors, audit_line=replay.details["line"],
                audit_exception=failures[0]["actual"],
            )
    return case_probe.discover(root, variants, profile, trusted=trusted, deadline=ends)
