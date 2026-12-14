"""Separate clean Git roots for xdist processes, with evidence checked by the parent."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
import re
import shutil
import time

from modai.orchestration.durable import git
from modai.quality.delivery_history import _file
from modai.quality.independent import integrity
from modai.security import secure_atomic_text


def enabled(workers, baseline):
    return (
        workers > 1
        and os.getenv("MODAI_DELIVERY_ISOLATION", "1") != "0"
        and sum(name.endswith(".py") for name in baseline) >= 8
    )


def have_space(root, workers):
    """Budget for independent copies of the files and Git metadata before launching."""
    try:
        remaining = shutil.disk_usage(root).free - 256 * 1024**2
        for folder, _, files in os.walk(root):
            for name in files:
                remaining -= max(4096, os.lstat(os.path.join(folder, name)).st_size) * workers
                if remaining < 0:
                    return False
        return remaining > 0
    except OSError:
        return False


def valid_proof(proof, count):
    """Treat the process result as data. Never forward unvalidated fields to run state."""

    def seconds(value):
        return type(value) in (float, int) and 0 <= value <= 86_400

    def fingerprint(value):
        return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)

    if not isinstance(proof, dict) or set(proof) != {
        "complete",
        "collected",
        "manifest",
        "workers",
        "modules",
    }:
        return False
    workers, modules = proof["workers"], proof["modules"]
    return bool(
        proof["complete"] is True
        and isinstance(proof["collected"], int)
        and not isinstance(proof["collected"], bool)
        and proof["collected"] > 0
        and fingerprint(proof["manifest"])
        and isinstance(workers, list)
        and len(workers) == count
        and all(
            isinstance(w, dict)
            and set(w) == {"tests", "seconds"}
            and isinstance(w["tests"], int)
            and not isinstance(w["tests"], bool)
            and w["tests"] >= 0
            and seconds(w["seconds"])
            for w in workers
        )
        and sum(w["tests"] for w in workers) == proof["collected"]
        and isinstance(modules, dict)
        and modules
        and all(fingerprint(k) and seconds(v) for k, v in modules.items())
    )


def digest(value):
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()


def estimates(path, baseline):
    try:
        if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > 512_000:
            return {}
        saved = json.loads(path.read_bytes())
        result = {}
        for name, fingerprint in baseline.items():
            key = digest(name)
            old, seconds = saved.get(key, (None, None))
            if (
                old == fingerprint
                and isinstance(seconds, (float, int))
                and not isinstance(seconds, bool)
                and math.isfinite(seconds)
                and 0 <= seconds <= 3600
            ):
                result[key] = seconds
        return result
    except (AttributeError, OSError, ValueError, TypeError, OverflowError, RecursionError):
        return {}


class WorkerPool:
    def __init__(self, source, folder, root, frozen, profile, tree, head, workers):
        self.root, self.tree, self.frozen, self.head = root, tree, frozen, head
        self.plan = folder / "workers.json"
        self.copies = [folder / f"process-{i}" / "checkout" for i in range(workers)]
        self.history = _file(source, profile).with_suffix(".modules")
        self.weights = estimates(self.history, frozen)
        self.priorities = {}

    def prioritize(self, learned):
        for row in learned:
            file = row["node"].partition("::")[0]
            if file in self.frozen:
                self.priorities.setdefault(digest(file), row["score"])

    def validate(self, path):
        if (
            path.is_symlink()
            or (path / ".git").is_symlink()
            or git(path, "rev-parse", "HEAD").decode().strip() != self.head
            or git(path, "write-tree") != self.tree
            or git(path, "diff", "--name-only")
            or integrity(path, self.frozen).verdict != "PASS"
        ):
            raise ValueError("Independent pytest checkout changed during verification")

    def prepare(self, runner, report):
        def copy(path):
            shutil.copytree(self.root, path, symlinks=True)
            self.validate(path)

        start = time.monotonic()
        with ThreadPoolExecutor(max_workers=min(2, len(self.copies))) as pool:
            list(pool.map(copy, self.copies))
        secure_atomic_text(
            self.plan,
            json.dumps(
                dict(copies=list(map(str, self.copies)), weights=self.weights, priorities=self.priorities)
            ),
        )
        runner.delivery_plan = self.plan
        report["process_setup_seconds"] = round(time.monotonic() - start, 3)
        report["learned_files"] = len(self.weights)

    def check(self, report):
        path = self.plan.with_suffix(".result")
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4_000_000:
            raise ValueError("Missing pytest process report")
        try:
            proof = json.loads(path.read_bytes())
        except RecursionError as exc:
            raise ValueError("Invalid pytest process report") from exc
        if not valid_proof(proof, len(self.copies)):
            raise ValueError("Incomplete pytest process coverage")
        for copy in self.copies:
            self.validate(copy)
        self.modules = proof.pop("modules")
        report["distribution"] = proof

    def remember(self):
        if not hasattr(self, "modules"):
            return False
        values = {}
        for name, fingerprint in self.frozen.items():
            key = digest(name)
            current = self.modules.get(key)
            if isinstance(current, (int, float)) and 0 <= current <= 3600:
                previous = self.weights.get(key, current)
                values[key] = [fingerprint, round(0.7 * current + 0.3 * previous, 4)]
        try:
            if self.history.parent.is_symlink() or self.history.is_symlink() or len(values) > 3000:
                return False
            self.history.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            secure_atomic_text(self.history, json.dumps(values))
            return True
        except OSError:
            return False
