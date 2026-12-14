"""Reuse verified boundary checks, never saved outputs or edit commands."""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path

from modai.core.decisions import test_file
from modai.core.project_history import history, verified
from modai.quality.review import review_group, _test_id
from modai.quality.review_plan import _definitions
from modai.quality.review_relations import ERRORS, valid


def _key(case):
    return case.get("path"), tuple(case.get("relation", []))


def _confirmed(state, profile, path, runs):
    delivery = state.get("delivery", {})
    if (not verified(state) or not state.get("isolated") or state.get("handoff", {}).get("profile") != profile
            or delivery.get("verdict") != "PASS" or delivery.get("base_commit") != state.get("base_commit")
            or not state.get("base_commit") or state.get("changed_paths") != [path]):
        return False
    checks = {row["name"] for row in delivery["checks"] if row["verdict"] == "PASS"}
    if not {"pytest", "pytest_replay", "test_integrity"} <= checks:
        return False
    patch = Path(state["patch"])
    return (patch.name == "changes.patch" and patch.parent.parent == runs and not patch.parent.is_symlink()
            and patch.is_file() and not patch.is_symlink() and 0 < patch.stat().st_size <= 1_100_000
            and hashlib.sha256(patch.read_bytes()).hexdigest() == delivery.get("sha256"))


def _method(root, profile, path, owner, name):
    for cls in _definitions(root, path, profile):
        if isinstance(cls, ast.ClassDef) and cls.name == owner:
            for fn in cls.body:
                if isinstance(fn, ast.FunctionDef) and fn.name == name and not fn.decorator_list:
                    return fn.lineno


def recall(project, runs, root, baseline, changed, profile, current=None):
    """Only replay a supported API on the same protected test and a changed implementation."""
    changed = {p for p in changed if p.endswith(".py") and p not in baseline and not test_file(p)}
    if not changed:
        return []
    seen = {_key(c) for c in review_group(current) if c.get("relation")} if current else set()
    results = []
    for state in history(project, runs):
        try:
            case = state.get("review_case")
            if not case or case["path"] not in changed or not _confirmed(state, profile, case["path"], runs):
                continue
            for old in review_group(case):
                relation = old.get("relation")
                node = old["node"]
                if (not valid(relation) or _key(old) in seen or not _test_id(node, baseline)
                        or old.get("exception") != ERRORS[relation[0]]):
                    continue
                test = node.partition("::")[0]
                if state["test_baseline"].get(test) != baseline[test]:
                    continue
                line = _method(root, profile, old["path"], *relation[1:])
                if not line:
                    continue
                # Rebuild a minimal case. No extra selectors from saved state.
                results.append(dict(node=node, path=old["path"], line=line, relation=relation,
                                    exception=ERRORS[relation[0]]))
                seen.add(_key(old))
                if len(results) == 6:
                    return results
        except (OSError, RuntimeError, KeyError, ValueError, TypeError, AttributeError):
            continue
    return results
