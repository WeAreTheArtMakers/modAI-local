"""Stress the real archive with synthetic sessions named from pinned Git trees.

Only Git tree metadata is read. No user transcripts, repo code or inference.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modai.core.long_memory import LongMemory
from modai.security import redact


def modules(repo):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

    commit = git("rev-parse", "HEAD")
    names = sorted({Path(p).stem for p in git("ls-tree", "-r", "--name-only", commit).splitlines()
                    if p.endswith(".py") and Path(p).stem.isidentifier()
                    and not Path(p).stem.startswith("_") and len(Path(p).stem) < 45})
    if not names:
        raise ValueError("Expected Python modules at HEAD")
    return commit, names[:100]


def record(text):
    return (json.dumps(dict(type="message", message=dict(role="user", content=text))) + "\n").encode()


def measure(root, names, project, count, minimum):
    root.mkdir()
    start = time.perf_counter()

    def reopen():
        return LongMemory(root, "guarded")

    archive = reopen()
    archive.maintain()
    keys = list(dict.fromkeys(["shared_worker", *names]))
    truth = {key: f"{key}@2 timeout {project * 1000 + i}" for i, key in enumerate(keys)}
    total = pages = 0

    def append(folder, text):
        nonlocal total, pages
        text = redact(text)
        total += count(text)
        pages += 1
        with (folder / "session.jsonl").open("ab") as f:
            f.write(record(text))

    # Alternate arrival order. Higher revision drafts must not displace a verified head.
    for i, key in enumerate(keys):
        for revision in ([2, 1, 3] if i % 2 else [1, 2, 3]):
            folder = root / f"r{i}-{revision}"
            folder.mkdir()
            append(folder, truth[key] if revision == 2 else f"{key}@{revision} timeout -{revision}")
            archive.sync(folder, verified=revision != 3)
    # Simulate an interrupted append across an archive close/reopen boundary.
    folder = root / "history"
    folder.mkdir()
    path = folder / "session.jsonl"
    sequence = 0
    while total < minimum:
        key = keys[sequence % len(keys)]
        text = "\n".join(f"job {sequence}:{i} inspect {key}.py retry test case {i} "
                         f"timeout {sequence % 13} keep previous decision and rerun checks"
                         for i in range(12))
        append(folder, text)
        sequence += 1
        if sequence % 512 == 0:
            archive.sync(folder, True)
    marker = "interrupted_write@1 status committed"
    encoded = record(marker)
    with path.open("ab") as f:
        f.write(encoded[:-2])
    archive.sync(folder, True)
    archive = reopen()
    if archive.recall("interrupted_write"):
        raise AssertionError("Partial record became visible")
    with path.open("ab") as f:
        f.write(encoded[-2:])
    archive.sync(folder, True)
    total += count(marker)
    pages += 1
    archive = reopen()
    archive.sync(folder, True)
    if [h["excerpt"] for h in archive.recall("interrupted_write")] != [marker]:
        raise AssertionError("Resume lost or repeated a record")
    conflict = root / "conflict"
    conflict.mkdir()
    append(conflict, "shared_worker@2 timeout ambiguous")
    archive.sync(conflict, True)
    if any(h["excerpt"].startswith("shared_worker@") for h in archive.recall("shared_worker")):
        raise AssertionError("Contested decision surfaced")
    archive.sync(conflict, False)
    excluded = archive.maintain()
    archive = reopen()
    seconds = time.perf_counter() - start
    times, sizes = [], []
    correct = stale = 0
    for key, expected in truth.items():
        start = time.perf_counter()
        window = archive.window("check timeout revision", targets=[key + ".py"], tokens=128)
        times.append((time.perf_counter() - start) * 1000)
        hits = window["hits"]
        sizes.append(window["bytes"])
        correct += int(bool(hits) and hits[0]["excerpt"] == expected)
        stale += sum(not h["verified_run"] or h["excerpt"] != expected for h in hits)
    if correct != len(truth) or stale or max(sizes) > 512:
        raise AssertionError((correct, len(truth), stale, max(sizes)))
    return dict(tokens=total, messages=pages, runs=archive.stats()["runs"], queries=len(times),
                top1=correct, stale_or_draft=stale, excluded=excluded, max_bytes=max(sizes),
                interrupted_append="pass", conflict_and_demotion="pass",
                build_and_reopen_s=round(seconds, 3), median_ms=round(median(times), 3),
                p95_ms=round(sorted(times)[math.ceil(len(times) * .95) - 1], 3))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer", required=True, type=Path)
    parser.add_argument("--repos", nargs="+", type=Path, required=True)
    parser.add_argument("--tokens", type=int, default=10_000_000)
    args = parser.parse_args()
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(args.tokenizer))
    tokenizer.no_truncation()
    tokenizer.no_padding()

    def count(s):
        return len(tokenizer.encode(s, add_special_tokens=False).ids)

    results = []
    with tempfile.TemporaryDirectory() as temp, patch.object(Path, "home", return_value=Path(temp)):
        for i, repo in enumerate(args.repos, 1):
            commit, names = modules(repo)
            row = measure(Path(temp) / str(i), names, i, count, math.ceil(args.tokens / len(args.repos)))
            results.append(dict(commit=commit, **row))
    print(json.dumps(dict(synthetic=True, tokenizer_sha256=hashlib.sha256(args.tokenizer.read_bytes()).hexdigest(),
                          tokens=sum(r["tokens"] for r in results), projects=results), indent=2))


if __name__ == "__main__":
    main()
