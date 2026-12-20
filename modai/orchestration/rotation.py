"""One offline planner, then one writer. A planner never gets tools or emits code."""
from __future__ import annotations

from pathlib import Path
import time

import httpx

from modai.models.llamacpp import LlamaCppClient, PREFIX, identifier
from modai.models.metal import configure_ssd, settle_ssd_server, wait_for_room
from modai.models.ollama import OllamaRuntime
from .scheduler import InferencePaused, LocalInferenceScheduler, mac_resource_snapshot


# The writer receives only a selected, fixed suggestion. Never forward planner text.
STRATEGIES = {
    "A": "Check invalid inputs first. Preserve the valid path.",
    "B": "Check index bounds and the exact boundary cases.",
    "C": "Check parsing, conversion and representation at the input boundary.",
    "D": "Trace the failing test to its source before choosing a minimal change.",
}


def choice(response):
    key = response.content.strip().upper()
    if (response.stop_reason == "stop" and not response.truncated and not response.error_code
            and not response.tool_calls and key in STRATEGIES):
        return key
    return None


def request_for(planner, writer, seconds, predictive, cache_mib):
    planner, writer = identifier(planner), identifier(writer)
    if Path(planner.removeprefix(PREFIX)).samefile(writer.removeprefix(PREFIX)):
        raise ValueError("Choose two distinct GGUF files for --planner-gguf and --gguf")
    return dict(model=planner, writer=writer, seconds=seconds, predictive=predictive, cache_mib=cache_mib)


def run_planner(request, task, row, deadline, notify, probe=mac_resource_snapshot):
    """Spend at most the planner slice and leave the writer time to work."""
    start = time.monotonic()
    end = min(deadline - 30, start + request["seconds"])
    row.update(status="waiting", guard={}, model=request["model"], writer=request["writer"])
    if end <= start:
        row["status"] = "budget_skipped"
        return None
    client = LlamaCppClient(request["model"], request["seconds"], 2048)
    client.deadline = end
    client.low_memory = True
    client.predictive = request["predictive"]
    try:
        info, _, required = configure_ssd(client, 2048, request["cache_mib"])
        client.ssd_eco = True
        row["cache_mib"] = info["expert_cache_mib"]
        notify("planner · checking capacity")
        row["wait_s"] = wait_for_room(end, report=notify, size=required, continuous=True,
                                        wait_until_deadline=True, eco=True)
        runtime = OllamaRuntime(client, client.model, options=dict(num_ctx=2048, temperature=0,
                                 num_predict=8, think=False), stream=False)
        def prepare():
            row["status"] = "loading"
            notify("planner · loading")
            client.start(2048, False)
            row["server"] = dict(client.stats)
            if not client.stats.get("metal_detected") or not client.stats.get("layers_offloaded"):
                raise InferencePaused("Planner could not confirm Metal")
            def settle():
                row["settle_s"] = settle_ssd_server(end, lambda: not client._running())
                row["status"] = "planning"
                notify("planner · read-only decision")
            schedule.after_load = settle
        schedule = LocalInferenceScheduler(runtime, prepare=prepare, probe=probe,
                                           wait_timeout=request["seconds"])
        schedule.guard_deadline, schedule.guard_probe, schedule.guard_record = end, probe, row["guard"]
        question = ("Choose one repair. A guard, B bounds, C conversion, D trace. Reply A/B/C/D only.\n"
                    + task[:650])
        result = schedule.generate([{"role": "user", "content": question}], [], max_output_tokens=8,
                                   think_override=False, stream_override=False)
        row.update(choice=choice(result), input=result.usage.input_tokens, output=result.usage.output_tokens)
        row["status"] = "selected" if row["choice"] else "invalid"
        return result
    except (InferencePaused, TimeoutError) as exc:
        row.update(status="paused", reason=str(exc)[:200])
    except (ValueError, OSError, RuntimeError, httpx.HTTPError) as exc:
        row.update(status="unavailable", reason=type(exc).__name__)
    finally:
        client.close()
        row.update(seconds=round(time.monotonic()-start, 3), released=not client._running())
        if client.predictive:
            row["prediction"] = dict(client.prediction)
            if row.get("server") and not client.prediction.get("active"):
                notify("planner · native predictor unavailable, standard cache used")
        notify(f"planner · {row['status']} · released")


def handoff(state, harness, client, deadline, notify):
    request = state["planner_request"]
    if (not isinstance(client, LlamaCppClient) or client.model != request["writer"]
            or state["model"] != client.model or not state.get("offline") or state.get("cloud_allowed")
            or not state.get("isolated") or not state.get("auto_mode") or state.get("mode") != "solo"):
        raise ValueError("Rotation requires the original offline isolated GGUF writer")
    if "rotation" not in state:
        client.close()
        row = state["rotation"] = {}
        reply = run_planner(request, state["task"], row, deadline, notify)
        if reply is not None:
            harness._record_usage(reply, "local")
    row = state["rotation"]
    if row.get("status") == "paused" and "writer_wait_s" not in row:
        # Use the same three-sample eco gate as the planner. Repeat it on resume
        # if a previous capacity wait ended before the writer could start.
        row["writer_wait_s"] = wait_for_room(
            min(deadline, time.monotonic() + 90), continuous=True, eco=True, report=notify,
            size=Path(client.model.removeprefix(PREFIX)).stat().st_size)
    if row.get("status") == "selected" and row.get("choice") in STRATEGIES:
        harness.rotation_hint = STRATEGIES[row["choice"]]
    notify("writer · " + Path(client.model).name)
