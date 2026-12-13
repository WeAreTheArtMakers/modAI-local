"""Share bounded pytest budgets and explicit selection across disposable copies."""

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
