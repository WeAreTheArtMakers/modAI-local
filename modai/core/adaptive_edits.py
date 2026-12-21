"""Small Python programs derived from execution evidence and protected examples."""
from __future__ import annotations

import ast
import sys

from modai.delivery_lab import read
from modai.security import sensitive_path
from . import function_synthesis as synth
from .decisions import test_file


def guards(name, source, executed, error, observations):
    """Synthesize only at a site reached with a known empty built-in input."""
    from .repo_repair import Option

    observed = {(line, index) for path, line, index in observations if path == name}
    if not observed:
        return
    lines = source.splitlines(keepends=True)
    tree = ast.parse(source)
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or fn.decorator_list:
            continue
        params = [arg.arg for arg in fn.args.posonlyargs + fn.args.args]
        empty = [arg for i, arg in enumerate(params) if (fn.lineno, i) in observed]
        if not empty:
            continue
        # Only descend into ordinary branches, not nested definitions or loops.
        branches = list(fn.body)
        for stmt in branches:
            if isinstance(stmt, ast.If):
                branches.extend(stmt.body)
                branches.extend(stmt.orelse)
            if stmt.lineno not in executed or stmt.end_lineno != stmt.lineno:
                continue
            old = lines[stmt.lineno - 1]
            if len(old) > 512 or source.count(old) != 1 or old.startswith("\t") or ";" in old:
                continue
            indent = old[:len(old) - len(old.lstrip())]
            if not indent or indent.strip(" "):
                continue

            def make(family, new):
                return Option(name, family, ((stmt.lineno, old, new),))

            if error == "exhaustion" and isinstance(stmt, ast.Expr):
                call = stmt.value
                if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name)
                        or call.func.id != "next" or len(call.args) != 1 or call.keywords
                        or not isinstance(call.args[0], ast.Name)):
                    continue
                iterator = call.args[0].id
                # Discarded next() only. The same iterator must be the result.
                final = fn.body[-1]
                if not (isinstance(final, ast.Return) and isinstance(final.value, ast.Name)
                        and final.value.id == iterator and fn.body[-2] is stmt):
                    continue
                yield make("guard", f"{indent}try:\n{indent}{old}{indent}except StopIteration:\n"
                                    f"{indent}{indent}return {iterator}\n")
                yield make("fallback", f"{indent}next({iterator}, None)\n")
            elif isinstance(stmt, ast.Return) and error in ("assertion", "index"):
                expr = stmt.value
                if not expr:
                    continue
                refs = {a.id for a in ast.walk(expr) if isinstance(a, ast.Name)}
                for param in empty:
                    if param not in refs:
                        continue
                    results = [p for p in params if p in refs and p != param]
                    results.extend(['""', param, "None"])
                    for result in results[:5]:
                        yield make("guard", f"{indent}if not {param}:\n{indent}{indent}return {result}\n{old}")
                        if isinstance(expr, ast.IfExp) and ast.unparse(expr.orelse) == result:
                            test = ast.unparse(expr.test)
                            if old.count(test) == 1:
                                yield make("fallback", old.replace(test, f"{param} and ({test})"))


def helpers(root, tests, error, tracked, tick, search=None):
    """Infer missing module functions from direct integer assertions in one failing test.

    A single option owns all dependent insertions. No AST or text from a model,
    test, or prior run is executed as a generated function.
    """
    from .repo_repair import Option

    if error[0] != "missing function":
        return
    file, _, test = tests.partition("::")
    tree = ast.parse(read(root / file, 256 << 10))
    imports = {a.name for node in tree.body if isinstance(node, ast.Import)
               for a in node.names if not a.asname and synth.public(a.name)}
    examples, anchors = {}, {}
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or fn.name != test or fn.decorator_list:
            continue
        for stmt in fn.body:
            if not isinstance(stmt, ast.Assert) or not isinstance(stmt.test, ast.Compare):
                continue
            check, call = stmt.test, stmt.test.left
            if (len(check.ops) != 1 or not isinstance(check.ops[0], ast.Eq) or not isinstance(call, ast.Call)
                    or not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name)
                    or not 1 <= len(call.args) <= 3 or call.keywords):
                continue
            module, symbol = call.func.value.id, call.func.attr
            path = module + ".py"
            target = root / path
            if (module not in imports or not synth.public(symbol) or path not in tracked or test_file(path)
                    or module in sys.stdlib_module_names or target.resolve() != target
                    or sensitive_path(target, root, "strict")):
                continue
            if module not in anchors:
                body = read(target, 128 << 10).decode()
                parsed = ast.parse(body)
                if not parsed.body or not body.endswith("\n") or not body.splitlines()[-1].strip():
                    continue
                last = body.splitlines(keepends=True)[-1]
                if body.count(last) != 1:
                    continue
                anchors[module] = (body, last)
            if symbol in anchors[module][0]:
                continue
            try:
                inputs = tuple(synth.integer(v) for v in call.args)
                output = synth.integer(check.comparators[0])
            except ValueError:
                continue
            examples.setdefault((module, symbol), []).append((inputs, output))
    if (tuple(error[1:]) not in examples or len(examples) > 3
            or len({m for m, _ in examples}) != len(examples)
            or len({f for _, f in examples}) != len(examples)):
        return
    specs = []
    for (module, symbol), rows in examples.items():
        if (not 3 <= len(rows) <= 32 or len({len(x) for x, _ in rows}) != 1
                or len(set(x for x, _ in rows)) < 3 or len(set(y for _, y in rows)) < 2):
            return
        params = tuple(f"arg{i+1}" for i in range(len(rows[0][0])))
        specs.append(synth.Contract(module, symbol, params, tuple(rows)))
    try:
        from . import verified_programs
        sources, program = verified_programs.build(specs, tick, search)
    except (ArithmeticError, ValueError):
        return
    group = []
    for spec in specs:
        body, last = anchors[spec.module]
        extra = sources[spec.path]
        # Imports are function-local to avoid changing module globals.
        header, _, function = extra.rpartition("\n\n\n")
        if header:
            opening, _, code = function.partition("\n")
            extra = opening + "\n" + "".join("    " + line + "\n" for line in header.splitlines()) + code
        new = last + "\n\n" + extra
        compile(body[:-len(last)] + new, spec.path, "exec")
        group.append(Option(spec.path, "synthesis", ((len(body.splitlines()), last, new),)))
    first = group[0]
    yield Option(first.path, first.family, first.edits, tuple(group[1:]), program)
