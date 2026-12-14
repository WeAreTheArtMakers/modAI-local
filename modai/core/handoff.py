"""Bounded, model-independent summaries, derived from evidence rather than model prose."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from modai.security import redact, sensitive_path


def note_failure(state, kind, message):
    # Keep identifiers rather than stdout, source text, user prompts or API responses.
    tests = re.findall(r"FAILED ([\w./-]+\.py::[\w:]+)", str(message))[:3]
    reason = next(
        (
            word
            for word in (
                "swap pressure",
                "thermal pressure",
                "system pressure",
                "time budget",
                "timeout",
                "timed out",
                "incomplete response",
                "invalid tool",
                "turn limit",
            )
            if word in str(message).lower()
        ),
        "",
    )
    item = {"check": redact(str(kind))[:64], "reason": reason, "tests": tests}
    failures = state.setdefault("attempt_failures", [])
    if item not in failures:
        failures.append(item)
        del failures[:-6]


def summarize(state, run_id, profile):
    root = Path(state["workspace"])

    def visible(name):
        return (
            isinstance(name, str)
            and 0 < len(name) <= 180
            and not Path(name).is_absolute()
            and ".." not in Path(name).parts
            and not sensitive_path(root / name, root, profile)
        )

    changes = [p for p in state.get("changed_paths", []) if visible(p)][:8]
    delivery = state.get("delivery", {})
    passed = (
        state["status"] == "completed"
        and state["verification"].get("verdict") == "PASS"
        and delivery.get("verdict", "PASS") == "PASS"
    )
    verified = None
    if passed and changes:
        verified = dict(
            run=run_id,
            files=changes,
            base=state.get("base_commit"),
            patch_sha256=delivery.get("sha256"),
            isolated=bool(state.get("isolated")),
        )
    remaining = [
        item["target"]
        for item in state.get("work_plan", [])
        if item.get("status") in ("pending", "active", "unconfirmed")
        and visible(item.get("target"))
    ]
    if passed:
        action = (
            "Review the isolated patch before applying."
            if state.get("patch")
            else "Review the completed work."
        )
    elif state.get("phase") == "delivery_pending" and state.get("delivery_ticket"):
        action = "Wait for stable resources and recover the saved delivery without inference."
    elif state.get("phase") == "delivery_permission":
        action = "Review test commands and reauthorize delivery."
    elif delivery.get("verdict") == "FAIL":
        action = "Inspect the clean replay failure before editing."
    elif state.get("attempt_failures"):
        last = state["attempt_failures"][-1]
        if not isinstance(last, dict):
            last = {}
        if "pressure" in str(last.get("reason") or ""):
            action = (
                "Wait for resource pressure to clear or resume with a smaller model."
            )
        else:
            nodes = last.get("tests")
            tests = [n for n in nodes if isinstance(n, str)] if isinstance(nodes, list) else []
            action = "Reproduce and resolve " + (
                ", ".join(tests) or str(last.get("check") or "the previous failed check")
            )
    else:
        action = "Inspect " + (
            remaining[0] if remaining else "the latest checkpoint and rerun checks."
        )
    return dict(
        run=run_id,
        profile=profile,
        status=state["status"],
        last_verified=verified,
        failures=list(state.get("attempt_failures", [])[-4:]),
        pending=remaining[:4],
        next=action,
    )


def recent(workspace, runs, profile):
    """Select the most recently updated session, even if an older run was resumed."""
    rows = []
    for folder in sorted(runs.glob("*"), reverse=True)[:250]:
        path = folder / "state.json"
        try:
            if (
                folder.is_symlink()
                or path.is_symlink()
                or path.stat().st_size > 2_000_000
            ):
                continue
            state = json.loads(path.read_text(encoding="utf-8"))
            summary = state.get("handoff")
            if (
                state.get("workspace") != str(workspace.resolve())
                or not isinstance(summary, dict)
                or summary.get("profile") != profile
                or summary.get("run") != folder.name
            ):
                continue
            rows.append((path.stat().st_mtime_ns, folder, summary))
        except (ValueError, OSError, AttributeError):
            continue
    if not rows:
        return {}
    rows.sort(reverse=True)
    result = dict(rows[0][2], last_verified=None)
    for _, folder, row in rows:
        item = row.get("last_verified")
        if not item:
            continue
        if item.get("isolated"):
            patch = folder / "changes.patch"
            try:
                if (
                    not item.get("patch_sha256")
                    or patch.is_symlink()
                    or hashlib.sha256(patch.read_bytes()).hexdigest()
                    != item["patch_sha256"]
                ):
                    continue
            except OSError:
                continue
        result["last_verified"] = item
        break
    return result


def context(summary):
    if not summary:
        return ""
    fields = {
        k: summary[k]
        for k in ("next", "pending", "failures", "last_verified")
        if k in summary
    }
    return redact(json.dumps(fields, ensure_ascii=False))[:700]
