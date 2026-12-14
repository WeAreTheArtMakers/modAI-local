"""Opt-in replay of trusted Python projects. Never modify the source workspace."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from modai.core.checkpoints import digest, replace_bytes
from modai.orchestration.durable import git, isolated_copy
from modai.quality.independent import snapshot
from modai.quality import solutions
from modai.quality.edits import mutations, render, split_edits
from modai.quality.locations import locate
from modai.quality.pytest_policy import pytest_seconds, replay_env
from modai.quality.failure_memory import FailureMemory, fingerprint
from modai.quality.probes import literal, run_cases, validate_target
from modai.quality.search import Evidence, search
from modai.security import sensitive_path, secure_atomic_text


def load_run(source, runs, key, *, checkpoint=False):
    if not re.fullmatch(r"[\w.-]{1,160}", key) or key in (".", ".."):
        raise ValueError("Expected a run ID")
    folder = runs.resolve() / key
    path = folder / "state.json"
    if path.resolve() != path or path.stat().st_size > 2_000_000:
        raise ValueError("Invalid run path")
    state = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(state, dict)
        or state.get("status")
        not in (
            ("needs_attention", "paused")
            if checkpoint
            else ("needs_attention", "completed")
        )
        or state.get("workspace") != str(source)
        or state.get("engine") != "coding-harness"
        or state.get("base_commit") != git(source, "rev-parse", "HEAD").decode().strip()
        or not state.get("task")
        or not isinstance(state.get("test_baseline"), dict)
    ):
        raise ValueError(
            "Expected a protected isolated run at this project's current HEAD"
        )
    return folder, state


def suite(root, *names, deadline=None):
    result = root.parent / "cases.xml"
    result.unlink(missing_ok=True)
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "--junitxml",
                str(result),
                *names,
            ],
            cwd=root,
            timeout=pytest_seconds(deadline),
            env=replay_env() if not names else dict(os.environ, PYTEST_ADDOPTS="", PYTHONPATH=""),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if (
            proc.returncode not in (0, 1)
            or result.is_symlink()
            or result.stat().st_size > 8_000_000
        ):
            return None
        passed, failed = set(), set()
        for case in ET.parse(result).iter("testcase"):
            key = case.attrib["classname"] + "::" + case.attrib["name"]
            if key in passed or key in failed or case.find("error") is not None:
                return None
            if case.find("skipped") is None:
                (failed if case.find("failure") is not None else passed).add(key)
        if (passed or failed) and bool(proc.returncode) == bool(failed):
            return Evidence(frozenset(passed), frozenset(failed))
    except (subprocess.TimeoutExpired, OSError, ET.ParseError, KeyError):
        return None


def fresh(source, tmp, state, profile):
    copy = {}
    root = isolated_copy(source, Path(tmp).resolve(), copy)
    if (
        copy["base_commit"] != state["base_commit"]
        or snapshot(root, profile) != state["test_baseline"]
    ):
        raise ValueError("Baseline changed since the original run")
    return root


def checkpoint_source(folder, state, target):
    """Read the last green version even if a later, unverified edit replaced it."""
    manifest = folder / "checkpoints" / "pending.json"
    if (
        manifest.resolve() != manifest
        or not manifest.is_file()
        or manifest.stat().st_size > 1_000_000
    ):
        raise ValueError("Invalid checkpoint journal")
    saved = json.loads(manifest.read_text(encoding="utf-8"))
    name = target.relative_to(folder / "checkout").as_posix()
    expected = saved.get("hashes", {}).get(name, "")
    if (
        saved.get("applying")
        or saved.get("verified") != [name]
        or not re.fullmatch("[0-9a-f]{64}", expected)
        or state.get("changed_paths") != [name]
        or not state.get("isolated")
        or state.get("status") not in ("needs_attention", "paused")
        or not state.get("probes")
        or state["probes"]["target"].rsplit(":", 1)[0] != name
    ):
        raise ValueError(
            "Need an interrupted single-file acceptance repair with a verified checkpoint"
        )
    backup = manifest.parent / expected
    for path in (target, backup):
        if path.resolve() == path and path.is_file() and path.stat().st_size <= 500000:
            content = path.read_bytes()
            if digest(content) == expected:
                return content
    raise ValueError("Verified checkpoint content missing or changed")


def combine(source, runs, ids, profile, budget=12, mode="file", *, checkpoint=False):
    if checkpoint:
        if len(ids) != 1 or mode != "file":
            raise ValueError("Recover one verified file at a time")
    elif not 2 <= len(ids) <= 8 or len(set(ids)) != len(ids):
        raise ValueError("Specify 2–8 distinct isolated run IDs")
    variants, baseline, original = {}, None, {}
    for key in ids:
        folder, state = load_run(source, runs, key, checkpoint=checkpoint)
        if baseline and any(
            state.get(k) != baseline.get(k)
            for k in ("task", "probes", "test_baseline", "base_commit")
        ):
            raise ValueError("Candidates need identical tasks and tests")
        baseline = state
        if state.get("parent_job"):
            raise ValueError(
                "Search from the same clean baseline, without inherited queue patches"
            )
        checkout = folder / "checkout"
        if (
            checkout.resolve() != checkout
            or git(checkout, "rev-parse", "HEAD").decode().strip()
            != state["base_commit"]
        ):
            raise ValueError("Candidate checkout changed")
        for name in state.get("changed_paths", []):
            path = checkout / name
            if (
                Path(name).is_absolute()
                or ".." in Path(name).parts
                or ".git" in Path(name).parts
                or str(Path(name)) != name
                or path.resolve() != path
                or path.suffix != ".py"
                or name in state["test_baseline"]
                or sensitive_path(path, checkout, profile)
                or (source / name).resolve() != source / name
                or not (source / name).is_file()
                or not path.is_file()
                or path.stat().st_size > 500_000
            ):
                raise ValueError(
                    "Only edits to tracked Python source files are supported"
                )
            git(
                source, "--literal-pathspecs", "ls-files", "--error-unmatch", "--", name
            )
            if (source / name).stat().st_size > 500000:
                raise ValueError("Source too large")
            original[name] = (source / name).read_bytes()
            content = (
                checkpoint_source(folder, state, path)
                if checkpoint
                else path.read_bytes()
            )
            if content != original[name]:
                for unit, edit in split_edits(
                    name, original[name], content, mode
                ).items():
                    if len(variants) >= 24 and unit not in variants:
                        raise ValueError(
                            "Too many edit groups, use file mode or split the task"
                        )
                    if edit not in variants.get(unit, {}).values():
                        variants.setdefault(unit, {})[key] = edit
    return evaluate(source, runs, profile, baseline, variants, original, budget, mode)


def diagnose(
    source,
    runs,
    profile,
    repair=False,
    budget=12,
    *,
    data_flow=False,
    deadline=None,
    probes=None,
    targets=None,
):
    state = {"probes": probes}
    with tempfile.TemporaryDirectory() as tmp:
        root = isolated_copy(source, Path(tmp).resolve(), state)
        state["test_baseline"] = snapshot(root, profile)
        report = locate(root, profile, data_flow, deadline=deadline)
        if (
            git(root, "diff", "HEAD")
            or snapshot(root, profile) != state["test_baseline"]
        ):
            raise ValueError("Tracing changed project files")
    if not report["tests"]:
        raise ValueError("No test calls were traced. Check skips and pytest settings")
    if not repair or not report["failures"]:
        return report
    variants, original = {}, {}
    for site in report["sites"]:
        name, line = site["path"], site["line"]
        if targets and name not in targets:
            continue
        path = source / name
        if path.resolve() != path or not path.is_file() or path.stat().st_size > 500000:
            continue
        git(source, "--literal-pathspecs", "ls-files", "--error-unmatch", "--", name)
        original[name] = path.read_bytes()
        for i, edit in enumerate(mutations(name, original[name], line)):
            variants.setdefault(f"{name}:{line}", {})[str(i)] = edit
    if not variants:
        return dict(
            report, passed=False, reason="No supported operator or integer edits"
        )
    return evaluate(
        source,
        runs,
        profile,
        state,
        variants,
        original,
        budget,
        "mutation",
        report,
        deadline,
    )


def evaluate(
    source,
    runs,
    profile,
    baseline,
    variants,
    original,
    budget,
    mode,
    trace=None,
    deadline=None,
):
    patch = None
    ranking = None
    proofs = {}

    def assess(selection):
        nonlocal patch
        if deadline and time.monotonic() >= deadline:
            raise ValueError("Insufficient remaining time for another trial")
        with tempfile.TemporaryDirectory() as tmp:
            root = fresh(source, tmp, baseline, profile)
            files = render(original, [variants[k][v] for k, v in selection.items()])
            if files is None:
                return None
            for name, content in files.items():
                if (root / name).read_bytes() != original[name]:
                    raise ValueError("Source changed")
                (root / name).write_bytes(content)
            diff = git(
                root, "diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD"
            )
            tests = suite(root, deadline=deadline)
            if not tests:
                return None
            if baseline.get("probes"):
                check = run_cases(root, baseline["probes"], profile, True)
                if check.verdict != "PASS" and not check.details.get("failures"):
                    return None
                tests = Evidence(
                    tests.passed
                    | ({"acceptance"} if check.verdict == "PASS" else set()),
                    tests.failed
                    | ({"acceptance"} if check.verdict != "PASS" else set()),
                )
            if snapshot(root, profile) != baseline["test_baseline"] or diff != git(
                root, "diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD"
            ):
                return None
            patch = diff
            if ranking and diff and len(selection) == 1:
                proofs[next(iter(selection.items()))] = fingerprint(diff)
            return tests

    def memory(evidence):
        nonlocal ranking
        try:
            book = FailureMemory(
                runs,
                str(source),
                profile,
                baseline["base_commit"],
                baseline["test_baseline"],
                baseline.get("probes"),
                sorted(evidence.passed),
                sorted(evidence.failed),
                sys.version,
                sys.executable,
            )
            known = book.known()
        except sqlite3.Error:
            return None, None
        if mode == "mutation" and solutions.enabled() and not replay_env()["PYTEST_ADDOPTS"]:
            ranking = solutions.MutationHistory(
                book.path, source, profile, baseline, evidence, variants, original
            )
        # Include every selected edit. A rejected single may still work in a pair.
        ids = {
            (k, v): fingerprint(e.path, e.start, e.stop, e.replacement)
            for k, group in variants.items()
            for v, e in group.items()
        }

        def key(proposal):
            return fingerprint(sorted(ids[item] for item in proposal.items()))

        def remember_rejection(proposal, reason):
            try:
                book.record(key(proposal), reason)
            except sqlite3.Error:
                pass

        return lambda p: known.get(key(p)), remember_rejection

    from modai.quality.strategies import family

    def strategy(pair):
        key, value = pair
        h = variants[key][value]
        lines = original[h.path].splitlines(True)
        return family(
            b"".join(lines[h.start : h.stop]).decode(errors="replace"),
            h.replacement.decode(errors="replace"),
        )

    data = search(
        variants,
        assess,
        budget,
        memory=memory,
        strategy=strategy if mode == "mutation" else None,
        prefer=lambda pair: ranking is not None and pair == ranking.preferred,
    )
    if mode == "mutation":
        for row in data["trials"]:
            row["strategies"] = sorted(
                {strategy(item) for item in row["selection"].items()}
            )
    data["granularity"] = mode
    if trace:
        data["trace"] = trace
    runs.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="search-", dir=runs))
    data.update(base=baseline["base_commit"], report=str(folder / "search.json"))
    if data["passed"] and patch:
        replace_bytes(folder / "changes.patch", patch, 0o600)
        data["patch"] = str(folder / "changes.patch")
    if ranking:
        data["solution_memory"] = ranking.finish(data, proofs)
    secure_atomic_text(folder / "search.json", json.dumps(data, indent=2))
    return data


def regression(source, runs, key, profile):
    folder, state = load_run(source, runs, key)
    probes = state.get("probes")
    patch = folder / "changes.patch"
    if (
        state.get("parent_job")
        or not probes
        or state.get("status") != "completed"
        or state["verification"]["verdict"] != "PASS"
        or patch.resolve() != patch
        or not patch.is_file()
    ):
        raise ValueError(
            "Need a completed isolated acceptance run with a verified patch"
        )
    _, symbol = validate_target(source, probes["target"], profile)
    name = probes["target"].rsplit(":", 1)[0]
    failed = state["initial_acceptance"]["details"]["failures"]
    cases = [
        (c["args"], c["expected"])
        for c in probes["cases"]
        if any(
            all(f.get(k) == c[k] for k in ("args", "expected", "source"))
            for f in failed
        )
    ]
    if not cases or not all(
        isinstance(a, list) and literal(a) and literal(v) for a, v in cases
    ):
        raise ValueError("No reproducible literal acceptance failures")
    body = f"""# Copy this file to the project root after reviewing it.
import json
from pathlib import Path
import runpy

target = runpy.run_path(str(Path(__file__).parent / {name!r}))[{symbol!r}]
"""
    for i, (args, value) in enumerate(cases[:16]):
        body += f"\n\ndef test_regression_{i}():\n    assert json.dumps(target(*{args!r})) == json.dumps({value!r})\n"
    filename = "test_modai_regression.py"
    evidence = []
    for apply in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            root = fresh(source, tmp, state, profile)
            if apply:
                git(root, "apply", "--index", str(patch))
            if (
                (root / filename).exists()
                or (root / filename).is_symlink()
                or snapshot(root, profile) != state["test_baseline"]
            ):
                raise ValueError("Test collision or changed protected files")
            secure_atomic_text(root / filename, body)
            evidence.append(suite(root, filename))
    red, green = evidence
    if (
        not red
        or not green
        or len(red.failed) != len(cases[:16])
        or green.failed
        or red.failed != green.passed
    ):
        raise ValueError("Generated tests did not reproduce red then green")
    secure_atomic_text(folder / filename, body)
    return dict(
        tests=len(red.failed), before="FAIL", after="PASS", file=str(folder / filename)
    )
