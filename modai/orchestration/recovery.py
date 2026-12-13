"""One bounded search and one authorized local escalation, only after a stall."""

import re
import tempfile
import time
from pathlib import Path

from modai.core.checkpoints import Checkpoints
from modai.core.decisions import test_file
from modai.core.work_plan import FILE
from modai.orchestration.durable import git, isolated_copy
from modai.orchestration.patch_search import diagnose
from modai.quality.independent import snapshot


def eligible(state, deadline):
    checks = state.get("verification", {}).get("checks", [])
    return (
        state.get("status") == "needs_attention"
        and state.get("auto_mode")
        and state.get("isolated")
        and state.get("write_allowed")
        and not state.get("parent_job")
        and deadline
        and time.monotonic() < deadline
        and state.get("metrics", {}).get("orchestra_stages", {}).get("code")
        != "completed"
        and not any(
            c["name"] in {"project_commands", "test_integrity"}
            and c["verdict"] == "FAIL"
            for c in checks
        )
        and not state.get("rollback", {}).get("error")
    )


def search_stage(source, checkout, runs, run_dir, state, profile, deadline):
    if (
        state.get("search_stage")
        or not state.get("fault_sites")
        or state.get("changed_paths")
        or state.get("cycles_left", 0) < 1
        or time.monotonic() + 180 >= deadline
        or not re.search(
            r"\b(?:fix|repair|debug|onar|düzelt)\w*\b", state["task"], re.I
        )
    ):
        return False
    targets = set(FILE.findall(state["task"]))
    allowed = {s["path"] for s in state["fault_sites"] if not test_file(s["path"])}
    if targets:
        allowed &= targets
    if not allowed:
        return False
    stage = state["search_stage"] = {"status": "searching"}
    report = diagnose(
        source,
        runs,
        profile,
        True,
        6,
        deadline=deadline,
        probes=state.get("probes"),
        targets=allowed,
    )
    stage.update(
        status="no_match",
        trials=len(report.get("trials", [])),
        known_failures_skipped=len(report.get("skipped", [])),
    )
    if (
        not report.get("passed")
        or not report.get("patch")
        or time.monotonic() >= deadline
    ):
        return False
    # Stage the verified candidate in another clean tree. Never overwrite user
    # edits, untracked test artifacts, or work from an earlier successful step.
    with tempfile.TemporaryDirectory() as temp:
        copy = {}
        tree = isolated_copy(source, Path(temp).resolve(), copy)
        if (
            report["base"] != state["base_commit"]
            or copy["base_commit"] != state["base_commit"]
            or git(checkout, "rev-parse", "HEAD").decode().strip()
            != state["base_commit"]
            or git(checkout, "diff", "HEAD")
            or snapshot(checkout, profile) != state["test_baseline"]
        ):
            raise ValueError("Candidate baseline changed")
        git(tree, "apply", "--index", report["patch"])
        files = (
            git(tree, "diff", "--cached", "--name-only", "-z").decode().split("\0")[:-1]
        )
        if (
            not files
            or not set(files) <= allowed
            or snapshot(tree, profile) != state["test_baseline"]
            or any(
                (checkout / f).resolve() != checkout / f
                or (tree / f).resolve() != tree / f
                or (checkout / f).read_bytes() != git(checkout, "show", "HEAD:" + f)
                for f in files
            )
        ):
            raise ValueError("Unexpected candidate scope or modified target")
        journal = Checkpoints(checkout, run_dir, profile)
        journal.apply_group(
            {name: (tree / name).read_bytes() for name in files},
            {name: git(checkout, "show", "HEAD:" + name) for name in files},
        )
        state.setdefault("changed_paths", []).extend(files)
        stage.update(status="candidate", paths=files)
        return True


def salvage(source, runs, folder, state, profile):
    """Replay a saved checkpoint for review without promoting a stalled run."""
    from modai.orchestration.patch_search import combine
    from modai.security import redact
    import sqlite3

    if (
        state.get("status") not in {"needs_attention", "paused"}
        or not state.get("auto_mode")
        or not state.get("isolated")
        or not state.get("write_allowed")
        or state.get("parent_job")
        or not state.get("probes")
        or not state.get("changed_paths")
        or state.get("rollback", {}).get("error")
        or state.get("phase") == "cloud_budget"
        or not (folder / "checkpoints" / "pending.json").is_file()
    ):
        return None
    try:
        result = combine(source, runs, [folder.name], profile, 1, checkpoint=True)
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        sqlite3.Error,
    ) as exc:
        state["recovery"] = {"status": "unavailable", "reason": redact(str(exc))[:200]}
        return None
    if result.get("passed") and result.get("stable") and result.get("patch"):
        state["recovery"] = dict(
            status="verified_candidate", patch=result["patch"], report=result["report"]
        )
        return result["patch"]
    state["recovery"] = dict(status="failed_replay", report=result.get("report"))
    return None
