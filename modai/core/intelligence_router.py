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
    # A model can only reorder families. A second failure by itself does
    # not make those hints more valuable than a cheap, isolated test.
    if all(len({o.family for o in spec.options}) == 1 for spec in specs):
        return result("cpu", "single_family")
    if len(specs) > 1 and forecast < 60:
        return result("model", "low_ranking_cost")
    return result("probe", "bounded_local_search", 2 if forecast >= 60 else 1)


def after_probe(record, passed, remaining, elapsed, budget, deadline, *, local_count=None):
    record["tested"] += 1
    record["spent_s"] = round(record["spent_s"] + elapsed, 4)
    if passed:
        record.update(route="cpu", reason="focused_test_passed")
    elif not remaining:
        record.update(route="cpu", reason="exhausted")
    elif deadline is not None and budget["forecast_s"] > deadline - time.monotonic():
        record.update(route="cpu", reason="forecast_over_budget")
    elif ((local_count if local_count is not None else record["tested"]) >= record["probes"]
          or record["spent_s"] >= 0.1 * budget["forecast_s"]):
        record.update(route="model", reason="local_candidates_rejected")


def probe(specs, record, ordered, attempt, budget, deadline, hint=None):
    """Retain a verified prefix and per-test failures across escalation."""
    tried = {s.node: set() for s in specs}
    for i, spec in enumerate(specs):
        options = ordered(spec, None)
        seen = tried[spec.node]
        for item in options[:record["probes"]]:
            start = time.monotonic()
            passed = attempt(spec, item, None)
            seen.add(item.key)
            after_probe(record, passed, len(options)-len(seen), time.monotonic()-start,
                        budget, deadline, local_count=len(seen))
            if record["route"] != "probe":
                break
        if not passed and record["route"] == "model" and hint and "small" not in record:
            remaining = [o for o in options if o.key not in seen]
            families = sorted({o.family for o in remaining})
            if len(families) > 1:
                family = hint(spec, families)
                if family in families:
                    candidate = next(o for o in remaining if o.family == family)
                    seen.add(candidate.key)
                    passed = attempt(spec, candidate, family)
                    record["small"]["focused_pass"] = passed
                    if passed:
                        record.update(route="cpu", reason="small_hint_verified")
        if not passed:
            return tried
        record["solved"] = i + 1
        if i + 1 < len(specs):
            if record["spent_s"] >= .1 * budget["forecast_s"] or record.get("small", {}).get("status") == "paused":
                record.update(route="cpu", reason="local_time_cap")
                return tried
            record["route"] = "probe"
    return tried


def candidates(options, family, evidence, selected):
    """A ranking hint may promote two edits, never exhaust a test's eight tries."""
    confirmed = {item.key for item in selected}
    promoted = {item.key for item in [o for o in options if o.family == family][:2]}
    return sorted(options, key=lambda option: (
        *evidence(option), option.key not in confirmed, option.key not in promoted))
