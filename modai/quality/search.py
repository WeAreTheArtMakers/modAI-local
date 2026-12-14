"""Bounded search over independent edits. Trials must run on a clean baseline."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations, product


@dataclass(frozen=True)
class Evidence:
    passed: frozenset
    failed: frozenset

    @property
    def tests(self):
        return self.passed | self.failed


def search(groups, assess, budget=12, *, memory=None, strategy=None, prefer=None):
    """Keep a partial only if it fixes a test without losing any prior pass."""
    if not 1 <= budget <= 64 or not 1 <= len(groups) <= 24:
        raise ValueError("Expected 1–24 edit groups and 1–64 trial runs")
    baseline = assess({})
    if not baseline or not baseline.failed or baseline.failed & baseline.passed:
        raise ValueError("Need reproducible failures on the clean baseline")
    known, remember = memory(baseline) if memory else (None, None)
    skipped = []
    best, accepted, seen, history = {}, baseline, set(), []
    choices = {k: list(dict.fromkeys(values))[:8] for k, values in groups.items()}
    if any(not values for values in choices.values()):
        raise ValueError("Empty edit group")

    def trial(proposal):
        nonlocal best, accepted
        signature = tuple(sorted(proposal.items()))
        if signature in seen or len(history) >= budget or not accepted.failed:
            return False
        seen.add(signature)
        if known and (reason := known(proposal)):
            skipped.append(dict(selection=proposal, reason=reason))
            return False
        result = assess(proposal)
        valid = bool(result and result.tests == baseline.tests and not result.passed & result.failed)
        improves = valid and accepted.failed > result.failed
        history.append(dict(selection=proposal, valid=valid, accepted=improves,
                            remaining=sorted(result.failed) if valid else None))
        if valid and remember and not result.failed < baseline.failed:
            reason = "unchanged" if baseline.failed == result.failed else "regression"
            remember(proposal, reason)
            history[-1]["reason"] = reason
        if improves:
            best, accepted = proposal, result
        return improves

    # Round robin across files so a single difficult site cannot exhaust the budget.
    singles = [(key, values[n]) for n in range(max(map(len, choices.values())))
               for key, values in choices.items() if n < len(values)]
    if strategy:
        from collections import Counter
        from modai.quality.strategies import diversify

        # Report known rejections before a short trial budget can hide them.
        # Keep the full choices below because a rejected single can work in a pair.
        fresh, penalties = [], Counter()
        for key, value in singles:
            candidate = {key: value}
            if known and (reason := known(candidate)):
                skipped.append(dict(selection=candidate, reason=reason))
                seen.add(((key, value),))
                penalties[strategy((key, value))] += 1
            else:
                fresh.append((key, value))
        singles = diversify(fresh, strategy, penalties)
    if prefer:
        # A stable promotion, after exact rejections and diversification.
        singles.sort(key=lambda item: not prefer(item))
    for key, value in singles:
        trial({**best, key: value})
    # A pair can unlock a test that no single edit fixes.
    for left, right in combinations(choices, 2):
        if len(history) >= budget or not accepted.failed:
            break
        for a, b in product(choices[left], choices[right]):
            if trial({**best, left: a, right: b}):
                break
    replay = assess(best) if best else None
    stable = bool(replay and replay == accepted)
    return dict(skipped=skipped, initial=sorted(baseline.failed), trials=history, selected=best if stable else {},
                remaining=sorted(accepted.failed if stable else baseline.failed),
                stable=stable, passed=stable and not accepted.failed)
