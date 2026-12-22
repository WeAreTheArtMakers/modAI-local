"""Bounded static Python import snapshots. Never import or execute project code."""

from __future__ import annotations

import ast
from pathlib import Path

from modai.quality.failure_memory import fingerprint
from modai.security import sensitive_path

MAX_FILES = 96
MAX_BYTES = 2_000_000
MAX_IMPORTS = 2048


def _imports(tree, owner):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split("."), False
        elif isinstance(node, ast.ImportFrom):
            parent = []
            if node.level:
                if node.level >= len(owner.parts):
                    raise ValueError("relative import outside package")
                parent = list(owner.parts[:-node.level])
            base = parent + (node.module.split(".") if node.module else [])
            if base:
                yield base, bool(node.level)
            for alias in node.names:
                if alias.name != "*":
                    yield base + [alias.name], bool(node.level)


def dependency_digest(root, target, tree, profile, *, tracked=None, project=None):
    """Conservatively include both root and src candidates, plus package initializers."""
    root = Path(root).resolve(strict=True)
    target = Path(target)
    if target.is_absolute() or ".." in target.parts or target.suffix != ".py":
        raise ValueError("invalid source")
    if (root / "src").is_symlink():
        raise ValueError("linked source root")
    pending = [(target, tree)]
    visited = {target}
    files = {}
    remaining = MAX_BYTES
    budget = MAX_IMPORTS

    def include(relative):
        nonlocal remaining
        if relative in visited:
            return
        visited.add(relative)
        path = root / relative
        if path.is_symlink():
            raise ValueError("linked dependency")
        if not path.exists():
            return
        if (path.resolve(strict=True) != path or not path.is_file()
                or sensitive_path(path, root, profile)
                or (tracked is not None and relative.as_posix() not in tracked)
                or len(files) >= MAX_FILES):
            raise ValueError("unavailable dependency")
        limit = min(512000, remaining)
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError("dependency budget")
        remaining -= len(data)
        parsed = ast.parse(data)
        files[relative.as_posix()] = fingerprint(ast.dump(project(relative, parsed) if project else parsed))
        pending.append((relative, parsed))

    for directory in target.parents:
        if directory.parts:
            include(directory / "__init__.py")
    while pending:
        owner, parsed = pending.pop()
        for parts, relative in _imports(parsed, owner):
            budget -= 1
            if budget < 0 or len(parts) > 32:
                raise ValueError("import budget")
            for prefix in ([Path()] if relative else [Path(), Path("src")]):
                base = prefix
                for part in parts:
                    base = base / part
                    include(base.with_suffix(".py"))
                    directory = root / base
                    if directory.is_symlink():
                        raise ValueError("linked package")
                    if not directory.is_dir():
                        break
                    include(base / "__init__.py")
    return fingerprint("python-imports-v1", files)
