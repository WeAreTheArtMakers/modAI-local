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
    if (not isinstance(old, dict) or old.get("offline") is not True
            or any(old.get(k) != state[k] for k in keys)):
        raise ValueError("Paused CLI run, model, contract, workspace and base commit must match")
    failed_delivery = old.get("status") == "needs_attention" and old.get("phase") == "delivery_failed"
    if failed_delivery:
        delivery = old.get("delivery")
        if not isinstance(delivery, dict) or delivery.get("verdict") != "FAIL":
            raise ValueError("Missing independent failure receipt")
        checks = delivery.get("checks")
        if not isinstance(checks, list) or any(not isinstance(row, dict) for row in checks):
            raise ValueError("Invalid independent checks")
        passed = {row.get("name") for row in checks if row.get("verdict") == "PASS"}
        failed = [row.get("name") for row in checks if row.get("verdict") != "PASS"]
        if failed != ["pytest"] or not {"cli_acceptance", "test_integrity"} <= passed:
            raise ValueError("Only an isolated pytest failure can request a format repair")
    elif old.get("status") != "paused":
        raise ValueError("Expected a paused CLI run")
    record = old.get("checkpoint", {})
    if not isinstance(record, dict) or not isinstance(record.get("failed", []), list):
        raise ValueError("Invalid CLI checkpoint")
    if failed_delivery and record.get("stage") != "accepted":
        raise ValueError("Missing acceptance checkpoint")
    hints = [s for s in record.get("failed", []) if s in [*labels, "complete Python syntax"]][:32]
    state["resumed_from"] = name
    metal = old.get("metal")
    if isinstance(metal, dict) and isinstance(metal.get("journal"), dict):
        plan = metal.get("io_governor")
        state["resumed_expression"] = "yes" if isinstance(plan, dict) and plan.get("expression") else "no"
    if record.get("stage") != "accepted":
        reason = str(old.get("reason", ""))
        if "resource pressure" in reason or reason.startswith(("SSD worker read budget", "SSD read budget insufficient")):
            state["resumed_after_pressure"] = True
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
    if failed_delivery:
        from modai.quality.execution_repair import serialize_mapping
        repair = serialize_mapping(text.decode("utf-8"), state["cli_contract"])
        if not repair:
            raise ValueError("No supported serializer repair. Start a fresh task.")
        program, state["checkpoint_repair"] = repair
        return [], program
    return [], text.decode("utf-8")
