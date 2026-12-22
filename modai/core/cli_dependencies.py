"""Bounded cross-revision evidence for a previously tested CLI. No imports run."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import subprocess
import sys

from modai.orchestration.durable import git
from modai.quality.repair_dependencies import dependency_digest
from modai.security import sensitive_path

_UNAVAILABLE = (
    ValueError,
    SyntaxError,
    OSError,
    RecursionError,
    RuntimeError,
    subprocess.SubprocessError,
    UnicodeError,
)


def _static(tree):
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names):
            raise ValueError("unknown imported names")
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            names = (
                [n.module or ""]
                if isinstance(n, ast.ImportFrom)
                else [a.name for a in n.names]
            )
            for name in names:
                if name.split(".")[0] in {
                    "importlib",
                    "runpy",
                    "subprocess",
                    "ctypes",
                    "os",
                    "pathlib",
                    "pkgutil",
                }:
                    raise ValueError("dynamic dependency")
        if isinstance(n, ast.Name) and n.id in {
            "eval",
            "exec",
            "open",
            "compile",
            "globals",
            "locals",
            "getattr",
            "setattr",
            "vars",
            "__import__",
        }:
            raise ValueError("dynamic access")
        if isinstance(n, ast.Attribute) and (
            n.attr.startswith("__")
            or n.attr
            in {
                "modules",
                "path",
                "open",
                "read_text",
                "read_bytes",
                "load_module",
                "import_module",
            }
        ):
            raise ValueError("dynamic lookup")


def _leaf(tree):
    """Only trim an unambiguous direct import of a pure function-only module."""
    modules = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(
                a.name.split(".")[0] not in sys.stdlib_module_names for a in node.names
            ):
                return None
        if isinstance(node, ast.ImportFrom):
            if node.level or not node.module or "." in node.module:
                return None
            if node.module not in sys.stdlib_module_names:
                modules.setdefault(node.module, set()).update(
                    a.name for a in node.names
                )
    return next(iter(modules.items())) if len(modules) == 1 else None


def _functions(tree, names):
    funcs = {}
    for n in tree.body:
        if (
            not isinstance(n, ast.FunctionDef)
            or n.name in funcs
            or n.decorator_list
            or n.args.defaults
            or any(n.args.kw_defaults)
            or getattr(n, "type_params", [])
            or n.returns
            or any(isinstance(a, ast.arg) and a.annotation for a in ast.walk(n))
            or any(
                isinstance(a, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal))
                for a in ast.walk(n)
            )
        ):
            return tree
        funcs[n.name] = n
    if not names.issubset(funcs):
        return tree
    needed = set(names)
    todo = list(names)
    while todo:
        for n in ast.walk(funcs[todo.pop()]):
            if isinstance(n, ast.Name) and n.id in funcs and n.id not in needed:
                todo.append(n.id)
                needed.add(n.id)
    return ast.Module(
        body=[f for name, f in funcs.items() if name in needed], type_ignores=[]
    )


def snapshot(checkout, spec, text):
    if spec["kind"] != "argv":
        return None
    try:
        tree = ast.parse(text)
        _static(tree)
        leaf = _leaf(tree)
        files = set()

        def project(path, parsed):
            _static(parsed)
            files.add(path.as_posix())
            if leaf and path.as_posix() in {leaf[0] + ".py", "src/" + leaf[0] + ".py"}:
                return _functions(parsed, leaf[1])
            return parsed

        signature = dependency_digest(
            checkout, spec["target"], tree, "guarded", project=project
        )
        # The projection is valid only for a single reachable file.
        if leaf and len(files) > 1:
            signature = dependency_digest(checkout, spec["target"], tree, "guarded")
        return dict(version=1, sha256=signature, files=len(files))
    except _UNAVAILABLE:
        return None


def compatible(old, new, text):
    """A missed optimization is preferable to guessing about an input."""
    previous, current = old["base_commit"], new["base_commit"]
    proof = old.get("cli_dependencies")
    if (
        not proof
        or previous == current
        or not all(
            isinstance(s, str) and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", s)
            for s in (previous, current)
        )
    ):
        return False
    try:
        root = Path(new["workspace"])
        git(root, "merge-base", "--is-ancestor", previous, current, timeout=5)
        changes = git(
            root,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--name-status",
            "-z",
            previous,
            current,
            "--",
            timeout=5,
        )
        fields = changes.decode().split("\0")[:-1]
        if len(fields) > 128 or len(fields) % 2:
            return False
        for status, name in zip(fields[::2], fields[1::2]):
            path = Path(name)
            if (
                (root / path).is_symlink()
                or sensitive_path(root / path, root, "guarded")
                or (status != "D" and not (root / path).is_file())
            ):
                return False
            if (
                path.suffix in (".md", ".rst")
                and status in ("A", "M", "D")
                and (
                    path.parts[0] == "docs"
                    or name in ("README.md", "README.rst", "CHANGELOG.md")
                )
            ):
                continue
            if (
                status != "M"
                or path.suffix != ".py"
                or path.name
                in {
                    "setup.py",
                    "conftest.py",
                    "sitecustomize.py",
                    "usercustomize.py",
                    "__init__.py",
                }
            ):
                return False
        return proof == snapshot(new["checkout"], new["cli_contract"], text)
    except _UNAVAILABLE:
        return False
