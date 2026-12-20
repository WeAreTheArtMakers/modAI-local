"""Neural Memory Engine v2. Retrieve a tested step by file, never an executable edit."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import re
import sqlite3
import sys

from .decision_evidence import snapshot
from .project_history import _delivered, _test_verdict
from .work_plan import FILE

MAX_STEPS = 512
MAX_CANDIDATES = 8


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).digest()


def _approved(state, run, workspace):
    checks = (state.get("verification"), state.get("delivery"))
    return (state.get("workspace") == str(workspace) and state.get("isolated")
            and state.get("long_memory") and state.get("offline")
            and not any(state.get(k) for k in ("cloud_allowed", "cloud_coder", "no_project_memory"))
            and state.get("status") == "completed" and all(_test_verdict(c, True) and any(
                item.get("name") == "test_integrity" and item.get("verdict") == "PASS"
                for item in c["checks"]) for c in checks)
            and not checks[1].get("pytest_timed_out") and not checks[1].get("error")
            and _delivered(state, run))


def _receipt(root, profile, state, path):
    """Recompute source, pytest, import and config fingerprints, including new edges."""
    item = state["staged"]["accepted"][path]
    symbol, node = item["target"], item["test"]
    if (symbol.partition(":")[0] != path or not FILE.fullmatch(path)
            or not FILE.fullmatch(node.partition("::")[0]) or len(symbol) + len(node) > 380
            or not any(c.get("name") == "stage_test" and c.get("verdict") == "PASS"
                       and c.get("details") == {"target": symbol, "node": node}
                       for c in state["verification"]["checks"])):
        return None
    _, inputs = snapshot(root, profile, symbol, node)
    if inputs[path] != item.get("sha256"):
        return None
    stamp = _key(sys.implementation.cache_tag, profile, symbol, node, inputs, state["delivery"]["sha256"])
    return stamp, symbol, node, len(inputs)


_ERRORS = (KeyError, TypeError, ValueError, OSError, RuntimeError, SyntaxError, OverflowError, AttributeError)


def remember(archive, run, state):
    """Store only bounded references and hashes. The original run remains authoritative."""
    if not state.get("staged") or not _approved(state, run, archive.workspace):
        return
    checkout = run / "checkout"
    if checkout.is_symlink() or not checkout.is_dir():
        return
    rows = []
    for path in list(state["staged"].get("accepted", {}))[:12]:
        try:
            result = _receipt(checkout, archive.profile, state, path)
            if result:
                rows.append((_key(path), run.name, result[0]))
        except _ERRORS:
            continue
    with closing(sqlite3.connect(archive.path, timeout=.5)) as db, db:
        db.execute("DELETE FROM step_v2 WHERE run=?", (run.name,))
        db.executemany("INSERT INTO step_v2 VALUES(?,?,?)", rows)
        db.execute("DELETE FROM step_v2 WHERE rowid IN "
                   "(SELECT rowid FROM step_v2 ORDER BY rowid DESC LIMIT -1 OFFSET ?)", (MAX_STEPS,))


def lookup(archive, targets, *, root=None, current=""):
    """Load only relevant receipts from the trusted run store, never run a test on recall."""
    if archive.runs is None:
        return []
    hits, inspected = [], 0
    with closing(sqlite3.connect(archive.path, timeout=.5)) as db:
        for path in dict.fromkeys(str(p) for p in targets if p):
            if len(hits) >= 2 or inspected >= MAX_CANDIDATES:
                break
            for name, stamp in db.execute(
                "SELECT s.run,s.stamp FROM step_v2 s JOIN runs r ON s.run=r.run "
                "WHERE s.scope=? AND s.run<>? AND r.verified=1 ORDER BY s.rowid DESC LIMIT ?",
                (_key(path), current, MAX_CANDIDATES - inspected)
            ):
                inspected += 1
                if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
                    continue
                run = archive.runs / name
                receipt = run / "state.json"
                try:
                    if (run.is_symlink() or receipt.is_symlink() or not receipt.is_file()
                            or receipt.stat().st_size > 2_000_000):
                        continue
                    state = json.loads(receipt.read_bytes())
                    if not isinstance(state, dict) or not _approved(state, run, archive.workspace):
                        continue
                    record = _receipt(root or archive.workspace, archive.profile, state, path)
                    if record and record[0] == stamp:
                        _, symbol, node, count = record
                        hits.append(dict(run=name, offset=-1 - len(hits), via="verified_step",
                                         verified_run=True, inputs=count, target=symbol, test=node,
                                         excerpt=f"Prior replay passed for {symbol} with {node} "
                                                 f"({count} matching files). Recheck after edits."))
                        break
                except _ERRORS:
                    continue
    return hits
