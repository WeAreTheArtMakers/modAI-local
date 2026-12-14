"""One-shot macOS GUI-domain jobs. No shell, inherited credentials or login agent."""

import json
import os
import plistlib
import subprocess
import sys
import time
import uuid
from pathlib import Path

from modai.security import secure_atomic_text

APP = Path(__file__).resolve().parents[2]


def validate_options(args, defaults):
    allowed = set(
        """workspace background task advisors overnight resume_automatically finish_on_pass auto_mode allow_write trust_project_commands
        no_internet no_color language mode low_memory model gguf auto_model fallback_model
        context_size max_hours cycles oracle acceptance independent_review counterexamples
        queue_run resume dynamic_load dynamic_context adaptive_resources long_memory
        protect_tests isolate verbose model_timeout_seconds model_max_output_tokens
        max_total_tokens no_visual_review""".split()
    )
    unexpected = [
        key
        for key, value in vars(args).items()
        if key not in allowed and value != getattr(defaults, key)
    ]
    if unexpected or not args.auto_mode or not args.allow_write or not args.workspace:
        raise ValueError(
            "Background requires --auto-mode --allow-write in a project. Unsupported options: "
            + ", ".join(unexpected)
        )
    if args.max_hours is not None and not 0.1 <= args.max_hours <= 168:
        raise ValueError("Expected --max-hours in 0.1–168")


def domain():
    return f"gui/{os.getuid()}"


def save(folder, state):
    secure_atomic_text(folder / "status.json", json.dumps(state))


def submit(base, workspace, argv):
    if sys.platform != "darwin":
        raise ValueError("--background requires a logged-in macOS session")
    if base.is_symlink():
        raise ValueError("Invalid jobs directory")
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = base.resolve() / uuid.uuid4().hex
    folder.mkdir(mode=0o700)
    label = "local.modai.task." + folder.name
    state = dict(
        id=folder.name,
        workspace=str(workspace),
        status="queued",
        created=int(time.time()),
        log=str(folder / "job.log"),
    )
    save(folder, state)
    secure_atomic_text(folder / "args.json", json.dumps(argv))
    secure_atomic_text(folder / "job.log", "")
    job = dict(
        Label=label,
        RunAtLoad=True,
        KeepAlive=False,
        WorkingDirectory=str(APP),
        ProgramArguments=[
            "/usr/bin/caffeinate",
            "-i",
            sys.executable,
            "-u",
            "-m",
            __name__,
            str(folder),
        ],
        StandardOutPath=state["log"],
        StandardErrorPath=state["log"],
        EnvironmentVariables={
            "HOME": str(Path.home()),
            "PATH": f"{Path.home()}/.lmstudio/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        },
    )
    path = folder / "task.plist"
    secure_atomic_text(path, plistlib.dumps(job).decode())
    result = subprocess.run(
        ["/bin/launchctl", "bootstrap", domain(), str(path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode:
        (folder / "args.json").unlink(missing_ok=True)
        save(folder, dict(state, status="launch_failed"))
        raise RuntimeError(result.stderr[:500])
    return state


def jobs(base, workspace):
    rows = []
    for folder in base.glob("?" * 32):
        file = folder / "status.json"
        if not file.is_file() or file.resolve() != file:
            continue
        row = json.loads(file.read_text(encoding="utf-8"))
        if row["workspace"] != str(workspace):
            continue
        if sys.platform == "darwin":
            target = domain() + "/local.modai.task." + folder.name
            if row["status"] in {"queued", "running"}:
                info = subprocess.run(
                    ["/bin/launchctl", "print", target],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if info.returncode or "state = not running" in info.stdout:
                    row = json.loads(file.read_text(encoding="utf-8"))
                    if row["status"] in {"queued", "running"}:
                        row["status"] = "interrupted"
            elif (
                row["status"] in {"completed", "needs_attention"}
                and time.time() - row["finished"] > 10
                and (folder / "task.plist").exists()
            ):
                if not subprocess.run(
                    ["/bin/launchctl", "bootout", target],
                    capture_output=True,
                    timeout=10,
                ).returncode:
                    (folder / "task.plist").unlink()
        rows.append(row)
    return sorted(rows, key=lambda r: r["created"], reverse=True)


def worker(folder):
    import orchestrator

    path = folder / "args.json"
    argv = json.loads(path.read_text(encoding="utf-8"))
    path.unlink()
    state = json.loads((folder / "status.json").read_text(encoding="utf-8"))
    state.update(status="running", started=int(time.time()))
    save(folder, state)

    def started(run_id):
        state.update(run_id=run_id)
        save(folder, state)

    code = 1
    try:
        code = orchestrator.main(argv, on_run=started)
        return code
    finally:
        save(
            folder,
            dict(
                state,
                status="completed" if code == 0 else "needs_attention",
                exit_code=code,
                finished=int(time.time()),
            ),
        )


if __name__ == "__main__":
    sys.exit(worker(Path(sys.argv[1])))
