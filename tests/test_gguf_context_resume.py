"""Regression from the 2K offline Qwen writer on a 16 GiB Mac."""
from types import SimpleNamespace

import pytest

import orchestrator
from config import Settings


@pytest.mark.parametrize("explicit,extra,expected", [
    (True, {}, 4096), (False, {}, 2048),
    (True, {"ssd_request": {"context": 2048}}, 2048),
    (True, {"planner_request": {"writer": "x"}}, 2048),
    (True, {"pressure_recovery": {"action": "lower_context"}}, 2048),
    (True, {"model_plan": {"calibration": {"context": 2048}}}, 2048),
    (True, {"final": "Paused by user"}, 2048),
    (True, {"model": "lmstudio:model"}, 2048),
    (True, {"model": "llamacpp:other"}, 2048),
])
def test_only_explicit_same_writer_can_raise_exhausted_context(tmp_path, explicit, extra, expected):
    model = "llamacpp:tiny"
    agent = SimpleNamespace(
        settings=Settings(model=model, context_size=4096), explicit_model=True, explicit_context=explicit,
        change_workspace=lambda *a: None, event=lambda *a: None, t=lambda tr, en: en,
        _execute_harness=lambda path, state, resume: state["context_cap"],
    )
    state = dict(workspace=str(tmp_path), model=model, model_plan={"primary": model}, status="paused",
                 final="Context budget exhausted. Shorten task or resume with more context.",
                 handoff=True, low_memory=True, offline=True, context_cap=2048)
    state.update(extra)
    assert orchestrator.Orchestrator._resume_harness(agent, tmp_path, state, None) == expected


@pytest.mark.parametrize("extra,explicit", [([], False), (["--num-ctx", "4096"], True)])
def test_low_memory_default_is_not_a_manual_resume_request(tmp_path, monkeypatch, extra, explicit):
    cfg = Settings(workspace=str(tmp_path))
    path = tmp_path / "tiny.gguf"
    path.write_bytes(b"GGUF")
    seen = []
    monkeypatch.setattr(orchestrator, "load_settings", lambda: cfg)
    def resume(agent, identifier, write_allowed):
        seen.append(agent.explicit_context)
        return "ok"
    monkeypatch.setattr(orchestrator.Orchestrator, "resume", resume)
    orchestrator.main(["--gguf", str(path), "--low-memory", "--resume", "demo", *extra])
    assert seen == [explicit]
