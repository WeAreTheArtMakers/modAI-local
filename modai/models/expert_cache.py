"""Choose an expert cache before fork. No direct device access. live_cache.py changes it later."""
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


SIZES = (2048, 1024, 512, 256, 128)
RESERVE_MIB = 6144  # other apps, macOS and the file cache. 4096 led to paging in long runs
WORKER_MIB = 1536   # shared weights, KV cache and compute buffers


def largest():
    """The largest automatic size. MODAI_EXPERT_CACHE_MAX lowers it when other programs need the memory."""
    value = os.environ.get("MODAI_EXPERT_CACHE_MAX", "")
    return next((size for size in SIZES if size <= int(value)), SIZES[-1]) if value.isdigit() else SIZES[0]


def choose(snapshot, io, cap=None):
    """Size a new worker from memory that is free now. Final admission still samples the host.

    This is the size at the start. The 6.46 worker can change it while it runs.
    """
    total = (snapshot.total_bytes or 0) // MIB
    free = snapshot.free_percent
    rate = snapshot.swapout_pages_per_second
    spare = None
    if not total or free is None or rate is None:
        ceiling, reasons = 128, ["missing_telemetry"]
    elif rate > 0 or free < 35:
        ceiling, reasons = 128, ["paging_or_tight_memory"]
    else:
        spare = total * free // 100 - max(RESERVE_MIB, total // 4) - WORKER_MIB
        ceiling = next((size for size in SIZES if size <= spare), 128)
        reasons = ["free_memory" if ceiling > 128 else "limited_headroom"]
    if ceiling > largest():
        ceiling = largest()
        reasons.append("user_limit")
    if cap is not None and cap < ceiling:
        ceiling = cap
        reasons.append("pressure_retry")
    return dict(selected_mib=ceiling, ceiling_mib=ceiling, host_mib=total, free_percent=free, swap_pages_s=rate,
                spare_mib=spare, probe=io, reasons=reasons)


def admitted(info, total_mib, free_percent):
    """Would the memory gate accept this estimate now? Mirrors its strictest formula."""
    required = info["estimate"]["metal_mib"] + 1024
    for name in ("prefill_policy", "predictive_prefill"):
        required = max(required, info.get(name, {}).get("admission_mib", 0))
    return free_percent * total_mib >= 100 * (required + 2048) + 2 * total_mib


def room_mib():
    """Free pages and file cache in MiB, or None. The free percentage also counts the memory of programs."""
    from .memory_room import measure
    row = measure()
    return row["room"] if row else None


def retry_cap(state):
    """Only an adaptive job can step down. Explicit MiB values stay pinned."""
    last = state.get("ssd", {}).get("adaptive_cache", {}).get("selected_mib")
    if last in (128, 256, 512, 1024, 2048) and state.get("pressure_recovery", {}).get("action") == "same_writer":
        return max(128, last // 2)
    return None
