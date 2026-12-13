"""Share bounded pytest budgets and explicit selection across disposable copies."""

import configparser
import importlib.util
import os
import shlex
import time


def pytest_seconds(deadline=None):
    try:
        seconds = int(os.getenv("MODAI_PYTEST_TIMEOUT", "600"))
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


def delivery_workers(root, baseline):
    """Use file-level concurrency only for a suite that has opted in."""
    setting = os.environ.get("MODAI_DELIVERY_WORKERS")
    if setting is None and "pytest.ini" in baseline:
        config = configparser.ConfigParser(interpolation=None)
        try:
            config.read_string((root / "pytest.ini").read_text(encoding="utf-8"))
            setting = config.get("modai", "delivery_workers", fallback=None)
        except (OSError, UnicodeError, configparser.Error):
            return 1, "unreadable configuration"
    if setting not in ("2", "3", "4"):
        return 1, "serial"
    if os.name != "posix" or os.environ.get("PYTEST_XDIST_WORKER"):
        return 1, "unsupported or nested worker"
    if os.environ.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD") or not importlib.util.find_spec("xdist"):
        return 1, "xdist unavailable"
    from modai.orchestration.scheduler import mac_resource_snapshot, memory_pressure

    machine = mac_resource_snapshot()
    if memory_pressure(machine, minimum_free_percent=20):
        return 1, "memory pressure"
    count = min(int(setting), os.cpu_count() or 1)
    return count, "loadfile" if count > 1 else "single CPU"
