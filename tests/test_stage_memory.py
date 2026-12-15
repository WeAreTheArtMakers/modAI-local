from pathlib import Path
from types import SimpleNamespace
import json

import pytest

from modai.core.long_memory import LongMemory
from modai.core.stages import checkpoints
from modai.core.work_plan import advance, evidence, focus, work_plan
from modai.models import calibration
from modai.models.experience import ProjectExperience
from modai.orchestration.scheduler import ResourceSnapshot


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return tmp_path.resolve()


def test_indirect_requirements_and_cycles_are_scheduled_without_adding_files(root):
    for filename, source in {"api.py": "import middle", "middle.py": "import db",
                             "db.py": "import schema", "schema.py": "import db",
                             "test_api.py": "import api"}.items():
        (root / filename).write_text(source)
    plan = work_plan("Fix api.py and db.py and schema.py. Keep middle.py unchanged.", root, True)
    assert [s["target"] for s in plan[1:-1]] == ["db.py", "schema.py", "api.py"]
    assert [s["stage"] for s in plan[1:-1]] == [1, 1, 2]
    assert plan[1]["together"] == ["schema.py"]
    assert plan[3]["depends_on"] == ["db.py", "schema.py"]
    assert plan[1]["suggested_tests"] == ["test_api.py"]
    advance(plan, [], inspected=True)
    assert "Stage 1" in focus(plan)
    advance(plan, ["db.py", "schema.py"])
    assert "Stage 2" in focus(plan)
    assert "Dependencies: db.py, schema.py" in focus(plan)
    assert plan[3]["supporting_files"] == ["middle.py"]
    checkpoints(plan, root, "guarded", edited="api.py")
    (root/"middle.py").write_text("import db  # changed")
    checkpoints(plan, root, "guarded")
    assert plan[3]["evidence"]["status"] == "stale"


@pytest.mark.parametrize("changed", ["lib.ts", "view.ts", "test_ui.ts"])
def test_saved_acceptance_expires_after_input_change(root, changed):
    (root/"view.ts").write_text('import { value } from "./lib"')
    (root/"lib.ts").write_text("export const value = 1")
    (root/"test_ui.ts").write_text('import "./view"')
    plan = work_plan("Update view.ts and lib.ts", root, True)
    assert plan[1]["target"] == "lib.ts"
    targets = ["lib.ts", "view.ts"]
    evidence(plan, targets, {"checks": [dict(name="acceptance", verdict="PASS",
                                             details={"target": "view.ts:render"})]})
    checkpoints(plan, root, "guarded", record=True)
    assert plan[1]["evidence"]["status"] == "unconfirmed"
    saved = json.loads(json.dumps(plan))
    checkpoints(saved, root, "guarded")
    assert saved[2]["evidence"]["status"] == "passed"
    (root / changed).write_text("// drift")
    checkpoints(saved, root, "guarded")
    advance(saved, targets, inspected=True)
    assert saved[2]["evidence"]["status"] == "stale"
    assert "Recheck" in focus(saved)


def test_memory_window_is_byte_bounded_and_keeps_revision_whole(root):
    book = LongMemory(root, "guarded")
    book.maintain()
    for i in range(1, 4):
        session = root / str(i)
        session.mkdir()
        text = f"orders@{i} currency ₺" + "ğ" * 45
        (session / "session.jsonl").write_text(json.dumps(dict(
            type="message", message=dict(role="user", content=text))) + "\n")
        book.sync(session, verified=i < 3)
    assert not book.window("tax", targets=["orders.py"], tokens=26)["hits"]
    result = book.window("tax", targets=["orders.py"], tokens=35)
    assert len(result["hits"]) == 1 and result["hits"][0]["run"] == "2"
    assert result["bytes"] == len(("2@0 " + result["hits"][0]["excerpt"]).encode()) <= 140


def recover(monkeypatch, values, *, pinned=False, partial=False, auto=False, clock_limit=60):
    monkeypatch.setattr("modai.orchestration.telemetry.host_overload", lambda: None)
    state = dict(model="first", effective_context=4096, resume_automatically=auto,
                 changed_paths=["a.py"] if partial else [],
                 model_plan=dict(calibration=dict(model="first", bytes=8000), alternatives=[
                     dict(model="cloud:model", bytes=1), dict(model="second", bytes=4096)]))
    def refresh(settings, names, probe):
        assert names == ["second"]
        return [dict(model="second", context=4096, role="writer", bytes=4096)]
    monkeypatch.setattr(calibration, "recommended", refresh)
    now = [0]
    levels = iter(values)
    def probe():
        return ResourceSnapshot(free_percent=50, swapout_pages_per_second=next(levels))
    ok = calibration.recover_pressure(state, SimpleNamespace(), pinned, clock_limit, probe,
                                       clock=lambda: now[0], sleep=lambda n: now.__setitem__(0, now[0]+n))
    return ok, state


def test_pressure_rechecks_revalidate_writer_and_reset_after_burst(monkeypatch):
    ok, state = recover(monkeypatch, [0, 0, 5090, 0, 0, 0])
    assert ok and state["model"] == "second"
    assert state["pressure_recovery"]["samples"] == 6
    assert state["model_plan"]["pressure_switch"]


@pytest.mark.parametrize("kw", [{"pinned": True}, {"partial": True}, {"clock_limit": 2}, {}])
def test_pressure_cannot_override_pin_edit_or_deadline(monkeypatch, kw):
    ok, state = recover(monkeypatch, [5000] * 12, **kw)
    assert not ok and state["model"] == "first"
    assert not state["model_plan"].get("pressure_switch")


def test_same_writer_retry_needs_explicit_continuation_and_calm_window(monkeypatch):
    ok, state = recover(monkeypatch, [0, 0, 0], pinned=True, auto=True)
    assert ok and state["model"] == "first"
    assert state["pressure_recovery"]["retried_same"]
    assert not calibration.recover_pressure(state, None, True, 100, None)


def test_verified_cost_includes_failures_and_never_assumes_missing_prices_are_zero():
    scoring = ProjectExperience("Update orders.py", ["a", "b"], cloud=True)
    for model, duration, price in [("a", 10, .09), ("b", 15, .02)]:
        for i in range(3):
            scoring.observe(dict(model=model, isolated=True, auto_mode=True, base_commit=str(i),
                                 status="completed" if i else "needs_attention", elapsed_seconds=duration,
                                 verification={"verdict": "PASS" if i else "FAIL"},
                                 delivery={"seconds": 1}, cloud_cost_usd_estimate=price), ["orders.py"])
    decision = scoring.decision()
    assert decision["selected"] == "b"
    assert decision["models"][0]["per_delivery"]["usd"] == 0.03
    assert decision["models"][0]["per_delivery"]["seconds"] == 22.5
    scoring.buckets["file"]["b"][0][2]["usd"] = None
    assert scoring.decision()["selected"] == "a"
