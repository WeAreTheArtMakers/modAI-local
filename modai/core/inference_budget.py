"""Forecast one Compact ranking pass. Never spend an inference allowance on tests."""
from __future__ import annotations

import hashlib
from itertools import islice
import json
import math
import time

from modai.orchestration.scheduler import InferencePaused


def samples(search, profile):
    """Only matching verified runs from this project can inform admission."""
    if not search.history["learn"]:
        return
    for path in sorted(search.run_dir.parent.glob("*/state.json"), reverse=True)[:64]:
        if path.parent == search.run_dir or path.is_symlink() or path.parent.is_symlink():
            continue
        try:
            if path.stat().st_size > 2 << 20:
                continue
            row = json.loads(path.read_bytes())
            data = row["inference_budget"]
            if (data["profile"] != profile or row["workspace"] != search.state["workspace"]
                    or row["status"] != "completed" or row["compact_experience"]["learn"] is not True
                    or row["delivery"]["verdict"] != "PASS" or row["verification"]["verdict"] != "PASS"
                    or data["route"] != "model" or row["inference_readiness"]["ranking_probe"]["status"] != "verified"):
                continue
            patch = path.parent / "changes.patch"
            if (not patch.is_file() or patch.is_symlink() or patch.stat().st_size > 1 << 20
                    or hashlib.sha256(patch.read_bytes()).hexdigest() != row["delivery"]["sha256"]):
                continue
            values = (data["elapsed_s"], data["tokens"], data["read_bytes"], data["sampled_rss"])
            if all(type(v) in (int, float) and 0 < v < 2**50 for v in values):
                yield values
        except (OSError, ValueError, TypeError, AttributeError, RecursionError, KeyError):
            continue


class InferenceBudget:
    """Estimates are scheduling hints. The current worker guard always has the final say."""

    def __init__(self, search, task, snapshot, limit):
        specs = search.functions
        size = sum(len(s.signature) for s in specs) + len(task.encode("utf8"))
        scope = [search.history["project_key"], len(specs), specs[0].text, snapshot.total_bytes,
                 size // 256]
        profile = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
        history = list(islice(samples(search, profile), 5))
        if history:
            seconds, tokens, reads, rss = map(max, zip(*history))
        else:
            # Uncalibrated planning allowances, not a prediction of total unified memory.
            tokens = 64 + math.ceil(size / 3) + len(specs)
            seconds = 60 + 1.6 * tokens
            reads = (12 + 6 * len(specs)) << 30
            rss = 1 << 30
        free = snapshot.free_percent
        pressure = (free is not None and free < 25 or (snapshot.swapout_pages_per_second or 0) >= 64
                    or snapshot.thermal in ("serious", "critical"))
        forecast = math.ceil(seconds * (1.5 if pressure else 1.1))
        self.record = search.state["inference_budget"] = dict(
            profile=profile, samples=len(history), limit_s=limit, pressure=pressure,
            forecast_s=forecast, estimate_tokens=math.ceil(tokens), estimate_read_bytes=math.ceil(reads),
            estimate_worker_rss=math.ceil(rss), route="pending")
        self.state, self.start, self.end = search.state, None, None

    def admit(self, deadline):
        now = time.monotonic()
        limit = self.record["limit_s"]
        self.end = deadline if limit is None else min(deadline, now + limit - self.record.get("small_elapsed_s", 0))
        if limit is not None and self.record["forecast_s"] > self.end - now:
            self.record.update(route="blocked", reason="forecast")
            raise InferencePaused("Model exceeds --inference-budget. Try --adaptive-solver cpu or raise the limit.")
        self.record["route"] = "model"
        self.start = now
        return self.end

    def finish(self, tokens):
        gate = self.state.get("inference_readiness", {})
        guards = [gate.get("guard", {}), self.state.get("inference_guard", {})]
        now = time.monotonic()
        self.record.update(elapsed_s=round(now - self.start, 3),
                           tokens=tokens + gate.get("input_tokens", 0) + gate.get("output_tokens", 0),
                           read_bytes=max(g.get("child_read_bytes", 0) for g in guards),
                           sampled_rss=max(g.get("sampled_peak_rss", 0) for g in guards))
        if now >= self.end:
            self.record.update(route="blocked", reason="elapsed")
            raise InferencePaused("Inference deadline reached. Discarded the ranking before synthesis.")
