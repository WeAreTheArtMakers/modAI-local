"""Blind line prediction on pinned historical BugsInPy changes. Never execute dataset or predictions."""

import argparse
import hashlib
import random
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.field_lab import ask, live, resume, save

REV = "11c5f1eea954a42132cfd06bf257766a7963e0fd"


def samples(repo):
    if subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"]).decode().strip() != REV:
        raise ValueError("Use pinned BugsInPy revision " + REV)
    if subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain"]):
        raise ValueError("Use a clean dataset")
    cases = []
    rng = random.Random(3105)
    for path in sorted((repo / "projects").glob("*/bugs/*/bug_patch.txt")):
        lines = path.read_text(errors="replace").splitlines()
        if sum(x.startswith("@@ ") for x in lines) != 1 or not any(
            x.startswith("--- a/") and x.endswith(".py") for x in lines
        ):
            continue
        delta = lines[next(i for i, x in enumerate(lines) if x.startswith("@@ ")) + 1 :]
        before = [
            x
            for x in delta
            if x.startswith((" ", "-")) and x[1:].strip() and not x[1:].strip().startswith("#")
        ]
        removed = [i for i, x in enumerate(before) if x.startswith("-")]
        after = [
            x[1:].strip()
            for x in delta
            if x.startswith("+") and x[1:].strip() and not x[1:].strip().startswith("#")
        ]
        if not removed or not after or len(before) < 3 or len(removed) > 3 or len(after) > 5:
            continue
        n = removed[0]
        start = rng.randint(max(0, n - 2), min(n, len(before) - 3))
        window = [x[1:].strip() for x in before[start : start + 3]]
        if any(len(x) > 150 for x in window) or len(after[0]) > 150:
            continue
        test = path.with_name("run_test.sh").read_text(errors="replace")
        hints = re.findall(r"test_\w+", test)
        question = (
            (hints[-1] if hints else path.parents[2].name)[:80]
            + " / "
            + " / ".join(f"{i+1}) {line}" for i, line in enumerate(window))
        )
        cases.append(
            (
                len(removed) + len(after),
                path.parents[2].name + "-" + path.parent.name,
                question,
                n - start + 1,
                after[0],
            )
        )
    rng.shuffle(cases)
    cases.sort(key=lambda r: r[0])
    if len(cases) < 100:
        raise ValueError(f"Only {len(cases)} usable changes")
    rows = cases[:100]
    rng.shuffle(rows)
    return rows


def score(row, answer):
    size, key, _, expected, fix = row
    line, _, text = str(answer).partition("|")
    line = line.strip()
    hit = line == str(expected)
    return dict(
        id=key,
        changed_lines=size,
        expected=expected,
        predicted=int(line) if line in ("1", "2", "3") else None,
        located=hit,
        passed=hit and text.strip() == fix,
        prediction_sha256=hashlib.sha256(str(answer).encode()).hexdigest(),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path("memory/validation/BugsInPy"))
    parser.add_argument("--model", default="lmstudio:google/gemma-4-e2b")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    cases = samples(args.repo)
    data = resume(args.report, lab="bugs-line-v1", model=args.model, revision=REV, context=2048)
    with live(args.model, 2048) as runtime:
        while len(data["results"]) < len(cases):
            n = len(data["results"])
            batch = cases[n : n + 5]
            answers, meta = ask(
                runtime,
                "Each bug has a test hint and 3 old Python lines. Predict the first "
                "faulty line number and the first corrected source line. Format each JSON "
                "string as 2|return a + b (number 1-3, pipe, Python only).",
                [r[2] for r in batch],
                kind="string",
            )
            data["batches"].append(meta)
            data["results"].extend(score(row, ans) for row, ans in zip(batch, answers, strict=True))
            data["located"] = sum(r["located"] for r in data["results"])
            save(args.report, data)


if __name__ == "__main__":
    main()
