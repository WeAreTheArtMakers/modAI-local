"""Find reproducible exceptions using only existing, protected pytest cases."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from modai.core.decisions import test_file
from modai.orchestration.durable import isolated_copy
from modai.quality.independent import integrity
from modai.quality.project import CheckResult
from modai.quality.pytest_policy import pytest_seconds, replay_env
from modai.security import redact, sensitive_path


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


def _run(root, baseline, deadline, node=""):
    limit = min(30 if node else 180, pytest_seconds(deadline))
    # Only vary the default file encoding. Keep the control channel UTF-8.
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
            "-X",
            "utf8=0",
            str(Path(__file__).with_name("review_runner.py")),
            str(report),
            str(limit),
        ]
        if node:
            cmd.append(node)
        proc = subprocess.run(
            cmd,
            cwd=root,
            env=env,
            input=json.dumps(list(baseline)).encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=limit,
        )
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
            if node and result.get("passed") == [node]:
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


def discover(root, baseline, profile, *, trusted, deadline=None):
    if not trusted:
        raise PermissionError("Repository review requires trusted project commands")
    if not any(test_file(path) and path.endswith(".py") for path in baseline):
        return None
    # Test code runs in a separate clone and cannot accidentally become part of the candidate.
    try:
        with tempfile.TemporaryDirectory(prefix="modai-baseline-") as tmp:
            clone = isolated_copy(root, Path(tmp).resolve(), {})
            failure, _ = _run(clone, baseline, deadline)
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
            failure, passed = _run(root, baseline, deadline, node)
            if passed:
                return CheckResult("pytest_replay", "PASS", [], {"node": node, "locale": "C"})
            if (
                isinstance(failure, dict)
                and all(failure.get(key) == case.get(key) for key in ("path", "node", "exception"))
                and location(failure)
            ):
                return CheckResult(
                    "pytest_replay", "FAIL", ["Same exception in the selected test"], location(failure)
                )
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return CheckResult(
        "pytest_replay", "FAIL", ["Original pytest failure did not pass in the same locale"]
    )
