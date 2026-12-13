"""Opt-in stop condition for one precisely scoped Python contract."""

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
