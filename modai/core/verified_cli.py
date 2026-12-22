"""Local pointers to previously delivered programs. Never cache a test verdict."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import time

from modai.models.expert_trace import read
from modai.security import secure_atomic_text


MAX_AGE = 7 * 24 * 3600
_INVALID = (
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    OSError,
    AttributeError,
    RecursionError,
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _scope(state):
    return {
        k: state[k]
        for k in (
            "engine",
            "workspace",
            "base_commit",
            "model",
            "effective_context",
            "cli_spec_name",
            "cli_contract",
            "test_baseline",
        )
    }


def pointer(state, *, family=False):
    # The engine fingerprint covers model, binary, GPU layers and context.
    # A measured change to the reader queue or expert RAM budget affects
    # calibration, not the identity of a finished Python artifact.
    scope = [
        _scope(state),
        state["metal"]["engine_key"],
        sys.implementation.cache_tag,
        sys.version,
    ]
    if family:
        scope[0].pop("base_commit")
        scope.insert(0, "dependency-family-1")
    key = digest(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode())
    return Path.home() / ".modai" / "verified-cli-v1" / (key + ".json")


def _proof(folder, state, labels):
    """Bind accepted bytes and the actual exported patch to independent delivery."""
    d = state["delivery"]
    checks = d["checks"]
    last = state["attempts"][-1]
    expected = len(labels)
    if not (
        state["status"] == "completed"
        and state["phase"] == "complete"
        and state["engine"] == "cli-contract"
        and not state.get("verified_reuse")
        and state["offline"] is True
        and state["cloud_allowed"] is False
        and state["auto_mode"] is True
        and state["isolated"] is True
        and state["no_project_memory"] is False
        and state["changed_paths"] == [state["cli_contract"]["target"]]
        and state["verification"]["verdict"] == d["verdict"] == "PASS"
        and state["base_commit"] == d["base_commit"]
        and all(c["verdict"] == "PASS" for c in checks)
        and {"test_integrity", "cli_acceptance", "pytest"}
        <= {c["name"] for c in checks}
        and d["pytest_counts"]["passed"] > 0
        and not d.get("pytest_timed_out")
        and d["cli_acceptance"]["failed"] == last["failed"] == []
        and d["cli_acceptance"]["passed"] == d["cli_acceptance"]["total"] == expected
        and last["status"] == state["checkpoint"]["stage"] == "accepted"
        and last["passed"] == last["total"] == expected > 0
    ):
        raise ValueError("No complete independent CLI delivery")
    data = read(folder / "accepted.py.txt", 24000)
    if (
        digest(data) != last["sha256"]
        or digest(data) != state["checkpoint"]["sha256"]
        or digest(read(folder / "changes.patch", 2_000_000)) != d["sha256"]
    ):
        raise ValueError("CLI artifact changed")
    return data.decode("utf-8")


def publish(folder, state, labels):
    try:
        path = pointer(state)
        if path.parent.is_symlink() or folder.is_symlink():
            return
        _proof(folder, state, labels)
        raw = read(folder / "state.json", 2_000_000)
        if raw != json.dumps(state, indent=2).encode():
            return
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        ref = json.dumps(
            dict(run=folder.name, receipt=digest(raw), at=int(time.time()))
        )
        secure_atomic_text(path, ref)
        if state.get("cli_dependencies"):
            secure_atomic_text(pointer(state, family=True), ref)
    except _INVALID:
        return  # Loss of optional memory must never undo a verified delivery.


def lookup(runs, state, labels, rejected):
    try:
        path = pointer(state)
        if path.parent.is_symlink():
            return None
        family = not path.exists() and not path.is_symlink()
        if family:
            path = pointer(state, family=True)
        ref = json.loads(read(path, 512))
        if (
            not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9]{6}", ref["run"])
            or type(ref["at"]) is not int
            or not 0 <= time.time() - ref["at"] <= MAX_AGE
        ):
            return None
        folder = runs / ref["run"]
        if folder.is_symlink():
            return None
        raw = read(folder / "state.json", 2_000_000)
        if digest(raw) != ref["receipt"]:
            return None
        old = json.loads(raw)
        if (
            _scope(old)
            != _scope(dict(state, base_commit=old["base_commit"]) if family else state)
            or old["metal"]["engine_key"] != state["metal"]["engine_key"]
            or old["checkpoint"]["sha256"] in rejected
        ):
            return None
        text = _proof(folder, old, labels)
        if family:
            from .cli_dependencies import compatible

            if not compatible(old, state, text):
                return None
        state["verified_reuse"] = dict(
            match="dependencies" if family else "exact",
            original_commit=old["base_commit"],
            run=ref["run"],
            patch_sha256=old["delivery"]["sha256"],
            source_sha256=old["checkpoint"]["sha256"],
            status="rechecking",
        )
        return text
    except _INVALID:
        return None


def invalidate(state):
    for family in (False, True):
        try:
            path = pointer(state, family=family)
            if (
                not path.parent.is_symlink()
                and json.loads(read(path, 512))["run"] == state["verified_reuse"]["run"]
            ):
                path.unlink()
        except _INVALID:
            continue
