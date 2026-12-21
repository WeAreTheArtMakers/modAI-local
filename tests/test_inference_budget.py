"""Resource estimates do not replace admission or clean verification."""
import hashlib
import json
from types import SimpleNamespace

import pytest

import orchestrator
from modai.core import inference_budget as budget
from modai.core.compact_create import validate
from modai.orchestration.scheduler import InferencePaused, ResourceSnapshot


def request(root):
    return SimpleNamespace(functions=[SimpleNamespace(text=True, signature="f(x)")] * 3,
                           state={"workspace": "same"}, run_dir=root / "new",
                           history={"learn": True, "project_key": "writer"})


def test_forecast_and_late_reply(tmp_path, monkeypatch):
    req = request(tmp_path)
    clock = [20.0]
    monkeypatch.setattr(budget, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    gate = budget.InferenceBudget(req, "", ResourceSnapshot(), 0)
    assert gate.record["samples"] == 0
    with pytest.raises(InferencePaused, match="budget"):
        gate.admit(5000)
    assert gate.record["route"] == "blocked" and gate.start is None
    pressure = budget.InferenceBudget(req, "", ResourceSnapshot(free_percent=20), 400)
    assert pressure.record["forecast_s"] > gate.record["forecast_s"]
    assert pressure.admit(5000) == 420
    clock[0] = 420
    with pytest.raises(InferencePaused, match="deadline"):
        pressure.finish(3)
    assert pressure.record["reason"] == "elapsed"


def test_matching_verified_history_only(tmp_path):
    req = request(tmp_path)
    snapshot = ResourceSnapshot(total_bytes=16 << 30)
    gate = budget.InferenceBudget(req, "task", snapshot, None)
    assert gate.admit(10**12) == 10**12
    req.state.update(inference_readiness=dict(input_tokens=17, output_tokens=3,
                     guard=dict(child_read_bytes=300, sampled_peak_rss=220), ranking_probe=dict(status="verified")),
                     inference_guard=dict(child_read_bytes=800, sampled_peak_rss=100))
    gate.finish(68)
    assert gate.record["tokens"] == 88 and gate.record["sampled_rss"] == 220 and gate.record["read_bytes"] == 800
    gate.record["elapsed_s"] = 298
    patch = b"my export"
    old = tmp_path / "old"
    old.mkdir()
    (old / "changes.patch").write_bytes(patch)
    req.state.update(status="completed", verification=dict(verdict="PASS"), compact_experience=dict(learn=True),
                     delivery=dict(verdict="PASS", sha256=hashlib.sha256(patch).hexdigest()))
    (old / "state.json").write_text(json.dumps(req.state))
    def forecast():
        return budget.InferenceBudget(req, "task", snapshot, 250)
    measured = forecast()
    assert measured.record["samples"] == 1
    assert measured.record["estimate_tokens"] == 88 and measured.record["forecast_s"] > 298
    with pytest.raises(InferencePaused):
        measured.admit(10**12)
    req.history["learn"] = False
    assert forecast().record["samples"] == 0
    req.history["learn"] = True
    req.state["workspace"] = "other"
    assert forecast().record["samples"] == 0
    req.state["workspace"] = "same"
    (old / "changes.patch").write_bytes(b"different")
    assert forecast().record["samples"] == 0


@pytest.mark.parametrize("mode,quality,value", [
    ("cpu", "adaptive", 1), ("model", "strict", 900), ("auto", "report", 50),
    ("auto", "adaptive", -1), ("model", "adaptive", 86401)])
def test_budget_flag_scoping(mode, quality, value):
    args = orchestrator.build_parser().parse_args(["--compact-functions", "--compact-candidates", "1",
          "--adaptive-solver", mode, "--inference-budget", str(value), "--compact-quality", quality])
    with pytest.raises(ValueError, match="inference-budget"):
        validate(args)
