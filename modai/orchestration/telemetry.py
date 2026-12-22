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


def memory_holder(total_bytes, *, run=None):
    """Return (name, GB) of a program that holds a third of the memory or more, else None. Read only."""
    if sys.platform != "darwin" or not total_bytes:
        return None
    import subprocess
    try:
        text = (run or subprocess.check_output)(
            ["/usr/bin/top", "-l", "1", "-n", "3", "-o", "mem", "-stats", "mem,command"],
            text=True, timeout=5, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in text.splitlines():
        size, _, name = line.strip().partition(" ")
        name = name.strip()
        unit = size.rstrip("+-")
        if unit[-1:] not in ("M", "G") or not unit[:-1].isdigit() or not name or name.startswith("llama-server"):
            continue
        held = int(unit[:-1]) << (30 if unit[-1] == "G" else 20)
        if held * 3 < total_bytes:
            return None
        return name, round(held / (1 << 30))
    return None


def memory_advice(total_bytes, *, turkish=False, holder=memory_holder):
    """One plain sentence about the program that leaves no room for the model."""
    found = holder(total_bytes)
    if not found:
        return None
    name, size = found
    if name.startswith("com.apple.Virt"):
        return (f"Bir sanal makine (örneğin Docker) {size} GB tutuyor. Docker Desktop › Settings › Resources "
                "bölümünde bellek sınırını düşür." if turkish else
                f"A virtual machine (for example Docker) holds {size} GB. Lower its memory limit in "
                "Docker Desktop › Settings › Resources.")
    return (f"{name} {size} GB tutuyor. Kapatırsan model daha hızlı çalışır." if turkish
            else f"{name} holds {size} GB. The model runs faster if you close it.")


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


def owned_usage(process):
    """Approximate resident high water and cumulative physical reads for our child only."""
    if process is None or not isinstance(process, subprocess.Popen) or process.poll() is not None:
        return None
    try:
        if sys.platform == "darwin":
            import ctypes
            # <sys/resource.h> rusage_info_v2: uuid followed by 18 uint64_t values.
            class Usage(ctypes.Structure):
                _fields_ = [("uuid", ctypes.c_uint8 * 16), ("counters", ctypes.c_uint64 * 18)]
            usage = Usage()
            read = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pid_rusage
            read.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
            read.restype = ctypes.c_int
            if read(process.pid, 2, ctypes.byref(usage)) == 0:
                return usage.counters[6], usage.counters[16]
        elif sys.platform == "linux":
            from pathlib import Path
            root = Path("/proc") / str(process.pid)
            rss = next(int(s.split()[1]) for s in (root/"status").read_text().splitlines()
                       if s.startswith("VmRSS:"))
            reads = next(int(s.split()[1]) for s in (root/"io").read_text().splitlines()
                         if s.startswith("read_bytes:"))
            return rss * 1024, reads
    except (OSError, ValueError, AttributeError, StopIteration, IndexError):
        pass
    return None


def observe_child(client, record):
    from modai.models.llamacpp import LlamaCppClient
    from modai.models.magnitude import StrataClient
    if isinstance(client, LlamaCppClient):
        process = client._process
        if client.predictive:
            client.read_prediction()
    elif isinstance(client, StrataClient) and client.compact is not None:
        process = client.compact.process
    else:
        return
    usage = owned_usage(process)
    if usage:
        rss, reads = usage
        if isinstance(client, StrataClient):
            reads = max(0, reads - getattr(client.compact, "read_offset", 0))
        record["sampled_peak_rss"] = max(record.get("sampled_peak_rss", 0), rss)
        record["child_read_bytes"] = max(record.get("child_read_bytes", 0), reads)
