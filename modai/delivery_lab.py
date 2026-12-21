"""Recheck one or more local MODAI deliveries against a separately sealed pytest suite.

For trusted projects only. A fresh Git clone is isolation from user edits, not a sandbox.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET


def require(condition, diagnostic):
    if not condition:
        raise ValueError(diagnostic)


def read(path, limit=2 << 20):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= limit, "Invalid lab input")
    return path.read_bytes()


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def command(root, args, deadline, *, data=b"", check=True):
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "SYSTEMROOT", "TMPDIR") if k in os.environ}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
               GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    with tempfile.TemporaryFile() as log:
        require(time.monotonic() < deadline, "Lab deadline exceeded")
        with subprocess.Popen(args, cwd=root, env=env, stdin=subprocess.PIPE, stdout=log,
                              stderr=subprocess.STDOUT, start_new_session=True) as child:
            try:
                child.communicate(input=data, timeout=max(0.01, deadline - time.monotonic()))
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                if os.name == "posix":
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    child.kill()
                child.wait()
                raise
        require(not check or child.returncode == 0, "Lab Git operation failed")
        log.seek(0)
        return child.returncode, log.read(128 << 10)


def suite(root, name, deadline, python, test=None):
    xml = root.parent / (name + ".xml")
    args = [python, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short", "--junitxml", str(xml)]
    if test:
        args += ["-c", os.devnull, str(test)]
    code, _ = command(root, args, deadline, check=False)
    require(xml.is_file(), "Missing pytest receipt")
    rows = ET.fromstring(read(xml, 16 << 20)).findall(".//testcase")
    failed = sum(r.find("failure") is not None for r in rows)
    errors = sum(r.find("error") is not None for r in rows)
    skipped = sum(r.find("skipped") is not None for r in rows)
    require(rows and code in (0, 1, 2), "Empty or interrupted suite")
    return dict(exit=code, passed=len(rows) - failed - errors - skipped, failed=failed, errors=errors,
                skipped=skipped, green=code == 0 and not (failed or errors or skipped))


def check_run(project, state_path, sealed, timeout, targets=None, python=sys.executable):
    """Baseline, independent clean apply, complete project suite, then previously hidden tests."""
    start = time.monotonic()
    deadline = start + timeout
    state = json.loads(read(state_path))
    base = state["base_commit"]
    require(re.fullmatch("[0-9a-f]{40,64}", base) and state["workspace"] == str(project), "Wrong project or base")
    require(state["status"] == "completed" and state["verification"]["verdict"] == "PASS"
            and state["delivery"]["verdict"] == "PASS" and state["delivery"]["base_commit"] == base,
            "Not a delivered run")
    allowed = set(targets or state.get("compact_targets", []))
    require(allowed and len(allowed) <= 32 and allowed == set(state["changed_paths"]), "Unexpected change set")
    for name in allowed:
        require(re.fullmatch(r"(?:[a-zA-Z][\w-]*/)*(?:[a-zA-Z][\w-]*|__init__)\.py", name)
                and name not in state["test_baseline"] and "tests" not in name.split("/")
                and not Path(name).name.startswith("test_"), "Expected source-only edits")
    patch = read(state_path.parent / "changes.patch", 1 << 20)
    require(checksum(patch) == state["delivery"]["sha256"], "Patch digest mismatch")
    with tempfile.TemporaryDirectory(prefix="modai-independent-") as directory:
        tmp = Path(directory).resolve()

        def git(root, *args, data=b""):
            return command(root, ["git", *args], deadline, data=data)[1]

        def clone(name):
            git(tmp, "clone", "--quiet", "--no-local", "--no-checkout", str(project), name)
            root = tmp / name
            git(root, "checkout", "--quiet", "--detach", base)
            require(git(root, "rev-parse", "HEAD").decode().strip() == base, "Wrong baseline")
            return root

        before = suite(clone("baseline"), "before", deadline, python)
        require(before["exit"] in (1, 2) and before["errors"] + before["failed"], "Baseline did not reproduce")
        root = clone("candidate")
        git(root, "apply", "--index", "--check", "-", data=patch)
        git(root, "apply", "--index", "-", data=patch)
        changed = git(root, "diff", "--cached", "--name-only", "--no-renames", "-z").decode().split("\0")[:-1]
        require(set(changed) == allowed and len(changed) == len(allowed), "Patch outside requested targets")
        sources = {f: checksum(read(root / f)) for f in changed}
        require(all((root / f).resolve().is_relative_to(root) for f in changed), "Invalid target")
        after = suite(root, "after", deadline, python)
        git(root, "diff", "--exit-code")
        # The agent and project suite never receive this file. A third copy
        # prevents caches or generated files left by project tests influencing it.
        independent = clone("independent")
        git(independent, "apply", "--index", "-", data=patch)
        external = tmp / "test_acceptance.py"
        external.write_bytes(sealed)
        held = suite(independent, "acceptance", deadline, python, external)
        git(independent, "diff", "--exit-code")
        require(read(external) == sealed and all(checksum(read(repo / f)) == digest
                for repo in (root, independent) for f, digest in sources.items()), "Evidence changed during testing")
        return dict(base=base, patch_sha256=checksum(patch), files=sorted(changed), baseline=before, project=after,
                    acceptance=held, false_positive=not (after["green"] and held["green"]),
                    verdict="PASS" if after["green"] and held["green"] else "FAIL",
                    seconds=round(time.monotonic() - start, 3))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="modai lab verify", description=__doc__)
    parser.add_argument("--python", default=sys.executable, help="Absolute path to a trusted project test interpreter")
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--state", required=True, action="append", type=Path)
    parser.add_argument("--target", action="append", help="Repeat for non-Compact Python deliveries")
    parser.add_argument("--holdout", required=True, type=Path)
    parser.add_argument("--sha256", required=True, help="Digest of the acceptance file fixed before generation")
    parser.add_argument("--timeout", default=300, type=int, help="Seconds per run")
    parser.add_argument("--trust-project-commands", action="store_true", required=True)
    args = parser.parse_args(argv)
    project = args.project.resolve()
    try:
        require(Path(args.python).is_absolute() and Path(args.python).is_file(), "Invalid interpreter")
        require(1 <= args.timeout <= 3600 and len(args.state) <= 32, "Invalid lab limits")
        require(not args.holdout.resolve().is_relative_to(project), "Keep holdout outside project")
        sealed = read(args.holdout)
        require(checksum(sealed) == args.sha256, "Holdout digest mismatch")
        runs = [check_run(project, path, sealed, args.timeout, args.target, args.python) for path in args.state]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ET.ParseError, subprocess.TimeoutExpired) as exc:
        print(json.dumps(dict(verdict="INCOMPLETE", reason=str(exc) if type(exc) is ValueError
                              else type(exc).__name__)))
        return 2
    ok = all(r["verdict"] == "PASS" for r in runs)
    print(json.dumps(dict(verdict="PASS" if ok else "FAIL", holdout_sha256=args.sha256, runs=runs), indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
