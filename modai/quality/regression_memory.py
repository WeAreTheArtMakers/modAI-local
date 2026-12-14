"""Reuse verified boundary checks, never saved outputs or edit commands."""
from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path

from modai.core.decisions import test_file
from modai.core.project_history import _notes_path, history, verified
from modai.security import secure_atomic_text
from modai.quality.review import review_group, _test_id
from modai.quality.review_plan import _definitions
from modai.quality.review_relations import ERRORS, valid


MAX_RUNS = 64
_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9]{6}")
_BAD_RECORD = (OSError, RuntimeError, KeyError, ValueError, TypeError, AttributeError, IndexError)


def _index(project, profile):
    scope = hashlib.sha256(profile.encode()).hexdigest()[:16]
    return _notes_path(project).with_suffix(f".{scope}.verified")


def _slots(folder):
    if folder.parent.is_symlink() or folder.is_symlink() or not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir() if _ID.fullmatch(p.name) and not p.is_symlink()
                   and p.is_file()), reverse=True)


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def remember(project, run, profile):
    """Pin a finalized review without duplicating source, patch or test output."""
    try:
        record = run / "state.json"
        if (not _ID.fullmatch(run.name) or run.is_symlink() or record.is_symlink()
                or not record.is_file() or record.stat().st_size > 2_000_000):
            return False
        raw = record.read_bytes()
        state = json.loads(raw)
        path = state["review_case"]["path"]
        if (state["workspace"] != str(project.resolve()) or state["engine"] != "coding-harness"
                or Path(state["patch"]).parent != run or not _confirmed(state, profile, path, run.parent)):
            return False
        folder = _index(project, profile)
        if folder.parent.is_symlink() or folder.is_symlink():
            return False
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        secure_atomic_text(folder / run.name, _digest(path.encode()) + _digest(raw))
        for stale in _slots(folder)[MAX_RUNS:]:
            stale.unlink(missing_ok=True)
        return True
    except _BAD_RECORD:
        return False


def _reviews(project, runs, changed, profile):
    """Use project-local pins even after other projects push a run out of history."""
    seen = set()
    try:
        slots = _slots(_index(project, profile))[:MAX_RUNS]
    except _BAD_RECORD:
        slots = []
    paths = {_digest(name.encode()) for name in changed}
    for slot in slots:
        directory = runs / slot.name
        seen.add(str(directory / "changes.patch"))
        try:
            record = directory / "state.json"
            if slot.stat().st_size != 128:
                continue
            proof = slot.read_text(encoding="ascii")
            if (proof[:64] not in paths or directory.is_symlink() or record.is_symlink()
                    or not record.is_file() or record.stat().st_size > 2_000_000):
                continue
            raw = record.read_bytes()
            if _digest(raw) != proof[64:]:
                continue
            state = json.loads(raw)
            if (state["workspace"] == str(project.resolve()) and state["engine"] == "coding-harness"
                    and state["patch"] == str(directory / "changes.patch")):
                yield state
        except _BAD_RECORD:
            continue
    # Backwards compatibility for verified sessions predating the index.
    for state in history(project, runs):
        if isinstance(state.get("patch"), str) and state["patch"] not in seen:
            yield state


def remembered_tests(project, runs, baseline, changed, profile, exclude=()):
    """Prefer tests that actually reproduced earlier defects. Advisory only."""
    paths = {p for p in changed if p.endswith(".py") and p not in baseline and not test_file(p)}
    if not paths:
        return []
    selected = []
    for state in _reviews(project, runs, paths, profile):
        try:
            case = state["review_case"]
            if case["path"] not in paths or not _confirmed(state, profile, case["path"], runs):
                continue
            for old in review_group(case):
                node = old["node"]
                if not _test_id(node, baseline) or node in selected or node in exclude:
                    continue
                test = node.partition("::")[0]
                if state["test_baseline"].get(test) == baseline[test]:
                    selected.append(node)
                    if len(selected) == 2:
                        return selected
        except _BAD_RECORD:
            continue
    return selected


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
    for state in _reviews(project, runs, changed, profile):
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
        except _BAD_RECORD:
            continue
    return results
