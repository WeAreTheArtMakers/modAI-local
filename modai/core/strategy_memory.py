"""Bounded, project-local evidence for ordering isolated repair strategies."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from contextlib import closing

from modai.core.long_memory import LongMemory
from modai.core.work_plan import task_language
from modai.orchestration.durable import git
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


def revision_scope(source, base, language):
    """Allow strategy votes across documentation-only Python revisions.

    Bind to Git object IDs and modes, including all source, tests, lockfiles,
    submodules and configuration. Unknown layouts keep the exact revision.
    """
    if language != "python" or not isinstance(base, str) or len(base) not in (40, 64):
        return base
    try:
        if git(source, "rev-parse", "HEAD").decode().strip() != base:
            return base
        tree = git(source, "ls-tree", "-r", "-z", base)
        if len(tree) > 8_000_000:
            return base
        kept = []
        for row in tree.split(b"\0"):
            meta, _, name = row.partition(b"\t")
            # Agent instructions and other Markdown inputs can affect a trial.
            if meta.startswith(b"100644 blob ") and (name in {b"README.md", b"CHANGELOG.md"}
                    or name.startswith(b"docs/") and name.endswith((b".md", b".rst"))
                    and name.rsplit(b"/", 1)[-1] not in {b"AGENTS.md", b"CLAUDE.md", b"SKILL.md"}):
                continue
            if name:
                kept.append(row)
        if any(r.endswith(b".py") for r in kept):
            return "tree-v1:" + hashlib.sha256(b"\0".join(kept)).hexdigest()
    except (ValueError, RuntimeError, OSError):
        pass
    return base


class StrategyMemory:
    """At most one vote per exact task in the same project, baseline and runtime."""

    def __init__(self, agent, source, task, base):
        settings = agent.settings
        self.path = LongMemory(source, settings.privacy_profile).path
        self.task = fingerprint(" ".join(task.split()))
        language = task_language(task)
        revision = revision_scope(source, base, language)
        runtime = [task_category(task), language, settings.model, settings.context_size,
                   settings.harness_mode, agent.low_memory, agent.accept_target,
                   agent.oracle, settings.trust_project_commands]
        self.scope = fingerprint([2, revision, *runtime])
        self.legacy_scope = fingerprint([1, base, *runtime])
        with closing(sqlite3.connect(self.path, timeout=1)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS strategy_trials (
                scope TEXT, task TEXT, winner TEXT, recorded INTEGER, PRIMARY KEY(scope,task))""")

    def order(self):
        # Leave this task out. Repeating the same example must not inflate confidence.
        names = list(STRATEGIES)[:3]
        votes = dict.fromkeys(names, 0)
        seen = set()
        with closing(sqlite3.connect(self.path, timeout=1)) as db:
            # Retain 6.10 votes only on their exact base. When both schemas
            # contain the same task, use its newest observation once.
            for task, name in db.execute(
                "SELECT task, winner FROM strategy_trials WHERE scope IN (?,?) AND task<>? "
                "ORDER BY recorded DESC, rowid DESC LIMIT 48",
                (self.scope, self.legacy_scope, self.task),
            ):
                if task in seen:
                    continue
                seen.add(task)
                if name in votes:
                    votes[name] += 1
                if len(seen) == 24:
                    break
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
