"""Workspace-local, evidence-backed cache decisions between private workers."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from statistics import median

from .expert_trace import read

SIZES = (128, 256, 512, 1024, 2048)


def _verified(folder, state):
    delivery = state["delivery"]
    acceptance = delivery["cli_acceptance"]
    checks = delivery["checks"]
    if (
        state["status"] != "completed"
        or delivery["verdict"] != "PASS"
        or state["verification"]["verdict"] != "PASS"
        or not checks
        or any(c["verdict"] != "PASS" for c in checks)
        or not {"cli_acceptance", "test_integrity"}.issubset(
            {c["name"] for c in checks}
        )
        or not 0 < acceptance["passed"] == acceptance["total"]
        or acceptance["failed"]
    ):
        return False
    return (
        hashlib.sha256(read(folder / "changes.patch", 2_000_000)).hexdigest()
        == delivery["sha256"]
    )


def evidence(runs, project, kind, *, engine=None, gains=True):
    """Reuse only local matching measurements. Pressure can reduce but never promote a budget."""
    for folder in sorted(runs.glob("*"), reverse=True)[:250]:
        if folder.is_symlink():
            continue
        try:
            state = json.loads(read(folder / "state.json", 2_000_000))
            if (
                state["workspace"] != str(project)
                or state["engine"] != "cli-contract"
                or state["cli_contract"]["kind"] != kind
                or state["no_project_memory"]
                or state["offline"] is not True
                or state["cloud_allowed"]
                or not state["isolated"]
                or not state["auto_mode"]
            ):
                continue
            metal = state["metal"]
            signature = metal["engine_key"]
            if engine is not None and signature != engine:
                continue
            context, size = metal["context"], metal["ssd"]["expert_cache_mib"]
            if (
                not isinstance(signature, str)
                or len(signature) != 64
                or not isinstance(size, int)
                or isinstance(size, bool)
                or size not in SIZES
                or context not in (1024, 2048, 4096)
            ):
                continue
            item = dict(
                model=Path(state["model"]).name,
                context=context,
                cache_mib=size,
                signature=signature,
                pressure=False,
                verified=False,
            )
            worker_bytes = metal.get("io", {}).get("child_read_bytes")
            if type(worker_bytes) is int and 0 < worker_bytes < 2**60:
                item["worker_bytes"] = worker_bytes
            if state["status"] == "paused" and state.get("reason", "").startswith(
                ("SSD worker read budget", "SSD read budget insufficient")
            ):
                yield dict(item, io_stop=True)
                continue
            if state["status"] == "paused" and "resource pressure" in state.get(
                "reason", ""
            ):
                yield dict(item, pressure=True)
                continue
            if state["status"] == "paused" and any(
                c.get("stop") == "deadline" for c in metal.get("calls", [])
            ):
                yield dict(item, timeout=True)
                continue
            if state["status"] == "needs_attention" and state["phase"] in (
                "rejected",
                "delivery_failed",
            ):
                yield dict(item, rejected=True)
                continue
            if (
                not _verified(folder, state)
                or not metal["server"]["direct_io_confirmed"]
            ):
                continue
            calls = [c for c in metal["calls"] if c["stage"] == "candidate"]
            if not calls or not calls[-1]["complete"]:
                continue
            cost = sum(c["seconds"] for c in calls)
            if not math.isfinite(cost) or not 0 < cost < 604800:
                continue
            item.update(
                verified=True,
                seconds=cost,
                pressure=bool(metal.get("cooldowns") or metal.get("pacing")),
            )
            reads = [c.get("child_read_bytes") for c in calls]
            if all(
                isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 2**60
                for n in reads
            ):
                item["read_bytes"] = sum(reads)
            if not gains:
                yield item
                continue
            trace = metal.get("expert_trace", {})
            if trace.get("status") == "verified" and trace.get("routes", 0) >= 1024:
                if (
                    hashlib.sha256(
                        read(folder / "expert-routes.mtr", 8192 * 512)
                    ).hexdigest()
                    == trace["sha256"]
                ):
                    policies = trace["policies"]
                    now = policies[trace.get("policy", "639")]["hit_rate"]
                    more = policies["double"]["hit_rate"]
                    if 0 <= now <= more <= 1:
                        item["gain"] = round(more - now, 6)
            yield item
        except (
            AttributeError,
            IndexError,
            KeyError,
            OSError,
            OverflowError,
            RecursionError,
            TypeError,
            ValueError,
        ):
            continue


def report(runs, project, kind):
    groups = {}
    for row in evidence(runs, project, kind, gains=False):
        key = row["signature"], row["cache_mib"]
        groups.setdefault(key, []).append(row)
    result = []
    for rows in groups.values():
        recent = rows[:12]
        times = [r["seconds"] for r in recent if r["verified"]]
        reads = [r["read_bytes"] for r in recent if "read_bytes" in r]
        # Include interrupted work only when all observed attempts have a
        # sample. A missing counter must not make a failing policy look cheap.
        workers = [r["worker_bytes"] for r in recent if "worker_bytes" in r]
        example = rows[0]
        result.append(
            dict(
                model=example["model"],
                context=example["context"],
                cache_mib=example["cache_mib"],
                deliveries=len(times),
                attempts=len(recent),
                rejected=sum(bool(r.get("rejected")) for r in recent),
                deadlines=sum(bool(r.get("timeout")) for r in recent),
                io_budget_stops=sum(bool(r.get("io_stop")) for r in recent),
                sampled_worker_bytes_per_delivery=(
                    round(sum(workers) / len(times)) if times and len(workers) == len(recent) else None
                ),
                median_candidate_bytes=median(reads) if reads else None,
                pressure_runs=sum(r["pressure"] for r in recent),
                median_candidate_s=round(median(times), 3) if times else None,
            )
        )
    # Count pressure stops and rejected programs in the denominator. A single
    # lucky delivery should not outrank multiple reliable, comparable runs.
    result.sort(
        key=lambda r: (
            not r["deliveries"],
            -(r["deliveries"] + 1) / (r["attempts"] + 2),
            r["pressure_runs"],
            -r["deliveries"],
            r["median_candidate_s"] or float("inf"),
        )
    )
    recommendation = None
    if (
        result
        and result[0]["deliveries"] >= 2
        and result[0]["deliveries"] * 2 > result[0]["attempts"]
    ):
        recommendation = {k: result[0][k] for k in ("model", "context", "cache_mib")}
    from .inference_economy import observations, summary
    return dict(
        economy=summary(observations(runs, project, kind)),
        kind=kind,
        recommended=recommendation,
        profiles=result,
        scope="Last 250 local runs, up to 12 observations per profile",
    )


def budget(plan, records):
    """Apply hysteresis to a new worker, inside the host and retry ceilings."""
    initial, limit = plan["selected_mib"], plan["ceiling_mib"]
    if records and records[0]["pressure"]:
        return min(initial, max(128, records[0]["cache_mib"] // 2)), "recent_pressure"
    if limit <= initial:
        return initial, "host_limit"
    # Require a material replay benefit or a proven larger setting. Never
    # jump multiple steps or use a paused run as positive evidence.
    for record in records[:3]:
        if record["pressure"] or not record["verified"]:
            break
        if (
            record["verified"]
            and record["cache_mib"] == initial
            and record.get("gain", 0) >= 0.02
        ):
            return min(limit, initial * 2), "replay_gain"
        if record["verified"] and record["cache_mib"] == initial * 2:
            return min(limit, initial * 2), "confirmed_budget"
    return initial, "static_probe"


def prepare(session, runs, project, kind, requested):
    from .metal import configure_ssd

    session.receipt["engine_key"] = session.engine_key
    if requested != "auto":
        return
    plan = session.receipt["ssd"]["adaptive_cache"]
    from itertools import islice

    matches = evidence(runs, project, kind, engine=session.engine_key)
    records = list(islice((r for r in matches if r["context"] == session.context), 3))
    target, reason = budget(plan, records)
    decision = dict(
        selected_mib=target,
        previous_mib=plan["selected_mib"],
        reason=reason,
        observations=len(records),
    )
    if target != plan["selected_mib"]:
        from .io_governor import profile
        info, session.key, session.preflight_bytes = configure_ssd(
            session.client, session.context, target, session.engine_key
        )
        info["adaptive_cache"] = dict(plan, selected_mib=target)
        info["storage_profile"] = session.client.storage_profile = profile(
            Path(session.model.removeprefix("llamacpp:")), plan["probe"], target
        )
        session.receipt["ssd"] = info
        session.enable_learning()
    session.receipt["expert_budget"] = decision
    print(
        f"SSD · {target} MiB · {reason} · {len(records)} previous observations",
        flush=True,
    )
