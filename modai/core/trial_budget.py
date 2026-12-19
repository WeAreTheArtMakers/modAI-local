"""Admission decisions before a new generation. Verification always stays mandatory."""
from __future__ import annotations

import math
import time


def next_candidate(rows, remaining, limit):
    """Use a high-water estimate including replay, with a small time margin."""
    if not rows:
        return None
    used = sum(row["tokens"] for row in rows)
    predicted = max(row["tokens"] for row in rows)
    seconds = round(max(row["seconds"] for row in rows) * 1.1, 3)
    cause = ""
    if limit and used + predicted > limit:
        cause = "tokens"
    elif remaining < seconds and any(r["eligible"] for r in rows):
        cause = "time"
    return dict(spent=used, predicted_tokens=predicted, predicted_seconds=seconds,
                remaining_seconds=round(max(0, remaining), 3), stop=cause)


def stage_plan(state, harness, prompt, maximum, options, *, clock=time.monotonic):
    """Fit finite JSON answers, preserve a trial and verification window, pause if exhausted."""
    records = state.setdefault("stage_budget", [])
    used = harness.usage.get("local_tokens", 0)
    limit = state.get("trial_token_budget")
    # Output choices are identifiers. Allow room for JSON, spaces and tokenizer variance.
    if options:
        maximum = min(maximum, 48 + max(len(v.encode()) for v in options))
    spent = [r for r in records if "elapsed" in r]
    estimate = max([prompt, *(r.get("input", 0) for r in spent[-3:])])
    remaining = harness.deadline - clock() if harness.deadline is not None else None
    reserve = math.ceil(max((r["elapsed"] for r in spent[-3:]), default=0) * 1.1) + 3
    reason = ""
    if limit:
        maximum = min(maximum, max(0, limit - used - estimate))
        if maximum < 32:
            reason = "tokens"
    if remaining is not None and remaining <= reserve:
        reason = "time"
    row = dict(prompt_estimate=estimate, output_cap=maximum, spent=used, reserve_seconds=reserve, stop=reason)
    records.append(row)
    del records[:-32]
    if reason:
        option = "--trial-token-budget" if reason == "tokens" else "--max-hours"
        raise ValueError(f"Trial {reason.rstrip('s')} budget reached before generation. Resume with a larger {option}.")
    return row
