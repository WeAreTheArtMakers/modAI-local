"""Portable checks. No Metal device, model file or external server needed."""

from types import SimpleNamespace
import json

import httpx
import pytest

from modai.models import expert_cache as ec, hardware
from modai.models.local import local_client, local_http
from modai.models.llamacpp import LlamaCppClient
from modai.models.magnitude import StrataClient
from modai.orchestration.continuity import wait_for_host
from modai.orchestration.scheduler import ResourceSnapshot


def snapshot(gib=16, free=60, rate=0):
    return ResourceSnapshot(gib << 30, free, swapout_pages_per_second=rate)


@pytest.mark.parametrize("host,latency,cap,expect", [
    (snapshot(16, 70), .3, None, 2048), (snapshot(16), .3, None, 2048),
    (snapshot(16, 56), 5, None, 1024), (snapshot(16, 51), .3, None, 512), (snapshot(16, 49), 5, None, 256),
    (snapshot(16, 45), .3, None, 128), (snapshot(8), .3, None, 128),
    (snapshot(32), 4, None, 2048), (snapshot(64), 4, None, 2048),
    (snapshot(64, rate=1), 4, None, 128), (snapshot(64, 28), 5, None, 128),
    (snapshot(64), 5, 256, 256), (ResourceSnapshot(), None, None, 128),
])
def test_cache_policy(host, latency, cap, expect):
    assert ec.choose(host, {"p95_ms": latency}, cap)["selected_mib"] == expect


def test_large_cache_must_fit_the_memory_gate():
    info = dict(estimate={"metal_mib": 3400}, predictive_prefill={"admission_mib": 5200})
    assert ec.admitted(info, 16384, 47)
    assert not ec.admitted(info, 16384, 46)
    info["predictive_prefill"]["admission_mib"] = 3200
    assert ec.admitted(info, 16384, 42)


def test_cache_backoff_bound_to_same_writer():
    state = dict(ssd={"adaptive_cache": {"selected_mib": 1024}})
    assert ec.retry_cap(state) is None
    state["pressure_recovery"] = {"action": "same_writer"}
    assert ec.retry_cap(state) == 512
    state["ssd"]["adaptive_cache"]["selected_mib"] = 128
    assert ec.retry_cap(state) == 128
    state["ssd"] = {"expert_cache_mib": 512}
    assert ec.retry_cap(state) is None


def test_probe_alignment_budget_and_failed_completion(tmp_path, monkeypatch):
    p = tmp_path / "s.gguf"
    p.write_bytes(bytes(256 * 4096))
    seen = []
    read = ec.os.pread
    def track(fd, n, offset):
        seen.append((offset, n))
        return read(fd, n, offset)
    monkeypatch.setattr(ec.os, "pread", track)
    spans = [(p, i * 8192 + 1, (i+1) * 8192) for i in range(64)]
    result = ec.probe_spans(spans)
    assert result["bytes"] == 65536 and result["depth"] == 2
    assert len(set(seen)) == 16 and all(o % 8192 == 4096 and n == 4096 for o, n in seen)
    assert not ec.probe_spans([(p, 3, 63)])["reads"]
    monkeypatch.setattr(ec.os, "pread", lambda *_: b"")
    with pytest.raises(ValueError, match="Short GGUF"):
        ec.probe_spans(spans)


def test_wait_before_checkout_respects_original_deadline():
    clock = [0]
    opts = dict(clock=lambda: clock[0], sleep=lambda n: clock.__setitem__(0, clock[0] + n))
    assert wait_for_host("high", 12, lambda: "high", lambda *_: None, **opts) == "high"
    assert clock == [12]
    assert wait_for_host("high", 20, lambda: None, lambda *_: None, **opts) is None
    assert clock == [17]


def test_route_by_scope_preserves_evidence_and_risk():
    options = [dict(model=name, bytes=gib << 30) for name, gib in [("big", 5), ("small", 1)]]
    def choose(category="repair", pressure=None, **kw):
        return hardware.order(options, ["big", "small"], snapshot(), pressure or {}, category=category, **kw)
    assert choose()[0] == "small"
    assert choose("tests")[1]["policy"] == "small_writer"
    assert choose("multi")[0] == choose("compat")[0] == "big"
    assert choose(proven="big")[0] == "big"
    assert choose(pressure={"small": 2})[0] == "big"
    assert choose(evidence=[dict(model="small", score=.2, weight=3)])[0] == "big"


def test_strata_routes_by_local_id(monkeypatch):
    efforts = []

    def serve(req):
        assert req.url.host == "127.0.0.1" and req.url.port == 8080
        assert "authorization" not in req.headers
        if req.url.path == "/v1/models":
            text = {"id": "test", "owned_by": "strata", "status": {"value": "loaded"},
                    "architecture": {"output_modalities": ["text"]}, "limit": {"context": 4096, "output": 80}}
            return httpx.Response(200, json={"data": [text, text, {"id": "\n"},
                {**text, "id": "image", "architecture": {"output_modalities": ["image"]}},
                {**text, "id": "other", "owned_by": "another"},
                {**text, "id": "cold", "status": {"value": "unloaded"}}]})
        assert req.url.path == "/v1/chat/completions" and json.loads(req.content)["model"] == "test"
        assert json.loads(req.content)["max_tokens"] == 80
        efforts.append(json.loads(req.content).get("reasoning_effort"))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "OK"}}]})
    client = local_client(SimpleNamespace(model_timeout_seconds=2), "strata:test")
    assert isinstance(client, StrataClient)
    local_http(client).close()
    client = StrataClient("strata:test", 2, transport=httpx.MockTransport(serve))
    with client.http:
        assert client.list()["models"] == [{"model": "strata:test", "context": 4096, "output": 80}]
        assert client.chat(model="strata:test", messages=[], options={})["message"]["content"] == "OK"
        for think in (False, True):
            client.chat(model="strata:test", messages=[], options={}, think=think)
        assert efforts == [None, "none", None]
        with pytest.raises(ValueError):
            client.show("strata:other")


def test_strata_missing_model_never_sends_request():
    def serve(req):
        assert req.method == "GET"
        return httpx.Response(200, json={"data": []})
    client = StrataClient("strata:test", 1, transport=httpx.MockTransport(serve))
    with client.http, pytest.raises(ValueError, match="advertise"):
        client.chat(model="strata:test", messages=[], options={})


def test_report_engine_counts_only_for_valid_outputs():
    c = LlamaCppClient("llamacpp:demo", 1, 2048)
    c.ssd_profile = True
    c._record_timings({"predicted_n": 0, "predicted_per_second": 990})
    assert not c.stats
    c._record_timings({"predicted_n": 8, "prompt_ms": 12.4, "predicted_ms": float("nan"),
                       "draft_n_accepted": 2, "text": "untrusted"})
    assert c.stats["last_completed_timings"] == {"predicted_n": 8, "prompt_ms": 12.4, "draft_n_accepted": 2}
