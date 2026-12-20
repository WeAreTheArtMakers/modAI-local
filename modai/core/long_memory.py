"""Incremental local search over append-only transcripts; no embedding model required."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from . import neural_memory as engine
from contextlib import closing
from pathlib import Path

from modai.core.project_history import _notes_path
from modai.security import PRIVACY_PROFILES, redact


class LongMemory:
    def __init__(self, workspace: Path, profile: str, *, runs=None):
        if profile not in PRIVACY_PROFILES:
            raise ValueError("Unknown privacy profile")
        self.workspace = workspace.resolve()
        self.profile = profile
        self.runs = Path(runs).resolve() if runs else None
        self.path = _notes_path(workspace).with_suffix(f".{profile}.sqlite3")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise ValueError("Invalid memory path")
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    run TEXT PRIMARY KEY, position INTEGER, verified INTEGER, chars INTEGER
                );
                CREATE TABLE IF NOT EXISTS hidden(id INTEGER PRIMARY KEY,reason TEXT);
                CREATE TABLE IF NOT EXISTS maintenance(key TEXT PRIMARY KEY, value INTEGER);
                CREATE TABLE IF NOT EXISTS step_v2(
                    scope BLOB,run TEXT,stamp BLOB,PRIMARY KEY(scope,run));
                CREATE TABLE IF NOT EXISTS edges_v3(
                    input BLOB,scope BLOB,run TEXT,PRIMARY KEY(input,scope,run));
                CREATE TABLE IF NOT EXISTS deliveries_v3(
                    scope BLOB,run TEXT,stamp BLOB,PRIMARY KEY(scope,run));
                CREATE TABLE IF NOT EXISTS failed_patches(
                    signature BLOB PRIMARY KEY, tests BLOB NOT NULL, seen INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS outcomes_v4(
                    failed BLOB PRIMARY KEY REFERENCES failed_patches(signature) ON DELETE CASCADE,
                    scope BLOB NOT NULL, cause TEXT NOT NULL, success BLOB, strategy TEXT);
                CREATE TABLE IF NOT EXISTS patterns_v5(
                    failed BLOB PRIMARY KEY REFERENCES failed_patches(signature) ON DELETE CASCADE,
                    shape BLOB NOT NULL, confirmed BLOB);
                CREATE TABLE IF NOT EXISTS groups_v6(
                    fingerprint BLOB PRIMARY KEY, success BLOB NOT NULL, files INTEGER NOT NULL, seen INTEGER NOT NULL);
                CREATE VIRTUAL TABLE IF NOT EXISTS pages USING fts5(
                    run UNINDEXED, pos UNINDEXED, body, tokenize='unicode61'
                );
            """)

    @staticmethod
    def _text(record):
        if record.get("type") == "message":
            msg = record.get("message", {})
            if msg.get("role") in ("tool", "user", "assistant"):
                return str(msg.get("content", "")).partition("\n\nCURRENT PROJECT TREE\n")[0]
        if record.get("type") == "verification":
            report = record.get("report", {})
            return json.dumps(
                {
                    "verdict": report.get("verdict"),
                    "paths": report.get("changed_paths"),
                    "failures": [
                        c.get("errors") for c in report.get("checks", []) if c.get("verdict") == "FAIL"
                    ],
                },
                ensure_ascii=False,
            )
        return ""

    def sync(self, run_dir: Path, verified=False):
        path = run_dir / "session.jsonl"
        if path.is_symlink() or not path.is_file():
            return
        run = run_dir.name
        with closing(sqlite3.connect(self.path)) as db, db, path.open("rb") as log:
            db.execute("BEGIN IMMEDIATE")
            position, chars, previous = db.execute(
                "SELECT position, chars, verified FROM runs WHERE run=?", (run,)
            ).fetchone() or (0, 0, 0)
            indexed = engine.enabled(db)
            if indexed:
                engine.begin(db)
            if position > path.stat().st_size:
                if indexed:
                    engine.refresh_run(db, run, False, remove=True)
                else:
                    db.execute("DELETE FROM hidden WHERE id IN (SELECT rowid FROM pages WHERE run=?)", (run,))
                    db.execute("DELETE FROM pages WHERE run=?", (run,))
                position, chars = 0, 0
            elif indexed and bool(previous) != bool(verified):
                engine.refresh_run(db, run, verified)
            log.seek(position)
            while line := log.readline():
                if not line.endswith(b"\n"):
                    break  # a concurrent append is not complete yet
                try:
                    text = redact(self._text(json.loads(line)))
                except (ValueError, AttributeError, TypeError):
                    text = ""
                for i in range(0, len(text), 1800):
                    body = text[i : i + 1900]
                    row = db.execute("INSERT INTO pages VALUES (?, ?, ?)", (run, position, body))
                    if indexed:
                        engine.add(db, row.lastrowid, run, body, verified)
                chars += len(text)
                position = log.tell()
            db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?, ?, ?, ?)", (run, position, int(verified), chars)
            )
            if indexed:
                engine.resolve(db)
            elif db.execute("SELECT 1 FROM maintenance WHERE key='enabled'").fetchone():
                engine.prepare(db)

    def maintain(self):
        """Create the retrieval index once, then update it transactionally on sync."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return engine.prepare(db)

    def recall(self, query, current="", *, limit=4):
        """Prefer applicable revision heads, then fill the remaining slots by relevance."""
        from .conflicts import reconcile

        limit = max(1, min(limit, 16))
        with closing(sqlite3.connect(self.path)) as db:
            hits = engine.anchors(db, query, limit)
        if len(hits) < limit:
            seen = {(h["run"], h["offset"], h["excerpt"]) for h in hits}
            for hit in self.search(query, current, limit=16):
                key = hit["run"], hit["offset"], hit["excerpt"]
                if key not in seen:
                    hits.append(dict(hit, via="text"))
                    seen.add(key)
        return reconcile(hits)[:limit]

    def window(self, query, current="", *, targets=(), tokens=400, root=None):
        """Build a bounded excerpt per active step. Never splice partial decisions."""
        from .conflicts import VERSIONED
        names = list(dict.fromkeys(Path(s).stem for s in targets if s))[:5]
        limit = min(4096, max(0, tokens * 4))
        # Avoid ranking the whole archive for generic words ("test", "fix")
        # when the current stage already has a matching verified decision.
        hits = []
        if names:
            with closing(sqlite3.connect(self.path)) as db:
                hits = engine.anchors(db, " ".join(names), 16)
                extra = engine.anchors(db, query, 4) if hits else []
        if hits:
            seen = {(h["run"], h["offset"]) for h in hits}
            hits += [h for h in extra if (h["run"], h["offset"]) not in seen]
        else:
            hits = self.recall(" ".join([*names, query]), current, limit=16)
        from .step_memory import lookup
        from .work_plan import FILE
        if limit and self.runs:
            targets = [*targets, *FILE.findall(query[:2048])][:12]
            hits = lookup(self, targets, root=root, current=current) + hits
        selected, included, used = [], set(), 0
        def priority(hit):
            match = next((n for n, name in enumerate(names) if name in hit["excerpt"]), len(names))
            return ({"verified_step": 0, "verified_dependency": 0, "delivery_history": 1, "revision": 1}.get(hit["via"], 2), match, not hit["verified_run"])
        # Spread the first pass across sessions. Repeated excerpts from a
        # single verbose writer must not displace an independent observation.
        pending = sorted(hits, key=priority)
        for distinct in (True, False):
            for hit in pending:
                if len(selected) >= 4:
                    break
                ref = (hit["run"], hit["offset"])
                if ref in included or (distinct and any(run == ref[0] for run, _ in included)):
                    continue
                prefix = f"{ref[0]}@{ref[1]} "
                remaining = limit - used - len(prefix.encode()) - int(bool(selected))
                text = hit["excerpt"]
                if len(text.encode()) > remaining:
                    if remaining < 96 or hit["via"] in {"revision", "verified_step", "verified_dependency", "delivery_history"} or VERSIONED.fullmatch(text.strip()):
                        continue
                    text = text.encode()[:remaining-3].decode(errors="ignore") + "…"
                selected.append(dict(hit, excerpt=text))
                included.add(ref)
                used += len((prefix + text).encode()) + int(len(selected) > 1)
        return dict(hits=selected, bytes=used, limit=limit, candidates=len(hits))

    def trace(self, query):
        counts = self.maintain()
        from .patch_memory import TTL
        now = int(time.time())
        with closing(sqlite3.connect(self.path)) as db:
            active = db.execute("SELECT count(*) FROM failed_patches "
                                "WHERE seen BETWEEN ? AND ?", (now - TTL, now)).fetchone()[0]
            links, patterns = db.execute(
                "SELECT count(*),count(p.confirmed) FROM outcomes_v4 o JOIN failed_patches f ON f.signature=o.failed "
                "LEFT JOIN patterns_v5 p ON p.failed=o.failed AND p.confirmed=o.success AND o.strategy='exact_type' "
                "WHERE f.seen BETWEEN ? AND ? AND o.success IS NOT NULL AND NOT EXISTS "
                "(SELECT 1 FROM failed_patches b WHERE b.signature=o.success AND b.seen BETWEEN ? AND ?)",
                (now - TTL, now, now - TTL, now)).fetchone()
            groups = db.execute("SELECT count(*), count(CASE WHEN files>1 THEN 1 END) FROM groups_v6 g "
                                "WHERE seen BETWEEN ? AND ? AND NOT EXISTS (SELECT 1 FROM failed_patches f "
                                "WHERE f.signature=g.success AND f.seen BETWEEN ? AND ?)",
                                (now-TTL, now, now-TTL, now)).fetchone()
        return dict(engine=engine.ENGINE, version=6,
                    repairs=dict(verified=links, patterns=patterns, guards=groups[0], multi_file=groups[1]),
                    archive=self.stats(), excluded=counts,
                    failed_patches=dict(active=active, ttl_seconds=TTL),
                    hits=self.recall(query), window=self.window(query))

    def search(self, query: str, current: str = "", *, include_incomplete=False, limit=4):
        terms = list(dict.fromkeys(re.findall(r"[\w]{3,64}", query.casefold())))[:20]
        if not terms:
            return []
        match = " OR ".join(f'"{term}"' for term in terms)
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                """
                SELECT pages.run, pos, verified, snippet(pages, 2, '', '', ' … ', 40)
                FROM pages JOIN runs ON pages.run = runs.run
                WHERE pages MATCH ? AND (verified = 1 OR pages.run = ? OR ?)
                AND (? OR NOT EXISTS (SELECT 1 FROM hidden WHERE id=pages.rowid))
                ORDER BY rank, pages.rowid DESC LIMIT ?
            """,
                (match, current, int(include_incomplete), int(include_incomplete), limit),
            )
            return [
                {"run": run, "offset": pos, "verified_run": bool(ok), "excerpt": body[:540]}
                for run, pos, ok, body in rows
            ]

    def stats(self):
        with closing(sqlite3.connect(self.path)) as db:
            runs, chars = db.execute("SELECT count(*), coalesce(sum(chars),0) FROM runs").fetchone()
            return {"runs": runs, "indexed_chars": chars, "estimated_tokens": chars // 4}
