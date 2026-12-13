"""Read small numeric examples from failing pytest nodes, never execute test syntax."""

import ast
import math
from pathlib import Path
from modai.core.decisions import test_file
from modai.security import sensitive_path


def simple(value, depth=0):
    if depth > 3:
        return False
    if isinstance(value, (list, tuple)):
        return len(value) <= 8 and all(simple(v, depth + 1) for v in value)
    return (
        value is None
        or isinstance(value, bool)
        or isinstance(value, (int, float))
        and abs(value) <= 1e9
        and math.isfinite(value)
    )


def examples(function):
    # Only direct assertions. Conditional branches, variables, strings, arbitrary
    # expressions and nested functions do not define reliable literal examples.
    for stmt in function.body:
        if (
            isinstance(stmt, ast.Assert)
            and isinstance(stmt.test, ast.Compare)
            and len(stmt.test.ops) == 1
            and isinstance(stmt.test.ops[0], ast.Eq)
        ):
            left, right = stmt.test.left, stmt.test.comparators[0]
        elif (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Call)
            and isinstance(stmt.value.func, ast.Attribute)
            and stmt.value.func.attr == "assertEqual"
            and len(stmt.value.args) == 2
        ):
            left, right = stmt.value.args
        else:
            continue
        if isinstance(right, ast.Call):
            left, right = right, left
        if (
            not isinstance(left, ast.Call)
            or not isinstance(left.func, ast.Name)
            or left.keywords
            or len(left.args) > 6
        ):
            continue
        try:
            args = [ast.literal_eval(arg) for arg in left.args]
            expected = ast.literal_eval(right)
        except (ValueError, TypeError, RecursionError, SyntaxError):
            continue
        if simple(args) and simple(expected):
            yield f"{left.func.id}({', '.join(map(repr,args))}) == {expected!r}"


def infer(records, root, profile):
    found = []
    parsed = {}
    for node, failed, _ in records:
        if not failed:
            continue
        name, *parts = node.split("[", 1)[0].split("::")
        path = root / name
        if (
            not parts
            or not test_file(name)
            or Path(name).is_absolute()
            or path.resolve() != path
            or not path.is_file()
            or path.stat().st_size > 256000
            or sensitive_path(path, root, profile)
        ):
            continue
        if name not in parsed:
            if len(parsed) >= 16:
                break
            try:
                parsed[name] = ast.parse(path.read_bytes()).body
            except (ValueError, SyntaxError, RecursionError):
                continue
        body = parsed[name]
        for parent in parts[:-1]:
            body = next(
                (
                    c.body
                    for c in body
                    if isinstance(c, ast.ClassDef) and c.name == parent
                ),
                [],
            )
        for func in body:
            if (
                isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef))
                and func.name == parts[-1]
            ):
                for example in examples(func):
                    if len(example) <= 150 and example not in found:
                        found.append(example)
                        if len(found) == 6:
                            return found
    return found
