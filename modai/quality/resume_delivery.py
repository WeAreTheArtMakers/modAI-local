"""Recover a pinned, verified candidate without invoking any model."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import time

from modai.core.handoff import summarize
from modai.core.work_plan import advance, evidence
from modai.orchestration.durable import build_patch, export_patch, git
from modai.orchestration.panel import Control
from modai.quality import delivery
from modai.security import secure_atomic_text


def pin(state, patch, profile):
    state["delivery_ticket"] = dict(
        sha256=hashlib.sha256(patch).hexdigest(),
        base=state["base_commit"],
        profile=profile,
        created=int(time.time()),
    )


def recover(source, folder, profile, *, trusted, deadline=None):
    """Only a full clean replay can promote a candidate. Keep the previous attempt."""
    source, folder = Path(source).resolve(), Path(folder)
    record = folder / "state.json"
    if (
        not trusted
        or folder.is_symlink()
        or record.is_symlink()
        or not record.is_file()
        or record.stat().st_size > 2_000_000
    ):
        raise ValueError("Use a trusted preserved run with --trust-project-commands")
    initial = record.read_bytes()
    saved = json.loads(initial)
    if (
        not isinstance(saved, dict)
        or not saved.get("isolated")
        or saved.get("workspace") != str(source)
        or saved.get("engine") != "coding-harness"
        or not saved.get("write_allowed")
        or saved.get("patch")
        or (folder / "changes.patch").exists()
        or (folder / "changes.patch").is_symlink()
    ):
        raise ValueError("Expected an isolated, unpublished MODAI candidate from this project")
    checkout = folder.resolve() / "checkout"
    previous = saved.get("delivery") or {}
    ticket = saved.get("delivery_ticket")
    pending = saved.get("phase") in ("delivery_pending", "interrupted") and saved.get("status") == "paused"
    if not pending and (saved.get("phase"), saved.get("status")) != ("delivery_failed", "needs_attention"):
        raise ValueError("No interrupted delivery to recover")
    if saved.get("auto_mode"):
        from modai.orchestration.telemetry import host_overload
        if reason := host_overload():
            raise ValueError(reason + ". Retry when load falls. Checkpoint unchanged.")
    if (
        checkout.is_symlink()
        or (checkout / ".git").is_symlink()
        or not (checkout / ".git").is_dir()
        or saved.get("checkout") != str(checkout)
        or git(checkout, "rev-parse", "HEAD").decode().strip() != saved["base_commit"]
    ):
        raise ValueError("Invalid preserved checkout")
    if ticket and (ticket.get("base") != saved["base_commit"] or ticket.get("profile") != profile):
        raise ValueError("Delivery scope changed")
    if pending:
        if not ticket or saved["verification"].get("verdict") != "PASS":
            raise ValueError("Missing verified checkpoint")
        expected = ticket["sha256"]
    else:
        delivery._timeout_candidate(folder, saved, profile)
        expected = previous["sha256"]
    if ticket and ticket["sha256"] != expected:
        raise ValueError("Inconsistent delivery fingerprint")
    active = Control(folder, source)
    try:
        if record.read_bytes() != initial:
            raise ValueError("Session changed")
        state = deepcopy(saved)
        checks = [c for c in state["verification"]["checks"] if c["name"] != "delivery"]
        if any(c["verdict"] == "FAIL" for c in checks):
            raise ValueError("Repair remaining failures first")
        state["verification"].update(checks=checks, verdict="PASS")
        state.update(status="completed", phase="complete")
        patch = build_patch(checkout, state, profile)
        if not patch or hashlib.sha256(patch).hexdigest() != expected:
            raise ValueError("Candidate fingerprint changed")
        active.update(state.get("turns", 0), "verifying")
        # Resolve at recovery time. A replay hook active during the initial
        # checkpoint import must not be retained by subsequent sessions.
        result = delivery.replay(source, patch, state, profile, trusted=True, deadline=deadline)
        if record.read_bytes() != initial:
            raise ValueError("Session changed during recovery")
        if result["verdict"] != "PASS" or result["sha256"] != expected:
            secure_atomic_text(folder / "recovery-report.json", json.dumps(result))
            return result
        state["delivery"] = result
        state["delivery_recovery"] = dict(
            previous=previous, phase=saved["phase"], recovered=int(time.time())
        )
        state["elapsed_seconds"] = round(state.get("elapsed_seconds", 0) + result["seconds"], 3)
        path = export_patch(checkout, folder, state, profile)
        if not path:
            raise ValueError("Recovery produced no patch")
        state.update(
            final=f"Recovered clean delivery · PATCH · {path}",
            updated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
        )
        advance(state.get("work_plan"), state["changed_paths"], verdict="PASS")
        evidence(
            state.get("work_plan"),
            state["changed_paths"],
            state["verification"],
            state.get("impact_preview"),
        )
        state["handoff"] = summarize(state, folder.name, profile)
        from modai.core.repair_memory import remember_export

        remember_export(source, state, path, profile)
        secure_atomic_text(record, json.dumps(state, ensure_ascii=False, indent=2))
        if state.get("review_case"):
            from modai.quality.regression_memory import remember

            remember(source, folder, profile)
        return dict(result, patch=str(path), recovered=True)
    finally:
        active.close()
