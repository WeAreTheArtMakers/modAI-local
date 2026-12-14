import json
from types import SimpleNamespace

import pytest

import providers
from modai.models.cloud_coder import CodingTransport
from scripts import benchmark_cloud as bench


@pytest.mark.parametrize("provider,model,sampling", [
    ("openai", "gpt-6.3-astra", False),
    ("anthropic", "claude-opus-5-5", False),
    ("anthropic", "claude-opus-4-7", False),
    ("anthropic", "claude-opus-4-6", True),
])
def test_current_writer_payloads_and_identity(monkeypatch, provider, model, sampling):
    monkeypatch.setattr(providers, "api_key_for", lambda _: "test")
    def send(self, url, payload, headers):
        assert ("temperature" in payload) is sampling and "tools" not in payload
        assert payload["model"] == model
        usage = dict(input_tokens=17, output_tokens=4)
        if provider == "openai":
            assert url.endswith("/v1/responses") and payload["max_output_tokens"] == 2048
            return dict(status="completed", output_text="done", model=model + "-2026-01-01", usage=usage)
        assert url.endswith("/v1/messages") and payload["max_tokens"] == 2048
        return dict(stop_reason="end_turn", model=model, usage=usage,
                    content=[dict(type="thinking", thinking="discard"), dict(type="text", text="done")])
    monkeypatch.setattr(providers.CloudClient, "_request", send)
    result = CodingTransport(provider, model).chat(messages=[dict(role="user", content="write code")])
    assert result["model_verified"] and result["message"]["content"] == "done"


GOOD = '''def physical_rows(text, keepends):
    if not text: return []
    lines = text.split("\\n")
    i = 0
    while keepends and i < len(lines) - 1:
        lines[i] += "\\n"
        i += 1
    if text.endswith("\\n"): lines.pop()
    return lines

def retry_workers(previous, capacity, timed_out, seconds_left):
    if not timed_out or seconds_left < 60: return 0
    if type(previous) is not int or type(capacity) is not int: return 0
    if previous < 1 or capacity < 1: return 0
    return min(capacity, 2)
'''


def test_benchmark_accepts_regular_python_and_catches_wrong_newlines(tmp_path):
    result = bench.evaluate(bench.source(GOOD), tmp_path)
    assert result["passed"] == result["strict_passed"] == result["total"] == 38 and result["repeat_250_ms"] is not None
    extra = GOOD.replace("if not text", "if not isinstance(text, str) or not text")
    result = bench.evaluate(extra, tmp_path)
    assert result["passed"] == 38 and result["strict_passed"] == 14
    assert result["invalid_times_handled"] == 0 and result["invalid_times_total"] == 3
    guarded = GOOD.replace("if not timed_out", "if type(seconds_left) is not int or not timed_out")
    assert bench.evaluate(guarded, tmp_path)["invalid_times_handled"] == 3
    wrong = GOOD.replace('if not text: return []', 'return text.splitlines(keepends)')
    result = bench.evaluate(bench.source(wrong), tmp_path)
    assert result["physical_rows"] < 24 and result["retry_workers"] == 14
    assert result["repeat_250_ms"] is None


def test_mismatched_api_model_is_not_scored(monkeypatch):
    monkeypatch.setattr(CodingTransport, "chat", lambda *a, **kw: {"model_verified": False})
    assert bench.measure("openai", "api")["status"] == "model_mismatch"


@pytest.mark.parametrize("bad", ["import os", "print(1)", "name = open('file')", "return text.__class__"])
def test_benchmark_rejects_non_task_code(bad):
    with pytest.raises(ValueError):
        bench.source(GOOD.replace("if not text: return []", bad))


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_cli_uses_fixed_prompt_and_never_returns_provider_content(monkeypatch, provider):
    method = "chatgpt" if provider == "openai" else "claude.ai"
    monkeypatch.setattr(bench, "native_session", lambda client, cwd: (method, "/native/" + client, {"LANG": "C"}))
    def respond(cmd, **kwargs):
        assert cmd[0].startswith("/native/") and kwargs["env"] == {"LANG": "C"}
        assert kwargs["input"] == bench.TASK and bench.MODELS[provider] in cmd
        if provider == "openai":
            assert "--ephemeral" in cmd and "read-only" in cmd
            rows = [{"type": "item.completed", "item": {"type": "agent_message", "text": GOOD}},
                    {"type": "turn.completed", "usage": {"input_tokens": 87, "output_tokens": 13}}]
            stdout = "\n".join(map(json.dumps, rows))
        else:
            assert cmd[cmd.index("--tools") + 1] == ""
            stdout = json.dumps(dict(subtype="success", modelUsage={bench.MODELS[provider]: {}},
                                     result=GOOD, usage={"input_tokens": 87, "output_tokens": 13}))
        return SimpleNamespace(returncode=0, stdout=stdout)
    monkeypatch.setattr(bench.subprocess, "run", respond)
    monkeypatch.setattr(bench, "evaluate", lambda code, path: {"passed": 38, "strict_passed": 38})
    report = bench.measure(provider, "cli")
    assert report["status"] == "pass" and report["input_tokens"] == 87
    assert "def physical_rows" not in json.dumps(report)


def test_missing_credentials_not_reported_as_provider_latency(monkeypatch):
    from providers import MissingAPIKey

    def missing(self, **kwargs):
        raise MissingAPIKey("do not include transport details")

    monkeypatch.setattr(CodingTransport, "chat", missing)
    result = bench.measure("openai", "api")
    assert result["status"] == "missing_api_key"
    assert "request_seconds" not in result and "do not include" not in str(result)


def test_identity_is_not_restored_by_a_later_matching_response(monkeypatch):
    replies = iter(["other-model", "expected"])
    monkeypatch.setattr(providers, "api_key_for", lambda _: "fixture")
    monkeypatch.setattr(providers.CloudClient, "_request", lambda *a, **kw: dict(
        status="completed", output_text="done", model=next(replies),
        usage=dict(input_tokens=12, output_tokens=1)))
    client = CodingTransport("openai", "expected")
    for _ in range(2):
        client.chat(messages=[dict(role="user", content="done")])
        assert client.identity_confirmed is False
