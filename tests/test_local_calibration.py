import json
import time
from dataclasses import replace
from unittest.mock import Mock

import pytest
from ollama import ChatResponse, Message

import orchestrator
from config import Settings
from modai.core.expression_repair import validated
from modai.models import calibration as cal
from modai.models.base import ModelResponse, ToolCall
from modai.models.skill_probe import STAGES, rehearsal, writer_ready
from modai.models.fake import ScriptedRuntime
from modai.models.ollama import OllamaRuntime
from modai.orchestration.scheduler import (
    InferencePaused,
    LocalInferenceScheduler,
    ResourceSnapshot,
)
from modai.quality.probes import EDGES, example


HOST = ResourceSnapshot(
    total_bytes=16 * cal.GIB, free_percent=40, swap_used_bytes=10 * cal.GIB
)
MODEL = "coder:1b"


def actions():
    return [
        ("read", {"path": "count.py"}),
        (
            "edit",
            {"path": "count.py", "edits": [{"old": "return n", "new": "return n + 1"}]},
        ),
        ("verify", {}),
        (
            "edit",
            {
                "path": "count.py",
                "edits": [{"old": "return n + 1", "new": "return max(0, n + 1)"}],
            },
        ),
    ]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_LLAMA_GPU_LAYERS", raising=False)
    monkeypatch.setattr(
        orchestrator,
        "load_settings",
        lambda: Settings(model="lmstudio:default", workspace=str(tmp_path)),
    )
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    return tmp_path


def test_real_ollama_response_object_is_not_a_stream():
    client = Mock()
    client.chat.return_value = ChatResponse(
        message=Message(role="assistant", content="ok"), eval_count=7
    )
    response = OllamaRuntime(client, MODEL).generate([], [], stream_override=False)
    assert response.content == "ok"
    assert response.usage.output_tokens == 7


def test_preflight_and_postload_pressure_do_not_generate(monkeypatch):
    poor = replace(HOST, free_percent=16, swapout_pages_per_second=70)
    runtime = ScriptedRuntime([ModelResponse(content="not called")])
    prepare = Mock()
    scheduler = LocalInferenceScheduler(
        runtime, probe=lambda: poor, prepare=prepare, pace={}
    )
    with pytest.raises(InferencePaused, match="active swap"):
        scheduler.generate([], [])
    prepare.assert_not_called()
    scheduler.probe = Mock(side_effect=[HOST, poor, poor, poor, poor])
    monkeypatch.setattr(scheduler._condition, "wait_for", Mock())
    with pytest.raises(InferencePaused, match="active swap"):
        scheduler.generate([], [])
    prepare.assert_called_once()
    assert not runtime.requests


def test_context_shrinks_before_pausing_and_explicit_models_never_switch():
    state = dict(
        model=MODEL,
        effective_context=8192,
        model_plan=dict(
            calibration=dict(model=MODEL, bytes=2000),
            alternatives=[
                dict(model="same", bytes=1999, context=4096),
                dict(model="lmstudio:smaller", bytes=1000, context=4096),
            ],
        ),
    )
    assert cal.reduce_pressure(state, True)
    assert state["model"] == MODEL and state["context_cap"] == 4096
    state["effective_context"] = 4096
    assert not cal.reduce_pressure(state, True)
    assert cal.reduce_pressure(state, False)
    assert state["model"] == "lmstudio:smaller" and state["dynamic_load"]
    assert not cal.reduce_pressure(state, False)


def test_auto_mode_does_not_reload_identical_profile_under_pressure(home, monkeypatch):
    agent = orchestrator.Orchestrator(
        Settings(model=MODEL, workspace=str(home)), client=Mock()
    )
    agent.auto_mode, agent.autonomous = True, 3
    folder = home / "run"
    folder.mkdir()
    state = dict(
        model=MODEL,
        task="Fix",
        status="running",
        effective_context=4096,
        changed_paths=[],
    )

    def paused(*_):
        state.update(
            status="paused", final="active swap pressure: 80 pages/s at 16% free memory"
        )
        return state["final"]

    agent._execute_attempt = Mock(side_effect=paused)
    monkeypatch.setattr(
        orchestrator.time,
        "sleep",
        Mock(side_effect=AssertionError("unexpected cooldown")),
    )
    assert "smaller local model" in agent._execute_harness(folder, state, False)
    agent._execute_attempt.assert_called_once()
    assert json.loads((folder / "state.json").read_text())["status"] == "paused"


@pytest.mark.parametrize(
    "text",
    [
        "sum(items[:1])",
        "0",
        "().__class__",
        "open('file')",
        "sum(items) or 0",
        "sum(items) ** 10000000",
        "True",
    ],
)
def test_rejects_invalid_edits_without_evaluation(text):
    cases = [example("sum", v, "test") for v in EDGES]
    response = ModelResponse(content=json.dumps({"expression": text}))
    assert validated(response, ["items"], cases) is None


def test_truncated_patch_fails_even_with_valid_json():
    response = ModelResponse(content='{"expression":"sum(items)"}', truncated=True)
    assert not validated(response, ["items"], [example("sum", [2], "test")])


def test_measure_retries_wrong_answer_and_cleans_up(monkeypatch):
    client = Mock()
    client.show.return_value = Mock(
        remote_host=None, remote_model=None, capabilities=["completion", "tools"]
    )
    client.ps.side_effect = [Mock(models=[]), Mock(models=[Mock(model=MODEL)])]
    client.chat.side_effect = [
        dict(message=dict(content=json.dumps({"expression": code})), eval_count=3)
        for code in ("0", "sum(items)", "abs(b-a)")
    ] + [
        dict(
            message=dict(tool_calls=[dict(function=dict(name=name, arguments=args))]),
            eval_count=5,
        )
        for name, args in actions()
    ]
    monkeypatch.setattr(cal, "local_client", lambda *a, **kw: client)
    monkeypatch.setattr(
        cal,
        "sample",
        lambda s: dict(
            thermal=None,
            swap_used_bytes=s.swap_used_bytes,
            free_percent=s.free_percent,
            process_rss_bytes=None,
            backend_rss_bytes=None,
        ),
    )
    row = cal.measure(
        Settings(), MODEL, (cal.GIB, "hash", False), 4096, "auto", probe=lambda: HOST
    )
    assert row["status"] == "pass" and row["tokens"] == 29 and row["retries"] == 1
    assert row["calls"] == 7 and row["role"] == "writer"
    assert writer_ready(row["capabilities"])
    assert [r["attempts"] for r in row["tasks"]] == [2, 1]
    client.generate.assert_called_once_with(model=MODEL, prompt="", keep_alive=0)
    client._client.close.assert_called_once()


def test_busy_or_oversized_model_is_skipped(monkeypatch):
    monkeypatch.setattr(
        cal, "local_client", Mock(side_effect=AssertionError("unexpected load"))
    )
    for size, busy in [(cal.GIB, True), (10 * cal.GIB, False)]:
        assert (
            cal.measure(
                Settings(), MODEL, (size, "id", busy), 4096, "auto", lambda: HOST
            )["status"]
            == "skipped"
        )


def good(name=MODEL, context=4096, seconds=2):
    return dict(
        model=name,
        stamp="digest",
        bytes=cal.GIB,
        status="pass",
        seconds=seconds,
        context=context,
        gpu_layers="auto",
        retries=0,
        min_free=30,
        swap_growth=0,
        capabilities={name: {"pass": True, "mode": "tool"} for name in STAGES},
        tasks=[{"pass": True, "task": t} for t in cal.TASKS],
    )


def test_non_matching_results_are_never_recommended():
    rows = {MODEL: (cal.GIB, "digest", False)}
    report = dict(
        version=2, hardware=cal.hardware(HOST), time=time.time(), results=[good()]
    )

    def pick():
        return cal.candidates(report, rows, HOST, 4096, [MODEL])

    assert pick()[0]["model"] == MODEL
    for bad in (
        dict(status="error"),
        dict(stamp="changed"),
        dict(context=8192),
        dict(tasks=[]),
        dict(capabilities={}),
        dict(seconds=float("nan")),
        dict(gpu_layers="garbage"),
    ):
        report["results"] = [dict(good(), **bad)]
        assert not pick()
    report.update(results=[good()], time=time.time() - 31 * 86400)
    assert not pick()
    report.update(time=time.time(), hardware=["other"])
    assert not pick()


def test_cli_profile_routes_across_engines_without_mutating_settings(
    home, monkeypatch, capsys
):
    rows = {
        MODEL: (cal.GIB, "digest", False),
        "lmstudio:default": (2 * cal.GIB, "id", False),
    }
    monkeypatch.setattr(cal, "inventory", lambda *a: (rows, []))
    monkeypatch.setattr(cal, "mac_resource_snapshot", lambda: HOST)
    monkeypatch.setattr(
        cal,
        "measure",
        lambda settings, name, meta, ctx, layer: good(name, ctx)
        if name == MODEL
        else dict(model=name, status="failed"),
    )
    assert orchestrator.main(["--calibrate"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["recommended"]["model"] == MODEL
    assert cal.profile_path().stat().st_mode & 0o777 == 0o600
    settings = Settings(
        model="lmstudio:default",
        dynamic_load=True,
        auto_model=True,
        workspace=str(home),
    )
    agent = orchestrator.Orchestrator(settings, resource_probe=lambda: HOST)
    monkeypatch.setattr(agent, "model_names", lambda: list(rows))
    result = agent._model_plan("Fix f.py", True)
    assert result["primary"] == MODEL and result["calibration"]["context"] == 4096
    assert agent.settings.model == "lmstudio:default"
    agent.explicit_dynamic = True
    assert agent._model_plan("Fix f.py", True)["primary"] == "lmstudio:default"
    cal.profile_path().write_text("bad data")
    assert not cal.recommended(settings, list(rows), lambda: HOST)
    agent.client.http.close()


@pytest.mark.parametrize(
    "extra",
    [
        ["--allow-cloud"],
        ["--allow-write", "do something"],
        ["--calibration-contexts", "8193"],
        ["--calibration-layers", "auto,invalid"],
    ],
)
def test_invalid_options_cannot_start_inference(home, monkeypatch, extra):
    monkeypatch.setattr(
        cal, "inventory", Mock(side_effect=AssertionError("unexpected scan"))
    )
    assert orchestrator.main(["--calibrate", *extra]) == 1


def test_ollama_slot_never_unloads_a_borrowed_session():
    client = Mock()
    client.ps.return_value.models = [Mock(model=MODEL)]
    slot = cal.OllamaSlot(client, MODEL)
    slot.prepare()
    slot.close()
    client.generate.assert_not_called()


def test_two_fresh_expressions_keep_correct_edits_in_normal_dispatch(home):
    from modai.core.expression_repair import propose
    from modai.core.harness import CodingHarness
    from modai.quality.probes import compile_contract

    target = home / "cart.py"
    target.write_text("def total(items):\n    return sum(items[:1])\n")
    runtime = ScriptedRuntime(
        [
            ModelResponse(content='{"expression":"0"}'),
            ModelResponse(content='{"expression":"sum(items)"}'),
        ]
    )
    agent = CodingHarness(
        runtime=runtime,
        workspace=home.resolve(),
        run_dir=home / "run",
        task="Fix cart.py",
    )
    agent.coding_tools.protected = {"test_cart.py": "hash"}
    agent.probes = compile_contract(
        home.resolve(), "cart.py:total", agent.task, "guarded", "sum"
    )
    response = propose(agent, "expected 0, got -1")
    assert (
        response.tool_calls[0].arguments["edits"][0]["new"] == "    return sum(items)"
    )
    retry = runtime.requests[1]["messages"][0]["content"]
    assert "items[:1]" not in retry
    assert agent.task in retry and "total([-1, 0, 1]) => 0" in retry
    assert "items[:1]" in target.read_text()


@pytest.mark.parametrize(
    "choice,ok", [("ValueError", True), ("TypeError", False), ("skip", False)]
)
def test_numeric_guard_only_accepts_the_replayed_exception(home, choice, ok):
    from modai.core.harness import CodingHarness
    from modai.core.line_repair import propose

    root = home.resolve()
    target = root / "quantity.py"
    target.write_text("def parse(text):\n    n = int(text)\n    return n\n")
    runtime = ScriptedRuntime(
        [ModelResponse(content=json.dumps({"catch": choice, "fallback": "None"}))]
    )
    agent = CodingHarness(
        runtime=runtime, workspace=root, run_dir=root / "run", task="Fix parse"
    )
    agent.probes = dict(
        target="quantity.py:parse", audit_line=2, audit_exception="ValueError"
    )
    agent.coding_tools.protected = {"test_quantity.py": "hash"}
    answer = propose(agent, "expected None, got ValueError")
    assert bool(answer) == ok
    if ok:
        change = answer.tool_calls[0].arguments["edits"][0]
        assert "        n = int(text)\n    except ValueError:" in change["new"]
        assert "except" not in target.read_text()


def test_guided_rehearsal_requires_fresh_complete_responses_and_correct_recovery(
    home, monkeypatch
):
    monkeypatch.chdir(home)
    target = home / "count.py"
    target.write_text("untouched")
    responses = []
    for name, args in actions():
        responses.extend(
            [
                ModelResponse(tool_calls=[ToolCall("cut", name, args)], truncated=True),
                ModelResponse(content=json.dumps(args)),
            ]
        )
    runtime = ScriptedRuntime(responses)
    stages = rehearsal(runtime)
    assert writer_ready(stages) and all(
        r["mode"] == "structured" for r in stages.values()
    )
    assert "expected 0" in runtime.requests[-1]["messages"][0]["content"]
    assert target.read_text() == "untouched"
    assert all("untouched" not in str(request) for request in runtime.requests)
    report = dict(
        version=2,
        hardware=cal.hardware(HOST),
        time=time.time(),
        results=[dict(good(), capabilities=stages)],
    )
    params = (report, {MODEL: (cal.GIB, "digest", False)}, HOST, 4096, [MODEL])
    excluded = set()
    assert not cal.candidates(*params, excluded=excluded)
    assert excluded == {MODEL}
    assert cal.candidates(*params, guided=True)[0]["role"] == "guided"
    report["version"] = 1
    assert not cal.candidates(*params, guided=True)


@pytest.mark.parametrize(
    "payload",
    [
        '{"path":"../count.py"}',
        '{"path":"wrong","path":"count.py"}',
        '{"path":"count.py","extra":1}',
        "Read count.py",
        "[]",
    ],
)
def test_bad_read_never_advances(payload):
    runtime = ScriptedRuntime(
        [ModelResponse(content=payload)],
    )
    result = rehearsal(runtime, structured_only=True)
    assert list(result) == ["read"] and not writer_ready(result)


def test_rehearsal_rejects_test_edits_executable_text_and_bad_second_fix(home):
    for new in ("return n + 1", "return __import__('os').getpid()", "return 0"):
        replies = [json.dumps(a) for _, a in actions()]
        replies[-1] = json.dumps(
            {"path": "count.py", "edits": [{"old": "return n + 1", "new": new}]}
        )
        result = rehearsal(
            ScriptedRuntime(ModelResponse(content=s) for s in replies),
            structured_only=True,
        )
        assert result["verify"]["pass"] and not result["recover"]["pass"]
    edits = actions()
    edits[1][1]["path"] = "test_count.py"
    result = rehearsal(
        ScriptedRuntime(ModelResponse(content=json.dumps(a)) for _, a in edits),
        structured_only=True,
    )
    assert not result["edit"]["pass"] and "verify" not in result


def test_auto_model_does_not_fall_back_to_failed_coder(home, monkeypatch):
    rows = {MODEL: (cal.GIB, "digest", False)}
    monkeypatch.setattr(cal, "inventory", lambda *a: (rows, []))
    cal.profile_path().parent.mkdir(exist_ok=True)
    cal.profile_path().write_text(
        json.dumps(
            dict(
                version=2,
                hardware=cal.hardware(HOST),
                time=time.time(),
                results=[dict(good(), status="failed")],
            )
        )
    )
    settings = Settings(model=MODEL, auto_model=True, workspace=str(home))
    agent = orchestrator.Orchestrator(settings, resource_probe=lambda: HOST)
    monkeypatch.setattr(agent, "model_names", lambda: [MODEL])
    with pytest.raises(ValueError, match="calibrated writer"):
        agent._model_plan("Fix f.py", True)
    agent.explicit_model = True
    assert agent._model_plan("Fix f.py", True)["primary"] == MODEL
    agent.client._client.close()


def test_live_cloud_calibration_requires_explicit_flags_and_never_writes_local_profile(
    home, monkeypatch, capsys
):
    from modai.models.cloud_coder import CodingTransport

    settings = Settings(workspace=str(home), cloud_enabled=True, cloud_model="example")
    monkeypatch.setattr(orchestrator, "load_settings", lambda: settings)
    replies = [{"expression": "sum(items)"}, {"expression": "abs(a-b)"}] + [
        a for _, a in actions()
    ]
    calls = []

    def chat(self, **kwargs):
        assert str(home) not in str(kwargs)
        calls.append(kwargs)
        return dict(
            message=dict(content=json.dumps(replies.pop(0))),
            model_verified=True,
            prompt_eval_count=30,
            eval_count=10,
        )

    monkeypatch.setattr(CodingTransport, "chat", chat)
    flags = ["--calibrate", "--cloud-coder", "--allow-cloud", "--internet"]
    for i in (1, 2, 3):
        assert orchestrator.main(flags[:i] + flags[i + 1 :]) == 1
    for extra in (["--model", "coder"], ["--allow-write"], ["project task"]):
        assert orchestrator.main(flags + extra) == 1
    assert not calls
    capsys.readouterr()
    assert orchestrator.main(flags) == 0
    result = json.loads(capsys.readouterr().out)
    assert len(calls) == 6 and result["tokens"] == 240 and result["model_confirmed"]
    assert result["role"] == "guided" and not cal.profile_path().exists()
    assert result["estimated_usd"] is None


def test_cloud_calibration_respects_cost_guard_and_model_identity(
    home, monkeypatch, capsys
):
    from modai.models.cloud_coder import CodingTransport

    settings = Settings(
        cloud_enabled=True,
        cloud_model="example",
        cloud_input_usd_per_million=1,
        cloud_output_usd_per_million=2,
        cloud_usd_limit=0.000001,
    )
    chat = Mock(return_value={"model_verified": False})
    monkeypatch.setattr(CodingTransport, "chat", chat)
    assert cal.run_cloud(settings) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "cost_budget"
    chat.assert_not_called()
    settings.cloud_usd_limit = None
    assert cal.run_cloud(settings) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "model_mismatch"


def test_transient_swap_after_generation_waits_without_repeating_work(monkeypatch):
    client = Mock()
    client.show.return_value = Mock(
        remote_host=None, remote_model=None, capabilities=["completion", "tools"]
    )
    client.ps.side_effect = [Mock(models=[]), Mock(models=[Mock(model=MODEL)])]
    client.chat.side_effect = [
        dict(message=dict(content=json.dumps({"expression": code})), eval_count=3)
        for code in ("sum(items)", "abs(a-b)")
    ] + [
        dict(
            message=dict(tool_calls=[dict(function=dict(name=name, arguments=args))]),
            eval_count=5,
        )
        for name, args in actions()
    ]
    monkeypatch.setattr(cal, "local_client", lambda *a, **kw: client)
    monkeypatch.setattr(
        cal,
        "sample",
        lambda s: dict(
            thermal=None,
            swap_used_bytes=s.swap_used_bytes,
            free_percent=s.free_percent,
            process_rss_bytes=None,
            backend_rss_bytes=None,
        ),
    )
    sleep = Mock()
    monkeypatch.setattr(cal.time, "sleep", sleep)
    poor = replace(HOST, free_percent=16, swapout_pages_per_second=200)
    snapshots = iter([HOST, HOST, HOST, poor, HOST, HOST, poor, HOST])
    row = cal.measure(
        Settings(),
        MODEL,
        (cal.GIB, "hash", False),
        4096,
        "auto",
        probe=lambda: next(snapshots, HOST),
    )
    assert row["status"] == "pass" and row["calls"] == 6
    assert sleep.call_count == 2 and row["settle_seconds"] == 4


def test_unconfigured_api_returns_no_model_calls_or_private_text(monkeypatch, capsys):
    from modai.models.cloud_coder import CodingTransport
    from providers import MissingAPIKey

    monkeypatch.setattr(
        CodingTransport, "chat", Mock(side_effect=MissingAPIKey("private text"))
    )
    assert cal.run_cloud(Settings(cloud_enabled=True, cloud_model="example")) == 1
    row = json.loads(capsys.readouterr().out)
    assert (row["reason"], row["calls"], row["tokens"]) == ("missing_api_key", 0, 0)
    assert "private text" not in str(row)


def test_anonymous_profile_does_not_discard_healthy_writer():
    bad = good()
    del bad["model"]
    report = dict(
        version=2, hardware=cal.hardware(HOST), time=time.time(), results=[bad, good()]
    )
    rows = {MODEL: (cal.GIB, "digest", False)}
    selected = cal.candidates(report, rows, HOST, 4096, [MODEL])
    assert [r["model"] for r in selected] == [MODEL]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        3,
        {"model": []},
        {"model": MODEL, "status": "pass"},
        dict(good(), tasks=None),
        dict(good(), capabilities={"read": "invalid"}),
        dict(good(), seconds=True),
        dict(good(), retries=-1),
        dict(good(), swap_growth="invalid"),
    ],
)
def test_unusable_record_does_not_poison_other_profiles(home, monkeypatch, bad):
    rows = {MODEL: (cal.GIB, "digest", False)}
    monkeypatch.setattr(cal, "inventory", lambda *a: (rows, []))
    report = dict(
        version=2,
        hardware=cal.hardware(HOST),
        time=time.time(),
        results=[bad, good(seconds=7)],
    )
    cal.profile_path().parent.mkdir(exist_ok=True)
    cal.profile_path().write_text(json.dumps(report))
    excluded = set()
    result = cal.recommended(Settings(), [MODEL], lambda: HOST, excluded=excluded)
    assert [choice["seconds"] for choice in result] == [7]
    assert not excluded
