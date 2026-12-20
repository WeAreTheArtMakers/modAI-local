"""Order already-qualified local writers without weakening admission checks."""
from collections import Counter
from itertools import islice

from modai.core.project_history import _entries


def recent_pressure(workspace, runs, profiles, low_memory):
    """Count at most one pressure event per matching session. Ignore cloud handoffs."""
    contexts = {p["model"]: p["context"] for p in profiles}
    result = Counter()
    for _, state in islice(_entries(workspace, runs, include_paused=True), 24):
        name = state.get("model")
        if (not isinstance(name, str) or name not in contexts or state.get("cloud_allowed")
                or state.get("effective_context") != contexts[name]
                or bool(state.get("low_memory")) != low_memory):
            continue
        recovery = state.get("pressure_recovery")
        plan = state.get("model_plan")
        if isinstance(plan, dict) and plan.get("pressure_switch"):
            continue  # don't attribute the initial pressure to the substitute
        if ((isinstance(recovery, dict) and recovery.get("action"))
                or (state["status"] == "paused" and str(state.get("final", "")).startswith(
                    ("active swap pressure:", "measured free memory ", "memory pressure:")))):
            result[name] += 1
    return result


def order(profiles, ranked, snapshot, pressure, *, category=None, evidence=None, proven=None):
    """Quality order within a risk tier. Allocated swap alone is not evidence of contention."""
    names = [p["model"] for p in profiles]
    preferred = next((name for name in ranked if name in names), names[0])
    total, free = getattr(snapshot, "total_bytes", None), getattr(snapshot, "free_percent", None)
    if (not total or free is None or len(profiles) < 2
            or not all(isinstance(p.get("bytes"), int) and p["bytes"] > 0 for p in profiles)):
        return preferred, {}
    rows = []
    for p in profiles:
        name = p["model"]
        # Same conservative proxy as calibration.fits. This is not available RAM in bytes.
        fraction = 100 * p["bytes"] / total
        recent = pressure.get(name, 0)
        reasons = []
        if free - fraction < 16:
            reasons.append("tight_margin")
        if recent >= 2:
            reasons.append("repeated_pressure")
        if free < 45 and (p.get("swap_growth") or 0) >= 128 * 1024**2:
            reasons.append("calibration_swap")
        rows.append(dict(model=name, size_percent=round(fraction, 2), recent_pressure=recent,
                         reasons=reasons, role=p.get("role", "writer")))
    # An equal-risk, qualified writer can earn small jobs with fewer bytes.
    # Do not override a measured winner or use size as a quality score.
    single = category in {"repair", "tests", "other"}
    scores = {r["model"]: r for r in evidence or ()}
    def priority(row):
        name = row["model"]
        score = scores.get(name, {})
        measured = score.get("weight", 0) > 0
        profile = next(p for p in profiles if p["model"] == name)
        preserve = not single or proven is not None
        return (row["role"] != "writer", len(row["reasons"]),
                0 if preserve else -score.get("score", .5),
                0 if preserve else -int(measured),
                0 if preserve else (profile.get("retries") or 0),
                0 if preserve else profile["bytes"],
                ranked.index(name) if name in ranked else len(ranked))
    rows.sort(key=priority)
    changed = preferred != rows[0]["model"]
    prior = next(r for r in rows if r["model"] == preferred)
    policy = ("small_writer" if changed and single and proven is None
              and len(prior["reasons"]) == len(rows[0]["reasons"])
              and prior["role"] == rows[0]["role"] else
              "resource_margin" if changed else "quality_order")
    return rows[0]["model"], dict(free_percent=free, preferred=preferred, candidates=rows,
                                   category=category, policy=policy, changed=changed)
