"""Bound speculative reads and measure I/O for one private predictive worker."""

from __future__ import annotations

from pathlib import Path
import json
import math

from .storage import _volume


def profile(path, probe, cache_mib):
    """Prefer measured latency to product names. Never persist volume identifiers."""
    volume = _volume(Path(path))
    bus = str(volume.get("bus", "")).lower()
    kind = "local"
    if volume:
        kind = "external"
        if "secure digital" in bus or bus in ("sd", "sdxc", "sdio", "mmc"):
            kind = "card"
        elif volume.get("medium") == "HDD":
            kind = "rotating"
        elif volume.get("medium") == "SSD":
            kind = "external_ssd"

    tail = probe.get("p95_ms")
    sampled = isinstance(tail, (float, int)) and math.isfinite(tail) and tail >= 0
    if kind in ("rotating", "card") or (sampled and tail >= 5):
        readers, mode = 2, "serial_friendly"
    elif not sampled or tail > 1 or kind == "external":
        readers, mode = 4, "balanced"
    else:
        readers, mode = 8, "low_latency"
    return dict(
        medium=kind,
        mode=mode,
        readers=readers,
        sampled=sampled,
        p95_ms=tail if sampled else None,
        demand_only=readers < 8 or cache_mib <= 256,
    )


def native_options(plan):
    readers = plan["readers"]
    if readers not in (2, 4, 8):
        raise ValueError("Invalid expert reader count")
    return {
        "MODAI_MOE_LOCALITY": "1",
        "MODAI_IO_READERS": str(readers),
        **({"MODAI_IO_DEMAND_ONLY": "1"} if plan["demand_only"] else {}),
    }


def setup(session, spec, *, low_memory, persistent, limit):
    """Keep normal retry and checkpoint prompts stable. Only condense boilerplate."""
    info = session.receipt["ssd"]
    plan = dict(info["storage_profile"])
    compact = (
        low_memory
        and not persistent
        and spec["kind"] == "argv"
        and info["architecture"] == "deepseek2"
        and (info["expert_bytes_per_token_no_cache"] or 0) >= 256 << 20
    )
    session.receipt["io_governor"] = dict(
        storage=plan,
        compact_first=compact,
        limit_bytes=(limit << 30) if limit is not None else None,
    )
    print(
        f"SSD · {plan['medium']} · {plan['mode']} · "
        f"{'compact' if compact else 'standard'} prompt",
        flush=True,
    )


def instruction(receipt, spec, hints):
    # Preserve the full user requirement. Failure examples and structural
    # instructions on a retry must not be dropped to save reads.
    policy = receipt.get("io_governor", {})
    if (
        not policy.get("compact_first")
        or hints
        or any(c["stage"] == "candidate" for c in receipt["calls"])
    ):
        return None
    # One short public example can disambiguate order, delimiters and repeats
    # without sending the suite. Never read the project's independent tests.
    examples = []
    for number, row in enumerate(spec.get("examples", ()), 1):
        args = row["args"]
        if row["exit"] or not args or len(args) == len(set(args)):
            continue
        data = json.dumps(args, ensure_ascii=False, separators=(",", ":"))
        output = json.dumps(row["output"], ensure_ascii=False)
        example = f"\nargv {data} -> {output}"
        if len(example.encode()) <= 72:
            examples.append((-len(set(args)), len(example), number, example))
    if examples:
        _, _, number, example = min(examples)
        policy["public_example"] = number
        return spec["task"] + example
    return spec["task"]


def stop_reason(receipt, *, before_trial=False, require_sample=False):
    """A per-process soft threshold. Polls can overshoot, never claim a device quota."""
    policy = receipt.get("io_governor")
    if not policy or not policy["limit_bytes"]:
        return None
    used = receipt.get("io", {}).get("child_read_bytes")
    if used is None or receipt.get("io", {}).get("counter_missing"):
        if require_sample:
            return "SSD worker read counters unavailable"
        return None
    remaining = policy["limit_bytes"] - used
    if remaining <= 0:
        return "SSD worker read budget reached"
    if before_trial:
        # Avoid paying for a repeat when even the last attempt no longer fits.
        prior = [
            c.get("child_read_bytes")
            for c in receipt["calls"]
            if c["stage"] == "candidate"
        ]
        if prior and (prior[-1] or 0) > remaining:
            return "SSD read budget insufficient for a measured retry"
    return None


def pace(plan, used, now, free, swap):
    """Yield only after concurrent sustained reads and swap activity on a tight host."""
    previous = plan.get("sample")
    if used is None:
        plan.pop("sample", None)
        plan["streak"] = 0
        return False
    plan["sample"] = (now, used)
    if not previous or now <= previous[0] or used < previous[1]:
        plan["streak"] = 0
        return False
    rate = int((used - previous[1]) / (now - previous[0]))
    plan["peak_sampled_bytes_s"] = max(plan.get("peak_sampled_bytes_s", 0), rate)
    tight = (
        free is not None and 15 <= free < 35 and swap is not None and 128 <= swap < 512
    )
    plan["streak"] = plan.get("streak", 0) + 1 if tight and rate >= 64 << 20 else 0
    if plan["streak"] < 2:
        return False
    plan["streak"] = 0
    return True
