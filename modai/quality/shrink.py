"""Bounded reduction for reproducible integer-oracle failures."""
import time

from modai.quality.probes import example, run_cases, validate_target
from modai.security import redact


def cost(values):
    return len(values), sum(abs(n) for n in values)


def candidates(values, pair):
    if not pair:
        for width in (max(1, len(values)//2), 1):
            for i in range(0, len(values)-width+1):
                yield values[:i] + values[i+width:]
    for i, n in enumerate(values):
        for simpler in (0, 1 if n > 0 else -1, int(n/2)):
            if abs(simpler) < abs(n):
                yield values[:i] + [simpler] + values[i+1:]


def _probe(root, contract, profile, deadline, *, trace=False):
    """Retry a cold child process once, within the existing reduction budget."""
    left = deadline - time.monotonic()
    if left <= 0:
        return None
    result = run_cases(root, contract, profile, True, trace=trace, timeout=min(1, left))
    left = deadline - time.monotonic()
    if result.details.get("timed_out") and left >= 0.5:
        return run_cases(root, contract, profile, True, trace=trace, timeout=min(2, left))
    return result


def reduce_failure(root, contract, initial, profile, trusted):
    oracle = contract.get("oracle")
    failures = initial.details.get("failures", [])
    if not trusted or not oracle or not failures:
        return None
    pair = oracle == "gap"
    def values(row):
        return row["args"] if pair else row["args"][0]
    best = min(failures, key=lambda row: cost(values(row)))
    original = values(best)
    seen = {tuple(original)}
    deadline = time.monotonic()+4
    for _ in range(5):
        if time.monotonic() >= deadline:
            break
        batch = []
        for xs in candidates(values(best), pair):
            if tuple(xs) not in seen:
                seen.add(tuple(xs))
                batch.append(example(oracle, xs, "reduced"))
            if len(batch) == 16:
                break
        if not batch:
            break
        probe = _probe(root, dict(contract, cases=batch), profile, deadline)
        if probe is None:
            break
        failed = probe.details.get("failures", [])
        if not failed:
            break
        best = min(failed, key=lambda row: cost(values(row)))
    case = example(oracle, values(best), "reduced")
    # Recheck alone: a stateful batch may produce non-reproducible failures.
    replay = _probe(root, dict(contract, cases=[case]), profile, deadline + 1, trace=True)
    if replay is None:
        return None
    if not replay.details.get("failures") or replay.details["failures"][0]["actual"] != best["actual"]:
        return None
    site = replay.details.get("line")
    excerpt = ""
    if site:
        path, _ = validate_target(root, contract["target"], profile)
        with path.open("rb") as f:
            lines = f.read(128000).decode(errors="replace").splitlines()
        if 0 < site <= len(lines):
            excerpt = redact(lines[site-1].strip())[:200]
    return dict(original=original, example=case, actual=best["actual"], tried=len(seen)-1,
                line=site, excerpt=excerpt, error=replay.errors[0])
