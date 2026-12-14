"""Native local transport, resume evidence and fresh-checkout delivery."""

import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
from unittest.mock import Mock

import httpx
import pytest

import orchestrator
from config import Settings
from modai.core.handoff import note_failure, recent, summarize
from modai.core.harness import CodingHarness
from modai.models.fake import ScriptedRuntime
from modai.models.base import ModelResponse
from modai.models.llamacpp import LlamaCppClient, catalog, identifier
from modai.models.local import local_client
from modai.orchestration.durable import build_patch, export_patch, git, isolated_copy
from modai.quality.delivery import recheck, replay
from modai.quality.independent import snapshot
from modai.quality.probes import compile_contract
from modai.quality.pytest_policy import delivery_workers


def test_catalog_and_gguf_cli_are_local(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("MODAI_GGUF_DIR", str(tmp_path))
    for name in [
        "gemma model.gguf",
        "gemma-mmproj-f16.gguf",
        "mtp-q.gguf",
        "q-00002-of-00003.gguf",
    ]:
        (tmp_path / name).write_bytes(b"GGUF")
    (tmp_path / "broken.gguf").write_bytes(b"html")
    path = tmp_path / "gemma model.gguf"
    model = identifier(str(path))
    assert catalog() == [(model, "llama.cpp · GGUF")]
    with pytest.raises(ValueError, match="header"):
        identifier(str(tmp_path / "broken.gguf"))
    with pytest.raises(ValueError, match="main language"):
        identifier(str(tmp_path / "gemma-mmproj-f16.gguf"))
    settings = Settings(workspace=str(tmp_path))
    monkeypatch.setattr(orchestrator, "load_settings", lambda: settings)
    seen = []

    def run(agent, task, write_allowed, allow_cloud):
        seen.append(agent.settings.model)
        assert isinstance(agent.client, LlamaCppClient) and not agent.client._running()
        assert not agent.settings.dynamic_load and agent.low_memory
        assert not agent.settings.internet_enabled
        return "ok"

    monkeypatch.setattr(orchestrator.Orchestrator, "run_task", run)
    assert orchestrator.main(["--gguf", str(path), "--low-memory", "inspect"]) == 0
    assert seen == [model]


def test_private_server_health_reuse_cleanup_and_stream(tmp_path, monkeypatch):
    path = tmp_path / "a b.gguf"
    path.write_bytes(b"GGUF")
    model = identifier(str(path))
    monkeypatch.setenv("MODAI_LLAMA_GPU_LAYERS", "32")
    client = local_client(Settings(context_size=4096), model)
    client.low_memory = True
    child = Mock()
    child.poll.return_value = None
    popen = Mock(return_value=child)
    monkeypatch.setattr("modai.models.llamacpp.subprocess.Popen", popen)
    monkeypatch.setattr(
        "modai.models.llamacpp.shutil.which", lambda _: "/test/llama-server"
    )
    monkeypatch.setenv("LM_API_TOKEN", "do-not-forward")
    monkeypatch.setenv("LLAMA_ARG_HOST", "unwanted")

    def mock(req):
        assert "authorization" not in req.headers
        if req.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        payload = json.loads(req.content)
        assert payload["model"] == "modai-gguf" and payload["stream"]
        stream = 'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n'
        return httpx.Response(200, text=stream)

    monkeypatch.setattr(httpx, "HTTPTransport", lambda uds: httpx.MockTransport(mock))
    try:
        for _ in range(2):
            rows = list(client.chat(model=model, messages=[], options={}, stream=True))
            assert rows[0]["message"]["content"] == "ok"
        popen.assert_called_once()
        command = popen.call_args.args[0]
        assert command[command.index("--model") + 1] == str(path)
        assert command[command.index("--ctx-size") + 1] == "4096"
        sock = Path(command[command.index("--host") + 1])
        assert sock.suffix == ".sock" and sock.parent.stat().st_mode & 0o077 == 0
        assert command[command.index("--gpu-layers") + 1] == "32"
        assert "--offline" in command and "--ubatch-size" in command
        assert not (
            {"LM_API_TOKEN", "LLAMA_ARG_HOST"} & popen.call_args.kwargs["env"].keys()
        )
    finally:
        client.close()
    assert not sock.parent.exists()
    child.terminate.assert_called_once()


def test_server_exit_does_not_leave_runtime_or_fall_back(tmp_path, monkeypatch):
    path = tmp_path / "test.gguf"
    path.write_bytes(b"GGUF")
    client = LlamaCppClient(identifier(str(path)), 1, 4096)
    monkeypatch.setattr(
        "modai.models.llamacpp.shutil.which", lambda _: "/test/llama-server"
    )
    process = Mock()
    process.poll.return_value = 1
    monkeypatch.setattr(
        "modai.models.llamacpp.subprocess.Popen", lambda *a, **kw: process
    )
    with pytest.raises(RuntimeError, match="startup failed"):
        client.start(4096)
    assert client._directory is None and client._process is None


@pytest.fixture
def cart(tmp_path):
    root = tmp_path.resolve() / "repo"
    root.mkdir()
    (root / "prices.py").write_text("def total(items): return 0\n")
    (root / "test_prices.py").write_text(
        "from prices import total\ndef test_easy(): assert total([])==0\n"
        "def test_discount(): assert total([5,-2])==3\n"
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
        "base",
    )
    run = tmp_path.resolve() / "runs" / "1"
    run.mkdir(parents=True)
    state = dict(
        status="completed",
        task="Fix prices.py",
        workspace=str(root),
        isolated=True,
        verification={"verdict": "PASS"},
        changed_paths=["prices.py"],
        test_baseline=snapshot(root, "guarded"),
    )
    checkout = isolated_copy(root, run, state)
    (checkout / "prices.py").write_text("def total(items): return sum(items)\n")
    return root, run, state, checkout


def test_clean_delivery_rechecks_contracts_and_patch_identity(cart, monkeypatch):
    root, run, state, checkout = cart
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k never_matches")
    state["probes"] = compile_contract(
        root, "prices.py:total", "Fix prices.py", "guarded", "sum"
    )
    state["parent_contracts"] = [state["probes"]]
    patch = build_patch(checkout, state, "guarded")
    delivery = state["delivery"] = replay(root, patch, state, "guarded", trusted=True)
    assert delivery["verdict"] == "PASS", delivery
    assert {"pytest", "acceptance", "parent_acceptance", "test_integrity"} <= {
        c["name"] for c in delivery["checks"]
    }
    output = export_patch(checkout, run, state, "guarded")
    (run / "state.json").write_text(json.dumps(state))
    assert recheck(root, run, "guarded", trusted=True)["verdict"] == "PASS"
    output.write_bytes(patch + b"changed")
    with pytest.raises(ValueError, match="fingerprint"):
        recheck(root, run, "guarded", trusted=True)
    (checkout / "prices.py").write_text("def total(items): return -1\n")
    with pytest.raises(ValueError, match="changed"):
        export_patch(checkout, run, state, "guarded")
    assert not git(root, "status", "--porcelain")


def test_clean_delivery_rejects_unfiltered_failure_and_test_tampering(
    cart, monkeypatch
):
    root, run, state, checkout = cart
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k test_easy")
    (checkout / "prices.py").write_text("def total(items): return len(items)\n")
    patch = build_patch(checkout, state, "guarded")
    assert replay(root, patch, state, "guarded", trusted=False)["verdict"] == "FAIL"
    failed = replay(root, patch, state, "guarded", trusted=True)
    assert failed["verdict"] == "FAIL" and any(
        c["name"] == "pytest" and c["verdict"] == "FAIL" for c in failed["checks"]
    )
    (checkout / "test_prices.py").write_text("def test_easy(): pass\n")
    state["changed_paths"].append("test_prices.py")
    blocked = replay(
        root, build_patch(checkout, state, "guarded"), state, "guarded", trusted=True
    )
    assert "protected" in blocked["error"] and not blocked["commands"]


def test_handoff_keeps_previous_hash_and_failed_tests_separate(cart):
    root, run, state, checkout = cart
    patch = export_patch(checkout, run, state, "guarded")
    state["delivery"] = dict(
        verdict="PASS", sha256=hashlib.sha256(patch.read_bytes()).hexdigest()
    )
    state["handoff"] = summarize(state, run.name, "guarded")
    (run / "state.json").write_text(json.dumps(state))
    other = run.parent / "2"
    other.mkdir()
    state.update(status="needs_attention", changed_paths=[".env"])
    note_failure(
        state,
        "pytest",
        "secret: never include this FAILED test_prices.py::test_discount",
    )
    state["handoff"] = summarize(state, other.name, "guarded")
    (other / "state.json").write_text(json.dumps(state))
    summary = recent(root, run.parent, "guarded")
    assert summary["last_verified"]["run"] == "1"
    assert (
        "test_discount" in summary["next"]
        and "secret" not in str(summary)
        and ".env" not in str(summary)
    )
    assert not recent(root, run.parent, "strict") and not recent(
        root.parent, run.parent, "guarded"
    )
    patch.write_bytes(b"changed")
    assert recent(root, run.parent, "guarded")["last_verified"] is None


def test_session_replaces_handoff_on_writer_change(tmp_path):
    for model in ("old", "new", "latest"):
        runtime = ScriptedRuntime([ModelResponse("Done.")])
        runtime.model = model
        harness = CodingHarness(
            runtime=runtime,
            workspace=tmp_path,
            run_dir=tmp_path / ".run",
            task="Read the project",
            write_allowed=False,
        )
        harness.handoff_context = "retry using " + model
        harness.run(resume=model != "old")
        messages = runtime.requests[0]["messages"]
        if model != "old":
            rows = [
                m["content"]
                for m in messages
                if m.get("role") == "system" and "Session checkpoint" in m["content"]
            ]
            assert len(rows) == 1 and model in rows[0] and "old" not in rows[0]


@pytest.mark.parametrize("passes", [True, False])
def test_real_export_requires_clean_replay(cart, monkeypatch, passes, capsys):
    root, run, _, _ = cart
    runs = run.parent / "controlled"
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(Path, "home", lambda: run.parent)
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k test_easy")
    settings = Settings(
        workspace=str(root),
        model="local",
        internet_enabled=False,
        long_memory=True,
        trust_project_commands=True,
        stream_output=False,
        harness_mode="solo",
    )
    monkeypatch.setattr(orchestrator, "load_settings", lambda: settings)
    value = "sum(items)" if passes else "len(items)"
    edit = dict(
        name="edit",
        arguments=dict(
            path="prices.py", edits=[{"old": "return 0", "new": "return " + value}]
        ),
    )
    client = Mock(spec=["chat"])
    client.chat.side_effect = [
        dict(message=dict(content="", tool_calls=[dict(id="e", function=edit)])),
        dict(message=dict(content="Done.")),
    ]
    writer = orchestrator.Orchestrator(settings, client=client)
    writer.isolate = writer.protect_tests = True

    def observe_pending(*args, **kwargs):
        pending = json.loads(next(runs.glob("*/state.json")).read_text(encoding="utf-8"))
        assert pending["phase"] == "delivery_pending" and pending["status"] != "completed"
        assert not pending.get("patch") and not pending.get("delivery")
        return replay(*args, **kwargs)

    with monkeypatch.context() as watch:
        watch.setattr(orchestrator.clean_delivery, "replay", observe_pending)
        writer.run_task("Fix prices.py", write_allowed=True)
    record = next(runs.glob("*/state.json"))
    state = json.loads(record.read_text(encoding="utf-8"))
    assert (state["status"] == "completed") == passes
    assert (state["delivery"]["verdict"] == "PASS") == passes
    assert (record.parent / "changes.patch").exists() == passes
    assert bool(state["handoff"]["last_verified"]) == passes
    assert not git(root, "status", "--porcelain")
    if passes:
        capsys.readouterr()
        assert (
            orchestrator.main(
                ["--verify-delivery", record.parent.name, "--trust-project-commands"]
            )
            == 0
        )
        assert json.loads(capsys.readouterr().out)["verdict"] == "PASS"
    else:
        assert state["phase"] == "delivery_failed"
        assert "delivery" in state["handoff"]["failures"][-1]["check"]


def test_expired_gguf_budget_never_loads_a_model(tmp_path, monkeypatch):
    path = tmp_path / "small.gguf"
    path.write_bytes(b"GGUF")
    monkeypatch.setenv("MODAI_LLAMA_GPU_LAYERS", "0")
    client = LlamaCppClient(identifier(str(path)), 90, 4096)
    client.deadline = 0
    assert client.cpu_only
    with pytest.raises(RuntimeError, match="budget"):
        client.start(4096)
    assert client._process is None


def test_compaction_does_not_lose_previous_edit_or_duplicate_it():
    from modai.core.context import ContextManager

    ctx = ContextManager(256, 60)
    messages = [
        {"role": "user", "content": "Fix prices.py"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "a"}]},
        {"role": "tool", "tool_call_id": "a", "content": "observed " * 500},
    ]
    for _ in range(2):
        messages = ctx.compact(messages, changed_paths={"prices.py"})
    assert all(m["role"] != "tool" for m in messages)
    summaries = [
        m["content"]
        for m in messages
        if m["role"] == "system" and "Already edited" in m["content"]
    ]
    assert len(summaries) == 1 and "prices.py" in summaries[0]


def test_isolated_solo_stops_after_one_edit_only_with_evidence(cart, monkeypatch):
    root, run, _, _ = cart
    runs = run.parent / "solo"
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(Path, "home", lambda: run.parent)
    monkeypatch.setattr(
        orchestrator,
        "load_settings",
        lambda: Settings(
            workspace=str(root),
            model="local",
            internet_enabled=False,
            stream_output=False,
        ),
    )
    edit = dict(
        name="edit",
        arguments=dict(
            path="prices.py", edits=[{"old": "return 0", "new": "return sum(items)"}]
        ),
    )
    client = Mock()
    client.chat.side_effect = [
        dict(message=dict(content="", tool_calls=[dict(id="e", function=edit)]))
    ]
    monkeypatch.setattr(orchestrator, "local_client", lambda *a, **kw: client)
    args = [
        "--mode",
        "solo",
        "--allow-write",
        "--isolate",
        "--finish-on-pass",
        "--acceptance",
        "prices.py:total",
        "--oracle",
        "sum",
        "Fix prices.py",
    ]
    assert orchestrator.main(args) == 1
    assert not client.chat.called
    assert orchestrator.main(["--trust-project-commands", *args]) == 0
    assert client.chat.call_count == 1
    record = json.loads(next(runs.glob("*/state.json")).read_text(encoding="utf-8"))
    assert record["delivery"]["verdict"] == "PASS"
    assert record["verification"]["sequence"] >= 2
    assert not git(root, "status", "--porcelain")


def test_handoff_works_when_saved_model_moved(tmp_path, monkeypatch, capsys):
    settings = Settings(
        workspace=str(tmp_path), model=f"llamacpp:{tmp_path}/moved.gguf"
    )
    monkeypatch.setattr(orchestrator, "load_settings", lambda: settings)
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    assert orchestrator.main(["--handoff"]) == 0
    assert json.loads(capsys.readouterr().out) == {}
    with pytest.raises(ValueError, match="local .gguf"):
        local_client(settings, settings.model).start(4096)


@pytest.fixture
def parallel_machine(monkeypatch):
    from modai.orchestration import scheduler

    for key in ("MODAI_DELIVERY_WORKERS", "PYTEST_XDIST_WORKER", "PYTEST_DISABLE_PLUGIN_AUTOLOAD"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    monkeypatch.setattr(scheduler, "mac_resource_snapshot", lambda: scheduler.ResourceSnapshot(free_percent=45))
    return scheduler


def test_workers_require_opt_in_and_respect_resource_limits(tmp_path, monkeypatch, parallel_machine):
    settings = tmp_path / "pytest.ini"
    settings.write_text("[pytest]\n[modai]\ndelivery_workers = 2\n", encoding="utf-8")
    baseline = {"pytest.ini": "protected"}
    assert delivery_workers(tmp_path, {})[0] == 1
    assert delivery_workers(tmp_path, baseline) == (2, "loadfile")
    monkeypatch.setenv("MODAI_DELIVERY_WORKERS", "1")
    assert delivery_workers(tmp_path, baseline)[0] == 1
    for value in ("-k other", "0", "32", "auto"):
        monkeypatch.setenv("MODAI_DELIVERY_WORKERS", value)
        assert delivery_workers(tmp_path, baseline)[0] == 1
    monkeypatch.setenv("MODAI_DELIVERY_WORKERS", "3")
    assert delivery_workers(tmp_path, {})[0] == 3
    for key in ("PYTEST_XDIST_WORKER", "PYTEST_DISABLE_PLUGIN_AUTOLOAD"):
        monkeypatch.setenv(key, "1")
        assert delivery_workers(tmp_path, baseline)[0] == 1
        monkeypatch.delenv(key)
    with monkeypatch.context() as no_plugin:
        no_plugin.setattr("importlib.util.find_spec", lambda name: None)
        assert delivery_workers(tmp_path, baseline) == (1, "xdist unavailable")
    monkeypatch.setattr(os, "cpu_count", lambda: 2)
    assert delivery_workers(tmp_path, baseline)[0] == 2
    monkeypatch.setattr(parallel_machine, "mac_resource_snapshot",
                        lambda: parallel_machine.ResourceSnapshot(free_percent=12))
    assert delivery_workers(tmp_path, baseline) == (1, "memory pressure")


def test_parallel_delivery_cannot_hide_other_module_failure(cart, monkeypatch, parallel_machine):
    root, run, state, checkout = cart
    (root / "test_other.py").write_text(
        "import os\nfrom prices import total\n"
        "def test_other():\n"
        "    assert os.environ['PYTEST_XDIST_WORKER_COUNT'] == '2'\n"
        "    assert total([3, 4]) == 7\n", encoding="utf-8"
    )
    git(root, "add", "test_other.py")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "add module")
    state.pop("base_commit")
    state["test_baseline"] = snapshot(root, "guarded")
    checkout = isolated_copy(root, run / "parallel", state)
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k test_easy")
    monkeypatch.setenv("MODAI_DELIVERY_WORKERS", "2")
    for expr, expected in [("sum(items)", "PASS"), ("min(sum(items), 3)", "FAIL")]:
        (checkout / "prices.py").write_text(f"def total(items): return {expr}\n", encoding="utf-8")
        patch = build_patch(checkout, state, "guarded")
        report = replay(root, patch, state, "guarded", trusted=True)
        assert report["verdict"] == expected, report
        assert report["pytest_workers"] == 2 and report["pytest_mode"] == "loadfile"
        assert report["timings"]["pytest"] > 0
        check = next(c for c in report["checks"] if c["name"] == "pytest")
        assert check["verdict"] == expected
        if expected == "FAIL":
            assert "test_other" in str(check["errors"])
    assert not git(root, "status", "--porcelain")


def test_parallel_delivery_rejects_crashed_worker(cart, parallel_machine):
    root, run, state, _ = cart
    (root / "pytest.ini").write_text("[pytest]\n[modai]\ndelivery_workers = 2\n", encoding="utf-8")
    (root / "test_crash.py").write_text(
        "import os\ndef test_crash():\n"
        "    if os.environ.get('PYTEST_XDIST_WORKER'):\n"
        "        os._exit(3)\n",
        encoding="utf-8",
    )
    git(root, "add", "pytest.ini", "test_crash.py")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "crash")
    state.pop("base_commit")
    state["test_baseline"] = snapshot(root, "guarded")
    checkout = isolated_copy(root, run / "crash", state)
    (checkout / "prices.py").write_text("def total(items): return sum(items)\n", encoding="utf-8")
    patch = build_patch(checkout, state, "guarded")
    report = replay(root, patch, state, "guarded", trusted=True)
    assert report["pytest_workers"] == 2
    assert report["verdict"] == "FAIL" and "error" not in report
    assert any(c["name"] == "pytest" and c["verdict"] == "FAIL" for c in report["checks"])


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups")
def test_timeout_stops_delivery_process_group(tmp_path, monkeypatch):
    from modai.tools.coding import CodingTools
    from modai.tools.policy import Capabilities, ToolPolicy

    runner = CodingTools(tmp_path, ToolPolicy(Capabilities()), tmp_path / "logs")
    child = Mock(pid=123)
    child.wait.side_effect = subprocess.TimeoutExpired("pytest", 1)
    popen = Mock()
    popen.return_value.__enter__ = Mock(return_value=child)
    popen.return_value.__exit__ = Mock(return_value=False)
    killpg = Mock()
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(os, "killpg", killpg)
    with pytest.raises(subprocess.TimeoutExpired):
        runner.bash(["pytest", "-q", "-n", "2"], timeout=1, clean_env=True)
    assert popen.call_args.kwargs["start_new_session"]
    killpg.assert_called_once_with(123, signal.SIGKILL)


def test_timeout_recheck_requires_exact_preserved_candidate_and_runs_all_tests(cart, monkeypatch):
    root, run, state, checkout = cart
    patch = build_patch(checkout, state, "guarded")
    failed = dict(name="pytest", verdict="FAIL", errors=["pytest timed out after 60 seconds"])
    state.update(status="needs_attention", phase="delivery_failed",
                 verification=dict(verdict="FAIL", checks=[
                     dict(name="pytest", verdict="PASS"), dict(name="delivery", verdict="FAIL")]),
                 delivery=dict(verdict="FAIL", base_commit=state["base_commit"],
                               sha256=hashlib.sha256(patch).hexdigest(), checks=[failed]))
    record = run / "state.json"
    record.write_text(json.dumps(state), encoding="utf-8")
    before = record.read_bytes()
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k test_easy")
    with pytest.raises(ValueError, match="trust-project-commands"):
        recheck(root, run, "guarded", trusted=False)
    result = recheck(root, run, "guarded", trusted=True)
    assert result["verdict"] == "PASS" and result["recovered_from_timeout"]
    assert result["pytest_counts"] == {"passed": 2}
    assert result["sha256"] == state["delivery"]["sha256"]
    assert record.read_bytes() == before and not (run / "changes.patch").exists()
    (checkout / "prices.py").write_text("def total(items): return len(items)\n", encoding="utf-8")
    with pytest.raises(ValueError, match="fingerprint"):
        recheck(root, run, "guarded", trusted=True)
    failed["errors"] = ["test_discount assertion failed"]
    record.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError, match="timeout"):
        recheck(root, run, "guarded", trusted=True)
    assert not git(root, "status", "--porcelain")


def test_handoff_missing_reason_preserves_failed_node(tmp_path):
    from modai.core.handoff import summarize

    state = dict(
        workspace=str(tmp_path),
        status="needs_attention",
        verification={"verdict": "FAIL"},
        attempt_failures=[{"check": "pytest", "tests": ["test_cart.py::test_sum"]}],
    )
    result = summarize(state, "trial", "guarded")
    assert result["next"] == "Reproduce and resolve test_cart.py::test_sum"
    assert result["last_verified"] is None
