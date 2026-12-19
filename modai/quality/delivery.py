"""Replay the exact candidate in a clean local clone before publishing it."""

from __future__ import annotations

import hashlib
import re
from contextvars import copy_context
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from runtime_context import set_workspace
from modai.orchestration.durable import git, isolated_copy
from modai.quality import delivery_history, worker_pool
from modai.quality.independent import integrity, snapshot
from modai.quality.probes import run_cases
from modai.quality.project import ProjectVerifier
from modai.quality.pytest_policy import delivery_slot, delivery_workers
from modai.quality.test_plan import discover_commands
from modai.security import redact
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy


def _diagnostic(name, error):
    """Preserve the pytest failure identity when progress fills the report."""
    text = redact(error)
    if name != "pytest":
        return text[:350]
    failures = re.findall(r"^(FAILED|ERROR) ([\w./-]+\.py::\w+(?:::\w+)?)(?=\[|\s|$)", text, re.M)
    if failures:
        return "\n".join(f"{kind} {node}" for kind, node in failures[:3])[:350]
    return text[-350:]


def replay(source, patch, state, profile, *, trusted, deadline=None, retry=False):
    """No model, writer files, installed workspace packages or inherited pytest filter."""
    # Project checks can change the workspace context. Discard their copy on
    # return without re-opening a caller's possibly expired temporary directory.
    return copy_context().run(_replay, source, patch, state, profile, trusted, deadline, retry)


def _replay(source, patch, state, profile, trusted, deadline, retry):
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
                errors=[_diagnostic(check.name, e) for e in check.errors[:2]],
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
            if state.get("engine") == "cli-contract":
                from modai.quality.cli_acceptance import load_contract
                if load_contract(root, state["cli_spec_name"]) != state["cli_contract"]:
                    raise ValueError("CLI contract changed")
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

            from modai.quality.change_history import ChangeHistory
            experience = ChangeHistory(source, root, baseline, paths, profile)
            pool = None

            def execute(argv, timeout):
                nonlocal pool
                label = next((name for name, args in commands if args == argv), "other")
                before = time.monotonic()
                try:
                    if label != "pytest" or argv != [sys.executable, "-m", "pytest", "-q"]:
                        return runner.bash(argv, check_time(timeout), clean_env=True)
                    with delivery_slot(root, baseline, deadline):
                        report["timings"]["pytest_queue"] = round(time.monotonic() - before, 3)
                        before = time.monotonic()
                        if retry:
                            from modai.quality.delivery_retry import ready_for_retry
                            if not ready_for_retry():
                                report["retry_skipped"] = "resources"
                                raise ValueError("Insufficient resources after waiting for pytest retry")
                        workers, mode = delivery_workers(root, baseline)
                        if retry:
                            from modai.quality.pytest_policy import _setting
                            if mode in {"memory pressure", "system pressure", "no memory telemetry",
                                        "no load telemetry"}:
                                report["retry_skipped"] = "resources"
                                raise ValueError("Resource pressure returned before pytest retry")
                            if _setting(root, baseline) == "adaptive":
                                workers = min(workers, 2)
                        isolated = worker_pool.enabled(workers, frozen)
                        if isolated and not worker_pool.have_space(root, workers):
                            workers, mode, isolated = 1, "limited disk space", False
                        report["pytest_workers"] = workers
                        report["pytest_mode"] = mode
                        if workers > 1:
                            argv = [*argv, "-n", str(workers), "--dist=loadfile", "--max-worker-restart=0"]
                        rows = delivery_history.samples(source, profile, baseline)
                        # Large serial suites also launch child Python interpreters.
                        # Share only checked-hash runtime imports within this one clean command.
                        runner.warm_large_suite = sum(p.endswith(".py") for p in baseline) >= 40
                        budget = delivery_history.plan(rows, workers, mode, large=runner.warm_large_suite)
                        if isolated:
                            pool = worker_pool.WorkerPool(source, folder, root, frozen, profile, tree,
                                                         state["base_commit"], workers)
                            learned = experience.ranked()
                            if learned:
                                report["change_history"] = learned
                                pool.prioritize(learned)
                            pool.prepare(runner, report)
                        allowed = check_time(budget["seconds"])
                        report["pytest_budget"] = dict(budget, effective_seconds=allowed)
                        report["pytest_timed_out"] = False
                        measured = time.monotonic()
                        try:
                            result = runner.bash(argv, allowed, clean_env=True)
                        except subprocess.TimeoutExpired:
                            report["pytest_timed_out"] = True
                            report["pytest_runtime"] = runner.pytest_runtime
                            report["timing_saved"] = delivery_history.save(
                                source, profile, rows, workers, time.monotonic() - measured, "timeout")
                            raise
                        finally:
                            runner.delivery_plan = None
                        report["pytest_runtime"] = runner.pytest_runtime
                        if result.get("exit_code") == 0:
                            if pool:
                                pool.check(report)
                            report["timing_saved"] = delivery_history.save(
                                source, profile, rows, workers, time.monotonic() - measured, "passed")
                    # Informational only. The verifier still requires the real exit status.
                    lines = result.get("output", "").strip().splitlines()
                    if lines and re.search(r"\bin [0-9.]+s\b", lines[-1]):
                        counts = re.findall(r"\b(\d{1,9}) (passed|failed|skipped|xfailed|xpassed|errors?)\b",
                                            lines[-1])
                        if counts:
                            report["pytest_counts"] = {k: int(n) for n, k in counts}
                    return result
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
                if confirmation.verdict == "PASS" and "diagnostics" in confirmation.details:
                    report["replayed_diagnostics"] = len(confirmation.details["diagnostics"])
                if confirmation.verdict != "PASS":
                    raise ValueError("Reproduced test did not pass in clean delivery")
            from modai.quality.regression_memory import recall
            recalled = recall(source, delivery_history.RUNS, root, baseline, paths, profile,
                              state.get("review_case"))
            if recalled:
                from modai.quality.review import replay as replay_pytest
                before = time.monotonic()
                report["recalled_diagnostics"] = []
                for case in recalled:
                    check_time(1)
                    confirmation = replay_pytest(root, baseline, case, trusted=True, deadline=deadline)
                    record(confirmation, "regression_replay")
                    report["recalled_diagnostics"].append(case["relation"][0])
                    if confirmation.verdict != "PASS":
                        raise ValueError("A previous boundary check failed or could not be observed")
                report["timings"]["regression_replay"] = round(time.monotonic() - before, 3)
            verification = verifier.verify(paths)
            for check in verification.checks:
                record(check)
            if state.get("engine") == "cli-contract":
                from modai.quality.cli_acceptance import check as check_cli
                spec = state["cli_contract"]
                # Contract and scope were frozen before the writer started.
                if paths != [spec["target"]] or baseline.get(spec["target"]):
                    raise ValueError("Unexpected CLI delivery scope")
                result = check_cli(root / spec["target"], spec, deadline or time.monotonic() + 120)
                report["cli_acceptance"] = result
                report["checks"].append(dict(name="cli_acceptance",
                    verdict="PASS" if result["passed"] == result["total"] and result["total"] else "FAIL",
                    errors=result["failed"]))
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
            final_integrity = integrity(root, frozen)
            record(final_integrity)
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
            if final_integrity.verdict == "PASS" and verification.verdict == "FAIL":
                saved = experience.remember(verification.checks)
                if saved:
                    report["learned_associations"] = saved
            if all(
                c["verdict"] == "PASS"
                or (c["name"] == "visual_design" and c["verdict"] == "UNAVAILABLE")
                for c in report["checks"]
            ):
                if pool:
                    report["module_timings_saved"] = pool.remember()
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


def _timeout_candidate(run_dir, state, profile):
    """Reconstruct a timed-out candidate without modifying its checkout or run state."""
    report = state.get("delivery", {})
    failed = [c for c in report.get("checks", []) if c.get("verdict") == "FAIL"]
    previous = state.get("verification", {}).get("checks", [])
    checkout = run_dir.resolve() / "checkout"
    # Retain compatibility with runs recorded before structured timeout events.
    timeout = report.get("pytest_timed_out")
    if "pytest_timed_out" not in report and len(failed) == 1:
        timeout = any("timed out after" in e for e in failed[0].get("errors", []))
    if (report.get("verdict") != "FAIL" or report.get("error")
            or report.get("base_commit") != state.get("base_commit")
            or len(failed) != 1 or failed[0]["name"] != "pytest"
            or timeout is not True
            or not any(c["name"] == "pytest" and c["verdict"] == "PASS" for c in previous)
            or any(c["verdict"] == "FAIL" and c["name"] != "delivery" for c in previous)
            or not state.get("test_baseline") or not state.get("changed_paths")
            or state.get("checkout") != str(checkout) or checkout.is_symlink()
            or not (checkout / ".git").is_dir() or (checkout / ".git").is_symlink()
            or git(checkout, "rev-parse", "HEAD").decode().strip() != state["base_commit"]):
        raise ValueError("Expected a preserved candidate from a pytest delivery timeout")
    paths = list(dict.fromkeys(state.get("inherited_paths", []) + state["changed_paths"]))
    return git(checkout, "--literal-pathspecs", "diff", "--binary", "--no-ext-diff", "--no-textconv",
               state["base_commit"], "--", *paths)


def recheck(source, run_dir, profile, *, trusted):
    import json

    source = source.resolve()
    patch = run_dir / "changes.patch"
    record = run_dir / "state.json"
    if not trusted or run_dir.is_symlink() or patch.is_symlink() or record.is_symlink():
        raise ValueError("Recheck requires a trusted run and --trust-project-commands")
    state = json.loads(record.read_text(encoding="utf-8"))
    if state.get("workspace") != str(source) or not state.get("isolated"):
        raise ValueError("Expected an isolated run from this project")
    retry = (state.get("status") == "needs_attention" and state.get("phase") == "delivery_failed"
             and not state.get("patch") and not patch.exists())
    if retry:
        data = _timeout_candidate(run_dir, state, profile)
    elif (state.get("status") == "completed" and state.get("patch") == str(patch)
          and state.get("verification", {}).get("verdict") == "PASS"):
        data = patch.read_bytes()
    else:
        raise ValueError("Expected an exported patch from this project")
    if not data or hashlib.sha256(data).hexdigest() != state.get("delivery", {}).get("sha256"):
        raise ValueError("Missing or mismatched patch fingerprint")
    result = replay(source, data, state, profile, trusted=True)
    if retry:
        result["recovered_from_timeout"] = result.get("verdict") == "PASS"
    return result
