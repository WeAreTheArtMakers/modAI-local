"""Check actual Strata generation with a fixed prompt before disclosing a task."""
from __future__ import annotations

import math
import sys
import time

import httpx

from modai.orchestration.scheduler import (
    InferencePaused, LocalInferenceScheduler, mac_resource_snapshot, memory_pressure,
)
from modai.orchestration.telemetry import host_overload, sample
from .lmstudio import LMStudioError
from .magnitude import StrataClient
from .ollama import OllamaRuntime


def _settle(probe, deadline, record):
    stable = 0
    for _ in range(6):
        if time.monotonic() >= deadline:
            raise InferencePaused("readiness deadline")
        mac = probe is mac_resource_snapshot and sys.platform == "darwin"
        snap = probe(sample_swap=True) if mac else probe()
        heat = sample(snap)["thermal"] if mac else snap.thermal
        rate = snap.swapout_pages_per_second
        free = snap.free_percent
        record["samples"] += 1
        if rate is not None:
            record["peak_swap_pages_s"] = max(record.get("peak_swap_pages_s", 0), rate)
        if free is not None:
            record["min_free_percent"] = min(record.get("min_free_percent", 100), free)
        if mac and (rate is None or free is None or heat is None):
            raise InferencePaused("macOS resource sample unavailable")
        reason = memory_pressure(snap) or (host_overload() if mac else None)
        if reason or heat in ("serious", "critical"):
            raise InferencePaused(reason or "thermal pressure")
        stable = stable + 1 if (rate or 0) < 64 else 0
        if stable >= 2 and time.monotonic() < deadline:
            return
    raise InferencePaused("paging has not settled or deadline expired")


def check(client, model, record, timeout, *, deadline=None, probe=mac_resource_snapshot):
    """Return advertised limits only after a completed, visible, tool-free reply."""
    if not isinstance(client, StrataClient) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Readiness requires a local Strata model and a positive timeout")
    start = time.monotonic()
    end = start + timeout
    if deadline is not None:
        end = min(end, deadline)
    record.clear()
    record.update(status="paused", phase="catalog", model=model, samples=0)

    def settle():
        if client.compact is None:
            return _settle(probe, end, record)
        governor = client.compact.governor
        before = governor.record["samples"]
        try:
            governor.settle(end)
        finally:
            record["samples"] += governor.record["samples"] - before
    try:
        if start >= end:
            raise InferencePaused("readiness deadline")
        limits = client.show(model)
        record["phase"] = "before"
        settle()
        record["phase"] = "generate"
        runtime = OllamaRuntime(client, model, options={"temperature": 0, "think": False}, stream=False)
        scheduler = LocalInferenceScheduler(runtime, wait_timeout=timeout, probe=probe)
        scheduler.guard_probe = probe
        scheduler.guard_deadline = end
        scheduler.guard_record = record.setdefault("guard", {})
        live_start = time.monotonic()
        response = scheduler.generate([{"role": "user", "content": "Reply only OK"}], [],
                                      max_output_tokens=6, think_override=False, stream_override=False)
        record.update(input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens,
                      live_seconds=round(time.monotonic() - live_start, 3))
        if (response.error_code or response.tool_calls or response.truncated or response.stop_reason != "stop"
                or response.content.strip().upper() not in {"OK", "OK."}):
            raise InferencePaused("no complete OK reply")
        memory = None
        if getattr(client.compact, "quality", None) == "adaptive":
            # The actual operation selection is the capability probe. No code admission
            # or cache entry follows from the transport check alone.
            search = getattr(client.compact, "search", None)
            if (not getattr(search, "functions", None) or search.solver not in ("model", "auto")
                    or len(search.plan) != 1 or not client.compact.guide or search.handoff):
                raise InferencePaused("Adaptive readiness requires a ranking-only task")
            record.update(code_quality=dict(mode="adaptive", status="not_applicable", reason="ranking_only"),
                          quality_seconds=0, ranking_probe=dict(status="pending", expected=len(search.functions)))
        elif getattr(client.compact, "quality", None) in ("strict", "report"):
            from .fidelity import code_check
            record["phase"] = "code_quality"
            from modai.core.readiness_memory import ReadinessMemory
            started = time.monotonic()
            cache = getattr(client.compact, "readiness_memory", None)
            if client.compact.quality == "report" and isinstance(cache, ReadinessMemory):
                memory = cache
            test = memory.lookup(client.compact, record) if memory else None
            if test is None:
                test = code_check(client.compact, scheduler)
            else:
                outcome = "passed" if test["passed"] else "failed"
                client.compact.event("score", f"Neural Memory Engine · reused advisory probe ({outcome}) after live OK")
            record["code_quality"] = test
            record["quality_seconds"] = round(time.monotonic() - started, 3)
            if not test["passed"] and client.compact.quality == "strict":
                raise InferencePaused("coding challenge failed before writer admission")
        record["phase"] = "after"
        settle()
        if memory:
            memory.remember(client.compact, record)
        record.update(status="ready", phase="complete")
        return limits
    except InferencePaused as exc:
        record["reason"] = str(exc)
    except LMStudioError:
        # Strata shares the chat transport. Do not direct users to LM Studio.
        record["reason"] = "Strata generation unavailable" if record["phase"] == "generate" else "Strata unavailable"
    except (httpx.HTTPError, OSError, RuntimeError, ValueError, TypeError, KeyError, IndexError) as exc:
        # Avoid including server output or model content in a session diagnostic.
        record["reason"] = type(exc).__name__
    finally:
        record["seconds"] = round(time.monotonic() - start, 3)
    hint = ("Check the private Metal log and retry the original command when the host is idle."
            if client.compact is not None else
            "Check --strata-models and retry --readiness when the host is idle.")
    raise InferencePaused(f"Strata readiness ({record['phase']}): {record['reason']}. {hint}")


def inspect(model, timeout):
    if not model or not model.startswith(StrataClient.prefix) or not 60 <= timeout <= 3600:
        raise ValueError("Use --readiness --model strata:ID [--model-timeout 60..3600]")
    client = StrataClient(model, timeout)
    record = {}
    try:
        try:
            check(client, model, record, timeout)
        except InferencePaused:
            pass
        return record
    finally:
        client.http.close()
