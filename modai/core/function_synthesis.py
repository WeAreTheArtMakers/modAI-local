"""Synthesize bounded Python functions from protected examples, without executing model text."""
from __future__ import annotations

import ast
from dataclasses import dataclass
from itertools import product
import keyword
import operator
import re
import sys

from modai.quality.independent import integrity


@dataclass(frozen=True)
class Contract:
    module: str
    name: str
    params: tuple[str, ...]
    examples: tuple

    @property
    def text(self):
        return type(self.examples[0][1]) is str

    @property
    def path(self):
        return self.module.replace(".", "/") + ".py"

    @property
    def signature(self):
        return f"{self.name}({', '.join(self.params)})"


def public(name):
    return bool(name and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,47}", name)
                and not keyword.iskeyword(name))


def package_module(root, module):
    parts = (module or "").split(".")
    if len(parts) != 2 or not all(map(public, parts)):
        return False
    package, name = parts
    if (package in sys.stdlib_module_names or package in {"modai", "tests", "pytest", "setup"}
            or name in {"conftest", "setup"} or name.startswith("test_")):
        return False
    directory = root / package
    marker = directory / "__init__.py"
    return (directory.is_dir() and not directory.is_symlink() and marker.is_file()
            and not marker.is_symlink() and not (directory / name).exists()
            and not (directory / name).is_symlink())


def integer(node):
    sign = 1
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        sign, node = -1, node.operand
    if isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) <= 10**8:
        return sign * node.value
    raise ValueError("Compact examples require bounded integer literals")


def literal(node):
    if isinstance(node, ast.Constant) and type(node.value) is str:
        if len(node.value.encode("utf8")) > 1024:
            raise ValueError("Text example exceeds 1024 bytes")
        return node.value
    return integer(node)


def discover(root, protected, contracts=None):
    """Only top-level imports and direct assertions in pytest functions define contracts."""
    if not protected or integrity(root, protected).verdict != "PASS":
        raise ValueError("Compact functions need intact protected tests")
    entries = {}
    total = 0
    if contracts is not None and contracts not in protected:
        raise ValueError("Select a protected pytest file relative to the workspace")
    for path in sorted(protected) if contracts is None else [contracts]:
        if not path.endswith(".py") or not path.split("/")[-1].startswith("test_"):
            continue
        total += (root / path).stat().st_size
        if total > 256 * 1024:
            raise ValueError("Compact test discovery exceeds 256 KiB")
        try:
            tree = ast.parse((root / path).read_text(encoding="utf8"))
        except (SyntaxError, RecursionError) as exc:
            raise ValueError("Unreadable Compact test contract") from exc
        imports = {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and not node.level and (
                    public(node.module) or contracts and package_module(root, node.module)):
                for alias in node.names:
                    if alias.asname is None and public(alias.name):
                        if imports.setdefault(alias.name, node.module) != node.module:
                            raise ValueError("Ambiguous function import")
        for test in tree.body:
            if not isinstance(test, ast.FunctionDef) or not test.name.startswith("test_"):
                continue
            for stmt in test.body:
                if not isinstance(stmt, ast.Assert) or not isinstance(stmt.test, ast.Compare):
                    continue
                cmp = stmt.test
                call = cmp.left
                if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                        and call.func.id in imports and len(cmp.ops) == 1 and isinstance(cmp.ops[0], ast.Eq)):
                    continue
                name, module = call.func.id, imports[call.func.id]
                params = tuple(arg.arg for arg in call.keywords)
                if (call.args or not 1 <= len(params) <= 4 or not all(map(public, params))
                        or len(set(params)) != len(params) or module in sys.stdlib_module_names
                        or module in {"conftest", "pytest", "modai", "setup"} or module.startswith("test_")):
                    raise ValueError("Expected Python modules and one to four named arguments")
                owner, names, cases = entries.setdefault(name, (module, params, {}))
                if name in params or module != owner or set(params) != set(names):
                    raise ValueError("Inconsistent function signature")
                inputs = {arg.arg: literal(arg.value) for arg in call.keywords}
                key = tuple(inputs[p] for p in names)
                output = literal(cmp.comparators[0])
                if (any(type(v) is not type(output) for v in key)
                        or isinstance(output, str) and len(key) != 1
                        or cases and type(next(iter(cases.values()))) is not type(output)):
                    raise ValueError("Use integers or a single string argument with a string result")
                if cases.setdefault(key, output) != output or len(cases) > 32:
                    raise ValueError("Conflicting or excessive examples")
    specs = sorted((Contract(module, name, params, tuple(cases.items()))
                    for name, (module, params, cases) in entries.items()), key=lambda s: len(s.params))
    if not 2 <= len(specs) <= 5 or len({s.module.lower() for s in specs}) != len(specs):
        raise ValueError("Expected two to five distinct new modules, each with one function")
    if any(s.text != specs[0].text for s in specs):
        raise ValueError("Use a single contract domain per run")
    for s in specs:
        target = root / s.path
        if (len(s.examples) < 3 or target.exists() or target.is_symlink()
                or (root / s.module).exists() or (root / s.module).is_symlink()):
            raise ValueError("Each function requires three distinct examples and a fresh module")
    return specs


OPS = {"add": ("+", operator.add, ast.Add), "subtract": ("-", operator.sub, ast.Sub),
       "multiply": ("*", operator.mul, ast.Mult), "floor": ("//", operator.floordiv, ast.FloorDiv),
       "remainder": ("%", operator.mod, ast.Mod)}
MAX_STEPS = 300_000


def bounded(n):
    if abs(n) > 10**12:
        raise ArithmeticError
    return n


def atoms(spec, solved):
    """Dependencies must already be checked and bind exclusively to named parameters."""
    rows = [dict(zip(spec.params, args)) for args, _ in spec.examples]
    values = {}
    for prev, expr in solved.items():
        if prev.name not in spec.params and set(prev.params) <= set(spec.params):
            try:
                values[prev.signature] = tuple(compute(expr, row, solved) for row in rows)
            except ArithmeticError:
                continue
    for name in spec.params:
        values[name] = tuple(row[name] for row in rows)
    for n in (0, 1):
        values[str(n)] = (n,) * len(rows)
    return values


def compute(node, row, solved):
    if isinstance(node, ast.Name):
        return row[node.id]
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Call):
        prev = next(s for s in solved if s.name == node.func.id)
        return compute(solved[prev], row, solved)
    func = next(fn for _, fn, kind in OPS.values() if isinstance(node.op, kind))
    return bounded(func(compute(node.left, row, solved), compute(node.right, row, solved)))


def checked(node, spec, solved):
    """Canonical allowlist for both the direct model route and synthesized trees."""
    allowed = atoms(spec, solved)
    def visit(expr):
        if isinstance(expr, ast.BinOp) and type(expr.op) in {k for _, _, k in OPS.values()}:
            return 1 + visit(expr.left) + visit(expr.right)
        if isinstance(expr, (ast.Name, ast.Call, ast.Constant)) and ast.unparse(expr) in allowed:
            return 1
        raise ValueError("Unknown expression")
    if visit(node) > 15:
        raise ValueError("Expression is too large")
    for inputs, expected in spec.examples:
        if compute(node, dict(zip(spec.params, inputs)), solved) != expected:
            raise ValueError("Counterexample")
    return node


def infer(spec, solved, ranking, tick, stats):
    """Bottom-up enumeration. Keep one minimal expression per observed integer vector."""
    goal = tuple(output for _, output in spec.examples)
    seen = {}
    for text, values in atoms(spec, solved).items():
        seen.setdefault(values, text)
    sizes = {1: list(seen.items())}
    if goal in seen:
        return ast.parse(seen[goal], mode="eval").body
    stats.update(steps=0, pruned=0)
    order = list(dict.fromkeys([*ranking, *OPS]))
    for size in (3, 5, 7):
        sizes[size] = []
        for op in order:
            symbol, fn, _ = OPS[op]
            for left in range(1, size, 2):
                right = size - left - 1
                if op in ("add", "multiply") and left > right:
                    continue
                for (a, x), (b, y) in product(sizes[left], sizes[right]):
                    stats["steps"] += 1
                    if stats["steps"] % 1024 == 0:
                        tick()
                    if stats["steps"] > MAX_STEPS:
                        return None
                    try:
                        # At the final depth only exact solutions matter.
                        if size == 7 and fn(a[0], b[0]) != goal[0]:
                            continue
                        values = tuple(bounded(fn(u, v)) for u, v in zip(a, b))
                    except ArithmeticError:
                        continue
                    if values == goal:
                        stats.update(root=op, nodes=size, ranked=op in ranking)
                        return ast.parse(f"({x} {symbol} {y})", mode="eval").body
                    if values in seen or size == 7:
                        stats["pruned"] += 1
                        continue
                    seen[values] = f"({x} {symbol} {y})"
                    sizes[size].append((values, seen[values]))
    return None


def build(specs, tick, records, *, ranks=None, draft=None, hints=None, recipes=None):
    """Generate new modules from checked ASTs. No raw model statement reaches a file."""
    if specs and specs[0].text:
        if draft is not None or hints is None:
            raise ValueError("Text transforms require ranked or deterministic search")
        from .transform_solver import build_transforms
        return build_transforms(specs, tick, records, ranks, hints, recipes)
    functions = {}
    if draft is not None:
        tree = ast.parse(draft.strip())
        for fn in tree.body:
            if (not isinstance(fn, ast.FunctionDef) or fn.decorator_list or fn.returns
                    or fn.args.kwonlyargs or fn.args.posonlyargs or fn.args.defaults or fn.args.kwarg
                    or fn.args.vararg or any(a.annotation for a in fn.args.args) or getattr(fn, "type_params", ())
                    or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return)):
                raise ValueError("Expected plain Python functions")
            functions[fn.name] = (tuple(a.arg for a in fn.args.args), fn.body[0].value)
        if len(tree.body) != len(specs) or set(functions) != {s.name for s in specs}:
            raise ValueError("Incomplete function set")
    solved, sources = {}, {}
    for index, spec in enumerate(specs):
        tick()
        stats = dict(examples=len(spec.examples))
        records.append(stats)
        if draft is None:
            if hints is not None:
                from .adaptive_solver import refine
                expr = refine(spec, solved, ranks[index], tick, stats, hints)
            else:
                expr = infer(spec, solved, ranks[index], tick, stats)
            if expr is None:
                raise ValueError("No bounded solution")
        else:
            params, expr = functions[spec.name]
            if params != spec.params:
                raise ValueError("Incorrect arguments")
        checked(expr, spec, solved)
        deps = {node.func.id for node in ast.walk(expr) if isinstance(node, ast.Call)}
        headers = [f"from {s.module} import {s.name}" for s in solved if s.name in deps]
        source = ("\n".join(headers) + "\n\n\n" if headers else "")
        source += f"def {spec.signature}:\n    return {ast.unparse(expr)}\n"
        compile(source, spec.path, "exec")
        stats.update(dependencies=len(headers), checked=True)
        if recipes is not None:
            from .adaptive_solver import key, encode
            recipes[key(spec)] = encode(expr)
        solved[spec] = expr
        sources[spec.path] = source
    return sources
