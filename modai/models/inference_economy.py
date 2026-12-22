"""Choose the first offline CLI request using bounded, workspace-local evidence."""

from __future__ import annotations

from collections import Counter
import json
import math

from .expert_trace import read


def observations(runs, project, kind, engine=None, spec=None):
    """A repeat is a delivery, but cannot teach a zero generation cost."""
    from .expert_memory import _verified

    if runs is None:
        return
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
                or not state["offline"]
                or state["cloud_allowed"]
                or not state["isolated"]
                or not state["auto_mode"]
                or state["status"] == "running"
            ):
                continue
            metal = state["metal"]
            if engine is not None and metal["engine_key"] != engine:
                continue
            mode = state.get("economy", {}).get("route")
            if mode not in {"expression", "program", "exact", "dependencies"}:
                continue
            passed = (
                _verified(folder, state) if state["status"] == "completed" else False
            )
            if mode in {"exact", "dependencies"}:
                if passed and not metal["starts"] and not metal["calls"]:
                    yield dict(route=mode, passed=True)
                continue
            if not metal["starts"] or not any(
                c["stage"] == "candidate" for c in metal["calls"]
            ):
                continue
            seconds = state["elapsed_seconds"]
            size = metal["io"]["child_read_bytes"]
            tokens = state["usage"]["local_tokens"]
            if (
                type(size) is not int
                or not 0 < size < 2**60
                or metal["io"].get("counter_missing")
                or type(tokens) is not int
                or not 0 <= tokens <= 1_000_000
                or not math.isfinite(seconds)
                or not 0 < seconds < 604800
            ):
                continue
            yield dict(
                route=mode,
                passed=passed,
                reads=size,
                seconds=seconds,
                tokens=tokens,
                rejected=state.get("phase") == "rejected"
                and state["cli_contract"] == spec,
            )
        except (
            ValueError,
            KeyError,
            OSError,
            AttributeError,
            TypeError,
            OverflowError,
            RecursionError,
        ):
            continue


def summary(rows):
    counts = Counter()
    costs = {}
    for row in rows:
        route = row["route"]
        if route in ("exact", "dependencies"):
            counts[route] += 1
            continue
        bucket = costs.setdefault(
            route, dict(attempts=0, deliveries=0, reads=0, seconds=0, tokens=0)
        )
        if bucket["attempts"] >= 8:
            continue
        bucket["attempts"] += 1
        bucket["deliveries"] += int(row["passed"])
        for field in ("reads", "seconds", "tokens"):
            bucket[field] += row[field]
    for bucket in costs.values():
        bucket["seconds"] = round(bucket["seconds"], 3)
        won = bucket["deliveries"]
        bucket["per_delivery"] = (
            {k: round(bucket[k] / won, 3) for k in ("reads", "tokens", "seconds")}
            if won
            else None
        )
    return dict(rechecks=dict(counts), measured=costs)


def prefer(costs):
    """Keep the default on sparse data. Failures add cost, never credit."""
    ranked = []
    for route, b in costs.items():
        if b["deliveries"] >= 2 and 2 * b["deliveries"] >= b["attempts"]:
            c = b["per_delivery"]
            ranked.append(
                (
                    -b["deliveries"] / b["attempts"],
                    c["reads"],
                    c["tokens"],
                    c["seconds"],
                    route,
                )
            )
    return min(ranked)[-1] if ranked else None


def choose(state, runs, session, hints, saved, *, fresh=False):
    plan = state["metal"]["io_governor"]
    spec = state["cli_contract"]
    decision = state["economy"] = dict(route="program", reason="default")
    if saved is not None:
        match = state.get("verified_reuse", {}).get("match", "checkpoint")
        decision.update(route=match, reason="recheck")
        return
    recent = []
    if not fresh and not state["no_project_memory"]:
        recent = list(
            observations(
                runs, state["workspace"], spec["kind"], session.engine_key, spec
            )
        )
        attempts = [r for r in recent if "reads" in r]
        if len(attempts) >= 2 and all(r.get("rejected") for r in attempts[:2]):
            decision["recommendation"] = "review_model_or_contract"
            print(
                "Economy · two rejected runs · check the contract or try a stronger local model",
                flush=True,
            )
    if hints:
        decision.update(reason="failure_feedback")
        return
    if (
        not plan["compact_first"]
        or not spec.get("examples")
        or any(e["exit"] for e in spec["examples"])
    ):
        return
    if plan.get("expression"):
        decision.update(
            route="expression",
            reason="pressure" if plan.get("pressure_recovery") else "read_budget",
        )
        return
    history = summary(recent)
    best = prefer(history["measured"])
    if best:
        decision.update(
            route=best, reason="verified_cost", measured=history["measured"]
        )
        if best == "expression":
            plan.update(expression=True)
            storage = plan["storage"]
            storage.update(readers=min(storage["readers"], 4), demand_only=True)
            session.client.storage_profile = storage
        print(f"Economy · {best} · earlier verified deliveries", flush=True)


def measure(state):
    decision = state.get("economy")
    if decision is None:
        return
    m = state["metal"]
    io = m.get("io", {})
    observed = None if io.get("counter_missing") else io.get("child_read_bytes")
    decision.update(
        worker_reads=observed if m.get("starts") else 0,
        calls=len(m["calls"]),
        tokens=state["usage"]["local_tokens"],
        seconds=state["elapsed_seconds"],
        passed_tests=state.get("delivery", {})
        .get("pytest_counts", {})
        .get("passed", 0),
    )
