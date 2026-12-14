"""Learn from rejected changes without persisting code, test names or pytest output."""

from __future__ import annotations

import ast
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

from modai.core.project_history import _notes_path
from modai.quality.impact import changed_symbols
from modai.quality.independent import CONFIG, digest
from modai.quality.review import _test_id
from modai.quality.review_plan import _definitions

LIMIT = 256
DAY = 86400
_ERRORS = (OSError, RuntimeError, ValueError, TypeError, OverflowError, subprocess.SubprocessError)
_FAILURE = re.compile(r"^FAILED ([\w./-]+\.py::\w+(?:::\w+)?)(?=\[|\s|$)", re.M)
_HEX = re.compile("[0-9a-f]{64}")


def _hash(*values):
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def _read(path, now):
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size > 160_000:
        return []
    try:
        rows = json.loads(path.read_bytes())
    except (ValueError, RecursionError):
        return []
    if not isinstance(rows, list) or len(rows) > LIMIT:
        return []
    return [
        row
        for row in rows
        if isinstance(row, list)
        and len(row) == 6
        and all(isinstance(v, str) and _HEX.fullmatch(v) for v in row[:4])
        and isinstance(row[4], int)
        and not isinstance(row[4], bool)
        and 1 <= row[4] <= 8
        and isinstance(row[5], int)
        and now - 30 * DAY <= row[5] <= now
    ]


def _append(path, items, now):
    # Losing a hint is preferable to blocking a verifier waiting for the history lock.
    if os.name != "posix" or path.parent.is_symlink() or path.is_symlink():
        return 0
    import fcntl
    from modai.security import secure_atomic_text

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(str(path) + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows = _read(path, now)
        seen = {tuple(row[:4]) for row in rows}
        fresh = [row for row in items if tuple(row[:4]) not in seen]
        if fresh:
            secure_atomic_text(path, json.dumps((rows + fresh)[-LIMIT:], separators=(",", ":")))
        return len(fresh)
    finally:
        os.close(fd)


def _nodes(root, file, profile):
    """Reconstruct selectors from protected Python definitions, never from memory."""
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    for node in _definitions(root, file, profile):
        if isinstance(node, functions) and node.name.startswith("test"):
            yield f"{file}::{node.name}"
        elif isinstance(node, ast.ClassDef):
            for method in node.body:
                if isinstance(method, functions) and method.name.startswith("test"):
                    yield f"{file}::{node.name}::{method.name}"


def _failures(checks):
    for check in checks:
        if (
            check.name not in {"pytest", "pytest_impact"}
            or check.verdict != "FAIL"
            or check.details.get("exit_code") != 1
        ):
            continue
        for error in check.errors[:1]:
            # The existing runner clips large logs. A missing summary gives no evidence.
            tail = error[-4000:]
            if not re.search(r"\b[1-9]\d* failed\b", tail):
                continue
            for node in _FAILURE.findall(tail)[:16]:
                if check.name == "pytest" or node in check.details.get("nodes", ()):
                    yield node


def rank_score(observations):
    """One vote per distinct change, halved each week and shared by touched symbols."""
    return sum(2 ** (-age_days / 7) / width for age_days, width in observations)


class ChangeHistory:
    def __init__(self, project, root, baseline, changed, profile):
        self.keys = set()
        self.cache = {}
        self.root, self.baseline, self.profile = root, baseline, profile
        if not baseline or os.getenv("MODAI_TEST_LEARNING") == "0":
            return
        try:
            paths = sorted(p for p in set(changed) if p.endswith(".py") and p not in baseline)
            if not paths or len(paths) > 8:
                return
            keys = set()
            versions = []
            for name in paths:
                if Path(name).is_absolute() or ".." in Path(name).parts:
                    return
                symbols = changed_symbols(root, name, profile)
                if not symbols:
                    return
                keys.update(_hash(name, symbol) for symbol in symbols)
                versions.append((name, digest(root / name)))
            if len(keys) > 8:
                return
            self.path = _notes_path(project).with_suffix(f".{_hash(profile)[:16]}.changes")
            self.config = _hash(sorted((k, v) for k, v in baseline.items() if Path(k).name in CONFIG))
            self.patch = _hash(versions)
            self.keys = keys
        except _ERRORS:
            return

    def _tests(self, file):
        if file not in self.cache:
            target = self.root / file
            if (
                not target.is_relative_to(self.root)
                or target.resolve() != target
                or target.stat().st_size > 256_000
                or digest(target) != self.baseline[file]
            ):
                self.cache[file] = {}
                return self.cache[file]
            self.cache[file] = {
                _hash(node): node
                for node in _nodes(self.root, file, self.profile)
                if _test_id(node, self.baseline)
            }
        return self.cache[file]

    def _version(self, file):
        return _hash(self.config, file, self.baseline[file])

    def remember(self, checks):
        if not self.keys:
            return 0
        try:
            now = int(time.time())
            items = []
            for node in sorted(set(_failures(checks)))[:8]:
                file = node.partition("::")[0]
                if file not in self.baseline or node != self._tests(file).get(_hash(node)):
                    continue
                if digest(self.root / file) != self.baseline[file]:
                    continue
                for key in sorted(self.keys):
                    items.append([key, self._version(file), _hash(node), self.patch, len(self.keys), now])
            return _append(self.path, items, now) if items else 0
        except _ERRORS:
            return 0

    def ranked(self, exclude=(), limit=3):
        if not self.keys:
            return []
        try:
            now = int(time.time())
            rows = [r for r in _read(self.path, now) if r[0] in self.keys]
            if not rows:
                return []
            files = {self._version(p): p for p in self.baseline if p.endswith(".py")}
            votes = defaultdict(dict)
            for _, version, test, patch, width, stamp in reversed(rows):
                file = files.get(version)
                if not file:
                    continue
                if file not in self.cache and len(self.cache) >= 16:
                    continue
                node = self._tests(file).get(test)
                if not node or node in exclude:
                    continue
                votes[node][patch] = ((now - stamp) / DAY, width)
            scores = {node: rank_score(items.values()) for node, items in votes.items()}
            return [
                dict(node=node, changes=len(votes[node]), score=round(scores[node], 4))
                for node in sorted(scores, key=lambda k: (-scores[k], k))[:limit]
            ]
        except _ERRORS:
            return []
