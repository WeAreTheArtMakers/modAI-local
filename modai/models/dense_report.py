"""Summarize completed dense reads in a local Compact lab log. Never echo log text."""
import os
from pathlib import Path
import re
import stat

_MAX = 64 << 20
_DENSE = re.compile(
    rb"MODAI dense: bytes=(\d{1,12}) max=(\d{1,12}) hits=(\d{1,8}) saved=(\d{1,12}) "
    rb"reserved=(\d{1,12}) peak=(\d{1,12}) lost=(\d{1,8}) dropped=(\d{1,8}) failed=(\d{1,8})"
)
_ADVICE = re.compile(rb"MODAI advice: requests=(\d{1,5}) accepted=(\d{1,5})")
_TIMING = re.compile(rb"MODAI timing: stage=(prefill|decode) rows=(\d{1,3}) ms=\d{1,10}\.\d{3} next=\d{1,3}")


def summarize(path):
    path = Path(path).expanduser()
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Expected a regular Compact log")
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                          getattr(os, "O_NONBLOCK", 0)), "rb") as log:
        info = os.fstat(log.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX:
            raise ValueError("Expected a regular Compact log up to 64 MiB")
        remaining = info.st_size
        totals = dict(prefill_chunks=0, decode_steps=0, read_bytes=0, saved_bytes=0, hits=0,
                      peak_reserved_bytes=0, lost=0, dropped=0, failed=0, cancellations=0)
        pending = advice = None
        age = 0
        while remaining:
            raw = log.readline(min(remaining, 65537))
            if not raw or not raw.endswith(b"\n"):
                if len(raw) > 65536:
                    raise ValueError("Compact log line too long")
                break
            remaining -= len(raw)
            line = raw.rstrip(b"\r\n")
            if match := _ADVICE.fullmatch(line):
                advice = tuple(map(int, match.groups()))
                age = 0
            age += 1
            timing = _TIMING.fullmatch(line)
            if pending and timing:
                if advice is not None and age == 4 and advice[1] <= advice[0]:
                    totals["hints_requested"] = totals.get("hints_requested", 0) + advice[0]
                    totals["hints_accepted"] = totals.get("hints_accepted", 0) + advice[1]
                advice = None
                read, _, hits, saved, _, peak, lost, dropped, failed = map(int, pending.groups())
                totals["prefill_chunks" if timing[1] == b"prefill" else "decode_steps"] += 1
                totals["read_bytes"] += read
                totals["saved_bytes"] += saved
                totals["hits"] += hits
                totals["peak_reserved_bytes"] = max(totals["peak_reserved_bytes"], peak)
                totals["lost"] += lost
                totals["dropped"] += dropped
                totals["failed"] += failed
            if line == b"MODAI stream: cancelled by local server":
                totals["cancellations"] += 1
            pending = _DENSE.fullmatch(line)
    demand = totals["read_bytes"] + totals["saved_bytes"]
    if not demand:
        raise ValueError("No complete MODAI dense measurements in this log")
    return dict(scope="completed dense blocks only", **totals,
                avoided_percent=round(100 * totals["saved_bytes"] / demand, 3))
