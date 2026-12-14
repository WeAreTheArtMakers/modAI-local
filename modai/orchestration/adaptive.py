"""Per-run evidence for writer guidance and a single, local handoff."""

from __future__ import annotations

import time

from modai.models import calibration
from modai.models.llamacpp import LlamaCppClient
from modai.orchestration.durable import git
from modai.orchestration.recovery import eligible
from modai.quality.independent import snapshot


class LiveRouting:
    """Only validated actions count. No prompts, source or tool arguments in this log."""

    def __init__(self, state):
        self.log = state.setdefault("adaptive_routing", {"writers": {}, "history": []})
        self.model = state["model"]
        self.writer = self.log["writers"].setdefault(
            self.model, {"requests": 0, "counts": {}, "mode": "normal", "streak": 0}
        )
        # Keep evidence across resume, but a fresh attempt gets its own retry window.
        self.writer.update(mode="normal", streak=0, repair=False)
        self.last_rejection = None

    @property
    def mode(self):
        return self.writer["mode"]

    def record(self, action, reason):
        history = self.log["history"]
        history.append(
            dict(
                model=self.model,
                request=self.writer["requests"],
                action=action,
                reason=reason,
            )
        )
        del history[:-24]

    def count(self, event):
        counts = self.writer["counts"]
        counts[event] = counts.get(event, 0) + 1

    def guidance(self):
        if self.mode == "guided":
            return (
                "The last action was unusable. Send one small valid tool call with "
                "the exact argument names. Do not repeat a failed operation."
            )
        if self.writer["repair"]:
            return (
                "Use the failed check as evidence. Repair its smallest cause in the "
                "implementation and rerun verification. Preserve tests and unrelated edits."
            )
        return ""

    def release_for_tests(self, client, slot, ollama):
        """Drop owned weights only. The scheduler can prepare them again on demand."""
        if isinstance(client, LlamaCppClient) and client.show(client.model)["loaded"]:
            client.close()
        elif slot and slot.owned:
            slot.close()
            if slot.owned:
                # ModelSlot logs failed unloads and retains the instance for cleanup.
                return False
            client.instance = None
        elif ollama and ollama.started and ollama.owned:
            ollama.close()
        else:
            return False
        self.count("release_before_tests")
        self.record("release", "large_suite")
        return True

    def reject(self, reason):
        # A malformed batch or an empty, truncated reply is still one generation.
        if self.last_rejection == self.writer["requests"]:
            return
        self.last_rejection = self.writer["requests"]
        self.count(reason)
        self.writer["streak"] += 1
        mode = "guided" if self.writer["streak"] == 1 else "handoff"
        self.writer["mode"] = mode
        self.record(mode, reason)

    def progress(self, reason):
        self.count(reason)
        if self.mode != "normal" and self.last_rejection != self.writer["requests"]:
            self.writer.update(mode="normal", streak=0)
            self.record("normal", reason)

    def observe(self, event):
        kind, data = event.kind, event.data
        if kind == "model_started":
            self.writer["requests"] += 1
        elif kind in {
            "review_retry",
            "review_exhausted",
            "invalid_tool_regenerated",
            "protocol_exhausted",
            "empty_model_response",
            "length_recovery",
            "truncated_tool_batch_rejected",
        }:
            self.reject(kind)
        elif kind == "tool_finished":
            result = data.get("result")
            if not isinstance(result, dict):
                return
            if not data.get("ok"):
                if result.get("error_code") == "INVALID_TOOL_ARGUMENTS":
                    self.reject("invalid_arguments")
                return
            if result.get("cached"):
                self.count("cached")
            elif data["name"] in {"find", "ls", "read", "grep"}:
                self.progress("inspection")
            elif result.get("changed") and data["name"] in {"edit", "write", "append"}:
                self.progress("mutation")
        elif kind == "verification_finished":
            if data.get("verdict") == "PASS" and data.get("changed_paths"):
                if self.writer["repair"]:
                    self.record("normal", "verified_repair")
                    self.writer["repair"] = False
                self.progress("verified")
            elif data.get("verdict") == "FAIL":
                # A failing test can be baseline evidence, a timeout or an
                # environment problem. Do not transfer authority on that alone.
                self.count("failed_checks")
                failed = [
                    c for c in data.get("checks", []) if c.get("verdict") == "FAIL"
                ]
                if (
                    data.get("changed_paths")
                    and failed
                    and not self.writer["repair"]
                    and not any(
                        c["name"] in {"project_commands", "test_integrity"}
                        or c.get("details", {}).get("timed_out")
                        or "timeout" in str(c.get("errors", [])).lower()
                        or "timed out" in str(c.get("errors", [])).lower()
                        for c in failed
                    )
                ):
                    self.writer["repair"] = True
                    self.record("repair", "failed_checks")
        elif kind == "no_progress":
            self.reject("no_progress")


def handoff_candidate(state, root, settings, probe, deadline, *, pinned, release=None):
    """Refresh calibration and check the real checkout before switching models."""
    plan = state.get("model_plan", {})
    log = state.get("adaptive_routing", {})
    writer = log.get("writers", {}).get(state.get("model"), {})
    if (
        pinned
        or not eligible(state, deadline)
        or not settings.trust_project_commands
        or not state.get("offline")
        or state.get("cloud_allowed")
        or state.get("cloud_coder")
        or state.get("cloud_review")
        or state.get("mode") == "orchestra"
        or state.get("changed_paths")
        or state.get("cycles_left", 0) < 1
        or not plan.get("calibration")
        or plan.get("switched")
        or plan.get("pressure_switch")
        or plan.get("fallback")
        or plan.get("review")
        or state.get("probes")
        or log.get("transfer")
        or writer.get("mode") != "handoff"
        or state["model"] != plan.get("primary")
        or state.get("metrics", {}).get("handoff_reason")
        not in {"capability_limit", "invalid_calls", "empty_replies", "no_progress"}
    ):
        return None
    cap = state.get("effective_context", settings.context_size)
    available = [
        p["model"]
        for p in plan.get("alternatives", [])
        if p.get("role") == "writer"
        and p["model"] not in log["writers"]
        and p["context"] <= cap
    ]
    if not available:
        log["declined"] = "no_alternate_writer"
        return None
    # A private instance otherwise makes the entire LM Studio catalog appear
    # busy. Free the old slot before measuring actual headroom for its successor.
    if release:
        release()
    # macOS can report the old writer's memory for several seconds after exit.
    # Wait only for transient memory pressure, then refresh the whole inventory.
    sizes = [
        p["bytes"]
        for p in plan["alternatives"]
        if p["model"] in available and isinstance(p.get("bytes"), int)
    ]
    if sizes:
        for attempt in range(11):
            if calibration.fits(min(sizes), probe()):
                break
            if attempt == 10 or time.monotonic() + 2 >= deadline:
                log["declined"] = "memory_pressure"
                return None
            log["memory_rechecks"] = attempt + 1
            time.sleep(2)
    if time.monotonic() >= deadline:
        log["declined"] = "deadline"
        return None
    profiles = calibration.recommended(settings, available, probe)
    selected = next(
        (
            p
            for p in profiles
            if p["model"] in available and p["context"] <= cap and p["role"] == "writer"
        ),
        None,
    )
    if not selected:
        log["declined"] = "no_fresh_profile"
        return None
    if (
        git(root, "rev-parse", "HEAD").decode().strip() != state.get("base_commit")
        or git(root, "status", "--porcelain").strip()
        or snapshot(root, settings.privacy_profile) != state.get("test_baseline")
        or time.monotonic() >= deadline
    ):
        log["declined"] = "checkout_or_deadline"
        return None
    log.pop("declined", None)
    return selected


def transfer(state, profile):
    plan = state["model_plan"]
    reason = state["metrics"]["handoff_reason"]
    state["adaptive_routing"]["transfer"] = {
        "from": state["model"],
        "to": profile["model"],
        "reason": reason,
    }
    plan.update(switched=True, reason=reason, calibration=profile, alternatives=[])
    state["cycles_left"] -= 1
    state["cycles_used"] = state.get("cycles_used", 0) + 1
    state.update(
        status="running",
        phase="adaptive_handoff",
        model=profile["model"],
        context_cap=profile["context"],
        dynamic_load=profile["model"].startswith(calibration.LM),
        metrics={},
    )
