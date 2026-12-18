"""Which failing checks this run caused: replay the checks on the project as it was before the run.

Observed: after a correct hello.txt, an unrelated index.html in the folder failed the static-site
checks it had always failed. The run was sent to "repair" it, and a 1.5B model tried to overwrite
the user's page. A failure that existed before the run is reported, never made the model's job;
only a failure this run introduced blocks delivery.

Only static-site, browser and Python-quality failures qualify. Never applied when the task is itself a repair ("fix the failing tests": the old failure is the
work), when probes or a reviewed case drive the run, or when the model ran commands that may have
changed files outside the write tools.
"""
from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from modai.quality.project import CheckResult, ProjectVerifier, VerificationReport

REPAIR = re.compile(r"\b(?:fix|repair|debug|failing|fails?|broken|errors?|bugs?|tests?|crash\w*|düzelt\w*|onar\w*|"
                    r"hata\w*|başarısız\w*|bozuk\w*|çalışmıyor)\b", re.I)
SKIP = {".git", "node_modules", ".modai", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache"}
MAX_FILES, MAX_BYTES = 3000, 64_000_000


def _failures(report, root=None, copy=None):
    rows = set()
    for check in report.checks:
        if check.verdict != "FAIL":
            continue
        for error in check.errors or ["(no detail)"]:
            text = str(error)
            if copy is not None:
                text = text.replace(str(copy), str(root))
            rows.add((check.name, text))
    return rows


def applies(harness) -> bool:
    return not (REPAIR.search(harness.task) or getattr(harness, "review_case", None)
                or getattr(harness, "probes", None) or getattr(harness, "ran_commands", False))


# Only deterministic checks that read the files themselves can call a failure "old". A missing requested
# file (artifact_contract) failed before the run too, but it is the work; a project command that could not
# run without permission was never verified; a failing test may be what the task needed. None of those is
# ever reported as an old failure.
SCOPED_CHECKS = {"static_site", "browser_quality", "python_quality"}


def scoped_report(harness, report):
    """(report, failing check names) when every failure also failed before this run, else None."""
    if report.verdict == "PASS" or not applies(harness):
        return None
    originals = dict(harness.coding_tools.originals)
    failing = _failures(report)
    if not failing or not originals or any(value is False for value in originals.values()):
        return None
    contract = getattr(getattr(harness, "contract", None), "files", []) or []
    named = set(originals) | set(contract) | set(getattr(harness.coding_tools, "mutated_paths", ()))
    if any(name not in SCOPED_CHECKS for name, _error in failing):
        return None
    if any(path and path in error for _name, error in failing for path in named):
        return None  # a failure about a file this task wrote or asked for is this task's business
    root = Path(harness.workspace)
    files = [path for path in root.rglob("*")
             if path.is_file() and not SKIP.intersection(path.relative_to(root).parts)]
    if len(files) > MAX_FILES or sum(path.stat().st_size for path in files) > MAX_BYTES:
        return None
    with tempfile.TemporaryDirectory(prefix="modai-before-") as folder:
        copy = Path(folder) / root.name
        shutil.copytree(root, copy, symlinks=True, ignore=shutil.ignore_patterns(*SKIP))
        for name, data in originals.items():
            target = copy / name
            if data is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        from modai.tools.coding import CodingTools
        tools = CodingTools(copy, harness.coding_tools.policy, Path(folder) / "logs",
                            privacy_profile=harness.privacy_profile)
        verifier = ProjectVerifier(copy, harness.task, tools.bash, harness.verifier.write_allowed,
                                   harness.verifier.allow_project_commands, harness.privacy_profile)
        before = verifier.verify(sorted(originals))
        earlier = _failures(before, root, copy)
    if not failing <= earlier:
        return None
    checks = [CheckResult(check.name, "PRE_EXISTING" if check.verdict == "FAIL" else check.verdict, check.errors,
                          {**check.details, "scope": "failed before this run; not changed by it"}
                          if check.verdict == "FAIL" else check.details) for check in report.checks]
    names = sorted({name for name, _error in failing})
    return VerificationReport("PASS", checks, report.sequence, report.changed_paths), names


def note(names) -> str:
    return (" Checks that already failed before this run still fail and were left as they were: "
            + ", ".join(names) + ".")


_READERS = {"ls", "cat", "head", "tail", "wc", "grep", "rg", "find", "pwd", "echo", "tree", "stat", "file", "which",
            "less", "diff"}


def read_only_command(arguments) -> bool:
    """True for a command that only reads: `ls`, `cat`, `git status` …"""
    argv = arguments.get("argv") if isinstance(arguments, dict) else None
    if not argv or not isinstance(argv, list):
        command = str(arguments.get("command", "")) if isinstance(arguments, dict) else ""
        argv = command.split()
    if not argv:
        return True
    head = str(argv[0]).rsplit("/", 1)[-1]
    if head == "git":
        return len(argv) > 1 and argv[1] in {"status", "diff", "log", "show", "branch", "ls-files", "blame"}
    return head in _READERS
