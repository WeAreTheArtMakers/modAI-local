"""Schedule only requested targets. Import edges are advisory, never write authority."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from modai.core.decisions import closure, test_file
from modai.core.graph import project_graph
from modai.security import sensitive_path


def arrange(items, workspace, profile):
    targets = {item["target"]: item for item in items if item.get("target")}
    if len(targets) < 2:
        return
    graph = project_graph(workspace, "", profile, limit=600, full_edges=True)
    imports = {node["path"]: node["imports"] for node in graph["matches"]}
    users = {node["path"]: node["used_by"] for node in graph["matches"]}
    # Include paths through modules not named by the user. With at most
    # twelve targets, mutual reachability gives us bounded cycle detection.
    inputs = {p: closure([p], imports) for p in targets}
    reach = {path: files & targets.keys() for path, files in inputs.items()}
    groups = {p: tuple(q for q in targets if q in reach[p] and p in reach[q]) for p in targets}
    remaining = list(dict.fromkeys(groups.values()))
    done, ordered = set(), []
    while remaining:
        group = next(g for g in remaining if reach[g[0]] - set(g) <= done)
        remaining.remove(group)
        stage = 1 + max((targets[p]["stage"] for p in reach[group[0]] - set(group)), default=0)
        for name in group:
            tests = sorted(t for t in closure([name], users) if test_file(t) and t != name)
            item = targets[name]
            support = sorted(inputs[name] - targets.keys())
            item.update(stage=stage, depends_on=sorted(reach[name] - set(group)),
                        together=[p for p in group if p != name], suggested_tests=tests[:4],
                        supporting_files=support[:48], inputs_truncated=len(support) > 48,
                        graph_partial=graph["limited"] or name not in imports)
            ordered.append(item)
        done.update(group)
    # Unscoped objectives keep their slots. Do not acquire any extra targets.
    by_stage = iter(sorted(ordered, key=lambda step: step["stage"]))
    items[:] = [next(by_stage) if item.get("target") else item for item in items]


def _stamp(root, item, profile):
    if item.get("inputs_truncated"):
        return None
    files = [item["target"], *item["depends_on"], *item["together"], *item["suggested_tests"],
             *item.get("supporting_files", [])]
    hashes = {}
    for name in files:
        path = root / name
        if (Path(name).is_absolute() or ".." in Path(name).parts or path.resolve() != path
                or sensitive_path(path, root, profile) or not path.is_file() or path.stat().st_size > 256000):
            return None
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def checkpoints(plan, root, profile, *, record=False, edited=None):
    """Bind progress to bytes. Only a targeted check can establish acceptance."""
    for item in plan or []:
        if not item.get("stage"):
            continue
        if edited == item["target"]:
            item.pop("stage_receipt", None)
            item["evidence"] = {"status": "unconfirmed", "changed": True}
        if record:
            item.pop("stage_receipt", None)
            evidence = item.get("evidence", {})
            if not evidence.get("changed"):
                continue
        elif edited != item["target"] and not item.get("stage_receipt"):
            continue
        try:
            stamp = _stamp(root.resolve(), item, profile)
        except (OSError, RuntimeError, ValueError):
            stamp = None
        if (record or edited == item["target"]) and stamp:
            item["stage_receipt"] = stamp
        elif item.get("stage_receipt") and item["stage_receipt"] != stamp:
            item.pop("stage_receipt", None)
            item["evidence"] = {"status": "stale"}


def context(plan):
    current = next((s for s in plan if s.get("status") == "active" and s.get("stage")), None)
    if not current:
        return ""
    status = current.get("evidence", {}).get("status")
    recheck = "Recheck this step before proceeding. " if status in {"stale", "failed"} else ""
    return (f"Stage {current['stage']} · {current['target']}. " + recheck +
            f"Dependencies: {', '.join(current['depends_on']) or 'none known'}. "
            f"Review together: {', '.join(current['together']) or 'none'}. "
            f"Related checks: {', '.join(current['suggested_tests']) or 'unknown'}. ")[:400]
