import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import orchestrator
import providers
from config import Settings
from modai.core.budget import allocate, tune_progress
from modai.core.completion import check_twice
from modai.core.continuity import Continuity
from modai.core.decisions import Decisions
from modai.core.long_memory import LongMemory
from modai.models.capabilities import project_choices
from modai.models.cloud_coder import CodingTransport
from modai.orchestration.durable import git
from modai.orchestration.scheduler import ResourceSnapshot
from modai.quality.strategies import family, diversify


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    root = tmp_path.resolve() / "src"
    root.mkdir()
    (root / "prices.py").write_text("def total(items): return sum(items[:1])\n")
    (root / "test_prices.py").write_text(
        "from prices import total\ndef test_total(): assert total([3,4]) == 7\n"
    )
    git(root, "init", "-q")
    git(root, "add", ".")
    git(
        root,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qm",
        "cart",
    )
    return root


def test_decision_concepts(repo):
    d = Decisions(Continuity(LongMemory(repo, "guarded"), repo, "guarded"))
    d.save("privacy", "Keep offline")
    d.save("price", "Retry once", ["prices.py"], ["privacy"])
    d.save("price", "Timeout after 10s")
    assert d.recall("Yeniden dene", repo) == []
    assert d.recall("Zaman aşımı", repo) == [
        "price@2 Timeout after 10s",
        "privacy@1 Keep offline",
    ]
    assert d.recall("Deadline in other.py", repo) == []


def test_scope_specialist(repo):
    for n, oracle in enumerate(["sum", "sum", "gap", "gap", "gap"]):
        folder = orchestrator.RUNS / str(n)
        folder.mkdir(parents=True)
        ok = oracle == "sum"
        verdict = "PASS" if ok else "FAIL"
        state = dict(
            model_plan=dict(category="repair"),
            write_allowed=True,
            model="m",
            workspace=str(repo),
            changed_paths=["prices.py"],
            engine="coding-harness",
            probes=dict(oracle=oracle),
            verification=dict(
                verdict=verdict, checks=[dict(name="acceptance", verdict=verdict)]
            ),
            status="completed" if ok else "needs_attention",
        )
        (folder / "state.json").write_text(json.dumps(state))
    data, scope = project_choices(
        repo, orchestrator.RUNS, "repair", "unknown", ["prices.py"], "sum"
    )
    assert data == {"m": [True, True]} and scope["m"] == "oracle:sum"


def test_diversity_and_pacing():
    assert family("return a+b", "return a-b") == "arithmetic"
    assert diversify(["a", "a", "b", "c"], str, {"a": 2}) == ["b", "c", "a", "a"]
    policy = {}
    budget = allocate(4096, 2048, "repair", ResourceSnapshot(free_percent=17), 10, 0)
    tune_progress(budget, policy, 1)
    assert policy["progress_delay"] == 4 and budget["tool_excerpt"] == 400
    tune_progress(budget, policy, 0)
    assert not policy["progress_delay"]


def test_contract_requires_stable_replay_and_clean_scope(repo):
    passed = SimpleNamespace(
        verdict="PASS",
        checks=[
            SimpleNamespace(name=name, verdict="PASS")
            for name in ("pytest", "acceptance", "test_integrity", "parent_acceptance")
        ],
    )
    h = SimpleNamespace(
        workspace=repo,
        probes=dict(target="prices.py:total"),
        parent_contracts=[{}],
        privacy_profile="guarded",
        coding_tools=SimpleNamespace(mutated_paths={"prices.py"}, protected={}),
        session=SimpleNamespace(pending=lambda: False, aborted=False),
        events=SimpleNamespace(emit=lambda *a, **kw: None),
        finish_base=(
            git(repo, "rev-parse", "HEAD").decode().strip(),
            git(repo, "write-tree").decode().strip(),
        ),
    )
    (repo / "prices.py").write_text("def total(items): return sum(items)\n")
    reports = iter([passed, SimpleNamespace(verdict="FAIL"), passed, passed])
    h._verify = lambda: next(reports)
    assert check_twice(h) is None
    assert check_twice(h) is passed
    (repo / "extra").write_text("unexpected")
    assert check_twice(h) is None


@pytest.mark.parametrize("provider", ["openai", "anthropic", "google", "groq"])
def test_cloud_adapters(provider, monkeypatch):
    monkeypatch.setattr(providers, "api_key_for", lambda provider: "dummy")
    usage = dict(input_tokens=12, output_tokens=3)
    replies = dict(
        openai=dict(output_text="ok", usage=usage),
        anthropic=dict(content=[dict(type="text", text="ok")], usage=usage),
        google=dict(
            candidates=[dict(content=dict(parts=[dict(text="ok")]))],
            usageMetadata=dict(promptTokenCount=12, candidatesTokenCount=3),
        ),
        groq=dict(
            choices=[dict(message=dict(content="ok"))],
            usage=dict(prompt_tokens=12, completion_tokens=3),
        ),
    )

    def request(self, url, payload, headers):
        assert "tools" not in payload and "sk-" + "x" * 48 not in json.dumps(payload)
        return replies[provider]

    monkeypatch.setattr(providers.CloudClient, "_request", request)
    client = CodingTransport(provider, "demo", 10)
    answer = client.chat(messages=[dict(role="user", content="key sk-" + "x" * 48)])
    assert answer["message"]["content"] == "ok" and answer["prompt_eval_count"] == 12
    with pytest.raises(ValueError):
        client.chat(messages=[dict(role="user", content="-----BEGIN PRIVATE KEY-----")])


@pytest.mark.parametrize("provider", [None, "openai", "anthropic", "google", "groq"])
def test_writer_and_advisors(repo, monkeypatch, provider):
    credential = "fixture-only-credential"
    monkeypatch.setattr(providers, "api_key_for", lambda provider: credential)
    monkeypatch.setattr(
        orchestrator,
        "load_settings",
        lambda: Settings(
            workspace=str(repo),
            cloud_enabled=provider is not None,
            cloud_provider=provider or "openai",
            cloud_model="demo",
        ),
    )
    calls = []

    def request(req, timeout):
        assert req.get_method() == "POST" and timeout > 0
        payload = json.loads(req.data)
        assert credential not in req.full_url and credential not in str(payload)
        assert any(credential in value for _, value in req.header_items())
        calls.append(payload)
        if len(calls) <= 3:
            assert "items[:1]" not in str(payload)
            text = "Preserve discounts."
        elif len(calls) == 4:
            text = json.dumps(
                {
                    "tool": "edit",
                    "args": {
                        "path": "prices.py",
                        "edits": [{"old": "sum(items[:1])", "new": "sum(items)"}],
                    },
                }
            )
        else:
            text = "Done."
        usage = dict(input_tokens=20, output_tokens=5)
        replies = dict(
            openai=dict(
                status="completed",
                output=[dict(content=[dict(type="output_text", text=text)])],
                usage=usage,
            ),
            anthropic=dict(
                stop_reason="end_turn", content=[dict(type="text", text=text)], usage=usage
            ),
            google=dict(
                candidates=[dict(finishReason="STOP", content=dict(parts=[dict(text=text)]))],
                usageMetadata=dict(promptTokenCount=20, candidatesTokenCount=5),
            ),
            groq=dict(
                choices=[dict(finish_reason="stop", message=dict(content=text))],
                usage=dict(prompt_tokens=20, completion_tokens=5),
            ),
        )
        return io.BytesIO(json.dumps(replies[provider]).encode())

    # Exercise request serialization and provider decoding without sending data.
    monkeypatch.setattr(providers, "urlopen", request)
    rc = orchestrator.main(
        [
            "--workspace",
            str(repo),
            "--cloud-coder",
            "--internet",
            "--allow-cloud",
            "--allow-write",
            "--trust-project-commands",
            "--advisors",
            "3",
            "--auto-mode",
            "--finish-on-pass",
            "--acceptance",
            "prices.py:total",
            "--oracle",
            "sum",
            "Fix prices.py",
        ]
    )
    if provider is None:
        assert rc != 0 and not calls
        return
    assert rc == 0
    state = json.loads(next(orchestrator.RUNS.glob("*/state.json")).read_text(encoding="utf-8"))
    assert state["status"] == "completed" and state["verification"]["verdict"] == "PASS"
    assert state["usage"]["cloud_tokens"] == 100 and not state["usage"]["local_tokens"]
    assert state["advisors"]["workers"] == 3 and len(calls) == 4
    git(repo, "apply", "--check", state["patch"])
    assert not git(repo, "status", "--porcelain")


@pytest.mark.parametrize(
    "provider,reply",
    [
        ("google", dict(candidates=[{"finishReason": "MAX_TOKENS"}])),
        ("openai", dict(status="incomplete")),
        ("anthropic", dict(stop_reason="max_tokens")),
        (
            "groq",
            dict(
                choices=[dict(finish_reason="length", message=dict(content="partial"))],
                usage=dict(prompt_tokens=10, completion_tokens=10),
            ),
        ),
    ],
)
def test_partial_cloud_actions_rejected(monkeypatch, provider, reply):
    monkeypatch.setattr(providers, "api_key_for", lambda provider: "dummy")
    monkeypatch.setattr(providers.CloudClient, "_request", lambda *args: reply)
    with pytest.raises(providers.CloudRequestError, match="incomplete_response"):
        CodingTransport(provider, "demo", 10).chat(
            messages=[dict(role="user", content="fix")]
        )


def test_cloud_budget_stops_before_edit_and_reauthorizes(repo, monkeypatch):
    monkeypatch.setattr(providers, "api_key_for", lambda provider: "dummy")
    monkeypatch.setattr(
        orchestrator,
        "load_settings",
        lambda: Settings(
            workspace=str(repo),
            cloud_enabled=True,
            cloud_provider="openai",
            cloud_model="demo",
        ),
    )
    replies = []

    def request(*args):
        replies.append(1)
        return {
            "output_text": json.dumps(
                {
                    "tool": "edit",
                    "args": {
                        "path": "prices.py",
                        "edits": [{"old": "sum(items[:1])", "new": "sum(items)"}],
                    },
                }
            ),
            "usage": {"input_tokens": 990, "output_tokens": 10},
        }

    monkeypatch.setattr(providers.CloudClient, "_request", request)
    flags = [
        "--workspace",
        str(repo),
        "--cloud-coder",
        "--internet",
        "--allow-cloud",
        "--allow-write",
        "--trust-project-commands",
        "--auto-mode",
    ]
    assert (
        orchestrator.main(
            [
                *flags,
                "--cloud-token-budget",
                "1000",
                "--finish-on-pass",
                "--acceptance",
                "prices.py:total",
                "--oracle",
                "sum",
                "Fix prices.py",
            ]
        )
        != 0
    )
    folder = next(orchestrator.RUNS.iterdir())
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert (
        state["phase"] == "cloud_budget"
        and not state["changed_paths"]
        and len(replies) == 1
    )
    assert (
        orchestrator.main(
            [*flags, "--cloud-token-budget", "1000", "--resume", folder.name]
        )
        != 0
    )
    assert len(replies) == 1
    assert (
        orchestrator.main(
            [*flags, "--cloud-token-budget", "4000", "--resume", folder.name]
        )
        == 0
    )
    assert (
        len(replies) == 2
        and json.loads((folder / "state.json").read_text(encoding="utf-8"))["usage"]["cloud_tokens"]
        == 2000
    )


def test_automatic_salvage_after_stalled_writer(repo, monkeypatch):
    from modai.models.base import ModelResponse, ToolCall
    from modai.models.fake import ScriptedRuntime

    runtime = ScriptedRuntime(
        [
            ModelResponse(
                tool_calls=[
                    ToolCall(
                        "1",
                        "edit",
                        dict(
                            path="prices.py",
                            edits=[dict(old="sum(items[:1])", new="sum(items)")],
                        ),
                    )
                ]
            ),
            RuntimeError("writer unavailable"),
        ]
    )
    runtime.options = {"num_predict": 2048}
    monkeypatch.setattr(
        orchestrator.Orchestrator, "_harness_runtime", lambda self, size: runtime
    )
    monkeypatch.setattr(
        orchestrator, "load_settings", lambda: Settings(workspace=str(repo))
    )
    monkeypatch.setattr(
        orchestrator, "mac_resource_snapshot", lambda: ResourceSnapshot(free_percent=80)
    )
    rc = orchestrator.main(
        [
            "--workspace",
            str(repo),
            "--auto-mode",
            "--mode",
            "solo",
            "--allow-write",
            "--trust-project-commands",
            "--acceptance",
            "prices.py:total",
            "--oracle",
            "sum",
            "Fix prices.py",
        ]
    )
    assert rc != 0
    state = json.loads(next(orchestrator.RUNS.glob("*/state.json")).read_text(encoding="utf-8"))
    assert state["status"] == "needs_attention" and not state.get("patch")
    assert state["recovery"]["status"] == "verified_candidate"
    git(repo, "apply", "--check", state["recovery"]["patch"])
    assert not git(repo, "status", "--porcelain")


def test_parent_regression_blocks_passing_child(repo):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    from modai.quality.probes import compile_contract

    (repo / "prices.py").write_text(
        "def total(items): return sum(items) if items != [0] else 99\n"
    )
    (repo / "stock.py").write_text("def gap(a,b): return abs(a-b)\n")
    h = CodingHarness(
        runtime=ScriptedRuntime([]),
        workspace=repo,
        run_dir=repo.parent / "check",
        task="Fix stock.py",
        allow_project_commands=True,
    )
    h.probes = compile_contract(repo, "stock.py:gap", h.task, "guarded", "gap")
    h.parent_contracts = [
        compile_contract(repo, "prices.py:total", "Fix prices.py", "guarded", "sum")
    ]
    h.coding_tools.mutated_paths.add("stock.py")
    report = h._verify()
    checks = {c.name: c.verdict for c in report.checks}
    assert checks["pytest"] == checks["acceptance"] == "PASS"
    assert checks["parent_acceptance"] == report.verdict == "FAIL"


def test_discovery_separates_long_trace_from_warnings(tmp_path):
    import sys
    from scripts.replay_lab import capture_discovery, split_trace, classify

    code = """
import sys
print('\\nMODAI_TRACE=["'+'x'*32768,end='',flush=True)
print('SyntaxWarning: diagnostic',file=sys.stderr,flush=True)
print('"]')
print('Ran 1 test\\nFAILED (failures=1)',file=sys.stderr)
sys.exit(1)
"""
    path = tmp_path / "trace"
    with path.open("wb") as stream:
        result = capture_discovery([sys.executable, "-c", code], stream)
    log, rows = split_trace(path.read_text())
    assert "SyntaxWarning" in log and rows == ["x" * 32768]
    assert classify(result.returncode, log) == "fail"


def test_local_advisors_discard_truncated_reports_without_blocking_writer():
    from modai.models.base import ModelResponse
    from modai.models.fake import ScriptedRuntime
    from modai.orchestration.advisors import consult

    runtime = ScriptedRuntime(
        [
            ModelResponse(content='{"advice":"partial"}', truncated=True),
            ModelResponse(content='{"advice":"Check discounts"}'),
            ModelResponse(content="invalid"),
        ]
    )
    runtime.provider = "local"
    runtime.model = "lmstudio:demo"
    accounted = []
    advice = consult(
        runtime,
        "fix total",
        2,
        1,
        lambda response, provider: accounted.append(provider),
    )
    assert advice == {"testing": "Check discounts"}
    assert runtime.requests[0]["response_format"]["required"] == ["advice"]
    assert not consult(runtime, "fix total", 1, 1, lambda *args: None)
    assert accounted == ["local", "local"]


def test_two_advisor_workers_operate_concurrently():
    from threading import Barrier
    from modai.models.base import ModelResponse
    from modai.orchestration.advisors import consult

    ready = Barrier(2)

    def generate(messages, tools, **kwargs):
        assert not tools
        ready.wait(timeout=5)
        return ModelResponse(content="Check tax")

    model = SimpleNamespace(provider="local", model="ollama", generate=generate)
    assert set(consult(model, "fix total", 2, 2, lambda *args: None)) == {
        "architecture",
        "testing",
    }


@pytest.mark.parametrize("provider,model", [
    ("openai", "gpt-6.3-astra"),
    ("anthropic", "claude-opus-5-5"),
])
def test_auto_mode_matches_cloud_receipts_offline(repo, monkeypatch, provider, model):
    """Simulated provider response, real checkout, edit, pytest and delivery."""
    monkeypatch.setattr(providers, "api_key_for", lambda name: "fixture")
    monkeypatch.setattr(orchestrator, "load_settings", lambda: Settings(
        workspace=str(repo), cloud_enabled=True, cloud_provider=provider,
        cloud_model=model, visual_review=False))
    calls = []

    def request(client, url, payload, headers):
        assert client.provider == provider and payload["model"] == model
        calls.append(provider)
        text = json.dumps(dict(tool="edit", args=dict(path="prices.py", edits=[
            {"old": "sum(items[:1])", "new": "sum(items)"}]))) if len(calls) == 1 else "Done."
        usage = dict(input_tokens=20, output_tokens=5)
        if provider == "openai":
            return dict(model=model, status="completed", output_text=text, usage=usage)
        return dict(model=model, stop_reason="end_turn", content=[dict(type="text", text=text)], usage=usage)

    monkeypatch.setattr(providers.CloudClient, "_request", request)
    rc = orchestrator.main([
        "--workspace", str(repo), "--auto-mode", "--auto-model", "--cloud-coder",
        "--cloud-candidate", provider + ":" + model, "--internet", "--allow-cloud",
        "--allow-write", "--trust-project-commands",
        "--cloud-token-budget", "6000", "Fix prices.py. Keep tests unchanged.",
    ])
    assert rc == 0
    state = json.loads(next(orchestrator.RUNS.glob("*/state.json")).read_text())
    assert state["cloud_model_confirmed"] and state["delivery"]["verdict"] == "PASS"
    assert state["usage"]["cloud_tokens"] == len(calls) * 25
    assert not git(repo, "status", "--porcelain")
    from modai.models.capabilities import observations

    data, _, _ = observations(repo, orchestrator.RUNS, "repair", "python", ["prices.py"], cloud=True)
    assert data == {"cloud:" + provider + ":" + model: [True]}
