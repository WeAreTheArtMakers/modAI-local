"""Bounded sequential trials on one Git baseline. Only clean, reproducible patches compete."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import time
from pathlib import Path

from modai.core.completion import pytest_summary
from modai.core.project_history import TESTS
from modai.core.strategy_memory import STRATEGIES, StrategyMemory
from modai.core.trial_budget import next_candidate
from modai.orchestration.diversity import structure
from modai.orchestration.durable import git, isolated_copy
from modai.quality.independent import digest, integrity
from modai.quality.project import ProjectVerifier
from modai.quality.python_checks import unreachable_statements
from modai.security import redact, secure_atomic_text
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy


def _reject(reason, failed=()):
    return dict(eligible=False, reason=reason, failed_checks=sorted(set(failed) & TESTS))


def evaluate(source, folder, state, base, profile, trusted):
    report = state.get("verification", {})
    if (state.get("status") != "completed" or report.get("verdict") != "PASS" or
            not state.get("patch") or state.get("base_commit") != base):
        return _reject(state.get("status", "missing"), [
            c["name"] for c in report.get("checks", []) if c["verdict"] == "FAIL"
            and (c["name"] == "acceptance" or c.get("details", {}).get("exit_code") == 1)])
    suites = {c["name"] for c in report["checks"] if c["name"] in TESTS and c["verdict"] == "PASS"}
    # Impact nodes are a fail-fast subset. A full replay intentionally omits
    # that preflight and must pass pytest itself, even for an impact-only report.
    if "pytest_impact" in suites:
        suites.remove("pytest_impact")
        suites.add("pytest")
    if not suites or any(c["verdict"] == "FAIL" for c in report["checks"]):
        return _reject("No consistent passing test suite")
    patch = folder / "changes.patch"
    if patch.is_symlink() or not patch.is_file():
        return _reject("Missing patch")
    sha = digest(patch)
    if state.get("delivery"):
        if state["delivery"].get("verdict") != "PASS":
            return _reject("Delivery did not pass")
        if state["delivery"].get("sha256") != sha:
            return _reject("Delivery patch changed")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        replay = {}
        root = isolated_copy(source, Path(temp), replay)
        if replay["base_commit"] != base:
            raise ValueError("Git HEAD changed during comparison")
        git(root, "apply", "--index", str(patch.resolve()))
        tree = git(root, "write-tree")
        changed = git(root, "diff", "--cached", "--no-renames", "--name-only", "-z", "HEAD").decode().split("\0")[:-1]
        if not changed or set(changed) != set(state["changed_paths"]):
            return _reject("Patch and reported paths differ")
        if integrity(root, state["test_baseline"]).verdict != "PASS":
            return _reject("Test integrity failed in replay")
        tools = CodingTools(root, ToolPolicy(Capabilities(test=trusted)), folder / "replay", privacy_profile=profile)
        verifier = ProjectVerifier(root, state["task"], tools.bash, True, trusted, profile, full_suite=True)
        # Keep the same change-aware gates (facts, headings, wiring) in the fresh copy.
        verifier.originals = {}
        for name in changed:
            path = root / name
            if name.endswith(".py") and path.is_file() and not path.is_symlink() and path.stat().st_size <= 512000:
                dead = unreachable_statements(path.read_bytes())
                if dead and git(root, "--literal-pathspecs", "ls-tree", "HEAD", "--", name):
                    dead -= unreachable_statements(git(root, "show", "HEAD:" + name))
                if dead:
                    return _reject(f"New unreachable code in {name}")
            if name.lower().endswith((".html", ".htm", ".js", ".mjs", ".css")):
                if git(root, "--literal-pathspecs", "ls-tree", "HEAD", "--", name):
                    verifier.originals[name] = git(root, "show", "HEAD:" + name)
        result = verifier.verify(changed)
        if state.get("probes"):
            from modai.quality.probes import run_cases
            result.checks.append(run_cases(root, state["probes"], profile, trusted))
            suites.add("acceptance")
        passed = {c.name for c in result.checks if c.verdict == "PASS"}
        failures = {c.name for c in result.checks if c.verdict == "FAIL"}
        if (integrity(root, state["test_baseline"]).verdict != "PASS" or git(root, "write-tree") != tree
                or git(root, "diff", "--name-only", "-z") or git(root, "rev-parse", "HEAD").decode().strip() != base
                or patch.is_symlink() or digest(patch) != sha):
            return _reject("Files changed during clean replay")
        if result.verdict != "PASS" or failures or not suites <= passed:
            return _reject("Clean replay failed", [c.name for c in result.checks if c.verdict == "FAIL"
                           and (c.name == "acceptance" or c.details.get("exit_code") == 1)])
        if state.get("trial_tests"):
            counts = [pytest_summary(c) for c in result.checks if c.name == "pytest"]
            if counts != [{"passed": state["trial_tests"]}]:
                return _reject("Clean replay did not pass the full baseline test count")
        shape, hints = structure(root, changed)
        stats = git(root, "diff", "--cached", "--numstat", "--no-renames", "HEAD").splitlines()
        lines = sum(int(n) for row in stats for n in row.split(b"\t")[:2])
    return dict(eligible=True, lines=lines, files=len(stats), size=patch.stat().st_size,
                sha256=sha, patch=str(patch), suites=sorted(passed & TESTS), structure=shape, constructs=hints)


def _guidance(policy, rows):
    hint = STRATEGIES[policy]
    used = list(dict.fromkeys(h for row in rows for h in row.get("constructs", [])))
    if used:
        hint += (" Previous candidates used these constructs: " + ", ".join(used[:10]) +
                 ". Seek a different algorithm if equally correct. Avoid cosmetic variation.")
    if rows and rows[-1].get("failed_checks"):
        # Only fixed vocabulary crosses trial boundaries. No test answers, logs or generated text.
        hint += " Earlier checks failed. Inspect boundary conditions before editing."
    return hint


def compare(agent, source, task, count):
    if not (agent.isolate and agent.protect_tests) or count not in (2, 3):
        raise ValueError("Comparison requires isolated copies and test protection")
    base = git(source, "rev-parse", "HEAD").decode().strip()
    if git(source, "status", "--porcelain").strip():
        raise ValueError("Alternative comparison needs a clean Git repository")
    rows, seen = [], {}
    order = list(STRATEGIES)[:3]
    memory = None
    learning = {"status": "off"}
    if agent.settings.long_memory and not agent.no_project_memory and not agent.settings.auto_model:
        try:
            memory = StrategyMemory(agent, source, task, base)
            order, votes = memory.order()
            learning = {"status": "active", "prior_wins": votes}
        except (ValueError, OSError, sqlite3.Error):
            memory = None
            learning = {"status": "unavailable"}
    strategies = order[:count]
    started = time.monotonic()
    forecasts = []
    limit = getattr(agent, "trial_token_budget", None)
    agent.comparison_deadline = started + agent.settings.max_hours * 3600
    agent.candidate_folder = None
    report_dir = None
    try:
        for i, policy in enumerate(strategies, 1):
            now = time.monotonic()
            forecast = next_candidate(rows, agent.comparison_deadline - now, limit)
            if forecast:
                forecasts.append(forecast)
                if forecast["stop"]:
                    agent.event("score", "TRIAL BUDGET · " + forecast["stop"])
                    break
            if now >= agent.comparison_deadline:
                break
            agent.event("score", f"CANDIDATE · {i}/{len(strategies)} · {policy}")
            agent.candidate = _guidance(policy, rows)
            agent.candidate_folder = None
            state = {}
            try:
                agent.run_task(task, write_allowed=True, allow_cloud=False)
                folder = agent.candidate_folder
                if folder is None:
                    raise ValueError("No candidate state")
                report_dir = folder
                state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
                trusted = state["mode"] != "orchestra" or agent.settings.trust_project_commands
                row = evaluate(source, folder, state, base, agent.settings.privacy_profile, trusted)
            except (ValueError, RuntimeError, OSError) as exc:
                row = _reject(redact(str(exc))[:300])
            finally:
                agent.change_workspace(source)
            row.update(policy=policy, strategy=agent.candidate,
                       run=agent.candidate_folder.name if agent.candidate_folder else None,
                       tokens=state.get("usage", {}).get("total_tokens", 0),
                       model_calls=state.get("metrics", {}).get("model_calls", 0),
                       seconds=round(time.monotonic() - now, 3))
            if row.get("structure"):
                prior = seen.setdefault(row["structure"], row["run"])
                if prior != row["run"]:
                    row["duplicate_of"] = prior
                    if (i == count and len(seen) == 1 and all(r.get("eligible") for r in rows)
                            and any(r["sha256"] != row["sha256"] for r in rows) and not agent.low_memory):
                        strategies.append("diverse")
            rows.append(row)
            if row.get("reason") in ("paused", "aborted"):
                break
    finally:
        agent.candidate = agent.comparison_deadline = agent.comparison_probes = None
    if git(source, "rev-parse", "HEAD").decode().strip() != base or git(source, "status", "--porcelain").strip():
        raise ValueError("Source changed during comparison. Run again on a clean baseline.")
    for row in rows:
        if row["eligible"]:
            patch = Path(row["patch"])
            if patch.is_symlink() or not patch.is_file() or digest(patch) != row["sha256"]:
                row.update(_reject("Patch changed after replay"))
    best = min((r for r in rows if r["eligible"]), key=lambda r: (r["lines"], r["files"], r["size"]), default=None)
    if memory:
        try:
            learning["recorded"] = memory.record(rows, best)
        except (ValueError, OSError, sqlite3.Error):
            learning["status"] = "unavailable"
    summary = {"distinct_structures": len({r.get("structure") for r in rows if r["eligible"] and r.get("structure")}),
               "base": base, "candidates": rows, "selected": best, "learning": learning,
               "budget": {"token_target": limit, "forecasts": forecasts,
                          "requested": count, "executed": len(rows), "tokens": sum(r["tokens"] for r in rows),
                          "model_calls": sum(r["model_calls"] for r in rows), "seconds": round(time.monotonic()-started, 3)}}
    if report_dir:
        path = report_dir / "comparison.json"
        summary["report"] = str(path)
        secure_atomic_text(path, json.dumps(summary, ensure_ascii=False, indent=2))
    return summary
