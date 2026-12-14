"""Read-only, bounded delivery evidence shared by Studio and the CLI."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import re

RUN_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9]{6}")
MAX_PATCH = 2_000_000


def number(value):
    if type(value) in (int, float) and 0 <= value < 1e18 and math.isfinite(value):
        return value
    return None


def count(value):
    return number(value) if isinstance(value, int) else None


def _match_patch(folder, state, delivery):
    """Never read a path supplied by saved metadata or run Git in the checkout."""
    path = folder / "changes.patch"
    if not state.get("patch"):
        return "none"
    if (
        path.is_symlink()
        or not path.is_file()
        or str(path) != state["patch"]
        or not re.fullmatch("[0-9a-f]{64}", str(delivery.get("sha256")))
    ):
        return "unverified"
    try:
        if path.stat().st_size > MAX_PATCH:
            return "too large"
        with path.open("rb") as f:
            data = f.read(MAX_PATCH + 1)
        if data and len(data) <= MAX_PATCH and hashlib.sha256(data).hexdigest() == delivery["sha256"]:
            return "matched"
    except OSError:
        pass
    return "unverified"


def _result(record):
    """A missing check, a conflict or a failure cannot be promoted to a clean pass."""
    checks = record.get("checks") or []
    if not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks):
        return "unknown"
    if (
        record.get("error")
        or record.get("verdict") == "FAIL"
        or any(c.get("verdict") == "FAIL" for c in checks)
    ):
        return "FAIL"
    if (
        record.get("verdict") == "PASS"
        and checks
        and all(c.get("verdict") == "PASS" and c.get("name") for c in checks)
    ):
        return "PASS"
    return "unknown"


def evidence(folder: Path, state: dict, live: bool) -> dict:
    delivery = state.get("delivery") or {}
    verification = state.get("verification") or {}
    first, clean = _result(verification), _result(delivery)
    counts = delivery.get("pytest_counts") or {}
    failed = count(counts.get("failed"))
    timed_out = delivery.get("pytest_timed_out") is True
    if timed_out or counts.get("failed") or counts.get("errors") or counts.get("error"):
        clean = "FAIL"
    base = state.get("base_commit")
    same_base = bool(
        isinstance(base, str)
        and re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", base)
        and base == delivery.get("base_commit")
    )
    patch = _match_patch(folder, state, delivery)
    phase, status = state.get("phase"), state.get("status")
    isolated = state.get("isolated") is True
    uncertain = bool(state.get("cloud_uncertain"))
    metrics = state.get("metrics") or {}
    model_calls = count(metrics.get("model_calls"))
    tool_calls = count(metrics.get("tool_calls"))
    no_edit = (
        status == "needs_attention"
        and state.get("write_allowed") is True
        and state.get("changed_paths") == []
        and not state.get("inherited_paths")
        and not delivery
        and patch == "none"
        and model_calls is not None
        and model_calls > 0
        and tool_calls == 0
        and any(
            c.get("name") == "artifact_change" and c.get("verdict") == "FAIL"
            for c in verification.get("checks", [])
        )
    )
    steps = {c.get("name") for c in delivery.get("checks", []) if isinstance(c, dict)}
    required = {"test_integrity"}
    if counts or "pytest" in delivery.get("commands", []):
        required.add("pytest")
    if state.get("probes"):
        required.add("acceptance")
    if state.get("review_case"):
        required.add("pytest_replay")
    if clean == "PASS" and (not required.issubset(steps) or not steps - {"test_integrity"}):
        clean = "unknown"
    if live:
        outcome = "In progress"
    elif uncertain:
        outcome = "Cloud response uncertain"
    elif timed_out:
        outcome = "Delivery timed out"
    elif no_edit:
        outcome = "No edit recorded"
    elif "FAIL" in (first, clean):
        outcome = "Checks failed"
    elif (
        status == "completed"
        and first == clean == "PASS"
        and isolated
        and same_base
        and patch == "matched"
        and (
            not state.get("cloud_review")
            or (
                state.get("opinions", {}).get("review", {}).get("decision") == "approve"
                and state["opinions"]["review"].get("sha256") == delivery.get("sha256")
            )
        )
    ):
        outcome = "Verified patch"
    elif status == "paused":
        outcome = "Paused"
    else:
        outcome = "No verified patch"

    scan = state.get("review_progress") or {}
    done, total = count(scan.get("done")), count(scan.get("total"))
    progress = f"{done}/{total}" if total and done is not None and done <= total else None
    duration = number(state.get("elapsed_seconds"))
    seconds = number(delivery.get("seconds"))
    share = (
        round(seconds * 100 / duration, 1)
        if duration and seconds is not None and seconds <= duration
        else None
    )

    hint = "Inspect the saved evidence before deciding whether to continue."
    action = "--inspect-run"
    if live:
        hint = "Follow the active run here. Wait for it to stop before starting a new attempt."
    elif uncertain:
        hint = "Check the provider's request history and charges before retrying."
    elif no_edit:
        hint = "The model made no recorded tool calls. Check its tool support and try a smaller editing task."
    elif outcome == "Verified patch":
        hint = "Review the exported patch. For a fresh check, review project commands first."
        action = "--verify-delivery"
    elif (
        isolated
        and state.get("write_allowed") is True
        and not state.get("patch")
        and not (folder / "changes.patch").exists()
        and not (folder / "changes.patch").is_symlink()
        and (
            (
                status == "paused"
                and phase in ("interrupted", "delivery_pending")
                and first == "PASS"
                and state.get("delivery_ticket")
            )
            or (status == "needs_attention" and phase == "delivery_failed" and timed_out and same_base)
        )
    ):
        hint = "Review project commands first. Recovery rechecks eligibility and runs a clean replay without inference."
        action = "--recover-delivery"
    elif status == "paused" and progress and scan.get("partial"):
        hint = "Discovery paused. These are scanned tests, not passing tests. Check the saved run before resuming."
    elif "FAIL" in (first, clean):
        hint = "Inspect the failing checks before asking for another edit."
    command = f"modai {action} {folder.name}"
    if action != "--inspect-run":
        command += " --trust-project-commands"
    return dict(
        outcome=outcome,
        initial=first,
        clean=clean,
        patch=patch,
        share=share,
        elapsed=duration,
        discovery=progress,
        failed=failed,
        hint=hint,
        command=command,
        workers=count(delivery.get("pytest_workers")),
        pytest=number((delivery.get("timings") or {}).get("pytest")),
        model_calls=model_calls,
        tool_calls=tool_calls,
    )


def report(row: dict) -> str:
    """Render only closed vocabulary and numeric measurements. No arbitrary saved text."""
    e = row["evidence"]

    def value(n, suffix=""):
        if isinstance(n, float) and n.is_integer():
            n = int(n)
        return "not recorded" if n is None else f"{n}{suffix}"

    share = "" if e["share"] is None else f" ({value(e['share'], '%')})"
    return "\n".join(
        [
            "# MODAI Studio · Run evidence",
            "",
            f"**{e['outcome']}**",
            "",
            f"- Writer: {'cloud' if row['cloud'] else 'local'}",
            f"- Recorded model calls: {value(e['model_calls'])}",
            f"- Recorded tool calls: {value(e['tool_calls'])}",
            f"- Local / cloud tokens: {value(row['local'])} / {value(row['remote'])}",
            f"- Discovery progress (not a pass count): {value(e['discovery'])}",
            f"- Initial checks: {e['initial']}",
            f"- Clean replay: {e['clean']}",
            f"- Exported patch fingerprint: {e['patch']}",
            f"- Clean pytest passed / failed: {value(row['passed'])} / {value(e['failed'])}",
            f"- Elapsed: {value(e['elapsed'], ' s')}",
            f"- Clean replay time: {value(row['seconds'], ' s')}{share}",
            f"- Pytest time / workers: {value(e['pytest'], ' s')} / {value(e['workers'])}",
            "",
            "Based on the saved run. This export does not rerun tests or certify the current checkout.",
            "For a pilot, add the agreed reproduction, baseline, model, hardware and limitations after review.",
            "",
        ]
    )
