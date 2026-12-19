from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import orchestrator
from modai import project_lab as lab
from modai.core.strategy_memory import revision_scope
from modai.core.trial_budget import next_candidate, stage_plan
from modai.orchestration.durable import git


def commit(repo, filename, body):
    (repo / filename).write_text(body)
    git(repo, "add", filename)
    git(repo, "-c", "user.name=Example", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "change")
    return git(repo, "rev-parse", "HEAD").decode().strip()


def test_cross_revision_strategy_transfer_is_conservative(tmp_path):
    git(tmp_path, "init", "-q")
    a = commit(tmp_path, "calc.py", "import tax\n")
    b = commit(tmp_path, "README.md", "# Guide\n")
    c = commit(tmp_path, "tax.py", "rate = 4\n")
    d = commit(tmp_path, "test_calc.py", "def test_case(): pass\n")
    e = commit(tmp_path, "AGENTS.md", "Check this\n")
    def scope(revision):
        return revision_scope(tmp_path, revision, "python")
    assert scope(e) != e
    assert scope(b) == b  # stale revision fails closed
    values = []
    for rev in (a, b, c, d, e):
        git(tmp_path, "checkout", "-q", "--detach", rev)
        values.append(scope(rev))
        assert revision_scope(tmp_path, rev, "unknown") == rev
    assert values[0] == values[1]
    assert len(set(values)) == 4


def test_dynamic_launch_guard_keeps_verified_work():
    prior = [dict(tokens=350, seconds=15, eligible=True), dict(tokens=700, seconds=12, eligible=False)]
    assert next_candidate(prior, 50, 1700)["stop"] == "tokens"
    assert next_candidate(prior, 15, 1800)["stop"] == "time"
    assert not next_candidate(prior, 50, 1800)["stop"]
    assert not next_candidate([], 50, 1)
    assert not next_candidate(prior[1:], 3, None)["stop"]


def test_dynamic_stage_records_reason_before_dispatch():
    h = SimpleNamespace(deadline=100, usage=dict(local_tokens=80))
    state = {"trial_token_budget": 860}
    first = stage_plan(state, h, 250, 256, ["first", "last"], clock=lambda: 0)
    assert 32 <= first["output_cap"] < 100
    first.update(input=300, elapsed=25)
    with pytest.raises(ValueError, match="time budget"):
        stage_plan(state, h, 150, 256, [], clock=lambda: 85)
    h.usage["local_tokens"] = 600
    with pytest.raises(ValueError, match="token"):
        stage_plan(state, h, 150, 256, [], clock=lambda: 10)
    assert state["stage_budget"][-1]["stop"] == "tokens"


def test_lab_requires_explicit_command_permission_and_isolated_output(tmp_path):
    args = ["--workspace", str(tmp_path), "lab", "--repo", str(tmp_path), "--case", "boltons",
            "--gguf", str(tmp_path / "model.gguf"), "--out", str(tmp_path / "result")]
    with pytest.raises(SystemExit):
        orchestrator.main(args)
    (tmp_path / "model.gguf").write_bytes(b"GGUF")
    assert orchestrator.main([*args, "--trust-project-commands"]) == 1
    assert not (tmp_path / "result").exists()


def test_lab_fixture_strips_history_and_preserves_local_edits(tmp_path):
    repo = tmp_path / "upstream"
    repo.mkdir()
    git(repo, "init", "-q")
    old = commit(repo, "a.py", "word = 1\n")
    tree = git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
    ref = commit(repo, "a.py", "word = 2\n")
    (repo / "a.py").write_text("private edit")
    case = lab.Case(ref, tree, "a.py", "word = 2", "word = 1", 1, "Fix the word", "")
    lab.fixture(repo, tmp_path / "lab", case)
    assert (repo / "a.py").read_text() == "private edit"
    assert lab.git(tmp_path / "lab", "rev-list", "--count", "--all") == "1"
    assert lab.git(tmp_path / "lab", "remote") == ""
    assert (tmp_path / "lab" / "a.py").read_text() == "word = 1\n"
    with pytest.raises(ValueError, match="tree"):
        lab.fixture(repo, tmp_path / "mismatch", case._replace(tree=old))


@pytest.mark.parametrize("line", ["10 passed, 1 skipped", "9 passed", "10 passed, 1 xfailed", "10 passed, 1 error"])
def test_lab_never_accepts_missing_or_skipped_cases(monkeypatch, tmp_path, line):
    monkeypatch.setattr(lab.sp, "run", Mock(return_value=SimpleNamespace(returncode=0, stdout=line)))
    with pytest.raises(ValueError, match="pytest"):
        lab.suite(tmp_path, {}, 10)


def test_resource_wait_does_not_start_an_overloaded_model(monkeypatch):
    now = [0]
    monkeypatch.setattr(lab, "host_overload", lambda: "load" if now[0] < 20 else None)
    tick = lambda: now[0]
    pause = lambda n: now.__setitem__(0, now[0] + n)
    with pytest.raises(ValueError, match="Host still busy"):
        lab.wait_for_capacity(10, clock=tick, sleep=pause)
    assert lab.wait_for_capacity(30, clock=tick, sleep=pause) == 10


def test_capacity_failure_records_a_blocked_phase(monkeypatch, tmp_path):
    monkeypatch.setattr(lab, "git", lambda *a: "revision")
    monkeypatch.setattr(lab, "wait_for_capacity", Mock(side_effect=ValueError("busy")))
    monkeypatch.setattr(lab.sp, "Popen", Mock(side_effect=AssertionError))
    result = lab.run_trial(tmp_path, tmp_path, lab.CASES["boltons"], None, {}, "control", 2048)
    assert result["status"] == "blocked" and result["wait_seconds"] >= 0
    assert not result["verified"] and result["calls"] == 0 and result["error"] == "busy"


def test_loading_is_bounded_and_settling_finishes_before_generation():
    from modai.models.llamacpp import LlamaCppClient
    from modai.orchestration.scheduler import LocalInferenceScheduler, ResourceSnapshot
    events = []
    class Writer:
        client = LlamaCppClient("llamacpp:writer", 5, 2048)
        provider, model, supports_native_tools = "local", "writer", True

        def generate(self, *args, **kwargs):
            events.append("generate")

    def prepare():
        events.append("prepare")
        if len(events) == 1:
            runner.after_load = lambda: events.append("settled")
    runner = LocalInferenceScheduler(Writer(), prepare=prepare, probe=ResourceSnapshot)
    runner.guard_probe = ResourceSnapshot
    runner.generate([], [])
    runner.generate([], [])
    assert events == ["prepare", "settled", "generate", "prepare", "generate"]


def test_cpu_mode_disables_metal_for_only_the_child(monkeypatch, tmp_path):
    from modai.models import llamacpp
    model = tmp_path / "small.gguf"
    model.write_bytes(b"GGUF")
    monkeypatch.setattr(llamacpp.sys, "platform", "darwin")
    monkeypatch.delenv("GGML_METAL_DEVICES", raising=False)
    monkeypatch.delenv("LLAMA_ARG_REPACK", raising=False)
    monkeypatch.setenv("MODAI_LLAMA_GPU_LAYERS", "0")
    monkeypatch.setattr(llamacpp.shutil, "which", lambda _: "/test/server")
    start = Mock(side_effect=FileNotFoundError("launch blocked in test"))
    monkeypatch.setattr(llamacpp.subprocess, "Popen", start)
    client = llamacpp.LlamaCppClient(llamacpp.identifier(str(model)), 60, 2048)
    client.low_memory = client.warm_before_inference = True
    with pytest.raises(FileNotFoundError):
        client.start(2048)
    assert start.call_args.kwargs["env"]["GGML_METAL_DEVICES"] == "0"
    assert start.call_args.kwargs["env"]["LLAMA_ARG_REPACK"] == "0"
    assert "LLAMA_ARG_REPACK" not in llamacpp.os.environ
    assert "--no-warmup" not in start.call_args.args[0]
    assert "GGML_METAL_DEVICES" not in llamacpp.os.environ


def test_real_strategy_votes_survive_only_documentation_edits(tmp_path, monkeypatch):
    from config import Settings
    from modai.core.strategy_memory import StrategyMemory

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    repo = tmp_path / "project"
    repo.mkdir()
    git(repo, "init", "-q")
    revision = commit(repo, "calc.py", "rate = 4\n")
    agent = SimpleNamespace(settings=Settings(model="fixture"), low_memory=True, accept_target=None, oracle=None)

    def book(task, base):
        return StrategyMemory(agent, repo, "Fix calc.py " + task, base)

    win = dict(eligible=True, policy="invariant", structure="simple", lines=1)
    loss = dict(eligible=False, failed_checks=["pytest"])
    previous = book("rounding", revision)
    previous.scope = previous.legacy_scope
    assert previous.record([win, loss], win)
    assert book("refund", revision).order()[1]["invariant"] == 1
    for task in ("rounding", "discount"):
        assert book(task, revision).record([win, loss], win)
    assert book("refund", revision).order()[1]["invariant"] == 2
    docs = commit(repo, "README.md", "# Docs\n")
    assert book("refund", docs).order()[0][0] == "invariant"
    assert book("rounding", docs).order()[1]["invariant"] == 1
    deps = commit(repo, "requirements.txt", "pytest\n")
    assert book("refund", deps).order()[1]["invariant"] == 0


def test_failure_in_independent_holdout_cannot_pass(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "-q")
    base = commit(source, "a.py", "number = 0\n")
    (source / "a.py").write_text("number = 1\n")
    (tmp_path / "changes.patch").write_bytes(git(source, "diff"))
    (source / "a.py").write_text("number = 0\n")
    monkeypatch.setattr(lab, "_test_verdict", lambda *args: True)
    monkeypatch.setattr(lab, "_delivered", lambda *args: True)
    monkeypatch.setattr(lab, "suite", lambda *args: {"passed": 1})
    state = dict(status="completed", isolated=True, offline=True, auto_mode=True, base_commit=base,
                 usage={"cloud_tokens": 0}, delivery={"sha256": "fixture"})
    case = lab.CASES["inflection"]._replace(path="a.py", holdout="from a import number\nassert number == 2")
    with pytest.raises(ValueError, match="Independent examples"):
        lab.verify(source, tmp_path, state, case, {}, base)
    assert not lab.git(source, "status", "--porcelain")


def test_warm_file_checks_pressure_before_reading_pages(tmp_path, monkeypatch):
    from modai.orchestration.scheduler import ResourceSnapshot

    model = tmp_path / "test.gguf"
    model.write_bytes(b"GGUF" + bytes(32768))
    monkeypatch.setattr(lab.sys, "platform", "darwin")
    monkeypatch.setattr(lab, "host_overload", lambda: None)
    pread = Mock(wraps=lab.os.pread)
    monkeypatch.setattr(lab.os, "pread", pread)
    probe = Mock(return_value=ResourceSnapshot(free_percent=42, swapout_pages_per_second=128))
    with pytest.raises(ValueError, match="pressure"):
        lab.warm_file(model, probe=probe)
    pread.assert_not_called()
    probe.return_value = ResourceSnapshot(free_percent=42, swapout_pages_per_second=0)
    with pytest.raises(ValueError, match="pressure"):
        lab.warm_file(model, probe=probe, thermal=lambda snap: {"thermal": "serious"})
    pread.assert_not_called()
    assert lab.warm_file(model, probe=probe, thermal=lambda snap: {"thermal": "nominal"}) >= 0
    assert pread.call_count >= 2 and model.read_bytes() == b"GGUF" + bytes(32768)


def test_retry_delivery_never_generates_again(tmp_path, monkeypatch):
    run = tmp_path / "learning" / "runs" / "run-id"
    monkeypatch.setattr(lab, "wait_for_capacity", Mock(return_value=10))
    process = Mock(return_value=SimpleNamespace(returncode=0))
    monkeypatch.setattr(lab.sp, "run", process)
    code, wait, seconds = lab.retry_delivery(tmp_path, run, tmp_path, {}, "learn")
    args = process.call_args.args[0]
    assert code == 0 and wait == 10 and seconds >= 0
    assert args[args.index("--recover-delivery") + 1] == "run-id"
    assert "--gguf" not in args and "--auto-mode" not in args and "--no-internet" in args
    monkeypatch.setattr(lab, "wait_for_capacity", Mock(side_effect=ValueError("busy")))
    with pytest.raises(ValueError, match="busy"):
        lab.retry_delivery(tmp_path, run, tmp_path, {}, "control")
    assert process.call_count == 1
