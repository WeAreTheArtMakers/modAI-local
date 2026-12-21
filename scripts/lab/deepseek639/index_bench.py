"""Compare metadata scans of complete local GGUF files using two trusted MODAI trees."""

import argparse
import importlib.util
import json
from pathlib import Path
from statistics import median
from time import perf_counter


def reader(root):
    spec = importlib.util.spec_from_file_location(
        "index", root / "modai/models/gguf_info.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.inspect_model


def compare(old, new, path):
    before, after = old(path)[0], new(path)[0]
    length = after.pop("index_bytes")
    after.pop("expert_bank_bytes_per_route")
    if before != after:
        raise ValueError("GGUF metadata changed between revisions")
    times = [[], []]
    for repetition in range(8):
        for index in (0, 1) if repetition % 2 == 0 else (1, 0):
            start = perf_counter()
            (old, new)[index](path)
            times[index].append(round(1000 * (perf_counter() - start), 3))
    return dict(
        model_bytes=after["model_bytes"],
        index_bytes=length,
        median_ms=[median(row) for row in times],
        samples_ms=times,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("models", type=Path, nargs="+")
    args = parser.parse_args()
    old, new = reader(args.previous), reader(args.current)
    print(json.dumps({p.name: compare(old, new, p) for p in args.models}, indent=2))
