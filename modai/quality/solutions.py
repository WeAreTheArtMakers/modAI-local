"""Rank current repair options with bounded, project-local outcome evidence."""

from __future__ import annotations

from contextlib import closing
import os
import sqlite3
import time

from modai.quality.failure_memory import fingerprint

TTL = 90 * 86400
LIMIT = 512


def enabled():
    return os.environ.get("MODAI_REPAIR_LEARNING") != "0"


def record(path, proof, rows, *, when=None):
    """One vote per distinct patch, scope and option. Store digests, never replacements."""
    if not rows or not enabled() or path.is_symlink() or path.parent.is_symlink():
        return False
    try:
        now = int(time.time())
        stamp = now if when is None else int(when)
        if not now - TTL <= stamp <= now:
            return False
        with closing(sqlite3.connect(path, timeout=0.5)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS solution_choices (
                scope TEXT, option TEXT, proof TEXT, passed INTEGER, stamp INTEGER,
                PRIMARY KEY(scope, option, proof))""")
            db.execute("DELETE FROM solution_choices WHERE stamp < ?", (now - TTL,))
            result = db.executemany(
                "INSERT OR IGNORE INTO solution_choices VALUES (?,?,?,?,?)",
                [(scope, fingerprint(option), proof, int(passed), stamp) for scope, option, passed in rows],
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
    """Prefer an unambiguous, positive balance. All options come from current code."""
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
        self.actions = {}
        choices = {}
        for key, group in variants.items():
            for index, edit in list(group.items())[:8]:
                before = b"".join(original[edit.path].splitlines(True)[edit.start : edit.stop])
                action = fingerprint(edit.path, before.strip(), edit.replacement.strip())
                pair = (key, index)
                self.actions[pair] = action
                choices[action] = pair if action not in choices else None
        self.options = {k: v for k, v in choices.items() if v is not None}
        self.rank = select(path, self.scope, self.options)
        self.preferred = self.options[self.rank["choice"]] if self.rank else None

    def finish(self, data, proofs):
        """Credit only a stable, complete, single-edit solution, never a partial or pair."""
        first = data["trials"][:1]
        report = dict(
            matched=bool(self.rank),
            verified=self.rank["verified"] if self.rank else 0,
            rejected=self.rank["rejected"] if self.rank else 0,
            prioritized=bool(self.preferred and first and first[0]["selection"] == dict([self.preferred])),
            learned=False,
        )
        if not data["passed"] or not data["stable"] or len(data["selected"]) != 1:
            return report
        pair = next(iter(data["selected"].items()))
        if pair not in proofs or self.actions[pair] not in self.options:
            return report
        report["learned"] = record(self.path, proofs[pair], [(self.scope, self.actions[pair], True)])
        for trial in data["trials"]:
            if len(trial["selection"]) != 1 or trial.get("reason") not in {"unchanged", "regression"}:
                continue
            rejected = next(iter(trial["selection"].items()))
            if rejected in proofs and self.actions[rejected] in self.options:
                record(self.path, proofs[rejected], [(self.scope, self.actions[rejected], False)])
        return report
