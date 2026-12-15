import hashlib
import json
import shlex
import sqlite3
from pathlib import Path
from unittest.mock import Mock

import pytest

from modai.core import neural_memory
from modai.core.long_memory import LongMemory
from modai.orchestration import demo, scheduler, telemetry


@pytest.fixture
def archive(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return LongMemory(tmp_path, "guarded")


def log(root, name, *lines):
    folder = root / name
    folder.mkdir(exist_ok=True)
    with (folder / "session.jsonl").open("a") as stream:
        for text in lines:
            print(json.dumps(dict(type="message", message=dict(role="user", content=text))), file=stream)
    return folder


def test_revision_index_warm_start_incremental_and_conflict(archive, tmp_path, monkeypatch):
    old = log(tmp_path, "first", "cart@1 timeout 9", "find discounts")
    archive.sync(old, True)
    new = log(tmp_path, "next", "cart@2 timeout 30")
    archive.sync(new, True)
    archive.sync(log(tmp_path, "draft", "cart@4 timeout 99"), False)
    result = archive.trace("cart")
    assert result["excluded"]["superseded"] == 1
    assert result["hits"] == [dict(excerpt="cart@2 timeout 30", run="next", offset=0,
                                  verified_run=True, via="revision")]
    spy = Mock(wraps=neural_memory._fingerprint)
    monkeypatch.setattr(neural_memory, "_fingerprint", spy)
    archive.maintain()
    archive.sync(new, True)
    spy.assert_not_called()
    conflict = log(tmp_path, "third", "cart@2 timeout 31")
    archive.sync(conflict, True)
    assert not archive.recall("cart")
    assert archive.maintain()["conflict"] == 2
    assert spy.call_count == 1
    archive.sync(conflict, False)
    assert archive.recall("cart")[0]["run"] == "next"
    (new / "session.jsonl").write_bytes(b"")
    archive.sync(new, True)
    assert archive.recall("cart")[0]["run"] == "first"
    assert not LongMemory(tmp_path / "different", "guarded").trace("cart")["hits"]
    assert not LongMemory(tmp_path, "strict").trace("cart")["hits"]


def test_old_project_anchor_beats_recent_noise_and_keeps_pointer(archive, tmp_path):
    archive.maintain()
    file = log(tmp_path, "old", "intro", "cart@12 timeout 99")
    archive.sync(file, True)
    archive.sync(log(tmp_path, "noise", *[f"cart timeout check {k}" for k in range(75)]), True)
    hits = archive.recall("cart timeout check")
    assert len(hits) == 4 and hits[0]["excerpt"] == "cart@12 timeout 99"
    with (file / "session.jsonl").open("rb") as stream:
        stream.seek(hits[0]["offset"])
        assert json.loads(stream.readline())["message"]["content"] == hits[0]["excerpt"]
    with sqlite3.connect(archive.path) as db:
        assert db.execute("SELECT count(*) FROM recall_index").fetchone() == (77,)


def test_clean_delivery_required_for_promotion(archive, tmp_path):
    archive.maintain()
    run = log(tmp_path, "run", "cart@1 limit 3")
    archive.sync(run)
    patch = run / "changes.patch"
    patch.write_bytes(b"diff content")
    checks = dict(verdict="PASS", checks=[dict(name="pytest", verdict="PASS")])
    state = dict(status="completed", long_memory=True, isolated=True, workspace=str(tmp_path.resolve()),
                 patch=str(patch), base_commit="base", verification=checks,
                 delivery=dict(**checks, base_commit="base", sha256=hashlib.sha256(patch.read_bytes()).hexdigest()))
    for change in ({"cloud_coder": True}, {"base_commit": "wrong"}, {"delivery": {}},
                   {"delivery": dict(state["delivery"], verdict="FAIL")}):
        assert not neural_memory.promote(tmp_path, run, {**state, **change}, "guarded")
    patch.write_bytes(b"changed")
    assert not neural_memory.promote(tmp_path, run, state, "guarded")
    assert not archive.recall("cart")
    patch.write_bytes(b"diff content")
    assert neural_memory.promote(tmp_path, run, state, "guarded")
    assert archive.recall("cart")[0]["verified_run"]


def test_high_swap_before_model_load_even_with_high_free_memory(monkeypatch):
    probe = Mock(return_value=scheduler.ResourceSnapshot(free_percent=38, swapout_pages_per_second=9796))
    monkeypatch.setattr(scheduler, "mac_resource_snapshot", probe)
    monkeypatch.setattr(telemetry, "host_overload", lambda: None)
    monkeypatch.setattr(telemetry, "sample", lambda s: {"time": 1, "thermal": None})
    first = telemetry.monitor(probe, {"auto_mode": True})()
    probe.assert_called_once_with(sample_swap=True)
    assert "9796" in scheduler.memory_pressure(first)
    assert not scheduler.memory_pressure(scheduler.ResourceSnapshot(free_percent=38, swapout_pages_per_second=0))


def test_demo_resume_hint_and_auto_selection(tmp_path, monkeypatch):
    import orchestrator
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(demo.tempfile, "tempdir", str(tmp_path))
    calls = []
    parse = orchestrator.build_parser().parse_args
    demo.run_demo(parse(["demo", "--auto-model"]), calls.append)
    opts = parse(calls[0])
    assert opts.auto_mode and opts.no_internet and opts.auto_model and not opts.allow_cloud
    state = dict(task=demo.TASK, auto_mode=True, isolated=True, offline=True, low_memory=True,
                 finish_on_pass=True, workspace=opts.workspace, model="llamacpp:/a b/coder.gguf")
    args = parse(shlex.split(demo.resume_hint(state, "run-123"))[1:])
    assert args.resume == "run-123" and args.workspace == opts.workspace
    assert args.gguf == "/a b/coder.gguf" and args.auto_mode and args.no_internet
    assert not demo.resume_hint(dict(state, cloud_allowed=True), "run-123")
    assert not demo.resume_hint(dict(state, workspace=str(tmp_path)), "run-123")
    with pytest.raises(ValueError):
        demo.run_demo(parse(["demo", "--auto-model", "--model", "foo"]), calls.append)


def test_demo_survives_temp_cleanup_and_lists_only_valid_local_projects(tmp_path, monkeypatch, capsys):
    import orchestrator
    import tempfile

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    runs = tmp_path / "runs"
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    calls = []
    parse = orchestrator.build_parser().parse_args
    with tempfile.TemporaryDirectory(dir=tmp_path) as scratch:
        monkeypatch.setattr(tempfile, "tempdir", scratch)
        demo.run_demo(parse(["demo", "--model", "lmstudio:google/gemma-4-e2b"]), calls.append)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    opts = parse(calls[0])
    project = Path(opts.workspace)
    assert project.parent == tmp_path.resolve() / ".modai" / "demos"
    assert (project / "prices.py").is_file() and (project / ".git").is_dir()
    assert not (project.stat().st_mode & 0o077)
    state = dict(task=demo.TASK, engine="coding-harness", auto_mode=True, isolated=True, offline=True,
                 low_memory=True, finish_on_pass=True, workspace=str(project), model=opts.model)
    for number, changes in enumerate([{"status": "running"}, {"status": "completed"},
                                      {"status": "paused", "cloud_coder": True},
                                      {"status": "running", "task": "private information"},
                                      {"status": "paused", "workspace": str(tmp_path / "missing")}]):
        folder = runs / f"20261215-111111-{number:06d}"
        folder.mkdir(parents=True)
        (folder / "state.json").write_text(json.dumps({**state, **changes}))
    capsys.readouterr()
    assert orchestrator.main(["demo", "--list-runs"]) == 0
    output = capsys.readouterr().out
    assert output.count("--resume") == 1 and output.count("modai studio") == 2
    assert "--resume 20261215-111111-000000" in output and "private information" not in output
    assert orchestrator.main(["demo", "--list-runs", "--allow-write"]) != 0


def test_demo_refuses_redirected_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".modai").symlink_to(tmp_path)
    with pytest.raises(ValueError, match="symlink"):
        demo.demo_directory()


def test_cold_load_wait_resets_after_busy_sample_and_respects_deadline(monkeypatch):
    monkeypatch.setattr(telemetry, "host_overload", lambda: None)
    rates = iter([0, 512, 0, 0, 0])
    now = [0.0]

    def sample(*, sample_swap):
        assert sample_swap
        return scheduler.ResourceSnapshot(free_percent=38, swapout_pages_per_second=next(rates))

    def advance(seconds):
        now[0] += seconds

    def settle(deadline, probe=sample, cancelled=lambda: False):
        return scheduler.settle_loaded_model(
            deadline, cancelled, probe=probe, clock=lambda: now[0], sleep=advance)

    assert settle(60) == 20
    with pytest.raises(scheduler.InferencePaused, match="cancelled"):
        settle(60, cancelled=lambda: True)
    with pytest.raises(scheduler.InferencePaused, match="stable window"):
        settle(20)
    assert settle(60, Mock(return_value=scheduler.ResourceSnapshot())) is None
    severe = scheduler.ResourceSnapshot(free_percent=32, swapout_pages_per_second=5000)
    with pytest.raises(scheduler.InferencePaused, match="swap pressure"):
        settle(60, Mock(return_value=severe))
    monkeypatch.setattr(telemetry, "host_overload", lambda: "system pressure")
    with pytest.raises(scheduler.InferencePaused, match="system pressure"):
        settle(60)
