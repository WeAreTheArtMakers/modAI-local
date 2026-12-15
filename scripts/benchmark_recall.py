"""Offline retrieval benchmark. Count actual records and bytes, never infer context size."""
import argparse
import json
from pathlib import Path
import statistics
import tempfile
import time
from unittest.mock import patch

from modai.core.long_memory import LongMemory


def measure(root, count):
    archive = LongMemory(root, "guarded")
    run = root / "history"
    run.mkdir()
    path = run / "session.jsonl"

    def append(lines):
        with path.open("a") as stream:
            for value in lines:
                print(json.dumps(dict(type="message", message=dict(role="user", content=value))), file=stream)

    append(f"unit{i}@1 budget {i}" for i in range(count))
    archive.sync(run, True)
    start = time.perf_counter()
    archive.maintain()
    cold = time.perf_counter() - start
    start = time.perf_counter()
    archive.maintain()
    warm = time.perf_counter() - start
    targets = list(range(0, count, count // 100))[:100]
    append(f"unit{i}@2 budget {i+1}" for i in targets)
    start = time.perf_counter()
    archive.sync(run, True)
    update = time.perf_counter() - start
    draft = root / "unverified"
    draft.mkdir()
    (draft / "session.jsonl").write_text("".join(
        json.dumps(dict(type="message", message=dict(role="user", content=f"unit{i}@3 budget 0")))+"\n"
        for i in targets))
    archive.sync(draft, False)
    times = []
    correct = leaks = 0
    for i in targets:
        start = time.perf_counter()
        hits = archive.recall(f"unit{i}")
        times.append((time.perf_counter() - start)*1000)
        correct += bool(hits and hits[0]["excerpt"] == f"unit{i}@2 budget {i+1}")
        leaks += any(not row["verified_run"] for row in hits)
    return dict(records=count + 200, db_bytes=archive.path.stat().st_size,
                migrate_ms=round(cold*1000, 2), warm_ms=round(warm*1000, 2),
                update_100_ms=round(update*1000, 2), median_ms=round(statistics.median(times), 3),
                p95_ms=round(sorted(times)[94], 3), queries=len(targets), correct=correct, leaks=leaks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=10000)
    args = parser.parse_args()
    if args.count < 100:
        parser.error("--count must be at least 100")
    with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
        result = measure(Path(tmp).resolve(), args.count)
    print(json.dumps(result))
    raise SystemExit(int(result["leaks"] > 0 or result["correct"] != result["queries"]))
