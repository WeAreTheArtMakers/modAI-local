"""Larger contexts are only for models streamed from the SSD."""
from types import SimpleNamespace

import pytest

from modai.core import budget
from modai.models.llamacpp import PREFIX
from modai.models.metal import ResidentGGUF
from tests.test_preflight647 import model


def snap(free=50, total=16 * 2**30):
    return SimpleNamespace(free_percent=free, total_bytes=total)


@pytest.fixture
def gguf(tmp_path):
    budget._streamed.cache_clear()

    def make(architecture):
        path = tmp_path / f"{architecture}.gguf"
        header, size = model(architecture, 64, 64)
        path.write_bytes(header + bytes(size - len(header)))
        return PREFIX + str(path)
    yield make
    budget._streamed.cache_clear()


def test_only_streamed_models_get_the_large_ceiling(gguf, tmp_path):
    assert budget.context_ceiling(gguf("qwen4exp")) == 32768
    assert budget.context_ceiling(gguf("qwen3next")) == 32768
    assert budget.context_ceiling(gguf("llama")) == 8192
    assert budget.context_ceiling(PREFIX + str(tmp_path / "missing.gguf")) == 8192
    assert budget.context_ceiling("lmstudio:qwen") == budget.context_ceiling("") == 8192


def test_unreadable_file_keeps_the_small_ceiling(tmp_path):
    path = tmp_path / "broken.gguf"
    path.write_bytes(b"not a model")
    assert budget.context_ceiling(PREFIX + str(path)) == 8192


@pytest.mark.parametrize("cap,free,previous,expected", [
    (8192, 50, 20000, 8192), (32768, 50, 0, 16384), (16384, 50, 20000, 16384),
    (32768, 50, 12000, 32768), (32768, 25, 20000, 4096), (6144, 50, 0, 4096),
])
def test_task_grows_step_by_step(cap, free, previous, expected):
    assert budget.task_context(cap, snap(free), write=True, files=2, task_chars=900, previous=previous) == expected


def test_a_short_question_stays_small():
    assert budget.task_context(32768, snap(), write=False, files=0, task_chars=50) == 2048


def test_resident_metal_model_refuses_a_large_context(monkeypatch):
    monkeypatch.setattr("platform.system", lambda: "Darwin")
    monkeypatch.setattr("platform.machine", lambda: "arm64")
    with pytest.raises(ValueError, match="streamed from the SSD"):
        ResidentGGUF("model.gguf", 16384, None)


def test_project_tasks_with_a_streamed_model_get_a_useful_window(gguf):
    assert budget.project_window(gguf("qwen4exp")) == 16384
    assert budget.project_window(gguf("deepseek2")) == budget.project_window("lmstudio:qwen") == 2048
    assert [budget.pressure_window(16384, level) for level in (0, 1, 2)] == [16384, 16384, 8192]


@pytest.mark.parametrize("free,files,expected", [(50, 2, 16384), (50, 1, 8192), (20, 2, 8192)])
def test_dynamic_window_of_a_streamed_task(free, files, expected):
    assert budget.task_context(16384, snap(free), write=True, files=files, task_chars=100, streamed=True) == expected


@pytest.mark.parametrize("architecture,flags,free,expected", [
    ("qwen4exp", [], 60, 16384), ("qwen4exp", ["--num-ctx", "32768"], 60, 32768),
    ("qwen4exp", ["--num-ctx", "4096"], 60, 4096), ("qwen4exp", [], 15, 8192),
])
def test_command_line_task_loads_the_window(gguf, tmp_path, monkeypatch, architecture, flags, free, expected):
    import orchestrator
    from config import Settings
    from modai.models import metal

    cfg = Settings(workspace=str(tmp_path))
    monkeypatch.setattr(orchestrator, "load_settings", lambda: cfg)
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    seen = []

    def attempt(agent, run_dir, state, resume):
        state["low_memory"] = agent.low_memory  # set by the skipped caller
        agent.resource_probe = lambda *a, **k: SimpleNamespace(
            free_percent=free, total_bytes=16 * 2**30, swapout_pages_per_second=0, swap_used_bytes=0,
            source="test", thermal="nominal")
        with pytest.raises(metal.InferencePaused, match="simulated"):
            agent._execute_attempt(run_dir, state, False)
        return "ok"

    def preflight(client, context, cache, **kwargs):
        seen.append(context)
        raise metal.InferencePaused("simulated")

    monkeypatch.setattr(metal, "configure_ssd", preflight)
    monkeypatch.setattr(orchestrator.Orchestrator, "_execute_harness", attempt)
    path = gguf(architecture)[len(PREFIX):]
    assert orchestrator.main(["--ssd", "--metal", "--auto-mode", "--gguf", path, "--allow-write", "--no-internet",
                              *flags, "Fix the date parser"]) == 0
    assert seen == [expected]


@pytest.mark.parametrize("architecture,flags,expected", [
    ("qwen4exp", [], 16384), ("qwen4exp", ["--num-ctx", "4096"], 4096), ("deepseek2", [], 2048),
])
def test_model_from_the_library_keeps_the_window_until_the_attempt(gguf, tmp_path, monkeypatch, architecture, flags, expected):
    import orchestrator
    from config import Settings
    from modai.models import library

    monkeypatch.setattr(orchestrator, "load_settings", lambda: Settings(workspace=str(tmp_path)))
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(library, "ssd_candidate", lambda path: True)
    seen = []

    def attempt(agent, run_dir, state, resume, *args, **kwargs):
        seen.append((state["context_cap"], state["ssd_request"]["context"], agent.settings.context_size))
        state.update(status="completed", final="ok")
        return "ok"

    monkeypatch.setattr(orchestrator.Orchestrator, "_execute_attempt", attempt)
    orchestrator.main(["--model", gguf(architecture), "--no-internet", "--allow-write", *flags, "Fix the date parser"])
    general = int(flags[1]) if flags else 8192
    assert seen[0] == (expected, expected, general)
