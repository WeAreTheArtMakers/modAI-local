import json
from pathlib import Path

import pytest

import orchestrator
from config import Settings
from modai.core.long_memory import LongMemory
from modai.core.project_history import history
from modai.models import calibration
from modai.models.hardware import order, recent_pressure
from modai.orchestration.scheduler import ResourceSnapshot
from scripts.benchmark_lifetime import measure

GIB = 1024**3
PROFILES = [dict(model=m, bytes=size * GIB, context=4096, role="writer")
            for m, size in [("large", 4), ("small", 1)]]


def test_rank_uses_telemetry_only_after_calibration():
    healthy = ResourceSnapshot(16 * GIB, 55, swap_used_bytes=5 * GIB)
    tight = ResourceSnapshot(16 * GIB, 36)
    assert order(PROFILES, ["large"], healthy, {})[0] == "large"
    assert order(PROFILES, ["large"], healthy, {"large": 1})[0] == "large"
    assert order(PROFILES, ["large"], healthy, {"large": 2})[0] == "small"
    assert order(PROFILES, ["large"], ResourceSnapshot(), {"large": 4}) == ("large", {})
    assert order(PROFILES, ["large"], tight, {})[0] == "small"
    assert order([PROFILES[0], dict(PROFILES[1], role="guided")], ["large"], tight, {})[0] == "large"


def test_pause_history_stays_out_of_verified_experience(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(Path, "home", lambda: root)
    runs = root / "runs"
    for i, extra in enumerate([{}, {}, {"cloud_allowed": True}, {"low_memory": False},
                               {"workspace": "other"}, {"model_plan": {"pressure_switch": True}},
                               {"effective_context": 8192}, {"final": "operator paused"}]):
        folder = runs / str(i)
        folder.mkdir(parents=True)
        state = dict(workspace=str(root), status="paused", engine="coding-harness", low_memory=True,
                     model="large", effective_context=4096, final="active swap pressure: 5000 pages/s")
        (folder / "state.json").write_text(json.dumps({**state, **extra}))
    assert not list(history(root, runs))
    assert recent_pressure(root, runs, PROFILES, True) == {"large": 2}
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(orchestrator, "get_workspace", lambda: root)
    settings = Settings(workspace=str(root), model="large", auto_model=True, context_size=4096)
    agent = orchestrator.Orchestrator(settings, resource_probe=lambda: ResourceSnapshot(16 * GIB, 60))
    agent.low_memory = True
    monkeypatch.setattr(agent, "model_names", lambda: ["large", "small"])

    def recommended(settings, pool, probe, **kwargs):
        probe()
        return list(PROFILES)
    monkeypatch.setattr(calibration, "recommended", recommended)
    plan = agent._model_plan("Fix test.py", True, quiet=True)
    assert plan["primary"] == "small" and plan["selection"] == "hardware_margin"
    assert plan["hardware_ranking"]["candidates"][1]["reasons"] == ["repeated_pressure"]
    agent.explicit_model = True
    assert agent._model_plan("Fix test.py", True, quiet=True)["primary"] == "large"


def test_reopen_reconcile_and_query_without_full_text(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for i in range(2):
        result = measure(tmp_path / str(i), ["orders", "prices"], i + 1, len, 1900)
        assert result["queries"] == result["top1"] == 3 and not result["stale_or_draft"]
    archive = LongMemory(tmp_path / "0", "guarded")
    monkeypatch.setattr(archive, "search", lambda *args, **kwargs: pytest.fail("unneeded full text ranking"))
    assert archive.window("timeout", targets=["orders.py"])["hits"][0]["excerpt"] == "orders@2 timeout 1001"
