"""Project-local structural evidence for a single, test-backed Python guard.

Only digests leave this module. A match can request a different candidate, never
supply an edit, suppress a verifier, or turn a similar change into a known failure.
"""
from __future__ import annotations

import ast
import hashlib
import platform
import subprocess
import sys

from modai.quality.independent import digest


def _normalize(fn):
    # Do not conflate globals or different closures with positional arguments.
    if (fn.decorator_list or fn.args.defaults or fn.args.kwonlyargs or fn.args.vararg
            or fn.args.kwarg or fn.args.posonlyargs or not fn.args.args):
        return False
    names = {arg.arg: "$" + str(i) for i, arg in enumerate(fn.args.args)}
    if names.keys() & {"type", "int", "isinstance", fn.name}:
        return False
    for node in ast.walk(fn):
        if node is not fn and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                                                ast.Lambda, ast.Global, ast.Nonlocal, ast.Import, ast.ImportFrom)):
            return False
        if isinstance(node, ast.Name) and node.id in names:
            if not isinstance(node.ctx, ast.Load):
                return False
            node.id = names[node.id]
        if isinstance(node, ast.arg):
            node.arg = names[node.arg]
    fn.name = "$subject"
    return True


def _predicate(guard, arguments, failed):
    if (not isinstance(guard, ast.If) or guard.orelse or len(guard.body) != 1
            or not isinstance(guard.body[0], ast.Return)):
        return False
    test = guard.test
    terms = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or) else [test]
    first = terms[0]
    if failed:
        if not isinstance(first, ast.UnaryOp) or not isinstance(first.op, ast.Not):
            return False
        call = first.operand
        if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name)
                or call.func.id != "isinstance" or call.keywords or len(call.args) != 2
                or not all(isinstance(a, ast.Name) for a in call.args)
                or call.args[0].id not in arguments or call.args[1].id != "int"):
            return False
        terms[0] = ast.parse(f"type({call.args[0].id}) is not int", mode="eval").body
        if first is test:
            guard.test = terms[0]
    return True


def _tests(tree, module, name):
    imported = False
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and not node.level and node.module == module:
            for item in node.names:
                if item.name == name and item.asname is None:
                    imported = True
                    item.name = "$subject"
    if not imported:
        return False
    called = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name:
            called = True
            node.func.id = "$subject"
    return called


def fingerprint(memory, name, candidate=None, *, failed):
    """Hash the precondition, hypothetical fix, protected tests and remaining Git entries."""
    from .patch_memory import _git, _key
    try:
        root = memory.root
        if len(memory.baseline) > 128 or (root / name).stat().st_size > 512000:
            return None
        old = ast.parse(_git(root, "show", "HEAD:" + name))
        new = ast.parse(candidate if candidate is not None else (root / name).read_bytes())
        if len(old.body) != len(new.body):
            return None
        pairs = [(a, b) for a, b in zip(old.body, new.body) if ast.dump(a) != ast.dump(b)]
        if len(pairs) != 1 or not all(isinstance(f, ast.FunctionDef) for f in pairs[0]):
            return None
        before, after = pairs[0]
        subject = before.name
        if (subject != after.name or len(after.body) != len(before.body) + 1
                or not _predicate(after.body[0], {a.arg for a in before.args.args}, failed)):
            return None
        guard = after.body.pop(0)
        if ast.dump(after) != ast.dump(before):
            return None
        after.body.insert(0, guard)
        if not _normalize(before) or not _normalize(after):
            return None
        # Keep call sites bound to the same positional contract after a rename.
        for tree in (old, new):
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == subject:
                    node.func.id = "$subject"
        tests = {}
        covered = False
        budget = 2_000_000
        for file, expected in sorted(memory.baseline.items()):
            path = root / file
            budget -= path.stat().st_size
            if (budget < 0 or path.resolve() != path or not path.is_relative_to(root)
                    or digest(path) != expected):
                return None
            tests[file] = expected
            if file.endswith(".py"):
                tree = ast.parse(path.read_bytes())
                if _tests(tree, name[:-3].replace("/", "."), subject):
                    covered = True
                    tests[file] = hashlib.sha256(ast.dump(tree).encode()).hexdigest()
        if not covered:
            return None
        # Conservatively bind transitive dependencies and project config too.
        rest = hashlib.sha256()
        for entry in _git(root, "ls-tree", "-rz", "HEAD").split(b"\0"):
            if entry:
                filename = entry.split(b"\t", 1)[1].decode()
                if filename != name and filename not in tests:
                    rest.update(entry + b"\0")
        return _key(["guard-v5", memory.profile, sys.version, platform.machine(), name, ast.dump(old),
                     ast.dump(new), tests, rest.hexdigest()])
    except (OSError, SyntaxError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
        return None
