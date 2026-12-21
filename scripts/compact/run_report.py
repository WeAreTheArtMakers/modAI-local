"""Summarize selected local MODAI run files as JSON Lines. Never print task or logs."""
import argparse
import json
from pathlib import Path
import stat
import sys

from report_model import model_label
from report_status import status_label


def summarize(path):
    metadata = path.lstat()
    limit = 2 << 20
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > limit:
        raise ValueError("Expected a regular state file up to 2 MiB")
    with path.open("rb") as file:
        raw = file.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("State file grew during read")
    state = json.loads(raw.decode("utf8"))
    if not isinstance(state, dict) or any(
        not isinstance(state.get(k), str) or not state[k].strip() or len(state[k]) > 256
        for k in ("status", "model")
    ):
        raise ValueError("Invalid run")
    record = json.dumps({k: state[k] for k in ("status", "model")})
    return {"status": status_label(record), "model": model_label(record)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("states", nargs="+", type=Path, metavar="state.json")
    result = 0
    for i, path in enumerate(parser.parse_args(argv).states, 1):
        try:
            row = summarize(path)
        except (ValueError, OSError, RecursionError):
            print(f"Input {i}: invalid or unreadable run state", file=sys.stderr)
            result = 1
        else:
            print(json.dumps(row, sort_keys=True))
    return result


if __name__ == "__main__":
    raise SystemExit(main())
