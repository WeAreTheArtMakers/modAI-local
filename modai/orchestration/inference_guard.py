"""Bound a single local inference, including streams that never stop sending data."""
from __future__ import annotations

import socket
import threading
import time

import httpx

from .scheduler import InferencePaused, mac_resource_snapshot, memory_pressure
from .telemetry import host_overload, sample, observe_child


def new_ssd_attempt(state):
    """Preserve pressure evidence without charging a new process for old pauses."""
    previous = state.get("inference_guard")
    if previous:
        history = state.get("ssd_guard_history", [])
        state["ssd_guard_history"] = [*history[-7:], previous]
    state["inference_guard"] = {}


class CallGuard:
    """Cancel only this call's connection or MODAI-owned process, never a shared server."""

    def __init__(self, client, probe, timeout, record, *, interval=2.0):
        self.client = client
        self.probe = probe
        self.limit = timeout
        self.record = record
        self.interval = interval
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.reason = None
        self.conn = None
        self.http = None
        self.owner = threading.get_ident()
        self.started = time.monotonic()
        self.samples = self.peak = 0
        self.loading = False

    def _request(self, request):
        if threading.get_ident() != self.owner:
            return
        if self.reason:
            raise InferencePaused(self.reason)
        request.headers["Connection"] = "close"
        previous = request.extensions.get("trace")

        def trace(name, info):
            if previous:
                previous(name, info)
            if name in {"connection.connect_tcp.complete", "connection.start_tls.complete"}:
                stream = info.get("return_value")
                if stream is not None:
                    with self.lock:
                        if self.reason:
                            raise InferencePaused(self.reason)
                        self.conn = stream.get_extra_info("socket")
        request.extensions["trace"] = trace

    def interrupt(self, reason):
        with self.lock:
            if self.done.is_set() or self.reason:
                return
            self.reason = reason
            self.done.set()
            from modai.models.magnitude import StrataClient
            if isinstance(self.client, StrataClient) and self.client.compact is not None:
                self.client.compact.abort()
            from modai.models.llamacpp import LlamaCppClient
            if isinstance(self.client, LlamaCppClient):
                proc = self.client._process
                if proc is not None and proc.poll() is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
            if self.conn is not None:
                try:
                    self.conn.shutdown(socket.SHUT_RDWR)
                except (AttributeError, OSError):
                    pass

    def _cool_ssd(self, snap, heat):
        """Suspend only our SSD child, never a shared server or the wall timer."""
        from modai.models.llamacpp import LlamaCppClient
        if not (isinstance(self.client, LlamaCppClient) and self.client.ssd_profile
                and (snap.free_percent or 0) >= 15 and heat not in ("critical", "serious")):
            return False
        proc = self.client._process
        if proc is None or proc.poll() is not None or self.done.is_set():
            return False
        from modai.models.metal import cool_owned_server
        stage = "loading" if self.loading else "generation"
        try:
            return cool_owned_server(
                proc, stop=self.done, deadline=self.started + self.limit,
                receipt=self.record.setdefault(stage, {}), stage=stage,
            )
        except (OSError, ValueError, TimeoutError):
            return False

    def _watch(self):
        from modai.models.magnitude import StrataClient
        if isinstance(self.client, StrataClient) and self.client.compact is not None:
            self._watch_compact(self.client.compact)
            return
        hot = 0
        next_heat = self.started
        while not self.done.wait(self.interval):
            try:
                if self.probe is mac_resource_snapshot:
                    reason = host_overload()
                    if reason:
                        self.interrupt(reason)
                        return
                    snap = mac_resource_snapshot(sample_swap=True)
                else:
                    snap = self.probe()
                if self.done.is_set():
                    return
                rate = snap.swapout_pages_per_second or 0
                observe_child(self.client, self.record)
                if snap.swapout_pages_per_second is not None:
                    self.record["sampled_peak_swap_pages_s"] = max(self.record.get("sampled_peak_swap_pages_s", 0), rate)
                self.samples += 1
                self.peak = max(self.peak, rate)
                hot = hot + 1 if rate >= 512 else 0
                heat = snap.thermal
                eco = getattr(self.client, "ssd_eco", False) is True
                if self.probe is mac_resource_snapshot and (eco or time.monotonic() >= next_heat):
                    heat = sample(snap)["thermal"]
                    next_heat = time.monotonic() + 12
                reason = memory_pressure(snap)
                if heat == "critical" or (eco and heat not in {"nominal", "fair"}):
                    reason = f"thermal pressure: {heat or 'unknown'}"
                elif eco and ((snap.free_percent or 0) < 15 or snap.swapout_pages_per_second is None):
                    reason = "memory pressure: SSD capacity unavailable"
                elif hot >= 2 or rate >= 4096 or (eco and reason and rate >= 64):
                    if self._cool_ssd(snap, heat):
                        hot = 0
                        continue
                    stage = "loading" if self.loading else "generation"
                    reason = f"active swap pressure: {rate} pages/s during {stage}"
                if reason:
                    self.interrupt(reason)
                    return
            except InferencePaused as exc:
                self.interrupt(str(exc))
                return
            except (OSError, ValueError, TimeoutError):
                # Missing telemetry must never disarm the separate wall clock.
                continue

    def _watch_compact(self, engine):
        while not self.done.wait(0.25):
            try:
                if not engine.active.is_set():
                    continue
                snap = engine.governor.probe()
                if self.done.is_set():
                    return
                observe_child(self.client, self.record)
                self.samples += 1
                self.peak = max(self.peak, snap.swapout_pages_per_second or 0)
                if engine.governor.observe(snap) == "wait" and not engine.governor.cool(
                        engine, self.done, self.started + self.limit):
                    self.interrupt("Compact pressure pause was not acknowledged")
                    return
            except Exception as exc:
                self.interrupt(str(exc) if isinstance(exc, InferencePaused) else "Compact monitor unavailable")
                return

    def run(self, call):
        if self.limit <= 0:
            raise InferencePaused("local generation time budget exhausted")
        timer = threading.Timer(self.limit, self.interrupt, ("local generation time limit reached",))
        timer.daemon = True
        worker = threading.Thread(target=self._watch, daemon=True, name="modai-resource-guard")
        http = getattr(self.client, "http", None) or getattr(self.client, "_client", None)
        if isinstance(http, httpx.Client):
            self.http = http
            http.event_hooks["request"].append(self._request)
        timer.start()
        worker.start()
        try:
            value = call()
        except Exception as exc:
            if self.reason:
                raise InferencePaused(self.reason) from exc
            raise
        finally:
            with self.lock:
                self.done.set()
                elapsed = time.monotonic() - self.started
                if not self.reason and elapsed >= self.limit:
                    self.reason = "local generation time limit reached"
            timer.cancel()
            if self.http is not None:
                self.http.event_hooks["request"].remove(self._request)
            observe_child(self.client, self.record)
            self.record.update(seconds=round(elapsed, 3), samples=self.samples,
                               peak_swap_pages_s=self.peak, reason=self.reason)
        if self.reason:
            raise InferencePaused(self.reason)
        return value
