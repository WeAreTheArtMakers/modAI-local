"""Project-local retrieval index. Only references and fingerprints live here.

A successful run is provenance, not an endorsement of everything it said.
Keep excerpts untrusted and let the harness enforce the prompt budget.
"""
from __future__ import annotations

import hashlib
import re

from modai.models.execution import STOPS

from .conflicts import VERSIONED
from .readiness_memory import ReadinessMemory as ReadinessMemory

ENGINE = "Neural Memory Engine"


def enabled(db):
    return db.execute("SELECT 1 FROM maintenance WHERE key='engine_v1'").fetchone() is not None


def _fingerprint(body):
    match = VERSIONED.fullmatch(body.strip())
    if match:
        subject, revision, field, value = match.groups()
        # Keep identifiers case-sensitive, as they are in source code.
        return ("v:" + subject + "/" + field, subject, int(revision),
                hashlib.sha256(value.encode()).digest())
    digest = hashlib.sha256(body.encode()).digest()
    return digest, None, 0, digest


def add(db, index, run, body, verified):
    scope, subject, revision, value = _fingerprint(body)
    db.execute("INSERT INTO recall_index VALUES(?,?,?,?,?,?,?)",
               (index, run, scope, subject, revision, value, int(verified)))
    if verified:
        db.execute("INSERT OR IGNORE INTO dirty VALUES(?)", (scope,))


def refresh_run(db, run, verified, *, remove=False):
    """Also invalidate old winners when a transcript is demoted or truncated."""
    db.execute("INSERT OR IGNORE INTO dirty SELECT scope FROM recall_index WHERE run=?", (run,))
    db.execute("DELETE FROM hidden WHERE id IN (SELECT id FROM recall_index WHERE run=?)", (run,))
    if remove:
        db.execute("DELETE FROM pages WHERE rowid IN (SELECT id FROM recall_index WHERE run=?)", (run,))
        db.execute("DELETE FROM recall_index WHERE run=?", (run,))
    else:
        db.execute("UPDATE recall_index SET ok=? WHERE run=?", (int(verified), run))


def begin(db):
    db.execute("CREATE TEMP TABLE IF NOT EXISTS dirty(scope PRIMARY KEY) WITHOUT ROWID")


def resolve(db):
    """Reconcile only changed keys. Never use insertion order to settle a conflict."""
    for scope, in db.execute("SELECT scope FROM dirty"):
        rows = db.execute(
            "SELECT id,rev,value FROM recall_index WHERE scope=? AND ok=1 ORDER BY rev DESC,id DESC",
            (scope,))
        first = rows.fetchone()
        if not first:
            continue
        index, newest, value = first
        db.execute("DELETE FROM hidden WHERE id=?", (index,))
        conflict = False
        for other, rev, candidate in rows:
            if rev < newest:
                reason = "superseded"
            elif value != candidate:
                reason = "conflict"
                if not conflict:
                    db.execute("INSERT OR REPLACE INTO hidden VALUES(?,'conflict')", (index,))
                    conflict = True
            else:
                reason = "duplicate"
            db.execute("INSERT OR REPLACE INTO hidden VALUES(?,?)", (other, reason))
    db.execute("DELETE FROM dirty")


def prepare(db):
    """Migrate the current archive atomically once. A warm start never reads pages."""
    if not enabled(db):
        begin(db)
        db.execute("CREATE TABLE recall_index(id INTEGER PRIMARY KEY,run TEXT,scope,"
                   "subject TEXT,rev INTEGER,value BLOB,ok INTEGER)")
        db.execute("CREATE INDEX recall_run ON recall_index(run)")
        db.execute("CREATE INDEX recall_scope ON recall_index(scope,ok,rev DESC,id DESC)")
        db.execute("CREATE INDEX recall_subject ON recall_index(subject,ok,id DESC) WHERE subject IS NOT NULL")
        db.execute("DELETE FROM hidden")
        for row in db.execute("SELECT pages.rowid,pages.run,body,verified FROM pages JOIN runs USING(run)"):
            add(db, *row)
        resolve(db)
        db.execute("INSERT INTO maintenance VALUES('engine_v1',1)")
    counts = dict(duplicate=0, superseded=0, conflict=0)
    counts.update(db.execute("SELECT reason,count(*) FROM hidden GROUP BY reason"))
    return counts


def anchors(db, query, limit):
    """Look up identifiers directly, even when common words swamp full-text rank."""
    if not enabled(db):
        return []
    result = []
    terms = list(dict.fromkeys(re.findall(r"[\w.-]+", query[:2048])))[:24]
    for term in terms:
        for run, pos, body in db.execute("""
            SELECT i.run,p.pos,p.body FROM recall_index i JOIN pages p ON p.rowid=i.id
            WHERE i.subject=? AND i.ok=1 AND NOT EXISTS (SELECT 1 FROM hidden WHERE id=i.id)
            ORDER BY i.id DESC LIMIT ?
        """, (term, limit)):
            result.append(dict(run=run, offset=pos, excerpt=body[:540],
                               verified_run=True, via="revision"))
            if len(result) >= limit:
                return result
    return result

def promote(source, run_dir, state, profile):
    """Bind the trust transition to the isolated run, independent checks and patch."""
    from .long_memory import LongMemory
    from .project_history import _delivered, _test_verdict

    delivery = state.get("delivery") or {}
    if (state.get("workspace") != str(source.resolve()) or not state.get("isolated")
            or not state.get("long_memory") or state.get("cloud_coder")
            or state.get("status") != "completed" or not _test_verdict(state.get("verification"), True)
            or not _test_verdict(delivery, True) or delivery.get("error")
            or delivery.get("pytest_timed_out") or not _delivered(state, run_dir)):
        return False
    archive = LongMemory(source, profile)
    archive.sync(run_dir, verified=True)
    from .patch_memory import promote_repair
    promote_repair(archive, run_dir, state)
    from .guard_memory import remember as remember_guards
    remember_guards(archive, run_dir, state)
    from .step_memory import remember as remember_steps
    remember_steps(archive, run_dir, state)
    if "discovery" in state:
        from .repair_experience import remember
        remember(archive, run_dir, state)
    return True


# No failure, even a perfect match, can waive a test or grant write permission.
COMPACT_FAILURES = STOPS | frozenset({"syntax", "tests", "format", "repetition", "duplicate", "limit", "grammar"})


def compact_scope(state, engine_key):
    """Match the exact writer, checkout, protected tests, task and target."""
    import json
    scope = [state[k] for k in ("workspace", "base_commit", "test_baseline", "task", "compact_create")]
    return hashlib.sha256(json.dumps([engine_key, scope], sort_keys=True).encode()).hexdigest()


def compact_history(runs, current, scope, declined=None, traces=None, project_key=None, prior=None, routes=None, lessons=None):
    """Return only bounded structured feedback, never advice or code from another run."""
    import json
    from collections import Counter
    failures, verified, rejected = Counter(), Counter(), set()
    paths = sorted((p for p in runs.glob("*/state.json") if p.parent != current), reverse=True)
    for path in paths[:64]:
        try:
            if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > 2 << 20:
                continue
            state = json.loads(path.read_bytes())
            evidence = state.get("compact_experience")
            if not evidence or evidence["learn"] is not True:
                continue
            if evidence["scope"] != scope:
                if (prior is not None and project_key and evidence.get("project_key") == project_key
                        and state.get("status") == "completed" and state.get("patch")
                        and state.get("delivery", {}).get("verdict") == "PASS"
                        and not state.get("compact_writer")):
                    wins = {row["strategy"] for row in evidence["trials"][:3]
                            if row["result"] == "passed" and row["strategy"] in ("direct", "concise", "feedback")}
                    if len(wins) == 1:
                        prior[wins.pop()] += 1
                continue
            if lessons is not None:
                for draft in state.get("compact_handoff", {}).get("drafts", [])[:2]:
                    result, digest = draft.get("result"), draft.get("digest")
                    if (result in ("syntax", "tests") and isinstance(digest, str)
                            and re.fullmatch("[0-9a-f]{64}", digest)):
                        rejected.add(digest)
                        if len(lessons) < 6:
                            names = [n for n in draft.get("failed_tests", [])[:3]
                                     if isinstance(n, str) and re.fullmatch("test_[a-zA-Z0-9_]{1,64}", n)]
                            lessons.append((result, names))
            if routes is not None and not routes:
                # Only an identical, fully measured, unsuccessful plan may
                # save a reload. A completed delivery always takes precedence.
                probe = state.get("inference_readiness", {})
                quality = probe.get("code_quality", {})
                attempts = evidence.get("trials")
                if state.get("status") == "completed" and not state.get("compact_writer"):
                    routes.add("delivered")
                elif (state.get("status") == "needs_attention" and not state.get("patch")
                      and not state.get("changed_paths") and probe.get("status") == "ready"
                      and quality.get("mode") == "report" and quality.get("passed") is False
                      and isinstance(attempts, list) and len(attempts) == 3
                      and {r["strategy"] for r in attempts} == {"direct", "concise", "feedback"}
                      and all(r["result"] in STOPS | {"repetition", "grammar"}
                              and re.fullmatch("[0-9a-f]{64}", r["prompt_sha256"]) for r in attempts)):
                    routes.add("exhausted")
            for row in evidence["trials"][:3]:
                strategy, verdict = row["strategy"], row["result"]
                if strategy not in ("direct", "concise", "feedback"):
                    continue
                if verdict in COMPACT_FAILURES:
                    if verdict == "duplicate":
                        continue
                    failures[strategy] += 1
                    # A greedy writer will repeat identical bad prompts. Rephrasing
                    # or changing the output budget must allow a new attempt.
                    if (traces is not None and verdict in STOPS and isinstance(row.get("signature"), str)
                            and re.fullmatch("[a-f0-9]{64}", row["signature"])):
                        traces.add(row["signature"])
                    if declined is not None and verdict in STOPS | {"format", "repetition", "limit", "grammar"}:
                        key = row.get("prompt_sha256")
                        if isinstance(key, str) and re.fullmatch("[a-f0-9]{64}", key):
                            declined.setdefault(key, verdict)
                    if verdict in {"syntax", "tests"} and re.fullmatch("[a-f0-9]{64}", row.get("digest", "")):
                        rejected.add(row["digest"])
                elif (verdict == "passed" and state.get("status") == "completed" and state.get("patch")
                      and state.get("delivery", {}).get("verdict") == "PASS"):
                    verified[strategy] += 1
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
    return failures, verified, rejected
