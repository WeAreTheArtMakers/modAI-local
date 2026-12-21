"""Run one trusted, pinned case at a time. All source inputs live outside the kit."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from prepare import HERE, UPSTREAM, git, receipt


def execute(args, item):
    name = item["name"]
    project = args.work / "cases" / name
    if (project.is_symlink() or git(project, "status", "--porcelain")
            or receipt(project, name) != item):
        raise ValueError(f"Expected the clean pinned tree and sealed tests for {name}")
    envdir = args.work / ("v314" if name == "toolz" else "v312")
    python = str(envdir / "bin/python")
    if name == "boltons":
        python = os.environ.get("BOLTONS_PY", python)
    if not Path(python).is_absolute() or not Path(python).is_file():
        raise ValueError(f"Missing interpreter for {name}")
    folder = args.out / name
    folder.mkdir(mode=0o700)
    cli = [python, "-B", str(args.modai / "orchestrator.py")]
    env = dict(os.environ, HOME=str(args.out / "home"),
               PATH=str(Path(python).parent) + os.pathsep + os.environ["PATH"],
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    flags = ["--trust-project-commands", "--allow-write", "--learn", "--share-repair-strategies"]
    if args.strata_lab:
        flags += ["--strata-lab", str(args.strata_lab), "--checkpoint", str(folder / "slot")]
    if args.mode == "model":
        flags += ["--require-model"]
    trial = subprocess.run([*cli, "--workspace", str(project), "lab", "repair", *flags],
                           cwd=project, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    (folder / "auto.log").write_text(trial.stdout)
    paths = [Path(line[8:].strip()) for line in trial.stdout.splitlines() if line.startswith("PATCH · ")]
    if trial.returncode or len(paths) != 1 or git(project, "status", "--porcelain"):
        return dict(name=name, verdict="INCOMPLETE")
    state = paths[0].parent / "state.json"
    if not state.is_absolute() or state.is_relative_to(project):
        raise ValueError("Expected an isolated delivery")
    check = [*cli, "lab", "benchmark", "--trust-project-commands"]
    if args.mode == "model":
        check += ["--require-model"]
    check += ["--case", name, str(project), str(state), str(HERE / "holdouts" / (name + ".py")),
              item["holdout"], python]
    replay = subprocess.run(check, cwd=project, capture_output=True, text=True, env=env)
    (folder / "benchmark.json").write_text(replay.stdout)
    result = json.loads(replay.stdout)
    if replay.returncode:
        return dict(name=name, verdict=result["verdict"])
    return result["runs"][0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("work", "modai", "out"):
        parser.add_argument(key, type=lambda arg: Path(arg).resolve())
    parser.add_argument("--case", choices=UPSTREAM)
    parser.add_argument("--mode", required=True, choices=["cpu", "model", "auto"])
    parser.add_argument("--strata-lab", type=lambda arg: Path(arg).resolve())
    parser.add_argument("--trust-project-commands", action="store_true", required=True)
    parser.add_argument("--allow-write", action="store_true", required=True)
    args = parser.parse_args()
    if bool(args.strata_lab) != (args.mode != "cpu"):
        parser.error("Supply --strata-lab for model or auto only")
    entries = json.loads((HERE / "manifest.json").read_text())
    if [e["name"] for e in entries] != list(UPSTREAM):
        parser.error("Check the benchmark manifest")
    if args.out.is_relative_to(args.work / "cases"):
        parser.error("Keep results outside the cases")
    args.out.mkdir(mode=0o700)
    (args.out / "home").mkdir(mode=0o700)
    rows = []
    for case in entries:
        if args.case and case["name"] != args.case:
            continue
        row = execute(args, case)
        rows.append(row)
        print(row["name"], row["verdict"], row.get("role", "-"), flush=True)
        (args.out / "summary.json").write_text(json.dumps(rows, indent=2) + "\n")
        if row["verdict"] == "INCOMPLETE":
            return 2
    return int(any(row["verdict"] != "PASS" for row in rows))


if __name__ == "__main__":
    sys.exit(main())
