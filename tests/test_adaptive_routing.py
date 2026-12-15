"""Runtime evidence, fresh retries and one budgeted local transfer."""

import json
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import orchestrator
from config import Settings
from modai.core.events import HarnessEvent
from modai.core.harness import CodingHarness
from modai.core.project_history import performance
from modai.core.review_repair import propose, repeats_missing_lookup
from modai.models import calibration
from modai.models.base import ModelResponse
from modai.models.fake import ScriptedRuntime
from modai.orchestration.adaptive import LiveRouting, handoff_candidate, transfer
from modai.orchestration.durable import git
from modai.orchestration.scheduler import ResourceSnapshot
from modai.quality.independent import snapshot


def emit(router, kind, **data):
    router.observe(HarnessEvent(kind, data))


def test_recover_without_copying_tool_data_and_count_once_per_generation():
    state = {"model": "small"}
    tracker = LiveRouting(state)
    emit(tracker, "model_started")
    emit(tracker, "length_recovery")
    emit(tracker, "empty_model_response")
    assert tracker.mode == "guided" and tracker.writer["streak"] == 1
    emit(tracker, "model_started")
    emit(tracker, "tool_finished", name="read", ok=True, result={"cached": True})
    assert tracker.mode == "guided"
    emit(
        tracker,
        "tool_finished",
        name="read",
        ok=True,
        result={"content": "private contents"},
    )
    assert tracker.mode == "normal" and tracker.writer["streak"] == 0
    emit(
        tracker,
        "verification_finished",
        verdict="FAIL",
        checks=[{"name": "pytest", "verdict": "FAIL"}],
    )
    assert not tracker.guidance()
    emit(
        tracker,
        "verification_finished",
        verdict="FAIL",
        changed_paths=["x.py"],
        checks=[{"name": "pytest", "verdict": "FAIL", "details": {"timed_out": True}}],
    )
    assert not tracker.guidance()
    emit(
        tracker,
        "verification_finished",
        verdict="FAIL",
        changed_paths=["x.py"],
        checks=[{"name": "pytest", "verdict": "FAIL", "errors": ["private contents"]}],
    )
    assert "failed check" in tracker.guidance()
    emit(tracker, "verification_finished", verdict="PASS", changed_paths=["x.py"])
    assert not tracker.guidance()
    assert "private contents" not in json.dumps(state)
    for _ in range(50):
        emit(tracker, "model_started")
        emit(tracker, "no_progress")
    assert len(tracker.log["history"]) == 24
    assert LiveRouting(state).writer["requests"] == 52


def test_same_key_rejection_is_fresh_and_guarded_access_remains_legal(tmp_path):
    root = tmp_path.resolve()
    target = root / "data.py"
    target.write_text("def parse(row):\n    return row['label']\n")
    failed = "row['label'] if row['label'] is not None else None"
    safe = "row['label'] if 'label' in row else None"
    assert not repeats_missing_lookup(("", "row['label']", ""), {"replacement": safe})
    runtime = ScriptedRuntime(
        [
            ModelResponse(content=json.dumps({"replacement": value}))
            for value in (failed, "row.get('label')")
        ]
    )
    harness = CodingHarness(
        runtime=runtime, workspace=root, run_dir=root / "run", task="Fix labels"
    )
    harness.coding_tools.protected = {"test_data.py": "hash"}
    harness.live_routing = LiveRouting({"model": "small"})
    harness.events.subscribe(harness.live_routing.observe)
    case = dict(
        node="test_data.py::test_label",
        line=2,
        columns=[11, 23],
        path="data.py",
        exception="KeyError",
    )
    answer = propose(harness, case, 1, retry=True)
    assert (
        answer.tool_calls[0].arguments["edits"][0]["new"]
        == "    return row.get('label')"
    )
    assert "condition itself" in runtime.requests[1]["messages"][0]["content"]
    assert failed not in str(runtime.requests[1])
    assert harness.live_routing.writer["counts"]["review_retry"] == 1
    assert "get(" not in target.read_text()


def test_displayed_tool_call_is_discarded_before_retry(tmp_path):
    root = tmp_path.resolve()
    (root / "note.md").write_text("original")
    bogus = ModelResponse(
        content='```json\n{"name":"write","arguments":{"path":"note.md","content":"wrong"}}\n```'
    )
    runtime = ScriptedRuntime([bogus, bogus])
    harness = CodingHarness(
        runtime=runtime,
        workspace=root,
        run_dir=root / "run",
        task="Fix note.md",
        max_auto_skills=0,
    )
    harness.recover_tools = True
    harness.live_routing = LiveRouting({"model": "small"})
    harness.events.subscribe(harness.live_routing.observe)
    result = harness.run()
    assert result.status == "needs_attention" and len(runtime.requests) == 2
    assert result.metrics["handoff_reason"] == "capability_limit"
    assert harness.live_routing.mode == "handoff" and result.metrics["tool_calls"] == 0
    assert (root / "note.md").read_text() == "original"


@pytest.fixture
def project(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(orchestrator, "RUNS", home / "runs")
    root = home / "project"
    root.mkdir()
    git(root, "init", "-q")
    (root / "note.md").write_text("original")
    git(root, "add", ".")
    git(
        root,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "base",
    )
    return root


def attempt(root):
    profile = dict(model="first", context=4096, role="writer")
    alternate = dict(model="second", context=4096, role="writer")
    state = dict(
        model="first",
        status="needs_attention",
        isolated=True,
        offline=True,
        write_allowed=True,
        auto_mode=True,
        cycles_left=2,
        effective_context=4096,
        metrics={"handoff_reason": "empty_replies"},
        test_baseline=snapshot(root, "guarded"),
        base_commit=git(root, "rev-parse", "HEAD").decode().strip(),
        model_plan=dict(primary="first", calibration=profile, alternatives=[alternate]),
    )
    tracker = LiveRouting(state)
    for _ in range(2):
        emit(tracker, "model_started")
        emit(tracker, "empty_model_response")
    return state, alternate


def select(state, root, *, pinned=False):
    return handoff_candidate(
        state,
        root,
        Settings(trust_project_commands=True),
        ResourceSnapshot,
        time.monotonic() + 10,
        pinned=pinned,
    )


@pytest.mark.parametrize(
    "blocked",
    [
        {"cloud_allowed": True},
        {"cloud_coder": True},
        {"offline": False},
        {"cycles_left": 0},
        {"changed_paths": ["note.md"]},
        {"mode": "orchestra"},
        {"write_allowed": False},
        {"parent_job": {"run": "parent"}},
        {"status": "paused"},
        {"rollback": {"error": "drift"}},
        {"metrics": {"handoff_reason": "transport"}},
        {"verification": {"checks": [{"name": "test_integrity", "verdict": "FAIL"}]}},
    ],
)
def test_never_escalates_on_unsafe_or_unrelated_failure(project, monkeypatch, blocked):
    state, _ = attempt(project)
    state.update(blocked)
    monkeypatch.setattr(
        calibration,
        "recommended",
        Mock(side_effect=AssertionError("unexpected lookup")),
    )
    assert select(state, project) is None


def test_slot_is_released_before_inventory_refresh(project, monkeypatch):
    state, other = attempt(project)
    events = []

    def refresh(settings, available, probe):
        events.append("refresh")
        return [other]

    monkeypatch.setattr(calibration, "recommended", refresh)
    assert handoff_candidate(
        state,
        project,
        Settings(trust_project_commands=True),
        ResourceSnapshot,
        time.monotonic() + 10,
        pinned=False,
        release=lambda: events.append("release"),
    ) == other
    assert events == ["release", "refresh"]


def test_guided_or_oversized_alternate_does_not_trigger_loading(project, monkeypatch):
    state, other = attempt(project)
    state["model_plan"]["alternatives"] = [
        dict(other, role="guided"),
        dict(other, context=8192),
    ]
    refresh = Mock()
    monkeypatch.setattr(calibration, "recommended", refresh)
    assert select(state, project) is None
    refresh.assert_not_called()
    assert state["adaptive_routing"]["declined"] == "no_alternate_writer"


@pytest.mark.parametrize(
    "levels,seconds,waits,accepted",
    [
        ([37, 43, 51], 60, 2, True),
        ([37], 1, 0, False),
        ([37] * 11, 60, 10, False),
    ],
)
def test_transfer_waits_for_free_memory_without_relaxing_admission(
    project, monkeypatch, levels, seconds, waits, accepted
):
    state, other = attempt(project)
    other["bytes"] = 5_919_250_702
    refresh = Mock(return_value=[other])
    monkeypatch.setattr(calibration, "recommended", refresh)
    sleep = Mock()
    # Patching the shared time.sleep also counts subprocess polling during
    # the final Git checks. Observe only the router's own two-second waits.
    monkeypatch.setattr("modai.orchestration.adaptive.time",
                        SimpleNamespace(monotonic=time.monotonic, sleep=sleep))
    probe = Mock(
        side_effect=[
            ResourceSnapshot(total_bytes=16 * 2**30, free_percent=value)
            for value in levels
        ]
    )
    candidate = handoff_candidate(
        state,
        project,
        Settings(trust_project_commands=True),
        probe,
        time.monotonic() + seconds,
        pinned=False,
    )
    assert bool(candidate) == accepted
    assert refresh.call_count == int(accepted)
    assert sleep.call_count == waits and probe.call_count == len(levels)
    assert all(call.args == (2,) for call in sleep.call_args_list)
    log = state["adaptive_routing"]
    assert log.get("memory_rechecks", 0) == waits
    assert log.get("declined") == (None if accepted else "memory_pressure")
    assert state["cycles_left"] == 2


def test_transfer_refreshes_calibration_and_rejects_drift_and_repeated_handoff(
    project, monkeypatch
):
    state, other = attempt(project)
    fresh = Mock(return_value=[])
    monkeypatch.setattr(calibration, "recommended", fresh)
    assert not select(state, project, pinned=True)
    fresh.assert_not_called()
    assert not select(state, project)
    fresh.return_value = [dict(other, role="guided"), dict(other, context=8192)]
    assert not select(state, project)
    fresh.return_value = [other]
    target = project / "note.md"
    target.write_text("user edit")
    assert not select(state, project)
    target.write_text("original")
    assert select(state, project) == other
    transfer(state, other)
    assert state["model"] == "second" and state["cycles_left"] == 1
    assert state["cycles_used"] == 1 and state["model_plan"]["switched"]
    assert state["adaptive_routing"]["transfer"]["from"] == "first"
    state["status"] = "needs_attention"
    assert not select(state, project)


def test_automatic_writer_switch_uses_one_session_and_keeps_model_pinned_afterwards(
    project, monkeypatch
):
    settings = Settings(
        model="first",
        workspace=str(project),
        auto_model=True,
        trust_project_commands=True,
        internet_enabled=False,
        stream_output=False,
        visual_review=False,
    )
    writer = dict(model="first", context=4096, role="writer")
    second = dict(writer, model="second")

    def recommended(settings, available, probe, **kwargs):
        return [p for p in (writer, second) if p["model"] in available]

    monkeypatch.setattr(calibration, "recommended", recommended)
    calls = []

    def chat(model, **kwargs):
        calls.append(model)
        return dict(message=dict(content=""), prompt_eval_count=4, eval_count=2)

    client = Mock(spec=["chat", "ps", "generate", "_client"])
    client.chat.side_effect = chat
    client.ps.return_value.models = []
    monkeypatch.setattr(orchestrator, "local_client", lambda *a, **kw: client)
    agent = orchestrator.Orchestrator(settings, resource_probe=ResourceSnapshot)
    monkeypatch.setattr(agent, "model_names", lambda: ["first", "second"])
    agent.auto_mode = agent.protect_tests = agent.isolate = True
    agent.autonomous = 2
    agent.run_task("Fix note.md", write_allowed=True)
    (state_file,) = list(orchestrator.RUNS.glob("*/state.json"))
    state = json.loads(state_file.read_text())
    assert calls == ["first", "first", "second", "second"]
    assert state["usage"]["total_tokens"] == 24
    assert state["adaptive_routing"]["transfer"]["to"] == "second"
    writers = state["adaptive_routing"]["writers"]
    assert writers["first"]["requests"] == writers["second"]["requests"] == 2
    assert state["cycles_used"] == 1 and state["model_plan"]["switched"]
    assert state["status"] == "needs_attention" and agent.settings.model == "first"
    assert not git(project, "status", "--porcelain")
    lines = performance(project, orchestrator.RUNS, ResourceSnapshot(), "en")
    assert any("Transferred to a calibrated writer" in line for line in lines)


def test_release_for_checks_never_unloads_borrowed_instances():
    live = LiveRouting({"model": "small"})
    client = Mock()
    slot = Mock(owned=None)
    ollama = Mock(started=True, owned=False)
    assert not live.release_for_tests(client, slot, ollama)
    slot.close.assert_not_called()
    ollama.close.assert_not_called()
    slot.owned = "private"
    assert not live.release_for_tests(client, slot, ollama)
    assert "release_before_tests" not in live.writer["counts"]
    slot.close.reset_mock()
    slot.close.side_effect = lambda: setattr(slot, "owned", None)
    assert live.release_for_tests(client, slot, ollama)
    slot.close.assert_called_once_with()
    assert client.instance is None
    ollama.owned = True
    assert live.release_for_tests(client, None, ollama)
    ollama.close.assert_called_once_with()
    assert live.writer["counts"]["release_before_tests"] == 2
    assert not live.writer["repair"]


def test_local_gguf_early_release_requires_active_server():
    from modai.models.llamacpp import LlamaCppClient

    client = Mock(spec=LlamaCppClient)
    client.model = "private"
    client.show.side_effect = [{"loaded": True}, {"loaded": False}]
    tracker = LiveRouting({"model": "small"})
    assert tracker.release_for_tests(client, None, None)
    assert not tracker.release_for_tests(client, None, None)
    client.close.assert_called_once_with()


def test_protected_keyerror_in_membership_rejects_condition_rewrite(tmp_path):
    root = tmp_path.resolve()
    path = root / "handoff.py"
    path.write_text('def diagnose(row):\n    if "wait" in row["reason"]:\n        return True\n')
    accepted = "row.get('reason', '')"
    runtime = ScriptedRuntime([
        ModelResponse(content=json.dumps({"replacement": "row.get('other', '')"})),
        ModelResponse(content=json.dumps({"replacement": accepted})),
    ])
    harness = CodingHarness(
        runtime=runtime, workspace=root, run_dir=root / "run", task="Fix missing reason"
    )
    harness.coding_tools.protected = {"test_diagnose.py": "hash"}
    case = dict(
        node="test_diagnose.py::test_missing_reason",
        line=2,
        columns=[17, 30],
        path="handoff.py",
        exception="KeyError",
    )
    proposal = propose(harness, case, 1, retry=True)
    assert proposal is not None
    assert proposal.tool_calls[0].arguments["edits"][0]["new"] == (
        '    if "wait" in ' + accepted + ":"
    )
    choices = runtime.requests[0]["response_format"]["properties"]["replacement"]["enum"]
    assert accepted in choices and "row.get('reason', None)" not in choices
    assert "get(" not in path.read_text()
