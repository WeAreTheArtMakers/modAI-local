"""Short-lived advisory evidence for guards in one or more connected Python modules."""
from __future__ import annotations

import ast
from contextlib import closing
import hashlib
import os
import platform
import re
import sqlite3
import sys
import time

from modai.quality.independent import snapshot
from modai.security import sensitive_path
from .patch_memory import PatchMemory, TTL, LIMIT, _git, _key, _UNAVAILABLE
from .work_plan import FILE


HINTS = {
    "bounds": "Check both sides of the allowed range and its exact endpoints before computing.",
    "mapping": "Check a missing key separately from a valid falsy value before accessing the mapping.",
    "type": "Validate the input type before conversion or arithmetic. Check boolean inputs separately.",
}
_ERRORS = _UNAVAILABLE + (TypeError, SyntaxError, RecursionError, KeyError)


def _request(task):
    names = sorted(set(FILE.findall(task)))
    if not 1 <= len(names) <= 4 or any(not name.endswith(".py") for name in names):
        return None
    for family, pattern in (
        ("mapping", r"missing (?:key|field)|keyerror|eksik (?:anahtar|alan)"),
        ("bounds", r"out.of.range|boundary|bounds?|limit|between|aralık|sınır|upper|lower"),
        ("type", r"validate (?:input|type)|invalid type|typeerror|tür kontrol|girdi tür"),
    ):
        if re.search(r"\b(?:" + pattern + r")", task, re.I):
            return names, family
    return None


def _guards(tree):
    result = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        tags = set()
        for term in ast.walk(node.test):
            if isinstance(term, ast.Compare):
                if any(isinstance(op, (ast.Gt, ast.Lt, ast.GtE, ast.LtE)) for op in term.ops):
                    tags.add("bounds")
                if any(isinstance(op, (ast.In, ast.NotIn)) for op in term.ops):
                    tags.add("mapping")
            if (isinstance(term, ast.Call) and isinstance(term.func, ast.Name)
                    and term.func.id in ("type", "isinstance")):
                tags.add("type")
        result[ast.dump(node.test)] = tags
    return result


def _key_for(memory, names, family, *, learning):
    root = memory.root
    if not memory.baseline or len(memory.baseline) > 512:
        return None
    if not learning and (_git(root, "diff", "--name-only", "HEAD")
                         or _git(root, "ls-files", "--others", "--exclude-standard")):
        return None
    modules = {name[:-3].replace("/", "."): name for name in names}
    edges = {n: set() for n in names}
    for name in names:
        path = root / name
        if (name in memory.baseline or path.resolve() != path or not path.is_relative_to(root)
                or not path.is_file() or path.stat().st_size > 512000
                or sensitive_path(path, root, memory.profile)):
            return None
        blob = _git(root, "show", "HEAD:" + name)
        if len(blob) > 512000:
            return None
        tree = ast.parse(blob)
        if learning:
            before = _guards(tree)
            after = _guards(ast.parse(path.read_bytes()))
            if not any(family in after[g] for g in after.keys() - before.keys()):
                return None
        for node in ast.walk(tree):
            imports = []
            if isinstance(node, ast.ImportFrom) and not node.level:
                imports = [node.module]
            elif isinstance(node, ast.Import):
                imports = [item.name for item in node.names]
            for module in imports:
                if module in modules:
                    edges[name].add(modules[module])
                    edges[modules[module]].add(name)
    reached = {names[0]}
    for _ in names:
        reached |= set().union(*(edges[x] for x in reached))
    if len(reached) != len(names):
        return None
    # Bind all tracked dependencies, configs and test inputs. Only top-level
    # documentation may differ. No file content or model-supplied text is stored.
    tree = hashlib.sha256()
    for entry in _git(root, "ls-tree", "-rz", "HEAD").split(b"\0"):
        if entry and entry.split(b"\t", 1)[1] not in (b"README.md", b"CHANGELOG.md"):
            tree.update(entry + b"\0")
    return _key(["group-6", memory.profile, sys.version, platform.machine(), names, family,
                 tree.hexdigest(), memory.baseline])


def remember(archive, run_dir, state):
    """Called only after independent verification and a matching delivered patch."""
    request = _request(state.get("task") or "")
    delivery = state.get("delivery") or {}
    if (not request or not state.get("auto_mode") or not state.get("offline") or state.get("cloud_allowed")
            or state.get("no_project_memory") or state.get("transfer_from") or state.get("parent_job")
            or state.get("staged") or not state.get("write_allowed")
            or delivery.get("retry_skipped") or os.getenv("MODAI_TEST_LEARNING") == "0"):
        return
    names, family = request
    checkout = run_dir / "checkout"
    try:
        passed = (delivery.get("pytest_counts") or {}).get("passed")
        if (type(passed) is not int or passed <= 0 or sorted(state.get("changed_paths", [])) != names
                or not any(c.get("name") == "test_integrity" and c.get("verdict") == "PASS"
                           for c in state.get("verification", {}).get("checks", []))
                or not any(c.get("name") == "pytest" and c.get("verdict") == "PASS"
                           for c in delivery.get("checks", [])) or checkout.is_symlink()
                or _git(checkout, "rev-parse", "HEAD").decode().strip() != state.get("base_commit")
                or hashlib.sha256(_git(checkout, "diff", "--no-ext-diff", "--binary", "HEAD")).hexdigest()
                != delivery.get("sha256")):
            return
        memory = PatchMemory(archive, checkout, snapshot(checkout, archive.profile), {})
        success = memory.signature(names)
        key = success and _key_for(memory, names, family, learning=True)
        if not key:
            return
        now = int(time.time())
        with closing(sqlite3.connect(memory.path, timeout=.1)) as db, db:
            db.execute("DELETE FROM groups_v6 WHERE seen NOT BETWEEN ? AND ?", (now - TTL, now))
            db.execute("INSERT OR REPLACE INTO groups_v6 VALUES (?,?,?,?)", (key, success, len(names), now))
            db.execute("DELETE FROM groups_v6 WHERE rowid NOT IN "
                       "(SELECT rowid FROM groups_v6 ORDER BY seen DESC, rowid DESC LIMIT ?)", (LIMIT,))
    except _ERRORS:
        return


def recall(memory, task):
    request = _request(task)
    if (not request or os.getenv("MODAI_TEST_LEARNING") == "0" or os.getenv("PYTEST_ADDOPTS")
            or os.getenv("MODAI_REVIEW_MAX_TESTS")):
        return
    names, family = request
    try:
        now = int(time.time())
        with closing(sqlite3.connect(memory.path, timeout=.1)) as db:
            keys = db.execute("SELECT fingerprint FROM groups_v6 g WHERE files=? AND seen BETWEEN ? AND ? "
                              "AND NOT EXISTS (SELECT 1 FROM failed_patches f WHERE f.signature=g.success "
                              "AND f.seen BETWEEN ? AND ?) LIMIT ?", (len(names), now-TTL, now, now-TTL, now, LIMIT)).fetchall()
        if keys and (key := _key_for(memory, names, family, learning=False)) and (key,) in keys:
            memory._count("guard_guidance")
            extra = " Verify the same contract at each connected module." if len(names) > 1 else ""
            return HINTS[family] + extra
    except _ERRORS:
        return
