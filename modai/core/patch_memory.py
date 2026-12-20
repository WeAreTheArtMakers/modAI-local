"""Short-lived, content-addressed repair evidence for isolated Auto Mode.

The archive never supplies code, commands, file names or selectors. All candidate
code comes from the current run and must pass every normal verification gate.
"""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import ast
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

from .repair_shape import fingerprint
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
        cause = "assertion"
        if not re.search(r"(?m)^E\s+(?:assert\s|AssertionError\b)", tail):
            # Limit runtime exceptions to a traceback pointing into the edited code.
            frame = re.search(r"(?m)^([^\n:]+\.py):\d+: (TypeError|ValueError|IndexError|KeyError|ZeroDivisionError)$", tail)
            if not frame or frame[1] not in changed or not re.search(r"(?m)^E\s+" + frame[2] + ":", tail):
                continue
            cause = frame[2]
        for node in _failures([check]):
            if _test_id(node, baseline):
                yield node, cause


class PatchMemory:
    def __init__(self, archive, root, baseline, counters, task=""):
        self.path = archive.path
        self.profile = archive.profile
        self.root = Path(root).resolve()
        self.baseline = baseline
        self.counters = counters
        self.task = _key(task).hex()
        self.scope = self.previous = self.hint = self.exact = None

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
            prefix = ["patch-1", self.profile, sys.version, platform.machine(), tree, self.baseline]
            self.scope = _key([*prefix, sorted(files), self.task])
            return _key([*prefix, files])
        except _UNAVAILABLE:
            return None

    def redirect(self, fallback):
        """Only fixed, local hints can influence the retry. Never replay a stored edit."""
        if not self.hint:
            return fallback
        self._count("guided")
        hint, branch = fallback
        return self.hint + " " + hint, branch

    def rejected(self, signature):
        self.hint = self.exact = None
        if signature is None or os.getenv("MODAI_TEST_LEARNING") == "0":
            return False
        try:
            with closing(sqlite3.connect(self.path, timeout=0.1)) as db:
                now = int(time.time())
                hit = db.execute(
                    "SELECT tests, scope, cause, strategy, "
                    "CASE WHEN NOT EXISTS (SELECT 1 FROM failed_patches b WHERE b.signature=o.success "
                    "AND b.seen BETWEEN ? AND ?) THEN success END FROM failed_patches f "
                    "LEFT JOIN outcomes_v4 o ON f.signature=o.failed "
                    "WHERE signature=? AND seen BETWEEN ? AND ?", (now - TTL, now, signature, now - TTL, now)).fetchone()
            if hit:
                self._count("blocked")
                self.previous = None
                tests, scope, cause, strategy, success = hit
                if scope and scope == self.scope and isinstance(tests, bytes) and len(tests) == 32:
                    self.previous = (signature, tests, scope)
                    if (isinstance(success, bytes) and len(success) == 32 and success != signature
                            and strategy in HINTS and cause in CAUSES):
                        if strategy == "exact_type":
                            self.exact = success
                        self.hint = f"Previous {cause} failure. " + HINTS[strategy]
                return True
        except sqlite3.Error:
            pass
        return False

    def observe(self, signature, changed, report):
        if signature is None or not any(c.name == "test_integrity" and c.verdict == "PASS" for c in report.checks):
            return
        self.counters.pop("candidate_pair", None)
        if report.verdict == "PASS":
            if (self.previous and self.previous[0] != signature and self.previous[2] == self.scope
                    and any(c.name == "pytest" and c.verdict == "PASS" and c.details.get("exit_code") == 0
                            for c in report.checks) and signature == self.signature(changed)):
                failed, tests, scope = self.previous
                self.counters["candidate_pair"] = [x.hex() for x in (failed, tests, scope, signature)]
            return
        evidence = sorted(set(_failures_in_candidate(report.checks, self.baseline, changed)))
        if not evidence or report.verdict != "FAIL" or signature != self.signature(changed):
            return
        tests = _key(sorted({node for node, _ in evidence}))
        shape = fingerprint(self, changed[0], failed=True) if len(changed) == 1 else None
        try:
            with closing(sqlite3.connect(self.path, timeout=0.1)) as db, db:
                now = int(time.time())
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("INSERT OR REPLACE INTO failed_patches VALUES (?,?,?)", (signature, tests, now))
                db.execute("INSERT OR REPLACE INTO outcomes_v4(failed,scope,cause) VALUES (?,?,?)",
                           (signature, self.scope, evidence[0][1]))
                if shape:
                    db.execute("INSERT OR REPLACE INTO patterns_v5(failed,shape) VALUES (?,?)", (signature, shape))
                db.execute("DELETE FROM outcomes_v4 WHERE failed NOT IN (SELECT signature FROM failed_patches)")
                db.execute("DELETE FROM failed_patches WHERE seen NOT BETWEEN ? AND ?", (now - TTL, now))
                db.execute("DELETE FROM failed_patches WHERE rowid NOT IN "
                           "(SELECT rowid FROM failed_patches ORDER BY rowid DESC LIMIT ?)", (LIMIT,))
            self.previous = (signature, tests, self.scope)
            self._count("learned")
        except sqlite3.Error:
            pass

    def _preview(self, call):
        """Preview the exact one-block edit before recording a mutation."""
        name = call.arguments["path"]
        edit, = call.arguments["edits"]
        try:
            path = self.root / name
            if path.resolve() != path or not path.is_relative_to(self.root) or path.stat().st_size > 2_000_000:
                return None
            raw = path.read_bytes()
            text = raw.decode("utf-8-sig").replace("\r\n", "\n")
            if text.count(edit["old"]) != 1:
                return None
            value = text.replace(edit["old"], edit["new"])
            if b"\r\n" in raw:
                value = value.replace("\n", "\r\n")
            encoded = value.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
            return self.signature([name], preview=(raw, encoded))
        except _UNAVAILABLE:
            return None

    def repeated_insertion(self, call):
        return self.rejected(self._preview(call))

    def analogous(self, call):
        """Ask once for a revision, without treating a new tree as an exact failure."""
        try:
            if self.exact or self._preview(call) is None:
                return False
            now = int(time.time())
            with closing(sqlite3.connect(self.path, timeout=0.1)) as db:
                rows = db.execute(
                    "SELECT p.shape FROM patterns_v5 p JOIN outcomes_v4 o ON p.failed=o.failed "
                    "JOIN failed_patches f ON f.signature=o.failed "
                    "WHERE p.confirmed=o.success AND o.strategy='exact_type' AND o.scope!=? "
                    "AND f.seen BETWEEN ? AND ? AND NOT EXISTS "
                    "(SELECT 1 FROM failed_patches b WHERE b.signature=o.success AND b.seen BETWEEN ? AND ?) "
                    "LIMIT ?", (self.scope, now - TTL, now, now - TTL, now, LIMIT)).fetchall()
            if rows:
                name = call.arguments["path"]
                edit, = call.arguments["edits"]
                source = (self.root / name).read_text(encoding="utf-8-sig")
                if source.count(edit["old"]) != 1:
                    return False
                shape = fingerprint(self, name, source.replace(edit["old"], edit["new"]), failed=True)
                if shape and (shape,) in rows:
                    self._count("analogous_guidance")
                    return True
        except _UNAVAILABLE:
            pass
        return False

    def reconstruct(self, call, plan):
        """Transform one live guard only if it reproduces the verified file byte for byte."""
        if not self.exact or not self.previous or self._preview(call) != self.previous[0]:
            return None
        proposal = deepcopy(call)
        edit, = proposal.arguments["edits"]
        lines = edit["new"].splitlines()
        index = plan[2]
        if (edit["old"] != plan[1] or index >= len(lines) or not lines[index].lstrip().startswith("if ")):
            return None
        line, count = re.subn(r"\bnot isinstance\(([a-zA-Z_]\w*), ([a-zA-Z_]\w*)\)",
                              r"type(\1) is not \2", lines[index], count=1)
        if not count:
            return None
        lines[index] = line
        edit["new"] = "\n".join(lines)
        if self._preview(proposal) != self.exact or self.scope != self.previous[2]:
            return None
        self._count("reconstructed")
        return proposal


CAUSES = {"assertion", "TypeError", "ValueError", "IndexError", "KeyError", "ZeroDivisionError"}
HINTS = {
    "exact_type": "A verified repair used an exact type check.",
    "boundary": "A verified repair checked the boundary before computing.",
    "guard": "A verified repair handled invalid input first.",
    "implementation": "A different implementation passed the full suite.",
}


def _strategy(patch):
    """Classify added guard predicates without retaining the predicate or its operands."""
    lines = [line[1:].strip() for line in patch.decode("utf-8").splitlines() if line.startswith("+")]
    for line in lines:
        if not line.startswith("if ") or not line.endswith(":") or len(line) > 512:
            continue
        try:
            test = ast.parse(line[3:-1], mode="eval")
        except (ValueError, SyntaxError, RecursionError):
            continue
        for node in ast.walk(test):
            if isinstance(node, ast.Compare) and isinstance(node.left, ast.Call) and (
                    isinstance(node.left.func, ast.Name) and node.left.func.id == "type"
                    and any(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops)):
                return "exact_type"
        if any(isinstance(n, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for n in ast.walk(test)):
            return "boundary"
        return "guard"
    return "implementation"


def promote_repair(archive, run_dir, state):
    """Called only by neural_memory.promote after both verification reports and delivery match."""
    from modai.quality.independent import snapshot
    pending = (state.get("patch_memory") or {}).get("candidate_pair")
    delivery = state.get("delivery") or {}
    passed = (delivery.get("pytest_counts") or {}).get("passed")
    changed = state.get("changed_paths")
    checkout = run_dir / "checkout"
    if (not isinstance(pending, list) or len(pending) != 4 or not isinstance(changed, list)
            or not all(isinstance(item, str) and re.fullmatch("[0-9a-f]{64}", item) for item in pending)
            or not all(isinstance(name, str) for name in changed)
            or state.get("no_project_memory") or not state.get("auto_mode") or state.get("transfer_from")
            or type(passed) is not int or passed < 1 or checkout.is_symlink()
            or not any(c.get("name") == "pytest" and c.get("verdict") == "PASS"
                       for c in delivery.get("checks", []))):
        return False
    failed, tests, scope, success = map(bytes.fromhex, pending)
    try:
        candidate = PatchMemory(archive, checkout, snapshot(checkout, archive.profile), {}, state.get("task", ""))
        if (failed == success or candidate.signature(changed) != success or candidate.scope != scope
                or _git(checkout, "rev-parse", "HEAD").decode().strip() != state.get("base_commit")):
            return False
        patch = _git(checkout, "diff", "--no-ext-diff", "--binary", "HEAD")
        if hashlib.sha256(patch).hexdigest() != delivery.get("sha256"):
            return False
        now = int(time.time())
        strategy = _strategy(patch)
        shape = (fingerprint(candidate, changed[0], failed=False)
                 if strategy == "exact_type" and len(changed) == 1 else None)
        with closing(sqlite3.connect(archive.path, timeout=0.1)) as db, db:
            result = db.execute(
                "UPDATE outcomes_v4 SET success=?,strategy=? WHERE failed=? AND scope=? "
                "AND EXISTS (SELECT 1 FROM failed_patches WHERE signature=? AND tests=? AND seen BETWEEN ? AND ?) "
                "AND NOT EXISTS (SELECT 1 FROM failed_patches WHERE signature=? AND seen BETWEEN ? AND ?)",
                (success, strategy, failed, scope, failed, tests, now - TTL, now, success, now - TTL, now))
            if result.rowcount == 1 and shape:
                db.execute("UPDATE patterns_v5 SET confirmed=? WHERE failed=? AND shape=?", (success, failed, shape))
            return result.rowcount == 1
    except _UNAVAILABLE:
        return False
