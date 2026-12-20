import json
from pathlib import Path
import shutil
import subprocess

import httpx
import pytest

from modai.models.magnitude import StrataClient
from modai.models.readiness import check, inspect
from modai.orchestration.scheduler import InferencePaused, ResourceSnapshot


def run_probe(record, calls, *, reply="OK", finish="stop", loaded=True, probe=ResourceSnapshot,
              deadline=None, tools=None):
    def serve(req):
        assert req.url.host == "127.0.0.1" and req.url.port == 8080
        if req.url.path == "/v1/models":
            row = {"id": "test", "owned_by": "strata", "status": {"value": "loaded"},
                   "architecture": {"output_modalities": ["text"]}, "limit": {"context": 2048}}
            return httpx.Response(200, json={"data": [row] if loaded else []})
        calls.append(json.loads(req.content))
        if finish == "error":
            return httpx.Response(503, text="PRIVATE SERVER LOG")
        return httpx.Response(200, json={"choices": [{"finish_reason": finish,
                              "message": {"content": reply, "tool_calls": tools}}],
                              "usage": {"prompt_tokens": 12, "completion_tokens": 1}})
    client = StrataClient("strata:test", 2, transport=httpx.MockTransport(serve))
    try:
        return check(client, client.model, record, 2, probe=probe, deadline=deadline)
    finally:
        client.http.close()


def test_gate_exercises_generation_with_no_task_or_tools():
    record, calls = {}, []
    assert run_probe(record, calls)["context"] == 2048
    assert record["status"] == "ready" and record["samples"] == 4 and record["output_tokens"] == 1
    call, = calls
    assert call["messages"] == [{"role": "user", "content": "Reply only OK"}]
    assert not call.get("tools") and call["max_tokens"] == 6 and call["reasoning_effort"] == "none"


@pytest.mark.parametrize("kwargs", [
    {"reply": ""}, {"reply": "OK", "finish": "length"}, {"reply": "PRIVATE"},
    {"finish": "error"}, {"reply": "OK", "tools": [{"id": "1", "type": "function",
        "function": {"name": "edit", "arguments": "{}"}}]},
])
def test_gate_refuses_bad_generation(kwargs):
    record, calls = {}, []
    with pytest.raises(InferencePaused):
        run_probe(record, calls, **kwargs)
    assert record["status"] == "paused" and record["phase"] == "generate"
    assert "PRIVATE" not in json.dumps(record)


@pytest.mark.parametrize("kwargs", [
    {"loaded": False}, {"deadline": 0}, {"probe": lambda: ResourceSnapshot(free_percent=9)},
    {"probe": lambda: ResourceSnapshot(thermal="serious")},
    {"probe": lambda: ResourceSnapshot(swapout_pages_per_second=65)},
])
def test_gate_prevents_inference(kwargs):
    record, calls = {"status": "ready"}, []
    with pytest.raises(InferencePaused):
        run_probe(record, calls, **kwargs)
    assert record["status"] == "paused" and not calls


def test_pressure_after_generation_prevents_task():
    record, calls = {}, []
    with pytest.raises(InferencePaused):
        run_probe(record, calls, probe=lambda: ResourceSnapshot(free_percent=9 if calls else 50))
    assert record["phase"] == "after" and record["min_free_percent"] == 9


@pytest.mark.parametrize("model", [None, "ollama", "openai:model", "strata: bad"])
def test_inspect_requires_local_strata(model):
    with pytest.raises(ValueError):
        inspect(model, 60)


@pytest.mark.skipif(not shutil.which("c++"), reason="requires a C++ compiler")
def test_stream_controller_slows_on_pressure_and_recovers_gradually(tmp_path):
    src = tmp_path / "test.cpp"
    src.write_text("""
#include "adaptive.hpp"
#include <assert.h>
int main() {
    AdaptiveStream control;
    auto steady = [&](){ control.observe(1400, 30, 0); };
    steady(); steady(); assert(control.rate == 192);
    steady(); assert(control.rate == 224);
    control.observe(2000, 30, 64); assert(control.rate == 112);
    control.observe(2000, 8, 0); assert(control.rate == 96);
    for (int i=0; i<200; ++i) steady();
    assert(control.rate == 768);
    for (int i=0; i<30; ++i) control.observe(40, 25, 0);
    assert(control.rate == 96);
    for (int i=0; i<30; ++i) steady();
    assert(control.rate > 96);
    control.observe(2000, -1, -1); assert(control.rate == 96);
}
""")
    binary = tmp_path / "controller"
    lab = Path(__file__).resolve().parents[1] / "scripts" / "compact"
    subprocess.run(["c++", "-std=c++17", "-I", str(lab), str(src), "-o", str(binary)], check=True, timeout=60)
    subprocess.run([str(binary)], check=True, timeout=5)


def test_compact_resume_requires_unanswered_first_turn(tmp_path):
    from modai.core.session import SessionStore
    from modai.core.ssd_edit import interrupted_insertion

    session = SessionStore(tmp_path)
    session.append_message({"role": "user", "content": "insert a guard"})
    session.append({"type": "event", "kind": "ssd_insertion"})
    assert not interrupted_insertion(session)
    session.append({"type": "event", "kind": "model_failed"})
    session.append({"type": "compaction", "messages": []})
    assert interrupted_insertion(session)
    session.append_message({"role": "assistant", "content": "some work"})
    session.append({"type": "compaction", "messages": []})
    assert not interrupted_insertion(session)


@pytest.mark.parametrize("kind", ["steering_count", "tool_started", "tool_finished", "model_finished"])
def test_compact_resume_never_discards_intervening_work(tmp_path, kind):
    from modai.core.session import SessionStore
    from modai.core.ssd_edit import interrupted_insertion

    session = SessionStore(tmp_path)
    session.append_message({"role": "user", "content": "insert a guard"})
    for event in ("ssd_insertion", "model_failed", kind):
        session.append({"type": "event", "kind": event})
    assert not interrupted_insertion(session)


def test_readiness_accepts_workspace_supplied_by_macos_launcher(tmp_path, monkeypatch, capsys):
    import orchestrator
    from modai.models import readiness

    calls = []

    def inspect_model(model, timeout):
        calls.append((model, timeout))
        return {"status": "ready"}

    monkeypatch.setattr(readiness, "inspect", inspect_model)
    args = ["--workspace", str(tmp_path), "--readiness", "--model", "strata:unit"]
    assert orchestrator.main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ready"
    assert orchestrator.main(args + ["--allow-write", "edit my project"]) == 1
    assert calls == [("strata:unit", 120)]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("value", ["", "-1", "0", "65536", "abc", "8080/path", "8111@example.org", "１２"])
def test_bad_port_never_changes_the_host(monkeypatch, value):
    monkeypatch.setenv("MODAI_STRATA_PORT", value)
    with pytest.raises(ValueError, match="MODAI_STRATA_PORT"):
        StrataClient("strata:test", 2)


def test_alternate_port_keeps_strata_on_loopback(monkeypatch):
    monkeypatch.setenv("MODAI_STRATA_PORT", "18089")
    def server(request):
        assert str(request.url) == "http://127.0.0.1:18089/v1/models"
        return httpx.Response(200, json={"data": []})
    client = StrataClient("strata:test", 2, transport=httpx.MockTransport(server))
    with client.http:
        assert client.list() == {"models": []}
