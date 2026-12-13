"""Local progress for discovery only. A cursor is never a test verdict."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def read_cursor(path, scope):
    if not path:
        return {}
    try:
        path = Path(path)
        if path.is_symlink() or path.stat().st_size > 1024:
            return {}
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("scope") != scope:
            return {}
        if record.pop("checksum", None) != digest(record):
            return {}
        start, done, total = (record[k] for k in ("start", "done", "total"))
        if all(isinstance(n, int) and not isinstance(n, bool) for n in (start, done, total)) and 0 <= start <= done <= total:
            return record
    except (OSError, ValueError, KeyError, RecursionError):
        pass
    return {}


class Scan:
    """Persist only a collection fingerprint and completed prefix, never test names."""

    def __init__(self, path, scope, cap, attempt=""):
        self.path = Path(path)
        self.scope = scope
        self.cap = cap
        self.attempt = attempt
        self.start = self.done = self.total = 0
        self.collection = ""

    def select(self, items):
        self.collection = digest([item.nodeid for item in items])
        self.total = len(items)
        old = read_cursor(self.path, self.scope)
        if (old.get("collection") == self.collection and old.get("total") == self.total
                and old["done"] < self.total):
            self.start = self.done = old["done"]
        self.save()
        return self.start

    def save(self):
        data = dict(scope=self.scope, collection=self.collection, attempt=self.attempt, start=self.start,
                    done=self.done, total=self.total)
        data["checksum"] = digest(data)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".scan-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)
