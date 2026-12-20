"""Share bounded pytest budgets and explicit selection across disposable copies."""

import configparser
from contextlib import contextmanager
import importlib.util
import os
from pathlib import Path
import shlex
import time


def pytest_seconds(deadline=None, *, large=False):
    try:
        seconds = int(os.getenv("MODAI_PYTEST_TIMEOUT", "900" if large else "600"))
    except ValueError:
        seconds = 600
    seconds = min(900, max(1, seconds))
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("No time left for pytest")
        return min(seconds, remaining)
    return seconds


def selection():
    """Copy only -k/-m expressions, never inject plugins or reporting flags."""
    args = iter(shlex.split(os.getenv("PYTEST_ADDOPTS", "")))
    result = []
    for arg in args:
        if arg in ("-k", "-m"):
            value = next(args, "")
            if not value or value.startswith("-"):
                raise ValueError(f"Missing pytest expression for {arg}")
            result.extend([arg, value])
        elif arg.startswith(("-k", "-m")):
            result.append(arg)
    return shlex.join(result)


def replay_env():
    return dict(os.environ, PYTEST_ADDOPTS=selection(), PYTHONPATH="")


def trace_automatically(baseline):
    # Line tracing is much more expensive than verification. Never implicitly
    # instrument a large suite without a selector. Explicit --locate still works.
    return sum(p.endswith(".py") for p in baseline) <= 12 or bool(selection())


def optional_trace_deadline(deadline, baseline, *, low_memory):
    """Reserve time for the actual repair and verification on large projects."""
    if not low_memory or sum(p.endswith(".py") for p in baseline) <= 12:
        return deadline
    now = time.monotonic()
    allowance = 45.0 if deadline is None else min(45.0, (deadline - now) / 4)
    if allowance < 1:
        raise ValueError("Skipping optional trace near the task deadline")
    return now + allowance


def _setting(root, baseline):
    setting = os.environ.get("MODAI_DELIVERY_WORKERS")
    if setting is None and "pytest.ini" in baseline:
        config = configparser.ConfigParser(interpolation=None)
        try:
            config.read_string((root / "pytest.ini").read_text(encoding="utf-8"))
            setting = config.get("modai", "delivery_workers", fallback=None)
        except (OSError, UnicodeError, configparser.Error):
            return None
    return setting


@contextmanager
def delivery_slot(root, baseline, deadline):
    """Do not stack adaptive pytest trees on one user's machine."""
    if (_setting(root, baseline) != "adaptive" or os.name != "posix"
            or os.getenv("PYTEST_XDIST_WORKER") or os.getenv("PYTEST_CURRENT_TEST")):
        yield
        return
    import fcntl

    directory = Path.home() / ".modai"
    directory.mkdir(mode=0o700, exist_ok=True)
    end = time.monotonic() + pytest_seconds(deadline)
    fd = os.open(directory / "delivery.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    raise ValueError("Timed out waiting for an adaptive delivery slot")
                time.sleep(min(0.2, remaining))
        yield
    finally:
        os.close(fd)


def delivery_workers(root, baseline):
    """Use file-level concurrency only for a suite that has opted in."""
    setting = _setting(root, baseline)
    if setting not in ("2", "3", "4", "adaptive"):
        return 1, "serial"
    if os.name != "posix" or os.environ.get("PYTEST_XDIST_WORKER"):
        return 1, "unsupported or nested worker"
    if os.environ.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD") or not importlib.util.find_spec("xdist"):
        return 1, "xdist unavailable"
    from modai.orchestration.scheduler import mac_resource_snapshot, memory_pressure

    machine = mac_resource_snapshot(sample_swap=True) if setting == "adaptive" else mac_resource_snapshot()
    if memory_pressure(machine, minimum_free_percent=20):
        return 1, "memory pressure"
    cpus = os.cpu_count() or 1
    if setting == "adaptive":
        # Only scale up with measured headroom. Reserve cores for browsers
        # and subprocesses launched by the suite itself.
        if machine.total_bytes is None or machine.free_percent is None:
            return 1, "no memory telemetry"
        free_gib = machine.total_bytes * machine.free_percent / (100 * 1024**3)
        try:
            load = os.getloadavg()[0]
        except OSError:
            return 1, "no load telemetry"
        # Browser-heavy workers launch multiple additional processes. Leave
        # room for those even if macOS reports ample reclaimable memory.
        capacity = min(4, machine.total_bytes // (5 * 1024**3), cpus // 2, int(free_gib))
        if load > 2 * cpus:
            capacity = min(capacity, 2)
        if load > 4 * cpus or (machine.swapout_pages_per_second or 0) >= 512:
            return 1, "system pressure"
        if capacity < 2:
            return 1, "limited capacity"
        count = capacity
    else:
        count = min(int(setting), cpus)
    return count, "loadfile" if count > 1 else "single CPU"


def warm_pytest_runtime(prefix):
    """Compile only isolated interpreter/pytest imports, never project code.

    Workers read checked-hash bytecode in this command's private directory.
    Do not enable timestamp caches, even briefly, inside the checkout.
    """
    import subprocess
    import sys

    try:
        prefix.mkdir(mode=0o700)
        subprocess.run(
            [sys.executable, "-I", "-B", "-X", f"pycache_prefix={prefix}", "-c", """
import py_compile, sys
import pytest
for module in tuple(sys.modules.values()):
    path = getattr(module, '__file__', None)
    if path and path.endswith('.py'):
        py_compile.compile(path, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
"""],
            cwd=prefix, timeout=5, check=True, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True
