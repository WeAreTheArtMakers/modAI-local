"""Decide whether current Python code is sufficiently like a verified repair."""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass

from modai.quality.failure_memory import fingerprint
from modai.quality.repair_dependencies import dependency_digest


@dataclass(frozen=True)
class Conditions:
    routine: str
    module: str
    dependencies: str = ""


def conditions(source, lines, protected, *, root=None, path=None, profile='guarded', tracked=None):
    """Ignore comments and shifted lines. Treat module-level edits conservatively."""
    if len(source) > 512000:
        return {}
    try:
        tree = ast.parse(source)
        dependencies = (
            dependency_digest(root, path, tree, profile, tracked=tracked) if root is not None else ""
        )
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
            result[line] = Conditions(fingerprint("routine-v1", contract, body), module, dependencies)
        return result
    except (OSError, RuntimeError, LookupError, SyntaxError, ValueError, TypeError, RecursionError, OverflowError):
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
    different = False
    for key, passed, routine, module, *extra in rows:
        if key not in current or not routine or not module:
            continue
        known = True
        option, condition = current[key]
        if condition.routine == routine:
            if condition.dependencies != ((extra[0] if extra else None) or ""):
                different = True
                continue
            applicable.append((option, passed, module, condition.module == module))
    if not applicable:
        if different:
            return result('dependency_changed')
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
