"""Remember rejected edits without retaining source, prompts or test output."""

from contextlib import closing
import hashlib
import json
import sqlite3
import time


def fingerprint(*parts):
    h = hashlib.sha256()
    for part in parts:
        data = (
            part
            if isinstance(part, bytes)
            else json.dumps(part, sort_keys=True).encode()
        )
        h.update(len(data).to_bytes(8, "big"))
        h.update(data)
    return h.hexdigest()


class FailureMemory:
    def __init__(self, folder, *scope):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = folder / "rejections.sqlite3"
        if self.path.is_symlink():
            raise ValueError("Unsafe failure memory")
        self.path.touch(mode=0o600, exist_ok=True)
        self.scope = fingerprint(*scope)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS failures (scope TEXT, edit TEXT, reason TEXT, stamp INTEGER, PRIMARY KEY(scope,edit))"
            )
            db.execute(
                "DELETE FROM failures WHERE stamp < ?", (time.time() - 7 * 86400,)
            )

    def known(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            return dict(
                db.execute(
                    "SELECT edit,reason FROM failures WHERE scope=?", (self.scope,)
                )
            )

    def record(self, edit, reason):
        if reason not in {"regression", "unchanged", "wrong-result"}:
            raise ValueError("Only classified test failures are reusable")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO failures VALUES (?,?,?,?)",
                (self.scope, edit, reason, int(time.time())),
            )

    def remember_cli(self, digest, labels):
        """Bind a rejection to generated case IDs, without persisting prompts or source."""
        keys = [fingerprint("case", label) for label in labels]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO failures VALUES (?,?,?,?)",
                       (self.scope, digest, json.dumps(keys), int(time.time())))
            db.execute("DELETE FROM failures WHERE scope=? AND rowid NOT IN "
                       "(SELECT rowid FROM failures WHERE scope=? ORDER BY stamp DESC,rowid DESC LIMIT 64)",
                       (self.scope, self.scope))

    def cli_rejections(self, allowed):
        names = {fingerprint("case", label): label for label in allowed}
        result = {}
        with closing(sqlite3.connect(self.path)) as db:
            for digest, encoded in db.execute("SELECT edit,reason FROM failures WHERE scope=? "
                                              "ORDER BY stamp DESC,rowid DESC LIMIT 64", (self.scope,)):
                try:
                    keys = json.loads(encoded)
                    if isinstance(keys, list) and keys and all(key in names for key in keys):
                        result[digest] = [names[k] for k in keys]
                except (ValueError, TypeError):
                    continue
        return result
