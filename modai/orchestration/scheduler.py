"""One-process FIFO gate for MODAI-owned local inference (not an Ollama server lock)."""
from __future__ import annotations

import re
import inspect
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable

from modai.models.base import ModelRuntime


class InferencePaused(RuntimeError):
    """No new inference may start until resource pressure or cancellation clears."""


@dataclass(frozen=True)
class ResourceSnapshot:
    total_bytes: int | None = None
    free_percent: int | None = None
    source: str = "unavailable"
    swap_used_bytes: int | None = None  # allocation only; never a pause criterion by itself
    swapout_pages_per_second: int | None = None  # recent activity, not cumulative swap use
    thermal: str | None = None


def memory_pressure(snapshot, minimum_free_percent=12):
    free, rate = snapshot.free_percent, snapshot.swapout_pages_per_second
    if free is not None and free < minimum_free_percent:
        return f"measured free memory {free}% below {minimum_free_percent}%"
    if rate is not None and rate >= 4096:
        return f"active swap pressure: {rate} pages/s"
    if free is not None and free < 25 and rate is not None and rate >= 64:
        return f"active swap pressure: {rate} pages/s at {free}% free memory"
    return None


def mac_resource_snapshot(*, sample_swap=False) -> ResourceSnapshot:
    """Best-effort macOS telemetry; no model load or global Ollama changes."""
    if sys.platform != "darwin":
        return ResourceSnapshot()
    total = None
    free = None
    swap_used = None
    swapouts = None
    try:
        result = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True,
                                text=True, timeout=2, check=False)
        if result.returncode == 0:
            total = int(result.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    try:
        result = subprocess.run(["memory_pressure", "-Q"], capture_output=True,
                                text=True, timeout=3, check=False)
        match = re.search(r"System-wide(?: memory)? free percentage:\s*(\d+)%", result.stdout)
        if result.returncode == 0 and match:
            free = max(0, min(int(match.group(1)), 100))
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        result = subprocess.run(["sysctl", "vm.swapusage"], capture_output=True,
                                text=True, timeout=2, check=False)
        match = re.search(r"\bused\s*=\s*([\d.]+)([MG])", result.stdout)
        if result.returncode == 0 and match:
            swap_used = int(float(match.group(1)) * (1024**2 if match.group(2) == "M" else 1024**3))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    # Delivery can request a fresh sample even with reclaimable memory.
    # Cumulative allocation alone cannot tell whether paging is active.
    if free is not None and (sample_swap or 5 <= free < 25):
        try:
            result = subprocess.run(["vm_stat", "-c", "2", "1"], capture_output=True,
                                    text=True, timeout=3, check=False)
            lines = [line.split() for line in result.stdout.splitlines() if line.strip()]
            header = next((parts for parts in lines if "swapouts" in parts), None)
            if result.returncode == 0 and header is not None:
                samples = [parts for parts in lines[lines.index(header) + 1:]
                           if len(parts) == len(header)]
                if len(samples) >= 2:
                    token = samples[-1][header.index("swapouts")]
                    if re.fullmatch(r"\d+", token):
                        swapouts = int(token)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return ResourceSnapshot(total, free,
                            "macOS memory_pressure" + (" + vm_stat" if swapouts is not None else "")
                            if free is not None else "unavailable", swap_used, swapouts)


def settle_loaded_model(deadline, cancelled, *, probe=mac_resource_snapshot,
                        clock=time.monotonic, sleep=time.sleep):
    """Separate an owned cold model load from generation on a small Mac."""
    from .telemetry import host_overload

    start = clock()
    end = min(start + 32, deadline if deadline is not None else float("inf"))
    quiet = 0
    burst = False
    for attempt in range(6):
        if cancelled():
            raise InferencePaused("local inference was cancelled")
        if clock() >= end:
            break
        if reason := host_overload():
            raise InferencePaused(reason)
        snapshot = probe(sample_swap=True)
        rate = snapshot.swapout_pages_per_second
        reason = memory_pressure(snapshot)
        # Loading MLX weights can cause an isolated page-out burst. Keep
        # inference stopped and sample again without unloading/reloading.
        # Sustained pressure, low headroom and host alarms still stop the run.
        if reason and (burst or snapshot.free_percent is None or snapshot.free_percent < 25
                       or rate is None or rate < 4096 or snapshot.thermal):
            raise InferencePaused(reason)
        burst = bool(reason)
        if cancelled():
            raise InferencePaused("local inference was cancelled")
        if clock() >= end:
            break
        if rate is None:
            # Keep the ordinary scheduler and in-flight checks on unsupported hosts.
            if not attempt:
                return None
            quiet = 0
        else:
            quiet = quiet + 1 if rate < 128 else 0
        if quiet == 3:
            return round(clock() - start, 3)
        if attempt < 5:
            sleep(min(5, max(0, end - clock())))
    raise InferencePaused("memory pressure: no stable window after loading local model")


def effective_context(requested: int, profile: str, snapshot: ResourceSnapshot) -> tuple[int, str | None]:
    """Conservative token-context target, not an estimate of KV-cache bytes."""
    if profile == "fast":
        return min(requested, 8192), None
    if profile == "balanced":
        if requested > 8192 and (snapshot.total_bytes or 0) >= 16 * 1024**3 and (snapshot.free_percent or 0) >= 35:
            return min(requested, 16384), "16K context depends on observed headroom; monitor memory pressure"
        return min(requested, 8192), "Context capped at 8192 without measured headroom" if requested > 8192 else None
    if profile == "extended":
        if (snapshot.total_bytes or 0) >= 24 * 1024**3 and (snapshot.free_percent or 0) >= 35:
            return min(requested, 32768), "Experimental extended context; memory use is model-dependent"
        return min(requested, 8192), "Extended context unavailable without >24 GB and measured headroom"
    raise ValueError("resource profile must be fast, balanced or extended")


class LocalInferenceScheduler:
    """Serialize only MODAI's model generations, preserving streaming callbacks."""

    def __init__(self, runtime: ModelRuntime, *, max_waiters: int = 8,
                 wait_timeout: float = 720.0,
                 probe: Callable[[], ResourceSnapshot] = mac_resource_snapshot,
                 minimum_free_percent: int = 12, pace: dict | None = None, prepare: Callable[[], None] | None = None) -> None:
        self.guard_probe = None
        self.guard_deadline = None
        self.guard_record = {}
        self.prepare = prepare
        self.after_load = None
        self.pace = pace
        self.last_call = None
        self.runtime = runtime
        self.provider = runtime.provider
        self.client = getattr(runtime, "client", None)
        self.model = runtime.model
        self.supports_native_tools = runtime.supports_native_tools
        self.max_waiters = max(1, max_waiters)
        self.wait_timeout = max(0.01, wait_timeout)
        self.probe = probe
        self.minimum_free_percent = minimum_free_percent
        self._condition = threading.Condition()
        self._queue: deque[object] = deque()
        self._active = False
        self._owner: int | None = None
        self._cancelled = False
        self.paused_reason: str | None = None
        self.max_observed_concurrency = 0
        try:
            self._reduced_context = "_reduced_context" in inspect.signature(runtime.generate).parameters
        except (TypeError, ValueError):
            self._reduced_context = False

    def cancel(self) -> None:
        with self._condition:
            self._cancelled = True
            self._condition.notify_all()

    def _guarded(self, call, *, loading=False):
        if self.guard_probe is None:
            return call()
        from .inference_guard import CallGuard
        limit = self.wait_timeout
        if self.guard_deadline is not None:
            limit = min(limit, self.guard_deadline - time.monotonic())
        guard = CallGuard(self.client, self.guard_probe, limit, self.guard_record)
        guard.loading = loading
        try:
            return guard.run(call)
        except InferencePaused as exc:
            self.paused_reason = str(exc)
            raise

    def generate(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *,
                 on_text: Any = None, max_output_tokens: int | None = None,
                 _reduced_context: bool = False,
                 response_format: dict[str, Any] | None = None,
                 stream_override: bool | None = None,
                 think_override: bool | None = None):
        if self.guard_probe is not None and self.paused_reason:
            raise InferencePaused(self.paused_reason)
        owner = threading.get_ident()
        ticket = object()
        deadline = time.monotonic() + self.wait_timeout
        with self._condition:
            if self._owner == owner:
                raise RuntimeError("reentrant local inference is not allowed")
            if self._cancelled:
                raise InferencePaused("local inference was cancelled")
            if len(self._queue) >= self.max_waiters:
                raise InferencePaused("local inference queue is full")
            self._queue.append(ticket)
            try:
                while self._queue[0] is not ticket or self._active:
                    if self._cancelled:
                        raise InferencePaused("local inference was cancelled")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise InferencePaused("local inference queue wait timed out")
                    self._condition.wait(min(remaining, 0.25))
                if self._cancelled:
                    raise InferencePaused("local inference was cancelled")
                self._active = True
                self._owner = owner
                self._queue.popleft()
                self.max_observed_concurrency = max(self.max_observed_concurrency, 1)
            except BaseException:
                if ticket in self._queue:
                    self._queue.remove(ticket)
                self._condition.notify_all()
                raise
        try:
            if self.prepare:
                try:
                    # Automatic runs must not load weights while the host is
                    # already paging. Keep the post-load settling window below.
                    if self.pace is not None:
                        reason = memory_pressure(self.probe(), self.minimum_free_percent)
                        if reason:
                            raise InferencePaused(reason)
                    from modai.models.llamacpp import LlamaCppClient
                    if isinstance(self.client, LlamaCppClient):
                        self._guarded(self.prepare, loading=True)
                        if self.after_load is not None:
                            settle, self.after_load = self.after_load, None
                            settle()
                    else:
                        self.prepare()
                except RuntimeError as exc:
                    self.paused_reason = str(exc)
                    raise InferencePaused(str(exc)) from exc
            # Dynamic loads can cause a short burst of paging. Wait without generating,
            # then checkpoint if pressure persists. Existing schedules still pause immediately.
            retries = 3 if self.prepare else 0
            for attempt in range(retries + 1):
                try:
                    snapshot = self.probe()
                except InferencePaused as exc:
                    self.paused_reason = str(exc)
                    raise
                if getattr(snapshot,"thermal",None) == "serious":
                    max_output_tokens = min(max_output_tokens or 768, 768)
                reason = memory_pressure(snapshot, self.minimum_free_percent)
                if not reason:
                    break
                if attempt == retries:
                    self.paused_reason = reason
                    raise InferencePaused(reason)
                with self._condition:
                    self._condition.wait_for(lambda: self._cancelled, timeout=2 ** (attempt + 1))
                    if self._cancelled:
                        raise InferencePaused("local inference was cancelled")
            if self.pace and self.last_call is not None:
                remaining = max(self.pace.get("delay", 0), self.pace.get("progress_delay", 0)) - (time.monotonic() - self.last_call)
                if remaining > 0:
                    with self._condition:
                        if self._condition.wait_for(lambda: self._cancelled, timeout=remaining):
                            raise InferencePaused("local inference was cancelled")
            kwargs = {"on_text": on_text, "max_output_tokens": max_output_tokens}
            if self._reduced_context:
                kwargs["_reduced_context"] = _reduced_context
            try:
                parameters = inspect.signature(self.runtime.generate).parameters
            except (TypeError, ValueError):
                parameters = {}
            for key, value in (("response_format", response_format),
                               ("stream_override", stream_override),
                               ("think_override", think_override)):
                if key in parameters and value is not None:
                    kwargs[key] = value
            return self._guarded(lambda: self.runtime.generate(messages, tools, **kwargs))
        finally:
            with self._condition:
                self.last_call = time.monotonic()
                self._active = False
                self._owner = None
                self._condition.notify_all()
