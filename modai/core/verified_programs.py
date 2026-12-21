"""Recreate evidence-backed integer programs using only current local atoms."""
from __future__ import annotations

from types import SimpleNamespace

from . import adaptive_solver, function_synthesis
from .repair_evidence import digest, verified


def history(run_dir, state, learn, share):
    return SimpleNamespace(run_dir=run_dir, state=state, history={"learn": learn, "share": share})


def behavior(specs):
    # Renaming a helper does not change the examples. Keep linked operations
    # in dependency order. Never share example values, code or test names.
    return digest([adaptive_solver.VERSION, [(len(s.params), sorted(s.examples)) for s in specs]])


def hints(search, specs, key):
    result = {}
    if not search or not search.history["learn"]:
        return result
    for shared in ([False, True] if search.history["share"] else [False]):
        for row in verified(search, shared=shared):
            try:
                memory = row["project_intelligence"]
                if shared and memory["share"] is not True:
                    continue
                for entry in memory["programs"][:5]:
                    if (entry["behavior"] != key or len(entry["recipes"]) != len(specs)
                            or not any(item["id"] == entry["id"] and item["result"] == "passed"
                                       for item in memory["attempts"][:40])):
                        continue
                    for spec, tree in zip(specs, entry["recipes"]):
                        bucket = result.setdefault(adaptive_solver.key(spec), [])
                        if len(bucket) < 4:
                            bucket.append(tree)
            except (TypeError, KeyError, ValueError):
                continue
    return result


def build(specs, tick, search):
    key = behavior(specs)
    stats, recipes = [], {}
    sources = function_synthesis.build(specs, tick, stats, ranks=[()] * len(specs),
                                       hints=hints(search, specs, key), recipes=recipes)
    evidence = dict(behavior=key, recipes=[recipes[adaptive_solver.key(s)] for s in specs],
                    checked=sum(s["examples"] for s in stats),
                    dependencies=[s["dependencies"] for s in stats],
                    reused=sum(bool(s.get("reused")) for s in stats))
    return sources, evidence
