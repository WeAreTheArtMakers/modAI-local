"""Decide whether current Python code is sufficiently like a verified repair."""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass

from modai.quality.failure_memory import fingerprint


@dataclass(frozen=True)
class Conditions:
    routine: str
    module: str


def conditions(source, lines, protected):
    """Ignore comments and shifted lines. Treat module-level edits conservatively."""
    if len(source) > 512000:
        return {}
    try:
        tree = ast.parse(source)
        module = fingerprint("module-v1", ast.dump(tree))
        contract = fingerprint(protected)
        functions = [
            node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        result = {}
        for line in set(lines):
            owners = sorted(
                (n for n in functions if n.lineno <= line <= n.end_lineno),
                key=lambda n: n.col_offset,
            )
            if not owners or isinstance(owners[-1], ast.ClassDef):
                body = module
            else:
                body = fingerprint([(type(n).__name__, n.name) for n in owners], ast.dump(owners[-1]))
            result[line] = Conditions(fingerprint("routine-v1", contract, body), module)
        return result
    except (SyntaxError, ValueError, TypeError, RecursionError, OverflowError):
        return {}


def decide(options, rows):
    """Only evidence for available edits is eligible. Exact conditions take precedence."""

    def result(reason, choice=None, wins=0, losses=0, contexts=0):
        return dict(reason=reason, choice=choice, verified=wins, rejected=losses, contexts=contexts)

    if not options:
        return result("unknown_context")
    current = {fingerprint(option): (option, condition) for option, condition in options.items()}
    applicable = []
    known = False
    for key, passed, routine, module in rows:
        if key not in current or not routine or not module:
            continue
        known = True
        option, condition = current[key]
        if condition.routine == routine:
            applicable.append((option, passed, module, condition.module == module))
    if not applicable:
        return result("routine_changed" if known else "no_evidence")
    exact = [entry for entry in applicable if entry[3]]
    evidence = exact or applicable
    wins = Counter(option for option, ok, *_ in evidence if ok)
    if not wins:
        return result("no_success", losses=len(evidence))
    if len(wins) != 1:
        return result("conflicting_solutions")
    option, count = next(iter(wins.items()))
    losses = sum(1 for key, ok, *_ in evidence if key == option and not ok)
    contexts = len({module for key, ok, module, _ in evidence if key == option and ok})
    if losses:
        return result("contradicted", wins=count, losses=losses, contexts=contexts)
    if not exact and contexts < 2:
        return result("insufficient_contexts", wins=count, contexts=contexts)
    return result("exact" if exact else "transfer", option, count, 0, contexts)
