"""Neural Memory Engine v3. Retrieve prior deliveries by source or dependency, never an executable edit."""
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
    return stamp, symbol, node, inputs


_ERRORS = (KeyError, TypeError, ValueError, OSError, RuntimeError, SyntaxError, OverflowError, AttributeError)


def _episode(root, profile, state):
    """A file-level history only. Never present it as a verified symbol or recommendation."""
    from .decision_evidence import _file
    paths = state.get("changed_paths")
    if not isinstance(paths, list) or not 1 <= len(paths) <= 12:
        return None
    if not all(isinstance(p, str) and len(p) <= 160 and FILE.fullmatch(p) for p in paths):
        return None
    sources = {p: hashlib.sha256(_file(root, p, profile).read_bytes()).hexdigest() for p in paths}
    failures = {"swap pressure", "thermal pressure", "system pressure", "time budget",
                "timeout", "timed out", "incomplete response", "invalid tool", "turn limit"}
    reasons = sorted({i.get("reason") for i in state.get("attempt_failures", [])[-6:]
                      if isinstance(i, dict) and i.get("reason") in failures})
    stamp = _key(profile, sources, state["delivery"]["sha256"], reasons)
    return stamp, sources, reasons


def remember(archive, run, state):
    """Store only bounded references and hashes. The original run remains authoritative."""
    if not _approved(state, run, archive.workspace):
        return
    checkout = run / "checkout"
    if checkout.is_symlink() or not checkout.is_dir():
        return
    rows, edges, deliveries = [], [], []
    if not state.get("staged"):
        try:
            item = _episode(checkout, archive.profile, state)
            if item:
                deliveries = [(_key(p), run.name, item[0]) for p in item[1]]
        except _ERRORS:
            return
    for path in list((state.get("staged") or {}).get("accepted", {}))[:12]:
        try:
            result = _receipt(checkout, archive.profile, state, path)
            if result:
                rows.append((_key(path), run.name, result[0]))
                edges.extend((_key(p), _key(path), run.name) for p in result[3] if p != path)
        except _ERRORS:
            continue
    with closing(sqlite3.connect(archive.path, timeout=.5)) as db, db:
        db.execute("DELETE FROM step_v2 WHERE run=?", (run.name,))
        db.execute("DELETE FROM edges_v3 WHERE run=?", (run.name,))
        db.execute("DELETE FROM deliveries_v3 WHERE run=?", (run.name,))
        db.executemany("INSERT INTO edges_v3 VALUES(?,?,?)", edges)
        db.executemany("INSERT INTO deliveries_v3 VALUES(?,?,?)", deliveries)
        db.execute("DELETE FROM deliveries_v3 WHERE rowid IN "
                   "(SELECT rowid FROM deliveries_v3 ORDER BY rowid DESC LIMIT -1 OFFSET 1024)")
        db.executemany("INSERT INTO step_v2 VALUES(?,?,?)", rows)
        db.execute("DELETE FROM step_v2 WHERE rowid IN "
                   "(SELECT rowid FROM step_v2 ORDER BY rowid DESC LIMIT -1 OFFSET ?)", (MAX_STEPS,))
        if rows:
            db.execute("DELETE FROM edges_v3 WHERE NOT EXISTS "
                       "(SELECT 1 FROM step_v2 s WHERE s.run=edges_v3.run AND s.scope=edges_v3.scope)")


def lookup(archive, targets, *, root=None, current=""):
    """Load only relevant receipts from the trusted run store, never run a test on recall."""
    if archive.runs is None:
        return []
    hits, inspected = [], 0
    with closing(sqlite3.connect(archive.path, timeout=.5)) as db:
        for path in dict.fromkeys(str(p) for p in targets if p):
            if len(hits) >= 2 or inspected >= MAX_CANDIDATES:
                break
            for name, stamp, target, kind in db.execute("""
                WITH refs AS (
                    SELECT run,stamp,scope,0 k FROM step_v2 WHERE scope=:key
                    UNION ALL SELECT s.run,s.stamp,s.scope,1 FROM edges_v3 e
                        JOIN step_v2 s ON s.scope=e.scope AND s.run=e.run WHERE e.input=:key
                    UNION ALL SELECT run,stamp,scope,2 FROM deliveries_v3 WHERE scope=:key
                ) SELECT refs.run,stamp,scope,k FROM refs JOIN runs r USING(run)
                  WHERE refs.run<>:current AND r.verified=1 ORDER BY k,r.rowid DESC LIMIT :remaining
            """, dict(key=_key(path), current=current, remaining=MAX_CANDIDATES-inspected)):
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
                    active = root or archive.workspace
                    if kind == 2:
                        episode = _episode(active, archive.profile, state)
                        if not episode or path not in episode[1] or stamp != episode[0]:
                            continue
                        reasons = ", ".join(episode[2])
                        excerpt = f"Past clean delivery touched {path} ({len(episode[1])} matching files)."
                        if reasons:
                            excerpt += f" Earlier interruptions: {reasons}."
                        hits.append(dict(run=name, offset=-1-len(hits), via="delivery_history",
                                         verified_run=True, excerpt=excerpt + " Retest current behavior."))
                        break
                    source = next((p for p in list(state["staged"]["accepted"])[:12] if _key(p) == target), None)
                    if not source or any(h.get("run") == name and h.get("target", "").partition(":")[0] == source
                                         for h in hits):
                        continue
                    record = _receipt(active, archive.profile, state, source)
                    if record and record[0] == stamp and path in record[3]:
                        _, symbol, node, inputs = record
                        count = len(inputs)
                        hits.append(dict(run=name, offset=-1 - len(hits), via="verified_dependency" if kind else "verified_step",
                                         verified_run=True, inputs=count, target=symbol, test=node,
                                         excerpt=f"Prior replay passed for {symbol} with {node} "
                                                 f"({count} matching files). Recheck after edits."))
                        break
                except _ERRORS:
                    continue
    return hits
