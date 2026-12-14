"""Rank current repair options with bounded, project-local outcome evidence."""

from __future__ import annotations

from contextlib import closing
import os
import sqlite3
import time

from modai.quality.failure_memory import fingerprint
from modai.quality.repair_context import conditions, decide

TTL = 90 * 86400
LIMIT = 512


def enabled():
    return os.environ.get("MODAI_REPAIR_LEARNING") != "0"


def record(path, proof, rows, *, when=None, contexts=None):
    """One vote per distinct patch, scope and option. Store digests, never replacements."""
    if not rows or not enabled() or path.is_symlink() or path.parent.is_symlink():
        return False
    try:
        now = int(time.time())
        stamp = now if when is None else int(when)
        if not now - TTL <= stamp <= now:
            return False
        with closing(sqlite3.connect(path, timeout=0.5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS solution_choices (
                scope TEXT, option TEXT, proof TEXT, passed INTEGER, stamp INTEGER,
                routine TEXT, module TEXT, dependencies TEXT, PRIMARY KEY(scope, option, proof))""")
            columns = {row[1] for row in db.execute("PRAGMA table_info(solution_choices)")}
            for name in ("routine", "module", "dependencies"):
                if name not in columns:
                    db.execute(f"ALTER TABLE solution_choices ADD COLUMN {name} TEXT")
            db.execute("DELETE FROM solution_choices WHERE stamp < ?", (now - TTL,))
            entries = []
            for scope, option, passed in rows:
                ctx = contexts[(scope, option)] if contexts is not None else None
                entries.append(
                    (
                        scope,
                        fingerprint(option),
                        fingerprint("imports", proof, ctx.dependencies) if ctx and ctx.dependencies else proof,
                        int(passed),
                        stamp,
                        ctx.routine if ctx else None,
                        ctx.module if ctx else None,
                        ctx.dependencies if ctx else None,
                    )
                )
            # A 5.8 vote can only acquire context from newly verified evidence
            # or a rechecked preserved patch. Never refresh its expiry on import.
            result = db.executemany(
                """INSERT INTO solution_choices(scope,option,proof,passed,stamp,routine,module,dependencies)
                   VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(scope,option,proof) DO UPDATE SET
                   routine=excluded.routine,module=excluded.module,dependencies=excluded.dependencies,stamp=MIN(stamp,excluded.stamp)
                   WHERE routine IS NULL AND excluded.routine IS NOT NULL AND passed=excluded.passed""",
                entries,
            )
            db.execute(
                """DELETE FROM solution_choices WHERE rowid NOT IN
                       (SELECT rowid FROM solution_choices ORDER BY stamp DESC, rowid DESC LIMIT ?)""",
                (LIMIT,),
            )
            return result.rowcount > 0
    except sqlite3.Error:
        return False


def select(path, scope, options):
    """Legacy 5.8 score for callers without context. Live decisions use assess."""
    if not enabled() or path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        return None
    now = int(time.time())
    try:
        with closing(sqlite3.connect(path, timeout=0.5)) as db:
            rows = db.execute(
                """SELECT option, SUM(passed), COUNT(*) - SUM(passed)
                FROM solution_choices WHERE scope=? AND stamp BETWEEN ? AND ?
                AND passed IN (0,1) GROUP BY option LIMIT ?""",
                (scope, now - TTL, now, LIMIT),
            ).fetchall()
    except sqlite3.Error:
        return None
    available = {fingerprint(value): value for value in options}
    candidates = [
        (wins - losses, wins, losses, available[key])
        for key, wins, losses in rows
        if key in available and wins > losses
    ]
    if not candidates:
        return None
    best = max(row[0] for row in candidates)
    leaders = [row for row in candidates if row[0] == best]
    if len(leaders) != 1:
        return None
    _, wins, losses, choice = leaders[0]
    return dict(choice=choice, verified=wins, rejected=losses)


def assess(path, scope, options):
    """Query only this project and return a reason even when declining to rank."""
    if not enabled() or path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        return decide(options, [])
    now = int(time.time())
    try:
        with closing(sqlite3.connect(path, timeout=0.5)) as db:
            rows = db.execute(
                """SELECT option, passed, routine, module, dependencies FROM solution_choices
                   WHERE scope=? AND stamp BETWEEN ? AND ? AND passed IN (0,1)
                   ORDER BY stamp DESC, rowid DESC LIMIT ?""",
                (scope, now - TTL, now, LIMIT),
            ).fetchall()
        return decide(options, rows)
    except sqlite3.Error:
        return decide(options, [])


class MutationHistory:
    """Transfer a single verified repair across revisions with the same failing tests."""

    def __init__(self, path, project, profile, baseline, evidence, variants, original):
        self.path = path
        self.scope = fingerprint(
            "mutation-v1",
            str(project.resolve()),
            profile,
            baseline["test_baseline"],
            baseline.get("probes"),
            sorted(evidence.passed),
            sorted(evidence.failed),
        )
        # Exclude absolute line numbers. Ignore ambiguous edits on duplicate lines.
        sites = {}
        for group in variants.values():
            for edit in group.values():
                sites.setdefault(edit.path, set()).add(edit.start + 1)
        profiles = {
            name: conditions(original[name], lines, baseline["test_baseline"],
                             root=project, path=name, profile=profile)
            for name, lines in sites.items()
        }
        self.contexts = {}
        self.actions = {}
        choices = {}
        for key, group in variants.items():
            for index, edit in list(group.items())[:8]:
                before = b"".join(original[edit.path].splitlines(True)[edit.start : edit.stop])
                action = fingerprint(edit.path, before.strip(), edit.replacement.strip())
                pair = (key, index)
                self.actions[pair] = action
                ctx = profiles[edit.path].get(edit.start + 1)
                if not ctx:
                    continue
                self.contexts[self.scope, action] = ctx
                choices[action] = pair if action not in choices else None
        self.options = {k: v for k, v in choices.items() if v is not None}
        self.rank = assess(path, self.scope, {k: self.contexts[self.scope, k] for k in self.options})
        self.preferred = self.options.get(self.rank["choice"])

    def finish(self, data, proofs):
        """Credit only a stable, complete, single-edit solution, never a partial or pair."""
        first = data["trials"][:1]
        report = dict(
            matched=self.preferred is not None,
            reason=self.rank["reason"],
            contexts=self.rank["contexts"],
            verified=self.rank["verified"],
            rejected=self.rank["rejected"],
            prioritized=bool(self.preferred and first and first[0]["selection"] == dict([self.preferred])),
            learned=False,
        )
        # Never credit a partial or a combination. A previously recommended
        # single edit can lose trust even when the remaining budget is zero.
        won = data["passed"] and data["stable"] and len(data["selected"]) == 1
        if won:
            pair = next(iter(data["selected"].items()))
            if pair in proofs and self.actions[pair] in self.options:
                report["learned"] = record(
                    self.path,
                    proofs[pair],
                    [(self.scope, self.actions[pair], True)],
                    contexts=self.contexts,
                )
        report["withdrawn"] = False
        for trial in data["trials"]:
            if (
                not trial.get("valid")
                or len(trial["selection"]) != 1
                or trial.get("reason") not in {"unchanged", "regression"}
            ):
                continue
            rejected = next(iter(trial["selection"].items()))
            if not won and rejected != self.preferred:
                continue
            if rejected in proofs and self.actions[rejected] in self.options:
                # A patch can regress without a diff change (e.g. a dependency).
                # Retain both observations, deduplicating each outcome separately.
                saved = record(
                    self.path,
                    fingerprint("rejected-v1", proofs[rejected]),
                    [(self.scope, self.actions[rejected], False)],
                    contexts=self.contexts,
                )
                if rejected == self.preferred:
                    report["withdrawn"] = saved
        return report
