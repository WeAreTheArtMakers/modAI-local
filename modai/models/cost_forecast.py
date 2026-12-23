"""Estimate storage reads for one generation from earlier measured windows."""
from __future__ import annotations

import json
import math
from statistics import median

from .expert_trace import read


def history(runs, engine):
    """Decode bytes per token and completed answer lengths on this exact engine."""
    rates, lengths, speeds = [], [], []
    for folder in sorted(runs.glob("*"), reverse=True)[:100]:
        if folder.is_symlink() or len(rates) >= 8:
            continue
        try:
            metal = json.loads(read(folder / "state.json", 2_000_000))["metal"]
            if metal["engine_key"] != engine:
                continue
            decode = metal["journal"]["decode"]
            count, size = decode["tokens"], decode["read_bytes"]
            if type(count) is int and type(size) is int and count >= 8 and 0 < size < 2**50:
                rates.append(size / count)
            seconds = decode.get("seconds")
            if type(count) is int and count >= 8 and type(seconds) in (int, float) and 0 < seconds < 86400:
                speeds.append(seconds / count)
            last = metal["calls"][-1]
            if last["complete"] and type(last["output"]) is int and 0 < last["output"] <= 4096:
                lengths.append(last["output"])
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
            continue
    return rates, lengths, speeds


def predict(session, tokens, runs):
    info, plan = session.receipt["ssd"], session.receipt.get("io_governor", {})
    block = session.client.predictive_ubatch
    # A wide pass reads an expert at most once, whatever the number of tokens.
    routed = info.get("expert_bytes_per_token_no_cache") or 0
    experts = info["tensor_bytes"]["experts"]
    prefill = sum(min(experts, routed * min(block, tokens - at)) for at in range(0, tokens, block))
    rates, lengths, speeds = history(runs, session.engine_key)
    rate = median(rates) if rates else routed
    output = math.ceil(median(lengths)) if lengths else 64
    result = session.receipt["forecast"] = dict(
        prompt_tokens=tokens, prefill_max_bytes=prefill, decode_bytes_per_token=round(rate),
        output_tokens=output, total_bytes=round(prefill + rate * output),
        source="measured" if rates else "weight layout", samples=len(rates))
    note = ""
    if speeds and lengths:
        # Writing time only. Loading and waiting for a quiet moment come on top.
        result["output_seconds"] = round(median(speeds) * output)
        note = f" · about {max(1, result['output_seconds'])} s of writing"
    print(f"Forecast · {result['total_bytes'] / 1e9:.0f} GB reads for {output} output tokens · {result['source']}{note}",
          flush=True)
    limit = plan.get("limit_bytes")
    used = session.receipt.get("io", {}).get("child_read_bytes") or 0
    # Refuse only on a clear shortage. The minimum assumes a very short answer.
    if limit and rates and used + rate * min(output, 16) > limit:
        from modai.orchestration.scheduler import InferencePaused
        raise InferencePaused("SSD read budget insufficient for the forecast generation")
    return result
