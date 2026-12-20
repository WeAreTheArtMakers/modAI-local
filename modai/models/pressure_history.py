"""Local-only preflight selection for a previously verified Strata/GGUF pair."""
from __future__ import annotations

from hashlib import sha256
from itertools import islice
import os
import time

from modai.core.project_history import _delivered, _entries, _test_verdict
from modai.core.work_plan import FILE
from modai.orchestration.scheduler import memory_pressure
from .calibration import fits, hardware
from .llamacpp import identifier, server_binary


def conditions(task, context, snapshot):
    """Record no task text, file names or model weights in the condition key."""
    files = sorted(set(FILE.findall(task)))
    return dict(machine=hardware(snapshot), context=context, port=os.getenv("MODAI_STRATA_PORT", "8080"),
                files=sha256(repr(files).encode()).hexdigest() if files else None,
                free=snapshot.free_percent, at=int(time.time()))


def _pass(directory, state):
    delivery = state.get("delivery")
    verification = state.get("verification")
    counts = delivery.get("pytest_counts") if isinstance(delivery, dict) else None
    return (state.get("status") == "completed" and isinstance(delivery, dict)
            and not any(delivery.get(k) for k in ("error", "pytest_timed_out", "retry_skipped"))
            and isinstance(counts, dict) and type(counts.get("passed")) is int and counts["passed"] > 0
            and all(_test_verdict(report, True)
                    and {"pytest", "test_integrity"}.issubset(
                        check["name"] for check in report["checks"] if check.get("verdict") == "PASS")
                    for report in (verification, delivery))
            and _delivered(state, directory))


def recommend(root, runs, plan, snapshot):
    """Prefer the authorized substitute only after two matching stalls and a real delivery."""
    from modai.orchestration.local_handoff import _identity
    current = plan["conditions"]
    primary, fallback = plan["primary"], plan["fallback"]
    if (not current["files"] or not snapshot.total_bytes or snapshot.free_percent is None
            or memory_pressure(snapshot) or not server_binary()):
        return None
    try:
        model = identifier(fallback)
        identity = list(_identity(model))
    except (OSError, ValueError):
        return None
    if not 4 < identity[-1] <= 4 * 1024**3 or not fits(identity[-1] + 512 * 1024**2, snapshot):
        return None
    count = wins = 0
    seen = set()
    for directory, state in islice(_entries(root, runs, include_paused=True), 32):
        previous = state.get("model_plan")
        if (not isinstance(previous, dict) or previous.get("primary") != primary
                or previous.get("review") or previous.get("language") != plan["language"]
                or previous.get("category") != plan["category"] or state.get("mode") != "solo"
                or not all(state.get(k) for k in ("write_allowed", "auto_mode", "isolated", "offline", "low_memory",
                                                   "long_memory"))
                or any(state.get(k) for k in ("cloud_allowed", "cloud_coder", "no_project_memory", "parent_job",
                                              "transfer_from", "staged", "research", "advisors"))):
            continue
        old = previous.get("conditions")
        gate = state.get("inference_readiness")
        if (not isinstance(old, dict) or not isinstance(gate, dict) or gate.get("model") != primary
                or any(old.get(k) != current[k] for k in ("machine", "context", "port", "files"))
                or type(old.get("at")) is not int or not 0 <= current["at"] - old["at"] <= 86400
                or type(old.get("free")) is not int or old["free"] + 5 < current["free"]):
            continue
        if state.get("model") == primary and _pass(directory, state):
            break  # newer primary success supersedes older pressure evidence
        transfer = state.get("local_handoff") or {}
        guard = state.get("inference_guard") or {}
        if not isinstance(transfer, dict) or not isinstance(guard, dict):
            continue
        reason = gate.get("reason") if gate.get("status") == "paused" else guard.get("reason")
        if transfer.get("status") == "switched":
            reason = transfer.get("cause")
        if (not str(reason).startswith(("active swap pressure:", "measured free memory "))
                or old["at"] in seen):
            continue
        seen.add(old["at"])
        count += 1
        if (state.get("model") == model and previous.get("switched") and transfer.get("status") == "switched"
                and transfer.get("writer_identity") == identity and _pass(directory, state)):
            wins += 1
    if count >= 2 and wins:
        return dict(model=model, pressure_runs=count, verified_transfers=wins)
    return None
