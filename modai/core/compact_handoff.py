"""One opt-in, calibrated GGUF draft after a clean, exhausted Compact search."""
from __future__ import annotations

import json
from pathlib import Path
import time

from modai.models import calibration
from modai.models.llamacpp import LlamaCppClient, PREFIX, identifier, server_binary
from modai.models.ollama import OllamaRuntime
from modai.orchestration.governor import MemoryGovernor, classify, measure
from modai.orchestration.local_handoff import _identity, _unchanged
from modai.orchestration.scheduler import InferencePaused, LocalInferenceScheduler, mac_resource_snapshot
from modai.quality.independent import integrity
from .compact_create import fresh, project
from .compact_search import check_deadline, evaluate


def qualified(model, snapshot):
    """Read one local calibration record, without polling unrelated model providers."""
    path = calibration.profile_path()
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 256000:
        return None
    info = Path(model.removeprefix(PREFIX)).stat()
    rows = {model: (info.st_size, str(info.st_mtime_ns), False)}
    try:
        profiles = calibration.candidates(json.loads(path.read_bytes()), rows, snapshot, 4096, {model})
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
        return None
    return profiles[0] if profiles else None


def run(search, harness, prompt, limit):
    state = search.state
    requested = search.handoff
    if (not requested or len(search.history["trials"]) != len(search.plan)
            or any(t["result"] == "passed" for t in search.history["trials"])
            or harness.coding_tools.mutated_paths or not harness.allow_project_commands
            or not state.get("isolated") or not state.get("offline") or state.get("cloud_allowed")
            or state.get("compact_handoff") or state.get("changed_paths") or state.get("patch")):
        return None
    check_deadline(harness)
    receipt = state["compact_handoff"] = dict(status="held", model=requested)
    search.persist()
    search.engine.close()
    end = min(harness.deadline or float("inf"), time.monotonic() + 240)
    if not server_binary() or not _unchanged(harness.workspace, state["base_commit"]):
        return None
    model = identifier(requested)
    if model != requested or model == PREFIX + str(search.engine.weights):
        return None
    original = _identity(model)
    MemoryGovernor(receipt.setdefault("governor", {})).settle(end)
    snap = measure()
    profile = qualified(model, snap)
    if (not profile or not snap.total_bytes or classify(snap) == "wait"
            or not calibration.fits(original[-1] + (512 << 20), snap)
            or original != _identity(model)):
        receipt["status"] = "missing_current_calibration_or_headroom"
        search.persist()
        return None
    check_deadline(harness)
    client = LlamaCppClient(model, min(180, max(1, end-time.monotonic())), profile["context"])
    client.low_memory = True
    client.gpu_layers = profile["gpu_layers"]
    client.cpu_only = client.gpu_layers == "0"
    client.deadline = end
    search.engine.event("score", "Compact · released Metal and admitted one calibrated offline GGUF draft")
    try:
        runtime = OllamaRuntime(client, model, options={"temperature": 0, "num_ctx": profile["context"]}, stream=False)
        scheduler = LocalInferenceScheduler(runtime, wait_timeout=180, prepare=lambda: client.start(client.context))
        scheduler.guard_probe = mac_resource_snapshot
        scheduler.guard_deadline = end
        scheduler.guard_record = receipt.setdefault("guard", {})
        receipt["status"] = "running"
        search.persist()
        harness._model_calls += 1
        response = scheduler.generate(prompt, [], max_output_tokens=limit, think_override=False, stream_override=False)
    finally:
        client.close()
    check_deadline(harness)
    if (original != _identity(model) or not _unchanged(harness.workspace, state["base_commit"])
            or not fresh(harness.workspace, harness.compact_create)
            or integrity(harness.workspace, harness.coding_tools.protected).verdict != "PASS"):
        raise InferencePaused("Local handoff inputs changed")
    receipt["status"] = "format"
    if project(response, harness.workspace, harness.compact_create):
        receipt["status"], receipt["failed_tests"] = evaluate(harness, response.tool_calls[0].arguments["content"])
    search.persist()
    if receipt["status"] == "passed":
        state["compact_writer"] = model
        return response
    harness._record_usage(response)
    return None
