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
