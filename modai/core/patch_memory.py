"""Short-lived, content-addressed negative evidence for isolated Auto Mode.

The archive never supplies code, commands, file names or selectors. A hit can
only decline a candidate. A different candidate still needs every normal gate.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
import sys
import time

from modai.quality.change_history import _failures
from modai.quality.independent import digest
from modai.quality.review import _test_id
from modai.security import sensitive_path

TTL = 86400
LIMIT = 512
_UNAVAILABLE = (OSError, RuntimeError, ValueError, sqlite3.Error, subprocess.SubprocessError)


def _key(parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, separators=(",", ":")).encode()).digest()


def _git(root, *args):
    return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=root,
                                   stderr=subprocess.DEVNULL, timeout=3)


def _failures_in_candidate(checks, baseline, changed):
    for check in checks:
        if (check.name not in {"pytest", "pytest_impact"} or check.verdict != "FAIL"
                or check.details.get("exit_code") != 1 or not check.errors):
            continue
        tail = check.errors[0][-4000:]
        if re.search(r"(?i)timed? ?out|timeout|interrupted|\b[1-9]\d* errors?\b", tail):
            continue
        if not re.search(r"(?m)^E\s+(?:assert\s|AssertionError\b)", tail):
            # Limit runtime exceptions to a traceback pointing into the edited code.
            frame = re.search(r"(?m)^([^\n:]+\.py):\d+: (TypeError|ValueError|IndexError|KeyError|ZeroDivisionError)$", tail)
            if not frame or frame[1] not in changed or not re.search(r"(?m)^E\s+" + frame[2] + ":", tail):
                continue
        for node in _failures([check]):
            if _test_id(node, baseline):
                yield node


class PatchMemory:
    def __init__(self, archive, root, baseline, counters):
        self.path = archive.path
        self.profile = archive.profile
        self.root = Path(root).resolve()
        self.baseline = baseline
        self.counters = counters

    def _count(self, name):
        self.counters[name] = self.counters.get(name, 0) + 1

    def signature(self, changed, *, preview=None):
        """Bind exact resulting files to the original Git tree and protected inputs."""
        if (not self.baseline or not 1 <= len(changed) <= 8 or os.getenv("MODAI_TEST_LEARNING") == "0"
                or os.getenv("PYTEST_ADDOPTS") or os.getenv("MODAI_REVIEW_MAX_TESTS")):
            return None
        try:
            tree = _git(self.root, "rev-parse", "--verify", "HEAD^{tree}").decode().strip()
            dirty = _git(self.root, "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", "HEAD")
            names = set(os.fsdecode(p) for p in dirty.split(b"\0") if p)
            if names != (set() if preview is not None else set(changed)):
                return None
            untracked = _git(self.root, "ls-files", "--others", "--exclude-standard", "-z")
            if any(p and not {b"__pycache__", b".pytest_cache"}.intersection(p.split(b"/"))
                   for p in untracked.split(b"\0")):
                return None
            files = {}
            for name in changed:
                path = self.root / name
                if (not name.endswith(".py") or name in self.baseline or path.resolve() != path
                        or not path.is_relative_to(self.root) or not path.is_file()
                        or sensitive_path(path, self.root, self.profile)):
                    return None
                value = digest(path)
                if preview is not None:
                    before, after = preview
                    if len(changed) != 1 or value != hashlib.sha256(before).hexdigest():
                        return None
                    value = hashlib.sha256(after).hexdigest()
                files[name] = (value, path.stat().st_mode)
            return _key(["patch-1", self.profile, sys.version, platform.machine(), tree, self.baseline, files])
        except _UNAVAILABLE:
            return None

    def rejected(self, signature):
        if signature is None:
            return False
        try:
            with closing(sqlite3.connect(self.path, timeout=0.1)) as db:
                now = int(time.time())
                hit = db.execute("SELECT 1 FROM failed_patches WHERE signature=? AND seen BETWEEN ? AND ?",
                                 (signature, now - TTL, now)).fetchone()
            if hit:
                self._count("blocked")
                return True
        except sqlite3.Error:
            pass
        return False

    def observe(self, signature, changed, report):
        if signature is None or not any(c.name == "test_integrity" and c.verdict == "PASS" for c in report.checks):
            return
        failed = sorted(set(_failures_in_candidate(report.checks, self.baseline, changed)))
        if not failed or report.verdict != "FAIL" or signature != self.signature(changed):
            return
        try:
            with closing(sqlite3.connect(self.path, timeout=0.1)) as db, db:
                now = int(time.time())
                db.execute("INSERT OR REPLACE INTO failed_patches VALUES (?,?,?)", (signature, _key(failed), now))
                db.execute("DELETE FROM failed_patches WHERE seen NOT BETWEEN ? AND ?", (now - TTL, now))
                db.execute("DELETE FROM failed_patches WHERE rowid NOT IN "
                           "(SELECT rowid FROM failed_patches ORDER BY rowid DESC LIMIT ?)", (LIMIT,))
            self._count("learned")
        except sqlite3.Error:
            pass

    def repeated_insertion(self, call):
        """Preview the exact one-block edit before recording a mutation."""
        name = call.arguments["path"]
        edit, = call.arguments["edits"]
        try:
            path = self.root / name
            if path.resolve() != path or not path.is_relative_to(self.root) or path.stat().st_size > 2_000_000:
                return False
            raw = path.read_bytes()
            text = raw.decode("utf-8-sig").replace("\r\n", "\n")
            if text.count(edit["old"]) != 1:
                return False
            value = text.replace(edit["old"], edit["new"])
            if b"\r\n" in raw:
                value = value.replace("\n", "\r\n")
            encoded = value.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
            return self.rejected(self.signature([name], preview=(raw, encoded)))
        except _UNAVAILABLE:
            return False
