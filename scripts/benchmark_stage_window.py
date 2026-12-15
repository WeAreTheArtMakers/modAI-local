"""Synthetic archive benchmark. No inference or user project history."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modai.core.long_memory import LongMemory
from scripts.benchmark_million import corpus


def measure(root, count):
    questions, stats = corpus(root, count)
    memory = LongMemory(root, "guarded")
    excluded = memory.maintain()
    memory = LongMemory(root, "guarded")
    times, sizes = [], []
    correct = leaks = 0
    for item in questions:
        key = item["key"]
        start = time.perf_counter()
        window = memory.window("check timeout revision", targets=[key + ".py"], tokens=128)
        times.append((time.perf_counter() - start) * 1000)
        sizes.append(window["bytes"])
        hits = window["hits"]
        expected = f"{key} revision 2 timeout {item['expected']}"
        correct += int(bool(hits) and hits[0]["excerpt"] == expected)
        leaks += int(any(not h["verified_run"] or h["run"] in {key+"-1", key+"-3"} for h in hits))
    return dict(tokens=stats["tokens"], runs=stats["runs"], queries=len(times),
                top1=correct, leaked_or_stale=leaks, excluded=excluded, max_bytes=max(sizes),
                median_ms=round(median(times), 3), p95_ms=round(sorted(times)[94], 3),
                archive_bytes=memory.path.stat().st_size)


if __name__ == "__main__":
    from tokenizers import Tokenizer
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer", type=Path, required=True)
    path = parser.parse_args().tokenizer
    tokenizer = Tokenizer.from_file(str(path))
    with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
        result = measure(Path(tmp), lambda s: len(tokenizer.encode(s, add_special_tokens=False)))
    result["tokenizer_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    print(json.dumps(result, indent=2))
    if result["top1"] != 100 or result["leaked_or_stale"] or result["max_bytes"] > 512:
        sys.exit(1)
