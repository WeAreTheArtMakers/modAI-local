"""Project-only, bounded projection of saved evidence. Source requires explicit, separate review permission."""

from __future__ import annotations

import json
from pathlib import Path
import re

from modai.security import redact, sensitive_path
from providers import contains_obvious_secret
from .studio_evidence import RUN_ID, evidence, number, report


def label(value):
    if (
        isinstance(value, str)
        and re.fullmatch(r"[\w.:-]{1,80}", value)
        and not contains_obvious_secret(value)
        and redact(value) == value
    ):
        return value
    return "unknown"


def summary(state, root):
    usage = state.get("usage", {})
    delivery = state.get("delivery") or {}
    checks = state.get("verification", {}).get("checks", [])
    ram = (state.get("resources") or [{}])[-1]
    names = []
    for name in state.get("changed_paths", [])[:40]:
        if (
            isinstance(name, str)
            and name.isprintable()
            and 0 < len(name) < 180
            and "\\" not in name
            and not Path(name).is_absolute()
            and ".." not in Path(name).parts
            and not sensitive_path(root / name, root, "strict")
            and not contains_obvious_secret(name)
            and redact(name) == name
        ):
            names.append(name)
    guard = state.get("inference_guard") or {}
    return dict(
        guard_seconds=number(guard.get("seconds")),
        guard_samples=number(guard.get("samples")),
        guard_swap=number(guard.get("peak_swap_pages_s")),
        guard_stopped=bool(guard.get("reason")),
        phase=label(state.get("phase")),
        status=label(state.get("status")),
        model=label(state.get("model", "").rsplit("/", 1)[-1]),
        cloud=bool(state.get("cloud_coder")),
        turn=number(state.get("turns")),
        context=number(state.get("effective_context")),
        peak=number(state.get("peak_context")),
        local=number(usage.get("local_tokens")),
        remote=number(usage.get("cloud_tokens")),
        cost=number(state.get("cloud_cost_usd_estimate")),
        limit=number(state.get("opinion_limit")),
        uncertain=bool(state.get("cloud_uncertain")),
        ram=number(ram.get("total_bytes")),
        free=number(ram.get("free_percent")),
        pressure=label(ram.get("thermal")),
        memory=number(state.get("memory_plan", {}).get("used_bytes")),
        recall_hits=number((state.get("activity") or {}).get("hits")),
        revision_hits=number((state.get("activity") or {}).get("revisions")),
        archive_tokens=number((state.get("activity") or {}).get("estimated_tokens")),
        files=names,
        plan=[
            dict(kind=label(x["kind"]), status=label(x["status"]))
            for x in state.get("work_plan", [])[:16]
        ],
        checks=[dict(name=label(c["name"]), verdict=label(c["verdict"])) for c in checks[:14]],
        delivery=label(delivery.get("verdict")),
        seconds=number(delivery.get("seconds")),
        passed=number(delivery.get("pytest_counts", {}).get("passed")),
        retries=number(state.get("service_retries", 0)),
        recovery=bool(state.get("delivery_recovery")),
    )


def read_run(runs, root, name, live=None, *, include_diff=False):
    if not RUN_ID.fullmatch(name):
        raise ValueError("Expected a MODAI session ID")
    folder = runs / name
    record = folder / "state.json"
    try:
        if (
            folder.is_symlink()
            or record.is_symlink()
            or not record.is_file()
            or record.stat().st_size > 2_000_000
        ):
            raise ValueError
        state = json.loads(record.read_bytes())
        if state.get("workspace") != str(root) or state.get("engine") != "coding-harness":
            raise ValueError
        row = summary(state, root)
        if not live and row["status"] == "running":
            row["status"] = "inactive"
        row["evidence"] = evidence(folder, state, bool(live))
        if include_diff:
            from .studio_review import preview
            row["diff"] = preview(folder, root, state, row)
            row["base"] = state["base_commit"]
        row["report"] = report(row)
        return dict(id=name, live=live, **row)
    except (AttributeError, IndexError, ValueError, OSError, TypeError, KeyError, RecursionError):
        raise ValueError("No readable Studio session for this project") from None


def overview(runs, root, jobs):
    active = {job["id"]: job for job in jobs}
    recent = (
        sorted((p.name for p in runs.iterdir() if RUN_ID.fullmatch(p.name)), reverse=True)[:80]
        if runs.is_dir()
        else []
    )
    rows = []
    for name in dict.fromkeys([*active, *recent]):
        try:
            rows.append(read_run(runs, root, name, active.get(name)))
        except ValueError:
            continue
        if len(rows) >= 6 and name not in active:
            break
    return dict(project=label(root.name), runs=rows)
