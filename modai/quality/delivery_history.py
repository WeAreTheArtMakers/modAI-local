"""Tail latency estimates for clean pytest delivery. No test results are cached."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import sys

from modai.core.project_history import _notes_path, history
from modai.quality.pytest_policy import pytest_seconds
from modai.security import secure_atomic_text


WINDOW = 12
RUNS = Path(__file__).resolve().parents[2] / "memory" / "runs"


def _file(project, profile):
    scope = json.dumps([1, profile, sys.platform, sys.executable, sys.version_info[:2]])
    return _notes_path(project).with_suffix(f".{hashlib.sha256(scope.encode()).hexdigest()[:16]}.pytest.json")


def _sample(workers, seconds, status):
    if (isinstance(workers, int) and not isinstance(workers, bool) and 1 <= workers <= 4
            and isinstance(seconds, (int, float)) and not isinstance(seconds, bool)
            and 0 < seconds <= 3600 and status in ("passed", "timeout")):
        return [workers, round(seconds, 3), status]


def _legacy(project, baseline, runs):
    """Seed a new profile only from this workspace's matching protected suite."""
    samples = []
    for state in history(project, runs):
        report = state.get("delivery")
        if (not isinstance(report, dict) or not state.get("isolated")
                or not baseline or state.get("test_baseline") != baseline or report.get("pytest_budget")):
            continue
        if report.get("verdict") == "PASS":
            status = "passed"
        elif any(c.get("name") == "pytest" and c.get("verdict") == "FAIL"
                 and any("timed out after" in error for error in c.get("errors", []))
                 for c in report.get("checks", [])):
            status = "timeout"
        else:
            continue
        row = _sample(report.get("pytest_workers"), report.get("timings", {}).get("pytest"), status)
        if row:
            samples.append(row)
        if len(samples) == WINDOW:
            break
    return samples[::-1]


def samples(project, profile, baseline):
    try:
        path = _file(project, profile)
        if path.parent.is_symlink() or path.is_symlink():
            return []
        if not path.exists():
            return _legacy(project, baseline, RUNS)
        if not path.is_file() or path.stat().st_size > 4096:
            return []
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [item for item in raw[-WINDOW:] if isinstance(item, list)
                    and len(item) == 3 and _sample(*item)]
    except (ValueError, TypeError, AttributeError, RecursionError, OSError, RuntimeError):
        pass
    return []


def plan(rows, workers, mode="", *, large=False):
    """Estimate the 90th percentile with headroom. A timeout is a lower bound."""
    same = [r for r in rows if r[0] == workers]
    comparable = same or rows
    completed = sorted(duration for _, duration, status in comparable if status == "passed")
    p90 = completed[math.ceil(0.9 * len(completed)) - 1] if completed else None
    recent = [duration for _, duration, status in rows[-3:] if status == "timeout"]
    limit = max(600, math.ceil((p90 or 0) * 1.30 + 5), math.ceil(max(recent, default=0) * 1.5))
    reason = "history" if limit > 600 else "default"
    if large and mode in ("system pressure", "memory pressure", "limited capacity"):
        limit, reason = 900, "limited_resources"
    if "MODAI_PYTEST_TIMEOUT" in os.environ:
        limit, reason = pytest_seconds(), "environment"
    return dict(seconds=min(900, limit), reason=reason, passed_samples=len(completed),
                p90_seconds=p90, recent_timeouts=len(recent), same_workers=bool(same))


def save(project, profile, rows, workers, seconds, status):
    item = _sample(workers, seconds, status)
    if not item:
        return False
    try:
        path = _file(project, profile)
        if path.parent.is_symlink() or path.is_symlink():
            return False
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        secure_atomic_text(path, json.dumps([*rows, item][-WINDOW:]))
        return True
    except (OSError, ValueError, RuntimeError):
        return False
