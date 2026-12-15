"""macOS thermal pressure and process RSS, reported separately from model file size."""

import os
import subprocess
import sys
import time


def host_overload():
    """On macOS catch sustained queueing even when memory looks healthy."""
    if sys.platform != "darwin":
        return None
    try:
        cores = os.cpu_count()
        recent, sustained, _ = os.getloadavg()
    except (AttributeError, OSError):
        return None
    if cores and (recent > 4 * cores or min(recent, sustained) > 2 * cores):
        return f"system pressure: load {recent:.1f}/{sustained:.1f} on {cores} CPUs"
    return None


def sample(snapshot):
    row = dict(
        time=int(time.time()),
        free_percent=snapshot.free_percent,
        total_bytes=snapshot.total_bytes,
        swap_used_bytes=snapshot.swap_used_bytes,
        swapout_pages_per_second=snapshot.swapout_pages_per_second,
        thermal=None,
        process_rss_bytes=None,
        backend_rss_bytes=None,
    )
    if sys.platform != "darwin":
        return row
    try:
        value = subprocess.check_output(
            [
                "osascript",
                "-l",
                "JavaScript",
                "-e",
                'ObjC.import("Foundation"); $.NSProcessInfo.processInfo.thermalState',
            ],
            timeout=3,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        row["thermal"] = ("nominal", "fair", "serious", "critical")[int(value.strip())]
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    try:
        output = subprocess.check_output(["ps", "-axo", "pid=,rss=,comm="], text=True, timeout=3)
        backend = 0
        for line in output.splitlines():
            pid, rss, command = line.split(None, 2)
            if int(pid) == os.getpid():
                row["process_rss_bytes"] = int(rss) * 1024
            if any(word in command.lower() for word in ("/.lmstudio/", "/lm studio.app/", "/ollama", "/llama-server")):
                backend += int(rss) * 1024
        row["backend_rss_bytes"] = backend or None
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return row


def monitor(probe, state):
    from dataclasses import replace
    from modai.core.budget import adapt_resources
    from modai.orchestration.scheduler import InferencePaused

    cold = True

    def measured():
        if state.get("auto_mode") and (reason := host_overload()):
            raise InferencePaused(reason)
        from .scheduler import mac_resource_snapshot
        # The first pre-load sample must see severe paging even with >25% reclaimable memory.
        nonlocal cold
        if cold and state.get("auto_mode") and probe is mac_resource_snapshot:
            snapshot = probe(sample_swap=True)
        else:
            snapshot = probe()
        cold = False
        history = state.setdefault("resources", [])
        if not history or time.time() - history[-1]["time"] > 10:
            history.append(sample(snapshot))
            del history[:-96]
        heat = history[-1]["thermal"]
        if heat == "critical":
            raise InferencePaused("thermal pressure: critical")
        if heat == "serious":
            # Keep true memory readings in the log. Signal throttle to the scheduler.
            snapshot = replace(snapshot, thermal=heat)
        adapt_resources(snapshot, state)
        return snapshot

    return measured
