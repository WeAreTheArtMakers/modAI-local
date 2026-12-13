"""Run a bounded, local, cumulative acceptance chain with a hidden final replay."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modai.orchestration.durable import git
from modai.security import secure_atomic_text

ROOT = Path(__file__).resolve().parents[1]
STEPS = [
    (
        "prices",
        "total",
        "items",
        "sum(items[:1])",
        "sum",
        "sum all items, including discounts",
    ),
    (
        "balance",
        "gap",
        "a,b",
        "a-b",
        "gap",
        "return the absolute difference between the two integers",
    ),
    (
        "history",
        "recent",
        "items",
        "items[:]",
        "reverse",
        "return the list in reverse order without modifying the input",
    ),
    (
        "catalog",
        "unique",
        "items",
        "list(items)",
        "unique",
        "remove duplicates preserving first occurrence order",
    ),
]
TESTS = """from prices import total
from balance import gap
from history import recent
from catalog import unique
def test_prices(): assert total([7,2,-1])==8
def test_gap(): assert gap(2,1)==1
def test_recent(): assert recent([])==[]
def test_unique(): assert unique([1,2])==[1,2]
"""
HIDDEN = """from test_store import *
assert total([-90,17,8,50])==-15
assert gap(-53,11)==64
a=[9,2,9,4,2]
assert unique(recent(a))==[2,4,9]
assert a==[9,2,9,4,2]
assert gap(total(unique(a)),total(a))==11
"""


def run(out, model):
    if not model.startswith("lmstudio:"):
        raise ValueError("Use a local LM Studio model")
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    root = out / "store"
    root.mkdir()
    for name, fn, args, wrong, _, _ in STEPS:
        (root / f"{name}.py").write_text(f"def {fn}({args}):\n    return {wrong}\n")
    (root / "test_store.py").write_text(TESTS)
    git(root, "init", "-q")
    git(root, "add", ".")
    git(
        root,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=lab@example.invalid",
        "commit",
        "-qm",
        "shop",
    )
    base = [
        sys.executable,
        "-u",
        str(ROOT / "orchestrator.py"),
        "--workspace",
        str(root),
        "--language",
        "en",
    ]
    parent = None
    for name, fn, _, _, oracle, goal in STEPS:
        cmd = [
            *base,
            "--enqueue",
            "--finish-on-pass",
            "--acceptance",
            f"{name}.py:{fn}",
            "--oracle",
            oracle,
        ]
        if parent:
            cmd.extend(["--after", parent])
        parent = json.loads(
            subprocess.check_output(
                [*cmd, f"Fix {fn} in {name}.py to {goal}. Preserve tests."],
                cwd=root,
                text=True,
            )
        )["id"]
    with (out / "worker.log").open("w") as log:
        proc = subprocess.run(
            [
                *base,
                "--queue-run",
                str(len(STEPS)),
                "--auto-mode",
                "--allow-write",
                "--trust-project-commands",
                "--model",
                model,
                "--mode",
                "solo",
                "--low-memory",
                "--num-ctx",
                "4096",
                "--max-hours",
                "0.75",
                "--cycles",
                "2",
            ],
            cwd=root,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    jobs = json.loads(subprocess.check_output([*base, "--queue"], cwd=root, text=True))
    result = dict(
        model=model,
        clean=not git(root, "status", "--porcelain"),
        steps=[],
        hidden=False,
    )
    for job in jobs:
        if not job["run"]:
            break
        folder = ROOT / "memory/runs" / job["run"]
        s = json.loads((folder / "state.json").read_text())
        v = s["verification"]
        result["steps"].append(
            dict(
                status=s["status"],
                seconds=s["elapsed_seconds"],
                tokens=s["usage"]["local_tokens"],
                cloud=s["usage"]["cloud_tokens"],
                model=s["model"],
                verification=v["verdict"],
                parents=sum(
                    c["name"] == "parent_acceptance" and c["verdict"] == "PASS"
                    for c in v["checks"]
                ),
                paths=s.get("inherited_paths", []) + s["changed_paths"],
            )
        )
    report = out / "report.json"
    secure_atomic_text(report, json.dumps(result, indent=2))
    if (
        proc.returncode
        or not result["clean"]
        or len(result["steps"]) != len(STEPS)
        or any(
            row["parents"] != i
            or row["status"] != "completed"
            or row["verification"] != "PASS"
            or row["cloud"]
            or row["model"] != model
            for i, row in enumerate(result["steps"])
        )
    ):
        raise ValueError("Chain incomplete. Inspect report.json and worker.log.")
    patch = folder / "changes.patch"
    git(root, "apply", "--check", str(patch))
    with tempfile.TemporaryDirectory() as tmp:
        clone = Path(tmp) / "check"
        git(root, "clone", "--no-local", "--quiet", ".", str(clone))
        git(clone, "apply", str(patch))
        if (clone / "test_store.py").read_text() != TESTS:
            raise ValueError("Tests changed")
        subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-q"], cwd=clone, check=True
        )
        subprocess.run([sys.executable, "-B", "-c", HIDDEN], cwd=clone, check=True)
    result["hidden"] = True
    secure_atomic_text(report, json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default="lmstudio:google/gemma-4-e2b")
    args = parser.parse_args()
    print(json.dumps(run(args.output.resolve(), args.model)))
