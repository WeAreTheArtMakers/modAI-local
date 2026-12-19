"""Verified, project-scoped repair experience for local discovery.

The index stores hashes and run IDs only. A hit can select a locally derived
edit for a new trial, never skip a check or supply executable text.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

from .decision_evidence import snapshot
from .project_history import _delivered, _test_verdict

_LIMIT = 512


def _hash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def fingerprint(root, profile, target, node, state):
    """Ignore unrelated commits. Keep the full import closure and current prefix."""
    _, stamps = snapshot(root, profile, target, node)
    return _hash(["repair-v1", sys.implementation.cache_tag, str(Path(state["workspace"]).resolve()),
                  profile, target, node, stamps, state["test_baseline"],
                  sorted((k, item["sha256"]) for k, item in state["staged"]["accepted"].items())])


def _proved(run, state, workspace, target, key, digest):
    if not isinstance(state, dict):
        return False
    stage = state.get("staged", {}).get("accepted", {}).get(target.split(":")[0], {})
    node = stage.get("test")
    verification, delivery = state.get("verification"), state.get("delivery") or {}
    return (state.get("status") == "completed" and state.get("isolated") and state.get("offline")
            and state.get("long_memory") and not state.get("no_project_memory")
            and not state.get("cloud_allowed") and not state.get("cloud_coder")
            and state.get("workspace") == workspace and stage.get("target") == target
            and node and state.get("discovery", {}).get("witnesses", {}).get(target, {}).get("test") == node
            and stage.get("experience_key") == key and stage.get("sha256") == digest
            and not stage.get("replayed_from") and stage.get("replay_cases", 0) > 0
            and _test_verdict(verification, True) and _test_verdict(delivery, True)
            and any(c.get("name") == "stage_test" and c.get("verdict") == "PASS"
                    and c.get("details") == {"target": target, "node": node} for c in verification["checks"])
            and all(any(c.get("name") == "test_integrity" and c.get("verdict") == "PASS"
                        for c in result["checks"]) for result in (verification, delivery))
            and not delivery.get("pytest_timed_out") and not delivery.get("error")
            and _delivered(state, run))


def remember(archive, run, state):
    """Called only after clean delivery. Replayed fixes never vote for themselves."""
    if "discovery" not in state:
        return
    with closing(sqlite3.connect(archive.path, timeout=0.4)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS repair_experience(
            scope TEXT, inputs TEXT, run TEXT, digest TEXT, PRIMARY KEY(scope, inputs, run))""")
        db.execute("DELETE FROM repair_experience WHERE run=?", (run.name,))
        for entry in state["staged"]["accepted"].values():
            target, key, digest = entry["target"], entry.get("experience_key"), entry["sha256"]
            if key and _proved(run, state, state["workspace"], target, key, digest):
                db.execute("INSERT INTO repair_experience VALUES (?,?,?,?)",
                           (_hash(target), key, run.name, digest))
        db.execute("DELETE FROM repair_experience WHERE rowid IN "
                   "(SELECT rowid FROM repair_experience ORDER BY rowid DESC LIMIT -1 OFFSET ?)", (_LIMIT,))


def lookup(archive, current_run, workspace, target, key, base=None):
    """Require a live, verified source receipt and unanimous candidate hashes."""
    with closing(sqlite3.connect(archive.path, timeout=0.4)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='repair_experience'").fetchone():
            return {"status": "miss"}
        rows = db.execute("""SELECT e.inputs, e.run, e.digest, r.verified
            FROM repair_experience e LEFT JOIN runs r ON r.run=e.run
            WHERE e.scope=? AND e.run<>? ORDER BY e.rowid DESC""",
            (_hash(target), current_run.name)).fetchall()
    matches = [r for r in rows if r[0] == key]
    if not matches:
        return {"status": "stale" if rows else "miss"}
    if len({row[2] for row in matches}) > 1:
        return {"status": "conflict"}
    for _, name, digest, verified in matches[:4]:
        if not verified or not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,80}", name):
            continue
        run = current_run.parent / name
        receipt = run / "state.json"
        try:
            if (run.is_symlink() or receipt.is_symlink() or not receipt.is_file()
                    or receipt.stat().st_size > 4_000_000):
                continue
            previous = json.loads(receipt.read_bytes())
            if _proved(run, previous, workspace, target, key, digest):
                match = {"status": "candidate", "run": name, "digest": digest}
                if base:
                    match["cross_revision"] = previous["base_commit"] != base
                return match
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            continue
    return {"status": "unavailable"}
