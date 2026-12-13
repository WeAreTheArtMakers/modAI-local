"""Replay the exact candidate in a clean local clone before publishing it."""

from __future__ import annotations

import hashlib
from contextvars import copy_context
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from runtime_context import set_workspace
from modai.orchestration.durable import git, isolated_copy
from modai.quality.independent import integrity, snapshot
from modai.quality.probes import run_cases
from modai.quality.project import ProjectVerifier
from modai.quality.pytest_policy import delivery_workers
from modai.quality.test_plan import discover_commands
from modai.security import redact
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy


def replay(source, patch, state, profile, *, trusted, deadline=None):
    """No model, writer files, installed workspace packages or inherited pytest filter."""
    # Project checks can change the workspace context. Discard their copy on
    # return without re-opening a caller's possibly expired temporary directory.
    return copy_context().run(_replay, source, patch, state, profile, trusted, deadline)


def _replay(source, patch, state, profile, trusted, deadline):
    started = time.monotonic()
    report = dict(
        verdict="FAIL",
        sha256=hashlib.sha256(patch).hexdigest(),
        base_commit=state["base_commit"],
        checks=[],
        commands=[],
        timings={},
    )

    def check_time(seconds):
        if deadline is None:
            return seconds
        remaining = int(deadline - time.monotonic())
        if remaining < 1:
            raise ValueError("Delivery time budget exhausted")
        return min(seconds, remaining)

    def record(check, name=None):
        report["checks"].append(
            dict(
                name=name or check.name,
                verdict=check.verdict,
                errors=[redact(e)[:350] for e in check.errors[:2]],
            )
        )

    try:
        if not trusted:
            raise ValueError(
                "Review the project commands and grant --trust-project-commands for delivery"
            )
        check_time(90)
        with tempfile.TemporaryDirectory(prefix="modai-delivery-") as tmp:
            folder = Path(tmp).resolve()
            clone = {}
            root = isolated_copy(source, folder, clone)
            set_workspace(root)
            if clone["base_commit"] != state["base_commit"]:
                raise ValueError("Project HEAD changed since the task started")
            baseline = snapshot(root, profile)
            if baseline != state.get("test_baseline", baseline):
                raise ValueError("Protected baseline changed")
            candidate = folder / "candidate.patch"
            candidate.write_bytes(patch)
            git(root, "apply", "--index", "--", str(candidate))
            paths = (
                git(root, "diff", "--cached", "--name-only", "-z")
                .decode()
                .split("\0")[:-1]
            )
            expected = set(state.get("inherited_paths", [])) | set(
                state["changed_paths"]
            )
            if not paths or set(paths) - expected:
                raise ValueError("Unexpected delivery scope")
            if integrity(root, baseline).verdict != "PASS":
                raise ValueError("Delivery modified protected tests or configuration")
            frozen = snapshot(root, profile)
            tree = git(root, "write-tree")
            runner = CodingTools(
                root,
                ToolPolicy(Capabilities()),
                folder / "checks",
                privacy_profile=profile,
            )
            report["timings"]["prepare"] = round(time.monotonic() - started, 3)
            commands = discover_commands(root, full=True)
            report["commands"] = [name for name, _ in commands]

            def execute(argv, timeout):
                label = next((name for name, args in commands if args == argv), "other")
                before = time.monotonic()
                try:
                    if label == "pytest" and argv == [sys.executable, "-m", "pytest", "-q"]:
                        workers, mode = delivery_workers(root, baseline)
                        report["pytest_workers"] = workers
                        report["pytest_mode"] = mode
                        if workers > 1:
                            argv = [*argv, "-n", str(workers), "--dist=loadfile", "--max-worker-restart=0"]
                    return runner.bash(argv, check_time(timeout), clean_env=True)
                finally:
                    report["timings"][label] = round(time.monotonic() - before, 3)

            verifier = ProjectVerifier(
                root, state["task"], execute, privacy_profile=profile, full_suite=True
            )
            if state.get("review_case"):
                from modai.quality.review import replay as replay_pytest
                before = time.monotonic()
                confirmation = replay_pytest(root, baseline, state["review_case"], trusted=True, deadline=deadline)
                report["timings"]["pytest_replay"] = round(time.monotonic() - before, 3)
                record(confirmation)
                if confirmation.verdict != "PASS":
                    raise ValueError("Reproduced test did not pass in clean delivery")
            for check in verifier.verify(paths).checks:
                record(check)
            contracts = [
                ("parent_acceptance", c) for c in state.get("parent_contracts", [])
            ]
            if state.get("probes"):
                contracts.append(("acceptance", state["probes"]))
            for name, contract in contracts:
                record(
                    run_cases(root, contract, profile, True, timeout=check_time(12)),
                    name,
                )
            record(integrity(root, frozen))
            check_time(1)
            if (
                git(root, "write-tree") != tree
                or git(root, "diff", "--name-only")
                or git(root, "rev-parse", "HEAD").decode().strip()
                != state["base_commit"]
                or git(source, "rev-parse", "HEAD").decode().strip()
                != state["base_commit"]
                or git(source, "status", "--porcelain").strip()
            ):
                raise ValueError(
                    "Project or staged files changed during delivery checks"
                )
            if all(
                c["verdict"] == "PASS"
                or (c["name"] == "visual_design" and c["verdict"] == "UNAVAILABLE")
                for c in report["checks"]
            ):
                report["verdict"] = "PASS"
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        report["error"] = redact(str(exc))[:500]
    report["seconds"] = round(time.monotonic() - started, 3)
    return report


def recheck(source, run_dir, profile, *, trusted):
    import json

    source = source.resolve()
    patch = run_dir / "changes.patch"
    record = run_dir / "state.json"
    if not trusted or run_dir.is_symlink() or patch.is_symlink() or record.is_symlink():
        raise ValueError("Recheck requires a trusted run and --trust-project-commands")
    state = json.loads(record.read_text(encoding="utf-8"))
    if (
        state.get("workspace") != str(source)
        or state.get("status") != "completed"
        or not state.get("isolated")
        or state.get("patch") != str(patch)
        or state.get("verification", {}).get("verdict") != "PASS"
    ):
        raise ValueError("Expected an exported patch from this project")
    data = patch.read_bytes()
    if hashlib.sha256(data).hexdigest() != state.get("delivery", {}).get("sha256"):
        raise ValueError("Missing or mismatched patch fingerprint")
    return replay(source, data, state, profile, trusted=True)
