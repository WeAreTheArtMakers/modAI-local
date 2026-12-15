"""Run-local Git copies and conservative continuation at model-turn boundaries."""
from __future__ import annotations

import hashlib
import os
import subprocess
import time
from pathlib import Path

from modai.core.checkpoints import replace_bytes
from modai.security import sensitive_path


def git(root, *args, timeout=90):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    result = subprocess.run(["git", *args], cwd=root, env=env, timeout=timeout,
                            stdin=subprocess.DEVNULL, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[:500] or "Git command failed")
    return result.stdout


def isolated_copy(source: Path, run_dir: Path, state):
    target = run_dir / "checkout"
    if state.get("base_commit"):
        if target.is_symlink() or not (target / ".git").is_dir():
            raise ValueError("Isolated copy missing. The original checkout was left untouched.")
        if git(target, "rev-parse", "HEAD").decode().strip() != state["base_commit"]:
            raise ValueError("Isolated HEAD changed. Inspect the saved checkout.")
        return target
    if not (source / ".git").exists() or git(source, "status", "--porcelain").strip():
        raise ValueError("--isolate requires a clean Git repository root. Commit or set aside pending edits first.")
    head = git(source, "rev-parse", "HEAD").decode().strip()
    # A busy disk can take longer than ordinary Git commands to materialize a tree.
    git(source, "clone", "--quiet", "--no-local", "--depth=1", "--single-branch",
        "--template=", "-c", "checkout.workers=2", "--",
        str(source.resolve()), str(target.resolve()), timeout=420)
    git(target, "remote", "remove", "origin")
    if git(target, "rev-parse", "HEAD").decode().strip() != head:
        raise ValueError("Source changed while making isolated copy")
    state["base_commit"] = head
    state["checkout"] = str(target)
    return target


def build_patch(folder, state, profile):
    if state["status"] != "completed" or state["verification"].get("verdict") != "PASS":
        return None
    paths = list(dict.fromkeys(state.get("inherited_paths", []) + state.get("changed_paths", [])))
    if not paths:
        return None
    for name in paths:
        target = folder / name
        if (Path(name).is_absolute() or ".." in Path(name).parts or ".git" in Path(name).parts
                or target.resolve() != folder.resolve() / name or not target.is_file()
                or sensitive_path(target, folder, profile)):
            raise ValueError(f"Cannot export {name}")
    git(folder, "--literal-pathspecs", "add", "-N", "--", *paths)
    patch = git(folder, "--literal-pathspecs", "diff", "--binary", "--no-ext-diff", "--no-textconv",
                state["base_commit"], "--", *paths)
    return patch or None


def export_patch(folder, run_dir, state, profile):
    patch = build_patch(folder, state, profile)
    if not patch:
        return None
    delivery = state.get("delivery")
    if state.get("cloud_review"):
        opinion = state.get("opinions", {}).get("review", {})
        if (not delivery or opinion.get("decision") != "approve"
                or opinion.get("sha256") != hashlib.sha256(patch).hexdigest()):
            raise ValueError("Matching independent review and clean delivery required")
    if delivery and (delivery["verdict"] != "PASS" or delivery["sha256"] != hashlib.sha256(patch).hexdigest()):
        raise ValueError("Patch changed after independent verification")
    path = run_dir / "changes.patch"
    replace_bytes(path, patch, 0o600)
    state["patch"] = str(path)
    return path


def progress_key(workspace, paths):
    result = hashlib.sha256()
    for name in sorted(paths):
        path = workspace / name
        if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(workspace.resolve()):
            result.update(name.encode())
            with path.open("rb") as file:
                for block in iter(lambda: file.read(65536), b""):
                    result.update(block)
    return result.hexdigest()


def continuation(state, folder, deadline):
    """Retry pressure, advancing test discovery, or a turn window with new file content."""
    if not deadline or time.monotonic() >= deadline or state.get("cycles_left", 0) <= 0:
        return None
    scan = state.get("review_progress") or {}
    if (state.get("auto_mode") and state.get("status") == "paused" and scan.get("partial")
            and state.get("metrics", {}).get("handoff_reason") == "review_pending"
            and not state.get("changed_paths") and not state.get("review_case")
            and 0 <= scan.get("start", 0) < scan.get("done", 0) < scan.get("total", 0)):
        return "review"
    if state.get("status") == "paused" and str(state.get("final", "")).startswith(
            ("thermal pressure:", "active swap pressure:", "measured free memory ",
             "memory pressure: no stable window", "system pressure:")):
        return "pressure"
    if (state.get("status") != "needs_attention" or not state.get("changed_paths")
            or state.get("metrics", {}).get("handoff_reason") != "turn_limit"
            or state.get("orchestra", {}).get("code") == "completed"):
        return None
    key = progress_key(folder, state["changed_paths"])
    if key in state.setdefault("progress_keys", []):
        return None
    state["progress_keys"].append(key)
    return "progress"


def inherit(root, state, runs, profile):
    """A dependent job starts with its parent's verified cumulative patch."""
    from modai.quality.independent import snapshot
    import json
    parent = state["parent_job"]
    key = parent["run"]
    folder = runs.resolve()/key
    patch = folder/"changes.patch"
    if (Path(key).name!=key or key in (".","..") or patch.resolve()!=patch
            or (folder/"state.json").resolve()!=folder/"state.json"):
        raise ValueError("Invalid dependency path")
    previous = json.loads((folder/"state.json").read_text(encoding="utf-8"))
    if (previous["status"]!="completed" or previous["verification"].get("verdict")!="PASS"
            or previous["workspace"]!=state["workspace"] or previous["base_commit"]!=state["base_commit"]
            or hashlib.sha256(patch.read_bytes()).hexdigest()!=parent["sha256"]):
        raise ValueError("Parent changed, refusing to replay")
    paths = list(dict.fromkeys(previous.get("inherited_paths",[])+previous["changed_paths"]))
    for name in paths:
        path = root/name
        if (Path(name).is_absolute() or ".." in Path(name).parts or ".git" in Path(name).parts
                or path.resolve()!=path or sensitive_path(path,root,profile)):
            raise ValueError("Invalid inherited path")
    git(root,"apply","--index",str(patch))
    if snapshot(root,profile)!=state["test_baseline"]:
        raise ValueError("Inherited changes touched protected tests")
    state["inherited_paths"] = paths
    contracts = list(previous.get("parent_contracts", []))
    if previous.get("probes"):
        contracts.append(previous["probes"])
    if len(contracts)>32:
        raise ValueError("Squash verified work before extending a chain beyond 32 contracts")
    state["parent_contracts"] = contracts
