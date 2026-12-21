"""Optional process reuse inside one foreground batch of trusted repositories."""
from __future__ import annotations

import contextvars
import os
import select
import threading
import time

from modai.orchestration.governor import measure, classify
from modai.orchestration.scheduler import InferencePaused
from modai.orchestration.telemetry import owned_usage

current = contextvars.ContextVar("compact_batch", default=None)


class Batch:
    """The slot is empty during active generation. Only a verified ranking may park."""

    def __init__(self):
        self.owner = None
        self.lock = threading.Lock()
        self.stop = threading.Event()

    def __enter__(self):
        self.token = current.set(self)
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        current.reset(self.token)
        self.stop.set()
        with self.lock:
            self.drop()
        self.thread.join(timeout=3)

    def watch(self):
        while not self.stop.wait(2):
            with self.lock:
                if self.owner is None:
                    continue
                try:
                    if time.monotonic() < self.expiry and classify(measure()) == "normal":
                        continue
                except (InferencePaused, ValueError, OSError):
                    pass
                self.drop()

    def drop(self):
        if self.owner:
            self.owner.reap()
            self.file.close()
            self.owner = None

    def park(self, engine):
        p = engine.process
        if (not p or p.poll() is not None or engine.active.is_set() or engine.stopped.is_set()
                or "reset-v1" not in engine.features or not getattr(engine, "rank_completed", False)
                or engine.record["holds"] or engine.record["mode"] != "normal"):
            return
        try:
            engine.send("RESET")
            if not select.select([p.stdout], [], [], 3)[0] or p.stdout.readline(64) != b"RESET OK\n":
                return
            with self.lock:
                self.drop()
                self.file = os.fdopen(os.dup(engine.store.transfer.fileno()), "r+b", buffering=0)
                self.file.truncate(0)
                self.file.seek(0)
                # Retain the pipes and anonymous transfer file only, no previous task object.
                self.owner = Slot(p, engine.pool_key, engine.features)
                engine.process = None
                engine.record["parked"] = True
                self.expiry = time.monotonic() + 60
        except (OSError, ValueError):
            return

    def take(self, engine):
        with self.lock:
            slot = self.owner
            if not slot:
                return False
            usage = owned_usage(slot.process)
            if (not usage or slot.key != engine.pool_key or engine.record["mode"] != "normal"
                    or time.monotonic() >= self.expiry):
                self.drop()
                return False
            engine.store.transfer.close()
            engine.store.transfer = self.file
            engine.process, engine.features = slot.process, slot.features
            self.owner = None
            engine.read_offset = usage[1]
            engine.record["worker_reused"] = True
            return True


class Slot:
    def __init__(self, process, key, features):
        self.process, self.key, self.features = process, key, features

    def reap(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=5)
        self.process.stdin.close()
        self.process.stdout.close()
