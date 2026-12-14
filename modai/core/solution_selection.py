"""Reconstruct finite review choices from a delivered patch and the live code."""

from __future__ import annotations

from datetime import datetime
from itertools import product
from pathlib import Path
import sqlite3
import subprocess

from modai.core.relation_repair import prompt_for, validated
from modai.quality import solutions
from modai.quality.failure_memory import fingerprint
from modai.quality.independent import CONFIG
from modai.quality.review import _selected, review_group
from modai.quality.review_relations import ERRORS, valid


def context(case, baseline, old):
    relation = case.get("relation")
    if not valid(relation) or case.get("exception") != ERRORS[relation[0]]:
        return None
    nodes = _selected(case, baseline)
    files = {node.partition("::")[0] for node in nodes}
    protected = sorted((k, v) for k, v in baseline.items() if k in files or Path(k).name in CONFIG)
    return fingerprint("relation-v1", case["path"], relation, old.strip(), sorted(nodes), protected)


def candidates(case, text, old, schema):
    field, prop = next(iter(schema["properties"].items()))
    for option in prop.get("enum", []):
        if option:
            edit = validated(case, {field: option}, text, old)
            if edit:
                yield option, edit


def learn(archive, state, proof, before, after, *, when=None):
    """Accept only the exact union of all independent, validated site edits."""
    if not solutions.enabled() or before == after:
        return False
    options = []
    scopes = []
    lines = before.splitlines()
    for case in review_group(state["review_case"]):
        if not 1 <= case["line"] <= len(lines):
            return False
        old = lines[case["line"] - 1]
        scope = context(case, state["test_baseline"], old)
        if not scope or not old.strip() or before.count(old) != 1:
            return False
        _, schema = prompt_for(case, "", "", old=old)
        choices = list(candidates(case, before, old, schema))
        if not choices:
            return False
        scopes.append(scope)
        options.append(choices)
    matched = []
    for combination in product(*options):
        edits = sorted(((before.index(e["old"]), e) for _, e in combination), key=lambda p: p[0])
        text = before
        edge = len(text)
        for start, edit in reversed(edits):
            stop = start + len(edit["old"])
            if stop > edge:
                break
            text = text[:start] + edit["new"] + text[stop:]
            edge = start
        else:
            if text == after:
                matched.append(combination)
    if len(matched) != 1:
        return False
    return solutions.record(
        archive.path, proof, [(key, item[0], True) for key, item in zip(scopes, matched[0])], when=when
    )


def _backfill(harness, case, key, available):
    """Consult a bounded number of preserved deliveries, once per review."""
    from modai.core.repair_memory import remember
    from modai.quality.regression_memory import _reviews, _confirmed

    project = harness.review_project
    if not project or getattr(harness, "_checked_solution_history", False):
        return
    harness._checked_solution_history = True
    runs = harness.run_dir.parent.resolve()
    profile = harness.privacy_profile
    for index, state in enumerate(_reviews(project, runs, [case["path"]], profile)):
        if index >= 12:
            break
        try:
            if (
                not state.get("long_memory")
                or state.get("cloud_coder")
                or not _confirmed(state, profile, case["path"], runs)
            ):
                continue
            if not any(
                member.get("relation") == case["relation"] for member in review_group(state["review_case"])
            ):
                continue
            patch = Path(state["patch"])
            checkout = patch.parent / "checkout"
            if state.get("checkout") != str(checkout) or checkout.is_symlink() or not checkout.is_dir():
                continue
            if (checkout / ".git").is_symlink() or not (checkout / ".git").is_dir():
                continue
            when = datetime.fromisoformat(state["updated_at"]).timestamp()
            if remember(harness.archive, state, patch, profile, when=when):
                if selected := solutions.select(harness.archive.path, key, available):
                    return selected
        except (
            OSError,
            RuntimeError,
            KeyError,
            TypeError,
            ValueError,
            AttributeError,
            SyntaxError,
            sqlite3.Error,
            OverflowError,
            subprocess.SubprocessError,
        ):
            continue


def prefer(harness, case, text, old, schema):
    """Prioritize a legal current strategy. Never insert archived code into the prompt."""
    if not harness.archive or not solutions.enabled():
        return None
    try:
        key = context(case, harness.coding_tools.protected, old)
        if not key:
            return None
        available = dict(candidates(case, text, old, schema))
        if not available:
            return None
        selected = solutions.select(harness.archive.path, key, available)
        if not selected:
            selected = _backfill(harness, case, key, available)
        if selected:
            return dict(selected, field=next(iter(schema["properties"])), eligible=list(available))
    except (
        AttributeError,
        KeyError,
        ValueError,
        TypeError,
        OSError,
        RuntimeError,
        SyntaxError,
        subprocess.SubprocessError,
    ):
        pass
    return None
