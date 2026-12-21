"""Link an interrupted CLI run to a new, isolated trial at the exact same Git revision."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from modai.security import secure_atomic_text


def checkpoint(run, state, status, hints=(), program=None):
    """Only a complete, acceptance-tested program can skip the next generation."""
    record = dict(stage=status, failed=list(hints)[:32])
    if program is not None:
        body = program.read_bytes()
        digest = hashlib.sha256(body).hexdigest()
        last = state["attempts"][-1]
        if digest != last["sha256"] or last["status"] != "accepted" or last.get("failed"):
            raise ValueError("Candidate changed after acceptance")
        secure_atomic_text(run / "accepted.py.txt", body.decode("utf-8"))
        record["sha256"] = digest
    state["checkpoint"] = record


def recover(runs: Path, name, state, labels):
    if not name or not re.fullmatch(r"\d{8}-\d{6}-\d{6}", name):
        raise ValueError("CLI recovery requires an explicit run ID")
    prior = runs / name
    path = prior / "state.json"
    if prior.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError("Invalid CLI receipt")
    old = json.loads(path.read_text(encoding="utf-8"))
    keys = ("engine", "workspace", "model", "base_commit", "cli_spec_name", "cli_contract")
    if (not isinstance(old, dict) or old.get("status") != "paused" or old.get("offline") is not True
            or any(old.get(k) != state[k] for k in keys)):
        raise ValueError("Paused CLI run, model, contract, workspace and base commit must match")
    record = old.get("checkpoint", {})
    if not isinstance(record, dict) or not isinstance(record.get("failed", []), list):
        raise ValueError("Invalid CLI checkpoint")
    hints = [s for s in record.get("failed", []) if s in [*labels, "complete Python syntax"]][:32]
    state["resumed_from"] = name
    if record.get("stage") != "accepted":
        return hints, None
    data = prior / "accepted.py.txt"
    if data.is_symlink() or not data.is_file() or data.stat().st_size > 24000:
        raise ValueError("Missing accepted CLI checkpoint")
    text = data.read_bytes()
    digest = hashlib.sha256(text).hexdigest()
    attempts = old.get("attempts")
    if (not isinstance(attempts, list) or not attempts or not isinstance(attempts[-1], dict)
            or attempts[-1].get("status") != "accepted" or attempts[-1].get("failed") != []
            or digest != record.get("sha256") or attempts[-1].get("sha256") != digest):
        raise ValueError("CLI checkpoint integrity check failed")
    return [], text.decode("utf-8")
