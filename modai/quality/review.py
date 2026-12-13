"""Find reproducible exceptions using only existing, protected pytest cases."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from modai.core.decisions import test_file
from modai.core.project_history import _notes_path
from modai.quality.review_progress import digest, read_cursor
from modai.orchestration.durable import isolated_copy
from modai.quality.independent import integrity
from modai.quality.project import CheckResult
from modai.quality.pytest_policy import pytest_seconds, replay_env
from modai.security import PRIVACY_PROFILES, redact, sensitive_path


def location(failure):
    line = failure.get("line")
    if not isinstance(line, int) or isinstance(line, bool) or line < 1:
        return {}
    result = {"line": line}
    span = failure.get("columns")
    if (
        isinstance(span, list)
        and len(span) == 2
        and all(isinstance(n, int) and not isinstance(n, bool) for n in span)
        and 0 <= span[0] < span[1] <= 4096
    ):
        result["columns"] = span
    names = failure.get("parameters")
    if (
        isinstance(names, list)
        and 1 <= len(names) <= 12
        and all(
            isinstance(n, str) and n.isidentifier() and len(n) <= 64 and redact(n) == n
            for n in [failure.get("callee"), *names]
        )
    ):
        result.update(callee=failure["callee"], parameters=names)
    return result


def _run(root, baseline, deadline, node="", *, scan=None, warning_site=None):
    limit = min(30 if node else 180, pytest_seconds(deadline))
    nodes = list(node) if isinstance(node, (list, tuple)) else [node] if node else []
    # Keep the control channel UTF-8 even under the alternate locale.
    env = dict(
        replay_env(),
        LC_ALL="C",
        PYTHONCOERCECLOCALE="0",
        PYTHONIOENCODING="utf-8",
        PYTHONUTF8="0",
        PYTHONDONTWRITEBYTECODE="1",
    )
    if node:
        env["PYTEST_ADDOPTS"] = ""
    with tempfile.TemporaryDirectory(prefix="modai-review-") as tmp:
        report = Path(tmp) / "result.json"
        cmd = [
            sys.executable,
            "-B",
            *(["-X", "warn_default_encoding"] if warning_site else []),
            "-X",
            "utf8=0",
            str(Path(__file__).with_name("review_runner.py")),
            str(report),
            str(limit),
        ]
        cmd.extend(nodes)
        # A hard timeout must not leave project subprocesses writing to
        # a checkout that is about to be removed.
        data = json.dumps(dict(protected=list(baseline), scan=scan, warning_site=warning_site)).encode()
        with subprocess.Popen(cmd, cwd=root, env=env, stdin=subprocess.PIPE,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              start_new_session=os.name == "posix") as proc:
            try:
                proc.communicate(data, timeout=limit)
            except BaseException:
                try:
                    if os.name == "posix":
                        os.killpg(proc.pid, signal.SIGKILL)
                    else:
                        proc.kill()
                except ProcessLookupError:
                    pass
                raise
        if (
            proc.returncode not in (0, 1)
            or not report.is_file()
            or report.is_symlink()
            or report.stat().st_size > 8192
        ):
            return None, None
        result = json.loads(report.read_text(encoding="utf-8"))
        if isinstance(result, dict):
            if proc.returncode == 1:
                return result.get("failure"), False
            if nodes and result.get("passed") == nodes:
                return None, True
        return None, None


def _test_id(node, baseline):
    if (
        not isinstance(node, str)
        or len(node) > 320
        or not node.isprintable()
        or node.startswith(("-", "@"))
        or redact(node) != node
    ):
        return False
    path, sep, case = node.partition("::")
    return bool(sep and case and path in baseline and test_file(path) and path.endswith(".py"))


def _scan_config(project, head, baseline, profile):
    if profile not in PRIVACY_PROFILES:
        return None
    try:
        from importlib.metadata import version
        path = _notes_path(project).with_suffix(f".{profile}.scan.json")
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        if path.is_symlink() or path.parent.is_symlink():
            return None
        scope = digest([1, head, baseline, profile, sys.version, sys.executable,
                        version("pytest"), replay_env()["PYTEST_ADDOPTS"]])
        cap = os.getenv("MODAI_REVIEW_MAX_TESTS", "")
        return dict(path=str(path), scope=scope, attempt=uuid4().hex,
                    cap=int(cap) if cap.isdecimal() and len(cap) <= 7 else 0)
    except (OSError, ValueError, ImportError):
        return None


def _warning_site(case):
    if "warning_lines" not in case:
        if case.get("exception") == "EncodingWarning":
            raise ValueError("Missing encoding diagnostic")
        return None
    lines = case["warning_lines"]
    module = case["path"].removesuffix(".py").replace("/", ".")
    if (not all(part.isidentifier() for part in module.split(".")) or not isinstance(lines, list)
            or not 1 <= len(lines) <= 8 or case.get("line") not in lines
            or any(not isinstance(n, int) or isinstance(n, bool) or not 0 < n <= 1_000_000 for n in lines)):
        raise ValueError("Invalid diagnostic scope")
    return module, lines


def _selected(case, baseline):
    nodes = case.get("nodes", [case["node"]])
    if (not isinstance(nodes, list) or not 1 <= len(nodes) <= 3 or case["node"] not in nodes
            or not all(_test_id(n, baseline) for n in nodes) or len(set(nodes)) != len(nodes)):
        raise ValueError("Invalid protected test group")
    return nodes


def _check_candidate(root, baseline, profile, candidate, deadline, record, cancelled):
    """Run one protected control, then independently reproduce the exact failure."""
    name = candidate["path"]
    nodes = _selected(candidate, baseline)

    def trial(site):
        if cancelled() or time.monotonic() >= deadline:
            raise ValueError("Review interrupted")
        with tempfile.TemporaryDirectory(prefix="modai-evidence-") as tmp:
            clone = isolated_copy(root, Path(tmp).resolve(), {})
            outcome = _run(clone, baseline, deadline, nodes, warning_site=site)
            if integrity(clone, baseline).verdict != "PASS":
                raise ValueError("Test baseline changed")
            return outcome

    record("control", "running", "reproduce", **candidate)
    failure, passed = trial(None)
    site = None
    if passed and "warning_lines" in candidate:
        site = _warning_site(candidate)
        record("control", "passed", "strict_encoding", **candidate)
        failure, passed = trial(site)
    if not failure:
        record("strict_encoding" if site else "control", "not_reproduced" if passed else "inconclusive",
               "next_candidate", **candidate)
        return None
    error = failure.get("exception")
    node = failure.get("node")
    path = root / name
    if (node not in nodes or failure.get("path") != name or name in baseline
            or test_file(name) or not path.is_relative_to(root) or path.resolve() != path
            or not path.is_file() or sensitive_path(path, root, profile) or not location(failure)
            or not isinstance(error, str) or not error.isidentifier() or len(error) > 64
            or not 1 <= failure["line"] <= len(path.read_bytes().splitlines())
            or (site and (error != "EncodingWarning" or failure["line"] not in site[1]
                          or failure.get("callee") != "read_text" or "encoding" not in failure.get("parameters", [])))):
        record("attribution", "unrelated", "next_candidate", **candidate)
        return None
    case = dict(node=node, nodes=nodes, path=name, exception=error, **location(failure))
    if site:
        case["warning_lines"] = site[1]
    observed = dict(candidate, node=node, line=case["line"], exception=error)
    record("strict_encoding" if site else "control", "failed", "clean_replay", **observed)
    again, _ = trial(site)
    if again != failure:
        record("clean_replay", "inconsistent", "next_candidate", **observed)
        return None
    record("clean_replay", "confirmed", "propose_edit", **observed)
    return case


def investigate(root, baseline, profile, *, trusted, deadline, record, cancelled):
    """A small independent budget. Never expand a user's test selector or slice."""
    if not trusted:
        raise PermissionError("Investigation requires trusted project commands")
    from modai.quality.review_plan import hypotheses
    if (os.getenv("MODAI_REVIEW_MAX_TESTS") or replay_env()["PYTEST_ADDOPTS"]
            or not baseline or cancelled()):
        return None
    end = time.monotonic() + 45
    if deadline is not None:
        end = min(end, deadline)
    if end <= time.monotonic():
        return None
    for candidate in hypotheses(root, baseline, profile):
        if time.monotonic() >= end or cancelled():
            break
        try:
            case = _check_candidate(root, baseline, profile, candidate, end, record, cancelled)
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            record("trial", "inconclusive", "next_candidate", **candidate)
            continue
        if case:
            return case
    return None


def discover(root, baseline, profile, *, trusted, deadline=None, project=None, progress=None):
    if not trusted:
        raise PermissionError("Repository review requires trusted project commands")
    if not any(test_file(path) and path.endswith(".py") for path in baseline):
        return None
    # Test code runs in a separate clone and cannot accidentally become part of the candidate.
    try:
        with tempfile.TemporaryDirectory(prefix="modai-baseline-") as tmp:
            state = {}
            clone = isolated_copy(root, Path(tmp).resolve(), state)
            scan = _scan_config(project, state["base_commit"], baseline, profile) if project else None
            timed_out = False
            try:
                failure, _ = _run(clone, baseline, deadline, scan=scan)
            except subprocess.TimeoutExpired:
                failure, timed_out = None, True
            if scan and progress is not None:
                saved = read_cursor(scan["path"], scan["scope"])
                # A timeout during collection may leave the prior attempt's
                # file intact. It cannot count as progress on this attempt.
                if saved.get("attempt") == scan["attempt"]:
                    progress.update({k: saved[k] for k in ("start", "done", "total")})
                    progress["partial"] = failure is None and saved["done"] < saved["total"]
                    progress["timed_out"] = timed_out
                elif timed_out:
                    progress.update(partial=True, timed_out=True, start=0, done=0, total=0)
            if not isinstance(failure, dict) or not _test_id(failure.get("node"), baseline):
                return None
            name, line, error = failure["path"], failure["line"], failure["exception"]
            path = root / name
            if (
                name in baseline
                or test_file(name)
                or not path.is_relative_to(root)
                or Path(name).is_absolute()
                or path.resolve() != path
                or path.suffix != ".py"
                or ".git" in path.parts
                or not path.is_file()
                or path.stat().st_size > 512000
                or sensitive_path(path, root, profile)
                or not location(failure)
                or not isinstance(error, str)
                or not error.isidentifier()
                or len(error) > 64
                or integrity(clone, baseline).verdict != "PASS"
            ):
                return None
            if not 1 <= line <= len(path.read_bytes().splitlines()):
                return None
        with tempfile.TemporaryDirectory(prefix="modai-repro-") as tmp:
            fresh = isolated_copy(root, Path(tmp).resolve(), {})
            replay, _ = _run(fresh, baseline, deadline, failure["node"])
            if replay == failure and integrity(fresh, baseline).verdict == "PASS":
                return dict(node=failure["node"], path=name, exception=error, **location(failure))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError):
        return None
    return None


def replay(root, baseline, case, *, trusted, deadline=None):
    node = case.get("node") if isinstance(case, dict) else None
    if trusted and _test_id(node, baseline) and integrity(root, baseline).verdict == "PASS":
        try:
            site = _warning_site(case)
            nodes = _selected(case, baseline)
            failure, passed = _run(root, baseline, deadline, nodes, warning_site=site)
            if passed:
                return CheckResult("pytest_replay", "PASS", [], {"node": node, "nodes": nodes, "locale": "C",
                                   "strict_encoding": bool(site)})
            if (
                isinstance(failure, dict)
                and failure.get("node") in nodes
                and all(failure.get(key) == case.get(key) for key in ("path", "exception"))
                and (not site or (failure.get("line") in site[1] and failure.get("callee") == "read_text"))
                and location(failure)
            ):
                return CheckResult(
                    "pytest_replay", "FAIL", ["Same exception in the selected test"],
                    dict(location(failure), node=failure["node"])
                )
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            pass
    return CheckResult(
        "pytest_replay", "FAIL", ["Original pytest failure did not pass in the same locale"]
    )
