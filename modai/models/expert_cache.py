"""Choose an expert cache before fork. No direct device access or live resizing."""
from __future__ import annotations

import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

PAGE = 4096
MAX_READS = 16
DEPTH = 2
MIB = 1 << 20


def probe_spans(spans):
    """Sample aligned expert rows only. Validate each completion before using timings."""
    from .storage import _uncached

    offsets = [(path, (start + PAGE - 1) // PAGE * PAGE) for path, start, end in spans
               if (start + PAGE - 1) // PAGE * PAGE + PAGE <= end]
    count = min(MAX_READS, len(offsets))
    if not count:
        return {"reads": 0, "bytes": 0, "p95_ms": None}
    requests = [offsets[i * len(offsets) // count] for i in range(count)]
    timings = []

    def read(fd, pos):
        start = time.monotonic()
        data = os.pread(fd, PAGE, pos)
        if len(data) != PAGE:
            raise ValueError("Short GGUF expert read. Reconnect the drive and verify the files.")
        return (time.monotonic() - start) * 1000

    with ExitStack() as stack:
        files = {}
        for path, _ in requests:
            if path not in files:
                handle = stack.enter_context(path.open("rb", buffering=0))
                _uncached(handle)
                files[path] = handle.fileno()
        with ThreadPoolExecutor(max_workers=DEPTH) as executor:
            for i in range(0, count, DEPTH):
                wave = [executor.submit(read, files[path], pos)
                        for path, pos in requests[i:i + DEPTH]]
                timings.extend(future.result() for future in wave)
    return dict(reads=count, bytes=count * PAGE, depth=DEPTH,
                p95_ms=round(sorted(timings)[math.ceil(.95 * count) - 1], 3))


def choose(snapshot, io, cap=None):
    """A policy ceiling, not a RAM forecast. Final admission still samples the host."""
    total = (snapshot.total_bytes or 0) // MIB
    free = snapshot.free_percent
    rate = snapshot.swapout_pages_per_second
    reasons = []
    ceiling = 2048 if total >= 49152 else 1024 if total >= 24576 else 512
    if not total or free is None or rate is None:
        ceiling = 128
        reasons.append("missing_telemetry")
    elif rate > 0 or free < 35:
        ceiling = 128
        reasons.append("paging_or_tight_memory")
    elif free < 50 or total <= 16384:
        ceiling = min(256, ceiling)
        reasons.append("limited_headroom")
    # Favour a smaller cache on fast media, keep more experts on slow media
    # only within the host budget. Never treat a zero cache as a smaller one.
    safe_limit = min(ceiling, cap) if cap is not None else ceiling
    latency = io["p95_ms"]
    if latency is not None and latency <= 1 and ceiling > 128:
        ceiling //= 2
        reasons.append("fast_sample")
    if cap is not None:
        ceiling = min(ceiling, cap)
        reasons.append("pressure_retry")
    return dict(selected_mib=ceiling, ceiling_mib=safe_limit, host_mib=total, free_percent=free, swap_pages_s=rate,
                probe=io, reasons=reasons or ["host_budget"])


def retry_cap(state):
    """Only an adaptive job can step down. Explicit MiB values stay pinned."""
    last = state.get("ssd", {}).get("adaptive_cache", {}).get("selected_mib")
    if last in (128, 256, 512, 1024, 2048) and state.get("pressure_recovery", {}).get("action") == "same_writer":
        return max(128, last // 2)
    return None
