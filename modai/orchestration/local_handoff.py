"""One bounded, explicitly authorized Strata to offline GGUF transition."""
from __future__ import annotations

import math
from pathlib import Path
import re
import subprocess
import sys
import time

from modai.models.calibration import fits
from modai.models.llamacpp import PREFIX, identifier, server_binary
from .durable import git
from .scheduler import mac_resource_snapshot, memory_pressure
from .telemetry import host_overload, sample


def _unchanged(root, base):
    return (base and git(root, "rev-parse", "HEAD", timeout=3).decode().strip() == base
            and not git(root, "status", "--porcelain", "--untracked-files=all", timeout=3))


def _identity(model):
    path = Path(identifier(model)[len(PREFIX):])
    if re.search(r"-\d+-of-\d+\.gguf$", path.name, re.I):
        raise ValueError("split model")
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size


def switch(state, root, settings, probe, deadline, *, clean_session, sleep=time.sleep):
    """Only an empty or interrupted pre-edit turn is portable. Keep the same run."""
    plan = state.get("model_plan", {})
    target = settings.fallback_model.strip()
    gate = state.get("inference_readiness", {})
    if (not clean_session or not target.startswith(PREFIX) or target != plan.get("fallback")
            or not settings.trust_project_commands or settings.internet_enabled
            or plan.get("switched") or plan.get("review") or "staged" in state
            or state.get("verification") not in (None, {}, {"verdict": "MISSING", "checks": []})
            or not state.get("model", "").startswith("strata:")
            or state["model"] != plan.get("primary") or gate.get("model") != state["model"]
            or state.get("status") != "paused" or state.get("mode") != "solo"
            or not all(state.get(k) for k in ("auto_mode", "offline", "low_memory", "isolated", "write_allowed"))
            or any(state.get(k) for k in ("cloud_allowed", "research", "parent_job", "changed_paths",
                                          "transfer_from", "dynamic_load", "probes",
                                          "opinion_grant", "review_case", "ssd_request", "planner_request"))
            or state.get("cycles_left", 0) < 1):
        return False
    if gate.get("status") == "paused":
        reason = gate.get("reason", "")
    elif gate.get("status") == "ready":
        reason = state.get("inference_guard", {}).get("reason") or ""
    else:
        return False
    if not (reason.startswith(("active swap pressure:", "measured free memory "))
            or (gate.get("status") == "paused" and gate.get("phase") == "generate"
                and reason in ("no complete OK reply", "Strata generation unavailable"))):
        return False
    report = state["local_handoff"] = dict(status="held", cause=reason, samples=0)
    expires = state.get("expires_at", math.inf)
    end = min(deadline, time.monotonic() + min(32, expires - time.time()))
    try:
        if not server_binary() or not _unchanged(root, state.get("base_commit")):
            return False
        model_id = identifier(target)
        identity = _identity(model_id)
        # Single local writer. Reserve extra space for runtime buffers and KV.
        size = identity[-1]
        if not 4 < size <= 4 * 1024**3:
            return False
        mac = probe is mac_resource_snapshot and sys.platform == "darwin"
        quiet = 0
        for _ in range(16):
            if time.monotonic() >= end:
                return False
            snap = probe(sample_swap=True) if mac else probe()
            heat = sample(snap)["thermal"] if mac else snap.thermal
            report["samples"] += 1
            rate = snap.swapout_pages_per_second
            if (heat not in ("nominal", "fair") or not snap.total_bytes or snap.free_percent is None
                    or rate is None or not math.isfinite(rate) or rate < 0):
                return False
            quiet = quiet + 1 if (rate < 64 and not memory_pressure(snap)
                                  and fits(size + 512 * 1024**2, snap)
                                  and not (mac and host_overload())) else 0
            if quiet >= 3:
                break
            sleep(min(1, max(0, end - time.monotonic())))
        if (quiet < 3 or model_id != identifier(target) or identity != _identity(model_id) or not _unchanged(root, state["base_commit"])
                or time.monotonic() >= end or expires <= time.time()):
            return False
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return False
    report.update(status="switched", guard=state.pop("inference_guard", {}),
                  metrics=state.get("metrics", {}), file_bytes=size, writer_identity=list(identity))
    plan.update(switched=True, reason="local_pressure_handoff")
    state.update(model=model_id, metrics={}, context_cap=min(2048, state.get("context_cap", 2048)),
                 cycles_left=state["cycles_left"] - 1, cycles_used=state.get("cycles_used", 0) + 1,
                 phase="execute", status="running", final="")
    return True


def retry_guard(state, root, deadline):
    """Spend at most one remaining cycle after a verified, reversible failed edit."""
    transfer = state.get("local_handoff", {})
    rollback = state.get("rollback", {})
    checks = rollback.get("failed_checks", {}).get("checks", [])
    if (transfer.get("status") != "switched" or transfer.get("retried")
            or not state.get("model", "").startswith(PREFIX) or state.get("cycles_left", 0) < 1
            or state.get("status") != "needs_attention" or state.get("changed_paths") or state.get("patch")
            or not state.get("long_memory") or state.get("no_project_memory")
            or state.get("patch_memory", {}).get("learned") != 1
            or not state.get("metrics", {}).get("compact_insertion")
            or rollback.get("error") or len(rollback.get("restored", [])) != 1
            or {c["name"] for c in checks if c["verdict"] == "FAIL"} != {"pytest"}
            or not any(c["name"] == "test_integrity" and c["verdict"] == "PASS" for c in checks)):
        return False
    try:
        if not _unchanged(root, state.get("base_commit")) or time.monotonic() >= deadline:
            return False
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False
    transfer.update(retried=True, first_edit_metrics=state["metrics"])
    state.update(status="running", phase="retry_insertion", cycles_left=state["cycles_left"] - 1,
                 cycles_used=state.get("cycles_used", 0) + 1, metrics={}, final="")
    return True
