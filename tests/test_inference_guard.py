import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from modai.models.lmstudio import LMStudioClient
from modai.models.llamacpp import LlamaCppClient
from modai.orchestration.inference_guard import CallGuard
from modai.orchestration.scheduler import InferencePaused, LocalInferenceScheduler, ResourceSnapshot


@pytest.mark.parametrize("snap,reason", [
    (ResourceSnapshot(free_percent=35, swapout_pages_per_second=980), "swap pressure"),
    (ResourceSnapshot(free_percent=8), "measured free"),
    (ResourceSnapshot(thermal="critical"), "thermal"),
])
def test_interrupt_only_own_child_and_discard_late_tool_call(snap, reason):
    stopped = threading.Event()
    client = LlamaCppClient("llamacpp:fake", 10, 4096)

    class Child:
        def poll(self):
            return None

        def kill(self):
            stopped.set()

    client._process = Child()
    evidence = {}
    guard = CallGuard(client, lambda: snap, 1, evidence, interval=.01)
    with pytest.raises(InferencePaused, match=reason):
        guard.run(lambda: stopped.wait(.8) and {"tool_calls": ["write"]})
    assert stopped.is_set() and evidence["reason"] and evidence["samples"] >= 1


def test_timeout_closes_only_matching_http_request_before_first_byte():
    release = threading.Event()

    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            release.wait(4)

        def do_GET(self):
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    client = LMStudioClient("http://127.0.0.1:" + str(http.server_port), 5)
    try:
        guard = CallGuard(client, ResourceSnapshot, .15, {})
        start = time.monotonic()
        with pytest.raises(InferencePaused, match="time limit"):
            guard.run(lambda: client.http.post("/v1/chat/completions"))
        assert time.monotonic() - start < 2
        assert not client.http.event_hooks["request"]
        assert client.http.get("/health").status_code == 204
    finally:
        release.set()
        client.http.close()
        http.shutdown()
        http.server_close()


def test_guard_is_latched_and_does_not_retry_generation():
    class Delayed:
        model = "sample"
        supports_native_tools = True
        provider = "local"
        calls = 0

        def generate(self, *args, **kwargs):
            self.calls += 1
            time.sleep(.05)
            return "late"

    scheduler = LocalInferenceScheduler(Delayed(), probe=ResourceSnapshot, wait_timeout=.02)
    scheduler.guard_probe = ResourceSnapshot
    for _ in range(2):
        with pytest.raises(InferencePaused, match="time limit"):
            scheduler.generate([], [])
    assert scheduler.runtime.calls == 1 and scheduler.guard_record["reason"]


def test_one_spike_and_large_idle_swap_do_not_stop_work():
    rows = iter([ResourceSnapshot(swapout_pages_per_second=700), ResourceSnapshot(swap_used_bytes=8*2**30)])
    guard = CallGuard(None, lambda: next(rows, ResourceSnapshot()), 3, {}, interval=.01)
    assert guard.run(lambda: time.sleep(.09) or "done") == "done"
    assert guard.record["peak_swap_pages_s"] == 700


def test_protect_loading_before_generation():
    class Waiting:
        provider = "local"
        supports_native_tools = True
        model = "llamacpp:test"
        client = LlamaCppClient(model, 60, 4096)

        def generate(self, *args, **kwargs):
            pytest.fail("Late load must not proceed to generation")

    guard = LocalInferenceScheduler(Waiting(), wait_timeout=.025, probe=ResourceSnapshot,
                                    prepare=lambda: time.sleep(.08))
    guard.guard_probe = ResourceSnapshot
    with pytest.raises(InferencePaused, match="time limit"):
        guard.generate([], [])
    assert guard.paused_reason


def test_new_ssd_process_preserves_bounded_history_and_gets_its_own_pause_budget():
    from modai.orchestration.inference_guard import new_ssd_attempt

    state = {}
    for i in range(12):
        state["inference_guard"] = {"peak_swap_pages_s": i, "generation": {"cooldowns": [{}, {}]}}
        new_ssd_attempt(state)
        assert state["inference_guard"] == {}
    assert [r["peak_swap_pages_s"] for r in state["ssd_guard_history"]] == list(range(4, 12))
    assert len(state["ssd_guard_history"][-1]["generation"]["cooldowns"]) == 2


def test_streaming_a_partial_tool_cannot_override_time_limit():
    class Streaming:
        provider = "local"
        supports_native_tools = True
        model = "test"

        def generate(self, *args, **kwargs):
            for _ in range(5):
                kwargs["on_text"]("chunk")
                time.sleep(.015)
            return {"tool_calls": [{"name": "write"}]}

    calls = []
    guard = LocalInferenceScheduler(Streaming(), wait_timeout=.03, probe=ResourceSnapshot)
    guard.guard_probe = ResourceSnapshot
    with pytest.raises(InferencePaused, match="time limit"):
        guard.generate([], [], on_text=calls.append)
    assert calls


@pytest.mark.parametrize("free,thermal,allowed", [(32, "nominal", True), (10, "nominal", False),
                                                 (32, "critical", False), (32, "serious", False)])
def test_ssd_cooldown_is_scoped_to_noncritical_owned_process(monkeypatch, free, thermal, allowed):
    from modai.models import metal
    from unittest.mock import Mock

    client = LlamaCppClient("llamacpp:fake", 10, 4096)
    client._process = Mock()
    client._process.poll.return_value = None
    cooldown = Mock(return_value=True)
    monkeypatch.setattr(metal, "cool_owned_server", cooldown)
    guard = CallGuard(client, ResourceSnapshot, 10, {})
    guard.loading = True
    snap = ResourceSnapshot(free_percent=free, swapout_pages_per_second=9000)
    assert not guard._cool_ssd(snap, thermal)
    client.ssd_profile = True
    assert guard._cool_ssd(snap, thermal) is allowed
    assert cooldown.call_count == int(allowed)
    if allowed:
        assert cooldown.call_args.args[0] is client._process
        assert cooldown.call_args.kwargs["deadline"] == guard.started + 10
        first = cooldown.call_args.kwargs["receipt"]
        assert first is guard.record["loading"]
        guard.loading = False
        assert guard._cool_ssd(snap, thermal)
        assert cooldown.call_args.kwargs["receipt"] is guard.record["generation"]
        assert cooldown.call_args.kwargs["receipt"] is not first
    client._process = None
