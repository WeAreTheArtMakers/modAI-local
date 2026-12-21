"""One opt-in, private GGUF hint. The model never sees files or writes a patch."""

from pathlib import Path
import time

import httpx

from modai.models.base import ModelResponse, Usage
from modai.models.llamacpp import LlamaCppClient, PREFIX, identifier
from modai.models.library import parts
from modai.orchestration.inference_guard import CallGuard
from modai.orchestration.scheduler import InferencePaused, mac_resource_snapshot
from modai.orchestration.telemetry import host_overload, sample
from .compact_search import check_deadline


def validate_small(file):
    path = Path(identifier(str(file)).removeprefix(PREFIX))
    if len(parts(path)) != 1 or path.stat().st_size > 3 << 30:
        raise ValueError("--small-gguf needs a single local GGUF file up to 3 GiB")
    return str(path)


def advise(search, harness, decision, spec, families):
    check_deadline(harness)
    budget = search.inference.record
    limit = budget["limit_s"]
    allowance = min(45, 0.2 * budget["forecast_s"])
    if limit is not None:
        allowance = min(allowance, limit - budget["forecast_s"])
    if harness.deadline is not None:
        allowance = min(allowance, harness.deadline - time.monotonic() - budget["forecast_s"])
    info = decision["small"] = dict(called=False, status="skipped")
    if allowance < 10 or budget.get("read_limit_bytes") is not None:
        return None
    start = time.monotonic()
    client = None
    try:
        model = PREFIX + validate_small(search.small_gguf)
        snap = mac_resource_snapshot(sample_swap=True)
        if (
            host_overload()
            or (snap.free_percent or 0) < 30
            or snap.swapout_pages_per_second != 0
            or (snap.thermal or sample(snap)["thermal"]) not in {"nominal", "fair"}
        ):
            info["status"] = "pressure"
            decision.update(route="cpu", reason="resource_pressure")
            return None
        client = LlamaCppClient(model, allowance, 1024)
        client.low_memory = True
        client.deadline = start + allowance
        labels = {chr(65 + i): name for i, name in enumerate(families)}
        prompt = (
            "Choose a repair family for a Python failure. Return a single letter only.\n"
            + spec.signature
            + " "
            + spec.shape
            + "\n"
            + "\n".join(f"{key} {name}" for key, name in labels.items())
        )
        info.update(status="started", model=Path(search.small_gguf).name)
        harness._model_calls += 1
        info["called"] = True
        guard = CallGuard(
            client, mac_resource_snapshot, client.deadline - time.monotonic(), info.setdefault("guard", {})
        )
        result = guard.run(
            lambda: client.chat(
                model=model,
                messages=[dict(role="user", content=prompt)],
                think=False,
                options=dict(num_ctx=1024, temperature=0, num_predict=12),
            )
        )
        usage = Usage(result["prompt_eval_count"], result["eval_count"])
        harness._record_usage(ModelResponse(usage=usage), provider="local")
        info["tokens"] = usage.output_tokens
        letter = result["message"]["content"].strip()
        if result["done_reason"] != "stop" or letter not in labels or not 0 < usage.output_tokens <= 12:
            info.update(status="rejected")
            return None
        info.update(status="hint", family=labels[letter])
        return labels[letter]
    except InferencePaused:
        info.update(status="paused")
        decision.update(route="cpu", reason="small_guard")
    except (RuntimeError, ValueError, KeyError, OSError, httpx.HTTPError):
        info.update(status="unavailable")
    finally:
        if client:
            client.close()
        info["seconds"] = round(time.monotonic() - start, 3)
        if limit is not None:
            budget["small_elapsed_s"] = info["seconds"]
            if budget["forecast_s"] + info["seconds"] >= limit:
                decision.update(route="cpu", reason="forecast_over_budget")
        check_deadline(harness)
    return None
