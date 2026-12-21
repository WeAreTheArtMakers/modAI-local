"""Independent replay of pinned historical Python defects with a local Auto Mode writer."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
import tempfile
import time
from typing import NamedTuple

from modai import __version__
from modai.models.llamacpp import identifier
from modai.core.project_history import _delivered, _test_verdict
from modai.security import secure_atomic_text
from modai.orchestration.scheduler import mac_resource_snapshot, memory_pressure
from modai.orchestration.telemetry import host_overload, sample

ROOT = Path(__file__).resolve().parents[1]


class Case(NamedTuple):
    commit: str
    tree: str
    path: str
    current: str
    previous: str
    tests: int
    prompt: str
    holdout: str


# Only the prompt and a history-free broken tree reach the writer. Holdouts
# are separate from both the project's tests and the agent's memory.
CASES = {
    "inflection": Case(
        "f06593039c0675f8c44b7981ffe0d707062e29ae", "bc59f11bb78c5ba516f0f61b1f504c47731b39ed",
        "inflection/__init__.py", "string[:1].lower()", "string[0].lower()", 470,
        "An empty string should stay empty when converting words to camel case with a lowercase first letter.",
        """from inflection import camelize
pairs = [("", ""), ("Box", "box"), ("A", "a"), ("red_ball", "redBall"),
         ("two_more_words", "twoMoreWords"), ("Ångström", "ångström")]
for value, expected in pairs:
    assert camelize(value, False) == expected
assert camelize("red_ball") == "RedBall"
"""),
    "boltons": Case(
        "5df26592c29b9561d122640868ba0522cbc1e20d", "13cc854dd780149293f2de23808b58b404acd026",
        "boltons/strutils.py", "return sep.join(ret_list)", "return ' '.join(ret_list)", 471,
        "Respect a custom separator when joining arguments. Keep quoted items and the default spacing intact.",
        """from boltons.strutils import args2sh
assert args2sh([]) == ""
assert args2sh(["a", "b"]) == "a b"
assert args2sh(["a", "b"], "") == "ab"
assert args2sh(["a b", "", "c"], " | ") == "'a b' | '' | c"
for sep in ("/", "🟣", " + "):
    assert args2sh(["a", "b", "c"], sep) == sep.join(["a","b","c"])
"""),
}


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    return sp.check_output(["git", "-c", "core.hooksPath=/dev/null", "-c", "advice.detachedHead=false",
                            "-c", "init.defaultBranch=main",
                            "-c", "commit.gpgsign=false", "-c", "user.name=MODAI",
                            "-c", "user.email=lab@example.invalid", *args], cwd=root, env=env, timeout=60).decode().strip()


def fixture(repo, dest, case):
    """Export just the regression commit. Never write to the supplied repository."""
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tmp = Path(tmp)
        git(tmp, "clone", "-q", "--no-local", "--no-checkout", "--template=", str(repo), "ref")
        ref = tmp / "ref"
        git(ref, "checkout", "-q", "--detach", case.commit)
        path = ref / case.path
        text = path.read_text()
        if text.count(case.current) != 1 or case.previous not in git(ref, "show", "HEAD^:" + case.path):
            raise ValueError("Historical edit site changed")
        path.write_text(text.replace(case.current, case.previous))
        git(ref, "add", "--", case.path)
        if git(ref, "write-tree") != case.tree:
            raise ValueError("Unexpected fixture tree")
        git(ref, "commit", "-qm", "Reproduce historical regression")
        git(tmp, "clone", "-q", "--no-local", "--depth=1", "--template=", str(ref), str(dest))
    git(dest, "remote", "remove", "origin")
    if git(dest, "rev-parse", "HEAD^{tree}") != case.tree or git(dest, "status", "--porcelain"):
        raise ValueError("Dirty fixture")


def suite(root, env, total, *, broken=False):
    result = sp.run([sys.executable, "-B", "-m", "pytest", "-q", "--tb=no"], cwd=root, env=env,
                    stdout=sp.PIPE, stderr=sp.STDOUT, timeout=240, text=True)
    summary = result.stdout.rstrip().splitlines()[-1:] or [""]
    counts = {k: int(n) for n, k in re.findall(
        r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed|deselected)\b", summary[0])}
    expected = {"passed": total - 1, "failed": 1} if broken else {"passed": total}
    if result.returncode != int(broken) or counts != expected:
        raise ValueError("Unexpected pytest result: " + summary[0][:180])
    return counts


def verify(source, run, state, case, env, base):
    delivery = state.get("delivery") or {}
    if (state.get("status") != "completed" or not state.get("isolated") or not state.get("offline")
            or not state.get("auto_mode") or state.get("probe_inputs") or state.get("cloud_allowed")
            or state.get("usage", {}).get("cloud_tokens") != 0 or state.get("base_commit") != base
            or not _test_verdict(state.get("verification"), True) or not _test_verdict(delivery, True)
            or delivery.get("pytest_timed_out") or not _delivered(state, run)):
        raise ValueError("Incomplete offline delivery")
    patch = run / "changes.patch"
    with tempfile.TemporaryDirectory(dir=source.parent) as tmp:
        clean = Path(tmp) / "proof"
        git(source, "clone", "-q", "--no-local", "--depth=1", "--template=", str(source), str(clean))
        if git(clean, "rev-parse", "HEAD") != base:
            raise ValueError("Revision changed")
        git(clean, "apply", "--index", str(patch))
        if git(clean, "diff", "--cached", "--no-renames", "--name-only", "HEAD") != case.path:
            raise ValueError("Unexpected patch scope")
        tree = git(clean, "write-tree")
        result = suite(clean, env, case.tests)
        proof = sp.run([sys.executable, "-I", "-B", "-c",
                        "import sys; sys.path.insert(0, '.')\n" + case.holdout + "\nprint('holdout-ok')"],
                       cwd=clean, env=env, capture_output=True, text=True, timeout=20)
        if proof.returncode or proof.stdout.strip() != "holdout-ok":
            raise ValueError("Independent examples failed")
        if (git(clean, "write-tree") != tree or git(clean, "diff", "--name-only")
                or git(clean, "rev-parse", "HEAD") != base or not _delivered(state, run)
                or git(source, "rev-parse", "HEAD") != base or git(source, "status", "--porcelain")):
            raise ValueError("Evidence changed during replay")
        return dict(tests=result, holdouts=7, sha256=delivery["sha256"])


# Use the real CLI entry point with a fresh settings object and an experiment-only run store.
_CHILD = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import orchestrator as app
from config import Settings
app.MEMORY = Path(sys.argv[2])
app.RUNS = app.MEMORY / "runs"
app.load_settings = lambda: Settings(workspace=str(Path.cwd()), harness_max_turns=8, visual_review=False)
raise SystemExit(app.main(sys.argv[3:]))
"""


def wait_for_capacity(timeout=180, *, clock=time.monotonic, sleep=time.sleep):
    start = clock()
    while host_overload():
        left = timeout - (clock() - start)
        if left <= 0:
            raise ValueError("Host still busy. No new model was loaded.")
        sleep(min(10, left))
    return round(clock() - start, 3)


def warm_file(path, *, probe=mac_resource_snapshot, thermal=sample, clock=time.monotonic):
    """Request file-backed pages gradually. Never pin weights or change the model."""
    if sys.platform != "darwin":
        raise ValueError("--warm-file needs macOS pressure measurements")
    start = clock()
    wait_for_capacity()
    stride = os.sysconf("SC_PAGESIZE")
    block = 64 << 20
    with path.open("rb") as stream:
        fd = stream.fileno()
        initial = os.fstat(fd)
        for n, offset in enumerate(range(0, initial.st_size, block)):
            # Each swap sample spans a second. Stop instead of faulting the
            # next 64 MiB if the machine can no longer spare that capacity.
            if clock() - start >= 390 or host_overload():
                raise ValueError("File warm-up stopped at the time or host load limit")
            snap = probe(sample_swap=True)
            if (memory_pressure(snap) or (snap.free_percent or 0) < 25
                    or snap.swapout_pages_per_second is None or snap.swapout_pages_per_second >= 128
                    or (n % 8 == 0 and thermal(snap)["thermal"] in ("serious", "critical"))):
                raise ValueError("File warm-up stopped before model launch due to resource pressure")
            # A single-byte pread does not retain a second copy of the model
            # or risk a mapped-file fault when a download is still changing.
            for page in range(offset, min(offset + block, initial.st_size), stride):
                if not os.pread(fd, 1, page):
                    raise ValueError("GGUF changed during warm-up")
        end = path.stat()
        if not os.path.samestat(initial, end) or (initial.st_size, initial.st_mtime_ns) != (end.st_size, end.st_mtime_ns):
            raise ValueError("GGUF changed during warm-up")
    return round(clock() - start, 3)


def retry_delivery(source, run, out, env, phase):
    """Retry only the pinned clean replay once. Keep the original phase log."""
    wait = wait_for_capacity()
    start = time.monotonic()
    with (out / (phase + "-delivery.log")).open("x") as log:
        result = sp.run([sys.executable, "-I", "-u", "-c", _CHILD, str(ROOT), str(run.parent.parent),
                         "--workspace", str(source), "--recover-delivery", run.name,
                         "--trust-project-commands", "--max-hours", "0.1", "--no-internet"],
                        cwd=source, env=env, stdout=log, stderr=sp.STDOUT, timeout=380)
    return result.returncode, wait, round(time.monotonic() - start, 3)


def run_trial(source, out, case, model, env, phase, ctx):
    base = git(source, "rev-parse", "HEAD")
    records = out / ("control" if phase == "control" else "learning")
    prior = set(records.glob("runs/*/state.json"))
    args = ["--workspace", str(source), "--gguf", str(model), "--auto-mode", "--discover",
            "--allow-write", "--trust-project-commands", "--no-internet", "--local-first", "--low-memory",
            "--num-ctx", str(ctx), "--cycles", "2", "--mode", "solo", "--max-hours", "0.15",
            "--model-max-output", "256", "--model-timeout", "125", "--language", "en",
            "--no-color", "--resume-automatically"]
    if phase == "control":
        args.append("--no-project-memory")
    row = dict(phase=phase, base=base, verified=False)
    wait_start = time.monotonic()
    try:
        row["wait_seconds"] = wait_for_capacity()
    except ValueError as exc:
        return dict(row, wait_seconds=round(time.monotonic() - wait_start, 3),
                    status="blocked", calls=0, tokens=0, seconds=0, error=str(exc))
    start = time.monotonic()
    print(f"{phase} · Auto Mode · {model.name}", flush=True)
    with (out / (phase + ".log")).open("x") as log:
        child = sp.Popen([sys.executable, "-I", "-u", "-c", _CHILD, str(ROOT), str(records), *args, case.prompt],
                         cwd=source, env=env, stdout=log, stderr=sp.STDOUT, start_new_session=True)
        try:
            code = child.wait(timeout=600)
        except sp.TimeoutExpired:
            return dict(row, status="timeout", seconds=round(time.monotonic() - start, 3),
                        error="Auto Mode exceeded 600 seconds")
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=10)
                except sp.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=10)
    row.update(seconds=round(time.monotonic() - start, 3), exit=code)
    files = set(records.glob("runs/*/state.json")) - prior
    if len(files) != 1:
        return dict(row, error="Expected one run receipt. Check the phase log.")
    path = files.pop()
    state = json.loads(path.read_bytes())
    if (code and state.get("phase") == "delivery_pending" and state.get("status") == "paused"
            and state.get("delivery_ticket") and state.get("base_commit") == base
            and state.get("verification", {}).get("verdict") == "PASS"):
        try:
            code, wait, elapsed = retry_delivery(source, path.parent, out, env, phase)
        except ValueError:
            return dict(row, status="paused", error="Delivery pending. Host still busy.")
        row.update(initial_exit=row["exit"], exit=code, recovery_wait_seconds=wait,
                   delivery_recovery_seconds=elapsed)
        state = json.loads(path.read_bytes())
        if not code and not state.get("delivery_recovery"):
            return dict(row, error="Missing clean replay receipt")
    recalls = list(state.get("experience_replay", {}).values())
    hits = [v["status"] for v in recalls]
    row["cross_revision"] = any(r.get("cross_revision") and r["status"] == "trial_passed" for r in recalls)
    # After automatic recovery, metrics describe the latest harness invocation.
    # Keep the number of attempted turns, including aborted loads, separately.
    transcript = path.with_name("session.jsonl")
    if transcript.is_file():
        with transcript.open() as events:
            row["turns_started"] = sum(json.loads(line).get("kind") == "model_started" for line in events)
    row.update(status=state.get("status"), calls=state.get("metrics", {}).get("model_calls", 0),
               tokens=state.get("usage", {}).get("local_tokens", 0), recall=hits,
               context=state.get("effective_context"), budget=state.get("stage_budget", []))
    if (code or state.get("model") != identifier(str(model)) or state.get("task") != case.prompt
            or not state.get("discovery") or bool(state.get("no_project_memory")) != (phase == "control")
            or (phase == "control" and (hits or state.get("long_memory")))):
        final = str(state.get("final", "")).partition("\n")[0]
        for reason in ("active swap pressure", "system pressure", "thermal pressure", "measured free memory"):
            if final.startswith(reason):
                return dict(row, error=reason)
        return dict(row, error="No matching successful CLI result")
    start = time.monotonic()
    try:
        proof = verify(source, path.parent, state, case, env, base)
    except (ValueError, sp.SubprocessError) as exc:
        return dict(row, error=str(exc)[:200] if isinstance(exc, ValueError) else "Replay failed")
    row.update(verified=True, independent_seconds=round(time.monotonic()-start, 3), **proof)
    return row


def main(argv):
    if argv[:1] == ["benchmark"]:
        from modai.benchmark import main as benchmark
        return benchmark(argv[1:])
    if argv[:1] == ["insights"]:
        from modai.core.repair_evidence import insights
        return insights(argv[1:])
    if argv[:1] == ["verify"]:
        from modai.delivery_lab import main as verify
        return verify(argv[1:])
    parser = argparse.ArgumentParser(prog="modai lab", description="Replay a historical regression, audit a delivery with verify, or inspect a repair with insights.")
    parser.add_argument("--case", required=True, choices=CASES)
    parser.add_argument("--repo", type=Path, required=True, help="Local full Git clone of the selected upstream")
    parser.add_argument("--gguf", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="New directory outside the repository")
    parser.add_argument("--num-ctx", type=int, choices=(2048, 4096, 8192), default=4096)
    parser.add_argument("--control", action="store_true", help="Also run without project memory on the second revision")
    parser.add_argument("--warm-file", action="store_true", help="Gradually read GGUF pages before the first run (macOS)")
    parser.add_argument("--trust-project-commands", action="store_true", required=True)
    args = parser.parse_args(argv)
    case = CASES[args.case]
    try:
        model = args.gguf.expanduser().resolve()
        identifier(str(model))
        repo, out = args.repo.resolve(strict=True), args.out.resolve()
        if out.is_relative_to(repo) or not repo.is_dir():
            raise ValueError("Use a new output path outside the source repository")
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
        home = out / "home"
        home.mkdir(mode=0o700)
        env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "LANG", "LC_ALL", "MODAI_LLAMA_GPU_LAYERS",
                                          "MODAI_LLAMA_SERVER") if k in os.environ}
        env.update(HOME=str(home), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", MODAI_DELIVERY_WORKERS="1",
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, PYTHONDONTWRITEBYTECODE="1")
        source = out / "project"
        fixture(repo, source, case)
        report = dict(version=__version__, case=args.case, upstream=case.commit, tree=case.tree,
                      model=model.name, context=args.num_ctx, prompt=case.prompt,
                      baseline=suite(source, env, case.tests, broken=True), runs=[])
        path = out / "report.json"
        secure_atomic_text(path, json.dumps(report, indent=2))
        print("Reproduced one failure. Original repository unchanged.", flush=True)
        if args.warm_file:
            print("Requesting GGUF pages in 64 MiB steps with macOS pressure checks.", flush=True)
            started = time.monotonic()
            try:
                report["warm_file_seconds"] = warm_file(model)
            except (ValueError, OSError) as exc:
                report["runs"].append(dict(phase="warm_file", status="blocked", verified=False, calls=0,
                                           tokens=0, seconds=round(time.monotonic() - started, 3),
                                           error=str(exc) if isinstance(exc, ValueError) else "GGUF read failed"))
                secure_atomic_text(path, json.dumps(report, indent=2) + "\n")
                raise
            secure_atomic_text(path, json.dumps(report, indent=2) + "\n")
        for phase in ["learn", "transfer"] + (["control"] if args.control else []):
            if phase == "transfer":
                (source / "MODAI-LAB.md").write_text("# Documentation-only revision\n")
                git(source, "add", "--", "MODAI-LAB.md")
                git(source, "commit", "-qm", "Document the project")
            try:
                row = run_trial(source, out, case, model, env, phase, args.num_ctx)
            except (OSError, ValueError, sp.SubprocessError) as exc:
                row = dict(phase=phase, verified=False, status="error", error=type(exc).__name__)
            report["runs"].append(row)
            secure_atomic_text(path, json.dumps(report, indent=2) + "\n")
            print(json.dumps(row), flush=True)
            if not row["verified"]:
                return 1
        return 0
    except (OSError, ValueError, sp.SubprocessError) as exc:
        print(f"Lab stopped · {exc}", file=sys.stderr)
        return 1
