"""Adaptive Memory Governor for one explicitly owned Compact Metal slot."""
from __future__ import annotations

import time
from dataclasses import replace

from .scheduler import InferencePaused, mac_resource_snapshot
from .telemetry import host_overload, sample


def measure():
    if reason := host_overload():
        raise InferencePaused(reason)
    snap = mac_resource_snapshot(sample_swap=True)
    return replace(snap, thermal=sample(snap)["thermal"])


def classify(snap):
    free, swap = snap.free_percent, snap.swapout_pages_per_second
    if (free is None or not 15 <= free <= 100 or swap is None or swap < 0
            or snap.thermal not in {"nominal", "fair"}):
        raise InferencePaused("Compact memory or thermal headroom unavailable")
    if free < 22 or swap >= 64:
        return "wait"
    if free < 30 or swap or snap.thermal == "fair":
        return "lean"
    return "normal"


class MemoryGovernor:
    """Two quiet windows to enter, one high sample to back off. Never reset timeouts."""

    def __init__(self, record, probe=measure):
        self.record = record
        self.probe = probe
        self.progress = None
        self.previous = None
        self.warning = 0
        record.update(samples=0, holds=0, resumes=0, wait_seconds=0, peak_swap_pages_s=0)

    def observe(self, snap):
        mode = classify(snap)
        r = self.record
        r["samples"] += 1
        r["min_free_percent"] = min(r.get("min_free_percent", 100), snap.free_percent)
        r["peak_swap_pages_s"] = max(r["peak_swap_pages_s"], snap.swapout_pages_per_second)
        # Forecast only one observation ahead. Warnings reduce the initial
        # allocation, never mask a real stop or reset the wall clock.
        now = time.monotonic()
        if self.previous and now - self.previous[0] <= 10:
            _, free, swap = self.previous
            delta = free - snap.free_percent
            rate = snap.swapout_pages_per_second
            if mode != "wait" and ((delta >= 3 and snap.free_percent - delta < 30)
                                   or (rate > swap and 2 * rate - swap >= 64)):
                self.warning = 3
                r["early_backoffs"] = r.get("early_backoffs", 0) + 1
        else:
            self.warning = 0
        self.previous = now, snap.free_percent, snap.swapout_pages_per_second
        if mode == "normal" and self.warning:
            self.warning -= 1
            return "lean"
        return mode

    def settle(self, deadline, stop=None):
        started = time.monotonic()
        quiet = []
        try:
            while time.monotonic() < min(deadline, started + 90):
                if stop and stop.is_set():
                    return None
                mode = self.observe(self.probe())
                if mode == "wait":
                    quiet.clear()
                    continue
                quiet.append(mode)
                if len(quiet) == 2:
                    if time.monotonic() >= min(deadline, started + 90):
                        break
                    return "lean" if "lean" in quiet else "normal"
            raise InferencePaused("Compact memory did not settle within the remaining budget")
        finally:
            self.record["wait_seconds"] = round(self.record["wait_seconds"] + time.monotonic() - started, 3)

    def budget(self, deadline, ceiling, stop=None):
        mode = self.settle(deadline, stop)
        if not mode:
            raise InferencePaused("Compact startup cancelled during admission")
        cap, chunk = (64, 64) if mode == "lean" else (512, 128)
        self.record.update(mode=mode, cache_mib=min(ceiling, cap), prompt_chunk=chunk)
        return self.record["cache_mib"], chunk

    def cool(self, engine, stop, deadline):
        if stop.is_set():
            return False
        paused = engine.pause()
        if paused is None:
            return True
        if not paused:
            return False
        self.record["holds"] += 1
        if self.progress and self.record["holds"] % 5 == 1:
            self.progress(self.record["holds"])
        if not self.settle(deadline, stop) or stop.is_set():
            return False
        engine.resume()
        self.record["resumes"] += 1
        return True
