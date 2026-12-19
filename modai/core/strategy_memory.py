"""Bounded, project-local evidence for ordering isolated repair strategies."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from contextlib import closing

from modai.core.long_memory import LongMemory
from modai.core.work_plan import task_language
from modai.models.scores import task_category

# Model output and test text can never become a strategy, a command, or a permission.
STRATEGIES = {
    "direct": "Prefer a minimal direct correction at the failing expression.",
    "invariant": "Check data flow and edge cases. Prefer correcting the underlying invariant.",
    "library": "Consider a simpler implementation using the existing standard library and preserve the public API.",
    "diverse": "Try a distinct algorithm, such as an explicit loop or a different decomposition.",
}


def fingerprint(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


class StrategyMemory:
    """At most one vote per exact task in the same project, baseline and runtime."""

    def __init__(self, agent, source, task, base):
        settings = agent.settings
        self.path = LongMemory(source, settings.privacy_profile).path
        self.task = fingerprint(" ".join(task.split()))
        self.scope = fingerprint([1, base, task_category(task), task_language(task),
                                  settings.model, settings.context_size, settings.harness_mode,
                                  agent.low_memory, agent.accept_target, agent.oracle,
                                  settings.trust_project_commands])
        with closing(sqlite3.connect(self.path, timeout=1)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS strategy_trials (
                scope TEXT, task TEXT, winner TEXT, recorded INTEGER, PRIMARY KEY(scope,task))""")

    def order(self):
        # Leave this task out. Repeating the same example must not inflate confidence.
        names = list(STRATEGIES)[:3]
        votes = dict.fromkeys(names, 0)
        with closing(sqlite3.connect(self.path, timeout=1)) as db:
            for (name,) in db.execute(
                "SELECT winner FROM strategy_trials WHERE scope=? AND task<>? ORDER BY recorded DESC, rowid DESC LIMIT 24",
                (self.scope, self.task),
            ):
                if name in votes:
                    votes[name] += 1
        ranked = sorted(names, key=lambda name: -votes[name])
        if votes[ranked[0]] >= 2 and votes[ranked[0]] > votes[ranked[1]]:
            names = ranked
        return names, votes

    def record(self, rows, best):
        # Only learn a contrast, never a tie between duplicate solutions or an outage.
        eligible = [r for r in rows if r["eligible"]]
        if not best or best["policy"] == "diverse" or not best.get("structure"):
            return False
        if any(r.get("structure") == best["structure"] for r in eligible if r is not best):
            return False
        if not any((r["eligible"] and r.get("structure") and r["lines"] > best["lines"])
                   or r.get("failed_checks") for r in rows if r is not best):
            return False
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("INSERT OR REPLACE INTO strategy_trials VALUES(?,?,?,?)",
                       (self.scope, self.task, best["policy"], time.time_ns()))
            db.execute("""DELETE FROM strategy_trials WHERE rowid NOT IN (
                SELECT rowid FROM strategy_trials ORDER BY recorded DESC, rowid DESC LIMIT 512)""")
        return True
