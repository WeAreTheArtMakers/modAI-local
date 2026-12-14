"""One resource-aware retry for a real pytest timeout during an Auto Mode delivery."""
from __future__ import annotations

import hashlib
import os
import time

from modai.orchestration.scheduler import mac_resource_snapshot, memory_pressure


def ready_for_retry():
    # A retry is optional. Fail closed when the host cannot report its limits.
    try:
        machine = mac_resource_snapshot(sample_swap=True)
        if (not machine.total_bytes or machine.free_percent is None
                or machine.swapout_pages_per_second is None
                or machine.swapout_pages_per_second >= 512
                or machine.thermal in {"serious", "critical"}
                or memory_pressure(machine, minimum_free_percent=25)):
            return False
        return os.getloadavg()[0] <= 2 * (os.cpu_count() or 1)
    except (AttributeError, OSError, RuntimeError, ValueError):
        return False


def _eligible(report, state):
    failed = [row["name"] for row in report["checks"] if row["verdict"] == "FAIL"]
    return (state.get("auto_mode") and state.get("isolated") and report.get("pytest_timed_out") is True
            and report["verdict"] == "FAIL" and not report.get("error") and failed == ["pytest"]
            and report["commands"] == ["pytest"] and report.get("base_commit") == state["base_commit"]
            and any(c["name"] == "test_integrity" and c["verdict"] == "PASS" for c in report["checks"])
            and os.getenv("MODAI_DELIVERY_RETRY", "1") != "0")


def auto_replay(source, patch, state, profile, *, trusted, deadline=None, checkpoint=None):
    from modai.quality.delivery import replay

    started = time.monotonic()
    first = replay(source, patch, state, profile, trusted=trusted, deadline=deadline)
    if not trusted or not _eligible(first, state):
        return first
    if checkpoint:
        checkpoint(first)

    def skip(reason):
        return dict(first, retry_skipped=reason, total_seconds=round(time.monotonic() - started, 3))

    # Never reset the task deadline. Reserve at least the previous pytest
    # window for a new attempt, in addition to a short observation period.
    required = first["pytest_budget"]["effective_seconds"]
    waits = (1, 5, 15)
    if state.get("resume_automatically") and deadline is not None:
        waits += (30, 60, 120)
    for delay in waits:
        if deadline is not None and deadline - time.monotonic() < required + delay + 2:
            return skip("deadline")
        time.sleep(delay)
        if ready_for_retry():
            break
    else:
        return skip("resources")
    if deadline is not None and deadline - time.monotonic() < required:
        return skip("deadline")
    if not patch or hashlib.sha256(patch).hexdigest() != first["sha256"]:
        return skip("patch_changed")

    # replay creates a new clone, validates HEAD and the protected baseline,
    # and resamples worker capacity inside the existing delivery slot.
    second = replay(source, patch, state, profile, trusted=True, deadline=deadline, retry=True)
    if (second.get("retry_skipped") == "resources" and not second.get("error")
            and second["sha256"] == first["sha256"] and second["base_commit"] == first["base_commit"]
            and [c["name"] for c in second["checks"] if c["verdict"] == "FAIL"] == ["pytest"]):
        # No second pytest started. Keep the original timeout eligible for a manual recheck.
        return skip("resources")
    if (second["sha256"] != first["sha256"] or second["base_commit"] != first["base_commit"]
            or not any(c["name"] == "pytest" and c["verdict"] == "PASS" for c in second["checks"])):
        second["verdict"] = "FAIL"
    second["first_attempt"] = first
    second["recovered_from_timeout"] = second["verdict"] == "PASS"
    second["total_seconds"] = round(time.monotonic() - started, 3)
    return second
