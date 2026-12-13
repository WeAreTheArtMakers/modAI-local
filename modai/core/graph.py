"""Small, bounded graph of Python and JS/TS definitions and local imports."""
from __future__ import annotations

import ast
from contextvars import ContextVar
import hashlib
import json
import sys
import os
import posixpath
import re
from pathlib import Path

from modai.security import PRIVACY_PROFILES, redact, secure_atomic_text, sensitive_path

SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs")
SKIP = {"node_modules", "vendor", "dist", "coverage", "build", "__pycache__", "venv"}
# Only the installation's own generated checkouts. Other projects can have
# legitimate packages named memory/runs or memory/validation.
RUNTIME_MEMORY = Path(__file__).resolve().parents[2] / "memory"


def _parse(name, text):
    if name.endswith(".py"):
        root = ast.parse(text)
        symbols, imports = [], []
        for node in ast.walk(root):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                symbols.append(f"{node.name}@{node.lineno}")
            elif isinstance(node, ast.Import):
                imports.extend(alias.name.replace(".", "/") for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                prefix = ""
                if node.level:
                    prefix = posixpath.dirname(name) + "/" if "/" in name else ""
                    prefix += "../" * (node.level - 1)
                module = prefix + (node.module or "").replace(".", "/")
                imports.append(module)
                imports.extend(posixpath.join(module, alias.name) for alias in node.names)
        return symbols, imports
    symbols = []
    for number, line in enumerate(text.splitlines(), 1):
        found = re.match(r"\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:class|function|const|interface|type)\s+(\w+)", line)
        if found:
            symbols.append(f"{found[1]}@{number}")
    imports = [posixpath.join(posixpath.dirname(name), item) for item in
               re.findall(r"""(?:\bfrom\s*|\bimport\s*(?:\(\s*)?|\brequire\(\s*)['"](\.[^'"]+)['"]""", text)]
    return symbols, imports


# Redirect only the active writer checkout to the original project's index.
# Other temporary projects in this process retain their own scope.
index_scope = ContextVar("modai_graph_scope", default=None)
_INDEX_VERSION = f"1-{sys.version_info.major}.{sys.version_info.minor}"
_LIMIT = 4_000_000


def _load_index(workspace, profile):
    from modai.core.project_history import _notes_path

    if profile not in PRIVACY_PROFILES:
        return None, {}
    scope = index_scope.get()
    project = scope[1] if scope and scope[0] == workspace.resolve() else workspace
    try:
        path = _notes_path(project).with_suffix(f".{profile}.graph.json")
        if path.is_symlink() or path.parent.is_symlink():
            return None, {}
        if not path.exists() or path.stat().st_size > _LIMIT:
            return path, {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, RecursionError):
            return path, {}
        if (isinstance(data, dict) and data.get("version") == _INDEX_VERSION
                and isinstance(data.get("entries"), dict)):
            return path, data["entries"]
        return path, {}
    except (OSError, RuntimeError):
        return None, {}


def _valid(entry, fingerprint):
    if not isinstance(entry, dict) or entry.get("sha256") != fingerprint:
        return False
    for key, count in (("symbols", 100), ("imports", 150)):
        items = entry.get(key)
        if not isinstance(items, list) or len(items) > count or any(
                not isinstance(s, str) or len(s) > 512 for s in items):
            return False
    return True


def _store_index(path, entries):
    if path is None:
        return False
    try:
        payload = json.dumps({"version": _INDEX_VERSION, "entries": entries}, separators=(",", ":"))
        if len(payload) > _LIMIT:
            return False
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        secure_atomic_text(path, payload)
        return True
    except (OSError, ValueError):
        return False


def project_graph(workspace: Path, query: str, profile="guarded", *, limit=20, full_edges=False):
    cache_path, previous = _load_index(workspace, profile)
    fresh = {}
    parsed = reused = 0
    nodes = {}
    budget = 8_000_000
    scanned = 0
    skipped = 0
    own_installation = workspace.resolve() == RUNTIME_MEMORY.parent
    for directory, dirs, files in os.walk(workspace):
        base = Path(directory)
        if own_installation and base == workspace / "memory":
            dirs[:] = [d for d in dirs if d not in {"runs", "validation"}]
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP
                         and not (base / d).is_symlink())
        for filename in sorted(files):
            path = base / filename
            if path.suffix not in SUFFIXES or path.is_symlink() or sensitive_path(path, workspace, profile):
                continue
            scanned += 1
            if scanned > 600:
                break
            name = path.relative_to(workspace).as_posix()
            try:
                size = path.stat().st_size
                if size > min(256000, budget) or not path.is_file():
                    skipped += 1
                    continue
                budget -= size
                # Size and mtime alone miss a rapid equal-length replacement.
                raw = path.read_bytes()
                fingerprint = hashlib.sha256(raw).hexdigest()
                entry = previous.get(name)
                if _valid(entry, fingerprint):
                    reused += 1
                    fresh[name] = entry
                else:
                    parsed += 1
                    symbols, imports = _parse(name, raw.decode("utf-8"))
                    entry = dict(sha256=fingerprint, symbols=symbols[:100], imports=imports[:150])
                    if (_valid(entry, fingerprint) and redact(name) == name
                            and all(redact(v) == v for v in entry["symbols"] + entry["imports"])):
                        fresh[name] = entry
                # Cache raw imports. A newly created target can resolve an
                # existing import without reparsing its unchanged importer.
                nodes[name] = {"path": name, "symbols": list(entry["symbols"]),
                               "imports": entry["imports"], "used_by": []}
            except (OSError, SyntaxError, ValueError, RecursionError):
                skipped += 1
        if scanned > 600:
            break
    persisted = bool(cache_path) if previous == fresh else _store_index(cache_path, fresh)
    for name, node in nodes.items():
        edges = set()
        for target in node["imports"]:
            target = posixpath.normpath(target)
            choices = [target, target + ".py", target + "/__init__.py", "src/" + target + ".py"]
            choices += [target + part + ext for ext in SUFFIXES[1:] for part in ("", "/index")]
            match = next((x for x in choices if x in nodes and x != name), None)
            if match:
                edges.add(match)
        node["imports"] = sorted(edges)
        for edge in edges:
            nodes[edge]["used_by"].append(name)
    words = {w.strip(".") for w in re.findall(r"[\w./-]+", query.casefold())}
    def priority(name):
        node = nodes[name]
        terms = {name.casefold(), Path(name).name.casefold(), Path(name).stem.casefold()}
        symbols = {s.partition("@")[0].casefold() for s in node["symbols"]}
        return (-(2 * len(terms & words) + len(symbols & words)), -len(node["used_by"]), name)

    selected = []
    for name in sorted(nodes, key=priority):
        if query and priority(name)[0] == 0:
            continue
        row = nodes[name]
        if query:
            row["symbols"].sort(key=lambda s: s.partition("@")[0].casefold() not in words)
        selected.append(row if full_edges else {"path": name, "imports": row["imports"][:10],
                         "used_by": row["used_by"][:10], "symbols": row["symbols"][:16]})
        if len(selected) >= limit:
            break
    return {"files": len(nodes), "limited": scanned > 600 or bool(skipped), "matches": selected,
            "index": {"parsed": parsed, "reused": reused, "removed": len(previous.keys() - fresh.keys()),
                      "persistent": persisted}}
