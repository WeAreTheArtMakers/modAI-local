"""Time and retry policy for one isolated run. No provider or storage dependencies."""

from __future__ import annotations

import math
import time


def wait_for_host(reason, deadline, probe, report, *, clock=time.monotonic, sleep=time.sleep):
    """Before creating a checkout, keep the same host gate and the original deadline."""
    start = notify = clock()
    while reason and clock() < deadline:
        now = clock()
        if now >= notify:
            report(round(now - start, 2), reason)
            notify = now + 30
        sleep(max(0, min(5, deadline - clock())))
        if clock() < deadline:
            reason = probe()
    return reason


def remaining(state, hours, *, wall=time.time):
    now = wall()
    allowed = hours * 3600
    expires = state.setdefault("expires_at", now + allowed)
    if not math.isfinite(expires) or expires <= now:
        raise ValueError("Overnight window expired. Review the saved session before manual resume.")
    return min(allowed, expires - now)


def service_pause(state, seconds_left):
    """Return a bounded retry delay only for a typed transient transport failure."""
    metrics = state.get("metrics") or {}
    attempts = state.get("service_retries", 0)
    if (
        not state.get("resume_automatically")
        or not state.get("auto_mode")
        or not state.get("isolated")
        or not state.get("write_allowed")
        or state.get("status") != "needs_attention"
        or state.get("phase") != "needs_attention"
        or state.get("delivery")
        or state.get("cycles_left", 0) <= 0
        or metrics.get("handoff_reason") != "transport"
        or metrics.get("service_error") not in {"rate_limit", "timeout", "network", "transient"}
        or not isinstance(attempts, int)
        or isinstance(attempts, bool)
        or not 0 <= attempts < 4
        or state.get("cloud_budget_pause")
        or state.get("cloud_uncertain")
        or (state.get("cloud_coder") and metrics.get("service_error") != "rate_limit")
        or any(c.get("verdict") == "FAIL" for c in state.get("verification", {}).get("checks", []))
    ):
        return None
    after = metrics.get("retry_after", 0)
    if not isinstance(after, int) or isinstance(after, bool) or not 0 <= after <= 3600:
        return None
    delay = max((10, 30, 120, 300)[attempts], after)
    return delay if seconds_left > delay + 5 else None


def wait_until_ready(state, deadline, *, sleep=time.sleep, wall=time.time, clock=time.monotonic):
    """Respect Retry-After on restart and detect wall-clock expiry across system sleep."""
    while True:
        now = wall()
        wait = state.get("retry_at", 0) - now
        if now >= state["expires_at"] or clock() >= deadline:
            raise ValueError("Overnight window expired while waiting. Session saved.")
        if wait <= 0:
            state.pop("retry_at", None)
            return
        sleep(min(wait, deadline - clock(), state["expires_at"] - now, 15))
