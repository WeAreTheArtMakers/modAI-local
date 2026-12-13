"""Run a timed, serial local coding soak against a frozen MODAI checkout."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modai.orchestration.durable import git, isolated_copy
from modai.orchestration.scheduler import mac_resource_snapshot
from modai.orchestration.telemetry import sample
from modai.security import secure_atomic_text


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def exercise(index):
    width = index % 5 + 1
    price = index + 11
    code = f"def total(items):\n    return sum(items[:{width}])\n"
    tests = (
        "from prices import total\n"
        "def test_empty(): assert total([]) == 0\n"
        f"def test_discount(): assert total({[price]*width + [-3]!r}) == {width*price-3}\n"
    )
    return code, tests


def trial(app, folder, model, index, timeout):
    project = folder / "project"
    project.mkdir(parents=True)
    code, tests = exercise(index)
    (project / "prices.py").write_text(code)
    (project / "test_prices.py").write_text(tests)
    git(project, "init", "-q")
    git(project, "add", ".")
    git(
        project,
        "-c",
        "user.name=Lab",
        "-c",
        "user.email=lab@example.invalid",
        "commit",
        "-qm",
        "fixture",
    )
    args = [
        sys.executable,
        "-u",
        str(app / "orchestrator.py"),
        "--workspace",
        str(project),
        "--model",
        model,
        "--auto-mode",
        "--low-memory",
        "--num-ctx",
        "6144",
        "--mode",
        "solo",
        "--max-hours",
        "0.2",
        "--cycles",
        "2",
        "--allow-write",
        "--trust-project-commands",
        "--acceptance",
        "prices.py:total",
        "--oracle",
        "sum",
        "Fix prices.py total to sum every item including negative discounts. Preserve the tests and verify.",
    ]
    runs = app / "memory/runs"
    before = set(runs.glob("*/state.json"))
    with (folder / "cli.log").open("wb") as log:
        proc = subprocess.Popen(
            args,
            cwd=project,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            proc.wait(timeout=timeout)
        except BaseException:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGINT)
                try:
                    proc.wait(timeout=25)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
            raise
    paths = set(runs.glob("*/state.json")) - before
    if len(paths) != 1:
        return dict(passed=False, reason="missing run", code=proc.returncode)
    path = paths.pop()
    state = json.loads(path.read_text(encoding="utf-8"))
    patch = path.parent / "changes.patch"
    result = dict(
        passed=False,
        status=state["status"],
        code=proc.returncode,
        local_tokens=state["usage"]["local_tokens"],
        cloud_tokens=state["usage"]["cloud_tokens"],
        model=state["model"],
        source_clean=not git(project, "status", "--porcelain").strip(),
    )
    if (
        proc.returncode
        or not result["source_clean"]
        or result["cloud_tokens"]
        or result["model"] != model
        or not patch.is_file()
        or state["verification"].get("verdict") != "PASS"
    ):
        return result
    root = isolated_copy(project, folder, {})
    git(root, "apply", "--index", str(patch))
    if git(root, "diff", "--cached", "--name-only").decode().splitlines() != [
        "prices.py"
    ]:
        return result
    with (root / "test_hidden.py").open("x") as f:
        f.write(
            "from prices import total\ndef test_hidden():\n"
            "    for n in (2, 9, 35, 500):\n"
            f"        items = [(i*17+{index})%23-10 for i in range(n)]\n"
            "        assert total(items) == sum(items)\n"
        )
    test = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "import sys,pytest;sys.path.insert(0,'.');sys.exit(pytest.main(['-q']))",
        ],
        cwd=root,
        capture_output=True,
        timeout=60,
    )
    result.update(passed=test.returncode == 0, replay=test.returncode)
    return result


def run(app, out, model, seconds, interval, *, previous=None):
    clock = time.monotonic
    started = clock()
    data = dict(
        started=now(),
        model=model,
        revision=git(app, "rev-parse", "HEAD").decode().strip(),
        duration_target=seconds,
        interval=interval,
        trials=[],
        status="running",
    )

    target = started
    if previous is not None:
        if data["revision"] != previous["revision"] or previous["model"] != model:
            raise ValueError("Frozen app or model changed")
        data = previous
        data.setdefault("recoveries", []).append(
            dict(at=now(), last_heartbeat=data["updated"])
        )
        data["status"] = "running"
        # Exclude time since the last durable heartbeat. Never count downtime as testing.
        started -= data["elapsed"]
        trials = data["trials"]
        if (out / f"trial-{len(trials):03d}").exists():
            trials.append(
                dict(
                    index=len(trials),
                    started=now(),
                    resources=sample(mac_resource_snapshot()),
                    passed=False,
                    reason="interrupted before durable result",
                    seconds=0,
                )
            )
        if trials:
            idle = (
                datetime.fromisoformat(data["updated"])
                - datetime.fromisoformat(trials[-1]["started"])
            ).total_seconds()
            target = clock() + max(15, interval - max(0, idle))

    def save():
        data.update(
            elapsed=round(clock() - started, 2),
            updated=now(),
            passed=sum(x.get("passed", False) for x in data["trials"]),
        )
        secure_atomic_text(out / "report.json", json.dumps(data, indent=2))

    save()
    try:
        while clock() < started + seconds:
            left = started + seconds - clock()
            if clock() < target or left < 60:
                time.sleep(
                    max(
                        0, min(60, left, target - clock() if clock() < target else left)
                    )
                )
                save()
                continue
            n = len(data["trials"])
            t = clock()
            row = dict(
                index=n, started=now(), resources=sample(mac_resource_snapshot())
            )
            try:
                if row["resources"]["thermal"] == "critical":
                    row.update(passed=False, reason="thermal")
                else:
                    row.update(
                        trial(app, out / f"trial-{n:03d}", model, n, min(900, left))
                    )
            except (
                OSError,
                ValueError,
                RuntimeError,
                subprocess.SubprocessError,
                KeyError,
            ) as exc:
                row.update(passed=False, reason=type(exc).__name__)
            row["seconds"] = round(clock() - t, 2)
            data["trials"].append(row)
            save()
            print(
                now(),
                n,
                row.get("passed"),
                row.get("reason", row.get("status")),
                flush=True,
            )
            target = max(t + interval, clock() + 15)
        data["status"] = "finished"
    finally:
        if data["status"] == "running":
            data["status"] = "interrupted"
        save()


def supervise(out, pid, model):
    import fcntl

    if pid < 2:
        raise ValueError("Expected an active process ID")
    with (out / "supervisor.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = out / "report.json"
        initial = json.loads(path.read_text(encoding='utf-8'))
        if initial["model"] != model or not 0 < initial["duration_target"] <= 86400:
            raise ValueError("Invalid endurance identity")
        if not 60 <= initial["interval"] <= 3600:
            raise ValueError("Invalid interval")
        print(now(), "Monitoring existing endurance worker", pid, flush=True)
        while True:
            state = json.loads(path.read_text(encoding='utf-8'))
            if state["status"] == "finished" or (out / "stop-supervisor").exists():
                return
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(10)
        # A final atomic save can race the process exit.
        state = json.loads(path.read_text(encoding='utf-8'))
        if state["status"] == "finished" or (out / "stop-supervisor").exists():
            return
        for key in ("started", "model", "duration_target", "revision", "interval"):
            if initial[key] != state[key]:
                raise ValueError("Unexpected report replacement")
        print(now(), "Resuming from durable heartbeat", state["updated"], flush=True)
        run(
            out / "app",
            out,
            model,
            state["duration_target"],
            state["interval"],
            previous=state,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--hours", type=float, default=8)
    parser.add_argument("--interval", type=int, default=600)
    parser.add_argument("--model", default="lmstudio:google/gemma-4-e2b")
    parser.add_argument(
        "--supervise-pid", type=int, help="Monitor and recover one existing worker"
    )
    args = parser.parse_args()
    if (
        not 0.1 <= args.hours <= 24
        or not 60 <= args.interval <= 3600
        or not args.model.startswith("lmstudio:")
    ):
        parser.error(
            "Expected 0.1–24 hours, 60–3600 second spacing and a local LM Studio model"
        )
    out = args.output.resolve()
    if args.supervise_pid is not None:
        supervise(out, args.supervise_pid, args.model)
        sys.exit(0)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1]
    git(
        source,
        "clone",
        "--quiet",
        "--no-local",
        "--depth=1",
        "--",
        str(source),
        str(out / "app"),
    )
    run(out / "app", out, args.model, int(args.hours * 3600), args.interval)
