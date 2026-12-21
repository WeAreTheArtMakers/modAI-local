"""Short-lived, model-local measurements of the optional Compact coding probe."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import sys
import time

from .checkpoints import replace_bytes

TTL = 6 * 3600
FAILURE_TTL = 3600


def fingerprint(engine):
    from modai.models.window_store import identity
    root = Path(__file__).parents[1] / "models"
    revisions = [hashlib.sha256((root / name).read_bytes()).hexdigest() for name in
                 ("compact.py", "fidelity.py", "readiness.py", "magnitude.py", "ollama.py")]
    # Only the fixed, tool-free challenge is shared across workspaces. Never
    # reuse task prompts, runtime admission, KV data or an authorization.
    scope = dict(schema=1, system=platform.platform(), machine=platform.machine(),
                 os_build=platform.version(), python=sys.version, language=engine.language,
                 control=str(engine.control.resolve()), adaptive=engine.adaptive_ssd,
                 ranked=bool(engine.guide), cache_ceiling=engine.ceiling, revisions=revisions)
    return identity(engine, scope, [], 24)


def _seal(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


class ReadinessMemory:
    """A private, typed hint. A miss, expiry or storage failure runs the live probe."""
    def __init__(self, directory, refresh=False):
        self.directory = Path(directory)
        self.refresh = refresh

    @staticmethod
    def private(path, directory=False):
        info = path.lstat()
        kind = stat.S_ISDIR if directory else stat.S_ISREG
        return (kind(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077
                and (directory or info.st_size <= 2048 and info.st_nlink == 1))

    def lookup(self, engine, record):
        meta = record["quality_memory"] = dict(status="miss")
        try:
            key = fingerprint(engine)
            self.directory.mkdir(mode=0o700, exist_ok=True)
            if not self.private(self.directory, True):
                meta.update(status="unavailable")
                return None
            meta["key"] = key
            if self.refresh:
                meta.update(status="refresh")
                return None
            path = self.directory / (key + ".json")
            if not self.private(path):
                return None
            data = json.loads(path.read_bytes())
            if (not isinstance(data, dict) or data.pop("checksum", None) != _seal(data)
                    or data.get("key") != key or data["language"] != engine.language
                    or type(data["passed"]) is not bool or type(data["timestamp"]) is not int
                    or type(data["tokens"]) is not int or not 1 <= data["tokens"] <= 24):
                return None
            age = int(time.time()) - data["timestamp"]
            if not 0 <= age < (TTL if data["passed"] else FAILURE_TTL):
                meta.update(status="expired")
                return None
            meta.update(status="hit", age_seconds=age, original_tokens=data["tokens"])
            return dict(mode="report", passed=data["passed"], language=engine.language, output_tokens=0)
        except (OSError, KeyError, ValueError, TypeError, RecursionError):
            return None

    def remember(self, engine, record):
        meta = record["quality_memory"]
        key = meta.get("key")
        test = record["code_quality"]
        if not key or meta["status"] == "hit" or test["mode"] != "report":
            return
        try:
            path = self.directory / (key + ".json")
            # A completed length-limited failure isn't usable source. Only
            # cache a visible, stopped response with a matching native receipt.
            receipt = engine.record["generations"][-1]
            if (not self.private(self.directory, True) or fingerprint(engine) != key
                    or (path.is_symlink() or path.exists() and not self.private(path))
                    or receipt.get("incomplete") or receipt.get("rejected") or not receipt.get("visible")
                    or receipt["output_tokens"] != test["output_tokens"]):
                return
            item = dict(key=key, timestamp=int(time.time()), language=engine.language,
                        passed=test["passed"], tokens=test["output_tokens"])
            replace_bytes(path, json.dumps(dict(item, checksum=_seal(item))).encode(), 0o600)
            meta["stored"] = True
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            meta["stored"] = False
