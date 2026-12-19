"""Make a condensed terminal replay from one verified modai lab run (no original files edited)."""
import hashlib
import json
import re
import subprocess as sp
import sys
import tempfile
from pathlib import Path


def scenes(folder):
    report = json.loads((folder / "report.json").read_text())
    learn, repeat = report["runs"][:2]
    assert [r["phase"] for r in report["runs"]] == ["learn", "transfer", "control"]
    assert all(r["verified"] and r["holdouts"] == 7 for r in report["runs"])
    assert report["case"] == "inflection" and report["version"] == "6.11.0"
    assert learn["verified"] and repeat["verified"] and repeat["cross_revision"] and not repeat["calls"]
    assert learn["sha256"] == repeat["sha256"] and repeat["holdouts"] == 7
    patch = sorted((folder / "learning/runs").glob("*/changes.patch"))[0]
    assert hashlib.sha256(patch.read_bytes()).hexdigest() == learn["sha256"]
    diff = "\n".join(s for s in patch.read_text().splitlines() if s.startswith(("+ ", "- ")))
    assert "string[:1]" in diff
    with tempfile.TemporaryDirectory() as tmp:
        def run(*args):
            return sp.check_output(args, cwd=tmp, text=True, stderr=sp.STDOUT, timeout=60).strip()
        run("git", "clone", "-q", "--no-local", str(folder / "project"), ".")
        run("git", "apply", "--check", str(patch))
        run("git", "apply", str(patch))
        status = run("git", "diff", "--stat").splitlines()[-1].strip()
        suite = run(sys.executable, "-m", "pytest", "-q").splitlines()[-1]
        assert "470 passed" in suite
    log = (folder / "learn.log").read_text().splitlines()
    proof = "\n".join(s.strip().lstrip("♫✓ ") for s in log if any(
        x in s for x in ("DISCOVER ·", "FILES 1", "DELIVERY · PASS", "All stages passed")))
    assert "DELIVERY · PASS" in proof and "camelize" in proof
    model = report["model"]
    assert re.fullmatch(r"[\w.-]+", model)
    name = "Llama 3 8B" if "llama-3-8b" in model else ("Gemma 4 E2B" if "gemma" in model else "Qwen 2.5 Coder")
    root = "https://github.com/jpvanhal/inflection.git"
    warmer = " --warm-file" if report.get("warm_file_seconds") else ""
    stages = [
        ("An empty string. One broken test.", "python3 -c 'from inflection import camelize;\nprint(camelize(\"\", False))'",
         "IndexError: string index out of range", "INFLECTION   /   HISTORICAL REGRESSION"),
        ("Check your tools", "modai --version\ncommand -v llama-server",
         "MODAI 6.11.0\n/opt/homebrew/bin/llama-server", "MACOS   /   APPLE M1 PRO   •   16 GB"),
        ("Start with an existing project", f"git clone {root}\ncd inflection\ngit status --short",
         "", "UPSTREAM   /   jpvanhal/inflection   •   CLEAN CLONE"),
        ("Use a file on your Mac", 'export MODAI_LLAMA_GPU_LAYERS=0\nMODEL="$HOME/Downloads/' + model + '"',
         "", "GGUF   /   CPU ONLY   •   PRIVATE LOCAL PROCESS"),
        ("Reproduce the bug in a copy", 'modai lab --case inflection --repo . \\\n  --gguf "$MODEL" --out ../trial \\\n  --num-ctx ' + str(report["context"]) + warmer + ' --control \\\n  --trust-project-commands',
         "Reproduced one failure. Original repository unchanged.", "PERMISSION   /   REVIEW PROJECT TESTS BEFORE RUNNING"),
        ("Give Auto Mode the symptom", "cd ../trial\npython3 -c 'import json;\nr=json.load(open(\"report.json\")); print(r[\"prompt\"])'",
         report["prompt"], "DISCOVERY   /   NO FILE OR FUNCTION NAME"),
        ("Follow the first repair", "cat learn.log", proof, "ACTUAL RUN LOG   /   EXCERPTS"),
        ("Recall, then verify again", """python3 -c 'import json
for r in json.load(open("report.json"))["runs"]:
    print(r["phase"], r["calls"], r["verified"])'""",
         "\n".join(f'{r["phase"]} {r["calls"]} {r["verified"]}' for r in report["runs"]),
         "PHASE    /    MODEL CALLS    /    VERIFIED"),
        ("Review the exact change", "PATCH=$(ls learning/runs/*/changes.patch | head -1)\ncat \"$PATCH\"",
         diff, "PATCH   /   inflection/__init__.py   •   camelize"),
        ("Apply it in the disposable copy", 'cd project\ngit apply --check "../$PATCH"\ngit apply "../$PATCH"\ngit diff --stat',
         status, "REVIEW   /   ORIGINAL CLONE UNCHANGED"),
        ("Run every project test", "python3 -m pytest -q", suite,
         "INDEPENDENT LAB   /   7 EXTRA EXAMPLES PASSED"),
        ("One repair. A record you can inspect.", "git diff --name-only\ncd ../../inflection\ngit status --short",
         "inflection/__init__.py", "GITHUB.COM / WEARETHEARTMAKERS / MODAI-LOCAL"),
    ]
    return dict(model=name, stages=stages)
