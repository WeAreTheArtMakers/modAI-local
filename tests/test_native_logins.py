"""Native sign-in checks should never print account data or make a model request."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import orchestrator
from modai.models import logins
from scripts import benchmark_cloud as benchmark


@pytest.fixture
def clients(tmp_path, monkeypatch):
    workspace = tmp_path / "project"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    for name in ("CODEX", "CLAUDE"):
        monkeypatch.setenv(f"MODAI_{name}_CLI", str(tmp_path / name.lower()))
    return workspace


def test_login_diagnostic_is_private_and_independent(clients, monkeypatch, capsys):
    monkeypatch.setenv("OPENAI_API_KEY", "sentinel")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sentinel")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sentinel")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "sentinel")
    monkeypatch.setenv("PATH", f"{clients}:.:/usr/bin")
    calls = []

    def respond(cmd, **kwargs):
        assert "sentinel" not in str(kwargs["env"])
        assert kwargs["stdin"] == subprocess.DEVNULL and kwargs["timeout"] <= 10
        assert Path(kwargs["cwd"]) != clients and not list(Path(kwargs["cwd"]).iterdir())
        assert str(clients) not in kwargs["env"]["PATH"]
        calls.append(cmd[1:])
        details = dict(loggedIn=True, authMethod="claude.ai", apiProvider="firstParty",
                       email="sentinel@example.org", orgId="sentinel")
        stdout = json.dumps(details) if "auth" in cmd else ""
        return SimpleNamespace(stdout=stdout, stderr="Logged in using ChatGPT\nsentinel", returncode=0)

    monkeypatch.setattr(logins.subprocess, "run", respond)
    assert orchestrator.main(["--check-logins", "--language", "en"]) == 0
    assert calls == [["login", "status"], ["auth", "status", "--json"]]
    output = capsys.readouterr().out
    assert "chatgpt" in output and "claude.ai" in output and "sentinel" not in output
    assert orchestrator.main(["--check-logins", "--auto-mode", "task"]) == 1
    assert len(calls) == 2


@pytest.mark.parametrize("client,stdout,error,code,expected", [
    ("codex", "", "Not logged in", 1, "signed_out"),
    ("codex", "", "Logged in using an API key sk-xxxx", 0, "api_key"),
    ("codex", "", "Logged in using ChatGPT", 1, "unknown"),
    ("claude", '{"loggedIn":false}', "", 1, "signed_out"),
    ("claude", '{"loggedIn":true,"authMethod":"api_key_helper"}', "", 0, "api_key"),
    ("claude", '{"loggedIn":true,"authMethod":"claude.ai","apiProvider":"thirdParty"}', "", 0, "other"),
    ("claude", '{"loggedIn":"true","authMethod":"claude.ai"}', "", 0, "unknown"),
    ("claude", "bad json", "secret", 0, "unknown"),
])
def test_status_classification(client, stdout, error, code, expected):
    result = SimpleNamespace(stdout=stdout, stderr=error, returncode=code)
    assert logins._parse(client, result) == expected


def test_reject_project_client_and_bound_wait(clients, monkeypatch):
    monkeypatch.setenv("MODAI_CODEX_CLI", str(clients / "bin" / "codex"))

    def timed_out(cmd, **kwargs):
        assert cmd[1] == "auth"
        raise subprocess.TimeoutExpired(cmd, 10)

    monkeypatch.setattr(logins.subprocess, "run", timed_out)
    assert logins.check_logins(clients) == {"codex": "untrusted_path", "claude": "timeout"}


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
@pytest.mark.parametrize("status", ["api_key", "unknown", "signed_out", "not_installed"])
def test_benchmark_requires_native_login(monkeypatch, provider, status):
    monkeypatch.setattr(benchmark, "native_session", lambda *args: (status, "client", {}))
    monkeypatch.setattr(benchmark.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected provider call"))
    assert benchmark.measure(provider, "cli")["status"] == f"cli_{status}"
