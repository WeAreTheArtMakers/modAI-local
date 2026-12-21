"""Bound deterministic work before opening the optional local ranking worker."""
import time


def plan(solver, specs, warm, budget, deadline):
    def result(route, reason, probes=0):
        return dict(route=route, reason=reason, probes=probes, spent_s=0.0, tested=0)

    if solver == "model":
        return result("model", "explicit_model")
    if solver == "cpu":
        return result("cpu", "explicit_cpu")
    if warm:
        return result("skills", "verified_local_history")
    limit = budget["limit_s"]
    if limit == 0:
        return result("cpu", "zero_budget")
    read_limit = budget.get("read_limit_bytes")
    if read_limit is not None and budget["estimate_read_bytes"] > read_limit:
        return result("cpu", "forecast_over_read_budget")
    if budget.get("pressure"):
        return result("cpu", "resource_pressure")
    remaining = deadline - time.monotonic() if deadline is not None else float("inf")
    forecast = budget.get("forecast_s", 0)
    if forecast > min(remaining, limit if limit is not None else remaining):
        return result("cpu", "forecast_over_budget")
    # For one localized defect, try the highest-priority candidate first.
    # Avoid spending an entire model pass to permute one family.
    if len(specs) == 1:
        families = {candidate.family for candidate in specs[0].options}
        if len(families) == 1:
            return result("cpu", "single_family")
        return result("probe", "bounded_local_search", 2 if forecast >= 60 else 1)
    return result("model", "multiple_failures")


def after_probe(record, passed, remaining, elapsed, budget, deadline):
    record["tested"] += 1
    record["spent_s"] = round(record["spent_s"] + elapsed, 4)
    if passed:
        record.update(route="cpu", reason="focused_test_passed")
    elif not remaining:
        record.update(route="cpu", reason="exhausted")
    elif deadline is not None and budget["forecast_s"] > deadline - time.monotonic():
        record.update(route="cpu", reason="forecast_over_budget")
    elif record["tested"] >= record["probes"] or record["spent_s"] >= 0.1 * budget["forecast_s"]:
        record.update(route="model", reason="local_candidates_rejected")


def candidates(options, family, evidence, selected):
    """A ranking hint may promote two edits, never exhaust a test's eight tries."""
    confirmed = {item.key for item in selected}
    promoted = {item.key for item in [o for o in options if o.family == family][:2]}
    return sorted(options, key=lambda option: (
        *evidence(option), option.key not in confirmed, option.key not in promoted))
