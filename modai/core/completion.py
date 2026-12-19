"""Opt-in stop conditions for focused Python repairs."""

import ast
import re
from typing import NamedTuple

from modai.orchestration.durable import git
from modai.quality.probes import validate_target
from modai.core.checkpoints import digest


def qualified(harness, report):
    if not report or report.verdict != "PASS" or not harness.probes:
        return False
    required = {"pytest", "acceptance", "test_integrity"}
    passed = {c.name for c in report.checks if c.verdict == "PASS"}
    inherited = [c for c in report.checks if c.name == "parent_acceptance"]
    return (
        required <= passed
        and len(inherited) == len(harness.parent_contracts)
        and all(c.verdict == "PASS" for c in inherited)
    )


def stamp(harness):
    root = harness.workspace
    path, _ = validate_target(root, harness.probes["target"], harness.privacy_profile)
    name = path.relative_to(root).as_posix()
    if (
        set(harness.coding_tools.mutated_paths) != {name}
        or not path.is_file()
        or path.stat().st_size > 500000
        or name in harness.coding_tools.protected
    ):
        return None
    # Only the declared target may differ from the inherited index.
    paths = git(root, "diff", "--name-only", "-z").decode().split("\0")[:-1]
    if paths != [name] or git(root, "ls-files", "--others", "--exclude-standard", "-z"):
        return None
    return (
        git(root, "rev-parse", "HEAD").decode().strip(),
        git(root, "write-tree").decode().strip(),
        digest(path.read_bytes()),
    )


def check_twice(harness):
    if harness.session.pending() or harness.session.aborted:
        return None
    before = stamp(harness)
    if before is None or before[:2] != harness.finish_base:
        return None
    for _ in range(2):
        harness._verification_cache = None
        report = harness._verify()
        if not qualified(harness, report) or stamp(harness) != before:
            return None
    if harness.session.pending() or harness.session.aborted:
        return None
    harness.events.emit("contract_complete", repetitions=2)
    return report


def has_printed_actions(text):
    """Detect leading, unevaluated model actions for the post-delivery display only."""
    import json

    for line in text.splitlines():
        line = line.strip()
        if not line or line in {"```json", "```"}:
            continue
        if not line.startswith("{") or len(line) > 8192:
            return False
        try:
            data = json.loads(line)
        except (ValueError, RecursionError):
            return False
        return (isinstance(data, dict) and
                ({"name", "arguments"} <= data.keys() or {"tool", "args"} <= data.keys()))
    return False


class TrialBaseline(NamedTuple):
    target: str
    tests: int
    assertion: str


def failing_assertion(output):
    """Show one bounded public-test expression. Exclude logs, comments and literal strings."""
    for line in output.splitlines():
        if not line.startswith(">") or len(line) > 240:
            continue
        try:
            tree = ast.parse(line[1:].strip())
        except (ValueError, SyntaxError, RecursionError):
            continue
        if len(tree.body) == 1 and isinstance(tree.body[0], ast.Assert):
            expr = tree.body[0].test
            if isinstance(expr, ast.Compare) and not any(
                    isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)) for n in ast.walk(expr)):
                return ast.unparse(expr)[:200]
    return ""


def pytest_summary(check):
    output = check.details.get("output", "").strip().splitlines()
    return {kind: int(n) for n, kind in re.findall(
        r"\b(\d{1,9}) (passed|failed|skipped|xfailed|xpassed|deselected|errors?)\b", output[-1] if output else "")}


def trial_baseline(harness):
    """A narrow, trusted Python comparison can stop generating once the failing test turns green."""
    from modai.quality.test_plan import discover_commands
    from modai.quality.pytest_policy import selection
    from modai.core.work_plan import FILE

    paths = set(FILE.findall(harness.task))
    if (len(paths) != 1 or not re.search(r"\b(?:fix|repair|düzelt\w*|onar\w*)\b", harness.task, re.I)
            or not re.search(r"\b(?:only|just|sadece|yalnızca)\b", harness.task, re.I)
            or not harness.allow_project_commands or harness.coding_tools.protected is None
            or harness.probes or selection() or not harness.coding_tools.policy.capabilities.write):
        return None
    name = paths.pop()
    if (not name.endswith(".py") or name in harness.coding_tools.protected
            or not (harness.workspace / name).is_file()):
        return None
    if [n for n, _ in discover_commands(harness.workspace, full=True)] != ["pytest"]:
        return None
    checks = harness.verifier._command_checks()
    if len(checks) != 1 or checks[0].details.get("exit_code") != 1:
        return None
    output = checks[0].details.get("output", "")
    counts = pytest_summary(checks[0])
    if (set(counts) - {"passed", "failed"} or not counts.get("failed")
            or not re.search(r"(?m)^FAILED .+::", output)):
        return None
    if git(harness.workspace, "status", "--porcelain").strip():
        return None
    return TrialBaseline(name, sum(counts.values()), failing_assertion(output))


def check_trial(harness, baseline):
    """Return a failed check for feedback or a provisional pass for clean replay."""
    if (not baseline or harness.session.pending() or harness.session.aborted or harness.ran_commands
            or set(harness.coding_tools.mutated_paths) != {baseline.target}):
        return None
    path = harness.workspace / baseline.target
    if not path.is_file() or path.is_symlink():
        return None
    before = digest(path.read_bytes())
    harness._verification_cache = None
    report = harness._verify()
    if report.verdict == "FAIL":
        return report
    passed = {c.name for c in report.checks if c.verdict == "PASS"}
    if (report.verdict == "PASS" and {"pytest", "test_integrity"} <= passed
            and all(pytest_summary(c) == {"passed": baseline.tests} for c in report.checks if c.name == "pytest")
            and path.is_file() and not path.is_symlink() and digest(path.read_bytes()) == before
            and not harness.session.pending() and not harness.session.aborted):
        return report
    return None
