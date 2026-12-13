"""Compare tested label lookups with spellings actually used in project docs."""

from __future__ import annotations

import ast
import json
import re
import time
import unicodedata

from modai.core.decisions import test_file
from modai.quality.probes import run_cases, validate_target
from modai.security import redact


def documented_words(root):
    """Only index words with an expanding case fold. Never execute README examples."""
    path = root / "README.md"
    try:
        if not path.is_file() or path.resolve() != path or path.stat().st_size > 512000:
            return {}
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return {}
    words = {}
    for word in re.findall(r"\b[^\W\d_]{3,64}\b", text):
        folded = word.casefold()
        if len(folded) > len(word):
            plain = "".join(c for c in folded if not unicodedata.combining(c))
            if plain != folded:
                words[plain] = word
    return words


def labels(tree, words):
    """Match direct, literal test assertions, including imports through a module alias."""
    modules, functions = {}, {}
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom) and stmt.module and not stmt.level:
            for item in stmt.names:
                local = item.asname or item.name
                functions[local] = (stmt.module, item.name)
                modules[local] = stmt.module + "." + item.name
        if isinstance(stmt, ast.Import):
            for item in stmt.names:
                if item.asname or "." not in item.name:
                    modules[item.asname or item.name] = item.name
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith("test"):
            continue
        for node in fn.body:
            if not isinstance(node, ast.Assert) or not isinstance(node.test, ast.Compare):
                continue
            compare = node.test
            call = compare.left
            if (
                len(compare.ops) != 1
                or not isinstance(compare.ops[0], ast.Eq)
                or not isinstance(call, ast.Call)
                or len(call.args) != 1
                or call.keywords
                or not isinstance(call.args[0], ast.Constant)
            ):
                continue
            arg = call.args[0].value
            if not isinstance(arg, str) or len(arg) > 96 or redact(arg) != arg:
                continue
            if isinstance(call.func, ast.Name) and call.func.id in functions:
                module, symbol = functions[call.func.id]
            elif (
                isinstance(call.func, ast.Attribute)
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id in modules
            ):
                module, symbol = modules[call.func.value.id], call.func.attr
            else:
                continue
            expected = compare.comparators[0]
            if not (
                isinstance(expected, ast.List)
                and 1 <= len(expected.elts) <= 8
                and all(
                    isinstance(e, ast.Constant)
                    and isinstance(e.value, str)
                    and re.fullmatch(r"[\w.-]{1,40}", e.value)
                    and redact(e.value) == e.value
                    for e in expected.elts
                )
            ):
                continue
            for match in re.finditer(r"\b\w+\b", arg):
                variant = words.get(match.group().casefold())
                if variant:
                    changed = arg[: match.start()] + variant + arg[match.end() :]
                    yield (
                        module.replace(".", "/") + ".py:" + symbol,
                        arg,
                        changed,
                        [e.value for e in expected.elts],
                        match.group(),
                        variant,
                    )


def fold_argument(stmt):
    if (
        isinstance(stmt, ast.Assign)
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
        and stmt.lineno == stmt.end_lineno
    ):
        call = stmt.value
        if (
            isinstance(call, ast.Call)
            and not call.args
            and not call.keywords
            and isinstance(call.func, ast.Attribute)
            and call.func.attr in {"lower", "casefold"}
            and isinstance(call.func.value, ast.Name)
        ):
            return call.func.value.id
    return None


def folding_line(fn):
    args = fn.args.posonlyargs + fn.args.args
    if not args or fn.decorator_list:
        return None
    lines = [stmt.lineno for stmt in fn.body if fold_argument(stmt) == args[0].arg]
    return lines[0] if len(lines) == 1 else None


def discover(root, candidates, profile, *, trusted, deadline):
    if not trusted:
        raise PermissionError("Input probes require trusted project commands")
    for target, original, variant, expected, word, spelling in candidates[:12]:
        if time.monotonic() >= deadline:
            break
        try:
            path, symbol = validate_target(root, target, profile)
            if test_file(target.split(":")[0]) or path.stat().st_size > 128000:
                continue
            (fn,) = [
                n
                for n in ast.parse(path.read_bytes()).body
                if isinstance(n, ast.FunctionDef) and n.name == symbol
            ]
            line = folding_line(fn)
            if not line:
                continue
        except (ValueError, OSError, SyntaxError, RecursionError):
            continue
        cases = [
            dict(args=[value], expected=expected, source=source)
            for value, source in (
                (original, "test"),
                (original.upper(), "control"),
                (variant, "documentation"),
            )
        ]
        contract = dict(target=target, oracle=None, discover=False, cases=cases)

        def check(batch):
            return run_cases(
                root,
                dict(contract, cases=batch),
                profile,
                trusted,
                timeout=max(0.01, min(3, deadline - time.monotonic())),
            )

        failures = check(cases).details.get("failures", [])
        if (
            len(failures) != 1
            or failures[0]["source"] != "documentation"
            or time.monotonic() >= deadline
        ):
            continue
        try:
            observed = json.loads(failures[0]["actual"])
        except ValueError:
            continue
        # A changed order, a new label or an exception is a different problem.
        if not isinstance(observed, list) or len(observed) >= len(expected):
            continue
        remaining = iter(expected)
        if not all(label in remaining for label in observed):
            continue
        if check(cases[-1:]).details.get("failures") == failures:
            return dict(
                contract, audit_line=line, case_variant={"original": word, "documented": spelling}
            )
    return None
