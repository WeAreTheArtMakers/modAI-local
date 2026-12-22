"""Offline Metal contract tests. No inference server required for regression runs."""

import json
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace as NS

import pytest

from modai.core import cli_contract as flow
from modai.models import metal
from modai.quality import cli_acceptance as cli
from modai.quality.failure_memory import FailureMemory


ARGV = dict(
    kind="argv",
    target="upper.py",
    task="Print the first argument in uppercase.",
    examples=[dict(args=["abc"], exit=0, output="ABC"), dict(args=["hi"], exit=0, output="HI")],
)
GOOD = "import sys\nprint(sys.argv[1].upper())\n"
BAD = "import sys\nprint(sys.argv[1])\n"


class Trial:
    model, context, key = "llamacpp:test.gguf", 1024, "measurement"

    def __init__(self, *answers):
        self.answers = iter(answers)
        self.prompts = []
        self.receipt = {"calls": []}
        self.deadline = time.monotonic() + 90
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def calibrate(self):
        self.receipt["calibration"] = {"source": "test"}

    def ask(self, stage, prompt, cap):
        assert stage == "candidate" and cap <= 512
        self.prompts.append(prompt)
        return next(self.answers)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    (root / "contract.json").write_text(json.dumps(ARGV))
    (root / "test_project.py").write_text(
        'from pathlib import Path\n\ndef test_project():\n    assert Path("upper.py").is_file()\n'
    )
    for cmd in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=Test", "-c", "user.email=a@b.local", "commit", "-qm", "fixture"],
    ):
        subprocess.run(["git", *cmd], cwd=root, check=True)
    args = NS(workspace=root, cli_contract="contract.json", cycles=2, no_project_memory=False)
    return args, tmp_path / "runs"


def receipts(runs):
    return [json.loads(p.read_text()) for p in sorted(runs.glob("*/state.json"))]


def test_rejection_repair_clean_replay_and_memory(project):
    args, runs = project
    trial = Trial(BAD, GOOD)
    assert flow.execute(args, runs, trial) == 0
    (state,) = receipts(runs)
    assert trial.closed and not (args.workspace / ARGV["target"]).exists()
    assert [r["status"] for r in state["attempts"]] == ["rejected", "accepted"]
    assert "example 1" in trial.prompts[1] and "example 1" not in trial.prompts[0]
    assert state["delivery"]["cli_acceptance"]["passed"] == 2
    assert Path(state["patch"]).read_text().count("diff --git") == 1
    args.cycles = 1
    again = Trial(BAD)
    assert flow.execute(args, runs, again) == 1
    assert "example 1" in again.prompts[0]
    assert receipts(runs)[-1]["attempts"][0]["status"] == "duplicate"
    args.no_project_memory = True
    assert flow.execute(args, runs, Trial(BAD)) == 1
    assert receipts(runs)[-1]["attempts"][0]["status"] == "rejected"
    assert len(list(runs.glob("*/changes.patch"))) == 1


def test_no_export_if_second_acceptance_fails(project, monkeypatch):
    args, runs = project
    calls = []
    trial = Trial(None, GOOD)

    def check(script, spec, deadline):
        calls.append(script)
        if len(calls) == 1:
            return dict(passed=2, failed=[], total=2)
        assert trial.closed
        return dict(passed=1, failed=["example 2"], total=2)

    monkeypatch.setattr(cli, "check", check)
    assert flow.execute(args, runs, trial) == 1
    (state,) = receipts(runs)
    assert state["attempts"][0]["status"] == "discarded"
    assert state["phase"] == "delivery_failed"
    assert len(set(calls)) == 2 and not list(runs.glob("*/changes.patch"))


def test_contract_rejects_unsafe_names_and_overwrites(tmp_path):
    path = tmp_path / "spec.json"
    (tmp_path / "existing.py").touch()
    (tmp_path / "broken.py").symlink_to("missing")
    for target in ("../out.py", "broken.py", "test_ok.py", "conftest.py", "existing.py", "run.sh"):
        path.write_text(json.dumps(dict(ARGV, target=target)))
        with pytest.raises(ValueError):
            cli.load_contract(tmp_path, path.name)
    for bad in (
        dict(ARGV, examples=ARGV["examples"] * 2),
        dict(ARGV, task=""),
        dict(ARGV, command="print"),
        dict(kind="file-digest", target="ok.py", algorithm="bad"),
    ):
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            cli.load_contract(tmp_path, path.name)


@pytest.mark.parametrize("algorithm", ["sha256", "sha384", "sha512"])
def test_generated_digest_cases_fresh_per_pass(tmp_path, algorithm):
    spec = dict(kind="file-digest", target="check.py", algorithm=algorithm)
    results = []
    for i in ("a", "b"):
        folder = tmp_path / i
        folder.mkdir()
        rows = cli.generate(spec, folder)
        assert len({row.name for row in rows}) == len(rows) == 20
        assert {row.exit for row in rows} == {0, 1, 2}
        assert {f.stat().st_size for f in folder.iterdir() if not f.is_symlink()} >= {
            65535,
            65536,
            65537,
        }
        results.append(rows[0].output)
    assert results[0] != results[1]


def test_scoped_memory_excludes_unknown_or_expired_labels(tmp_path, monkeypatch):
    memo = FailureMemory(tmp_path, "a")
    memo.remember_cli("a" * 64, ["case A"])
    assert not memo.cli_rejections(["case B"])
    assert not FailureMemory(tmp_path, "b").cli_rejections(["case A"])
    assert b"case A" not in memo.path.read_bytes()
    future = time.time() + 8 * 86400
    monkeypatch.setattr(time, "time", lambda: future)
    assert not FailureMemory(tmp_path, "a").cli_rejections(["case A"])


def test_capacity_needs_quiet_samples(monkeypatch):
    now = [0]
    monkeypatch.setattr(metal, "host_overload", lambda: "busy")
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (1, 1, 1))
    monkeypatch.setattr(metal, "sample", lambda _: {"thermal": "nominal"})
    monkeypatch.setattr(metal, "idle_cpu", lambda: 60)
    rates = iter([0, 400, 0, 0])

    def probe(**_):
        return NS(free_percent=40, swapout_pages_per_second=next(rates))

    def sleep(s):
        now[0] += s

    assert metal.wait_for_room(40, clock=lambda: now[0], sleep=sleep, probe=probe) == 7
    monkeypatch.setattr(metal, "idle_cpu", lambda: 3)
    rates = iter([0, 0])
    with pytest.raises(metal.InferencePaused):
        metal.wait_for_room(17, clock=lambda: now[0], sleep=sleep, probe=probe)


def measured(tmp_path, monkeypatch):
    path = tmp_path / "tiny.gguf"
    path.write_bytes(b"GGUF")
    monkeypatch.setattr(metal.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(metal.platform, "machine", lambda: "arm64")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MODAI_LLAMA_SERVER", "/bin/sh")
    monkeypatch.setenv("MODAI_LLAMA_GPU_LAYERS", "auto")
    return metal.ResidentGGUF(path, 1024, time.monotonic() + 120)


def test_two_probe_calibration_cache_and_invalidation(tmp_path, monkeypatch):
    session = measured(tmp_path, monkeypatch)

    def probe(stage, prompt, cap):
        session.receipt["calls"].append({"seconds": 0.15})
        return prompt.rsplit(": ", 1)[1]

    monkeypatch.setattr(session, "ask", probe)
    session.calibrate()
    assert len(session.receipt["calls"]) == 2
    session.calibrate()
    assert session.receipt["calibration"]["source"] == "cache"
    assert session.key != metal.fingerprint(session.model, 2048, "auto")
    (tmp_path / "tiny.gguf").write_bytes(b"GGUF updated")
    assert session.key != metal.fingerprint(session.model, 1024, "auto")
    session.cache.write_text("broken")
    monkeypatch.setattr(session, "ask", lambda *_: "result = 999")
    with pytest.raises(ValueError, match="Calibration"):
        session.calibrate()


def test_resident_process_loss_and_length_stop(tmp_path, monkeypatch):
    session = measured(tmp_path, monkeypatch)
    session.process = session.client._process = object()
    monkeypatch.setattr(session.client, "_running", lambda: True)
    monkeypatch.setattr(
        session.client,
        "chat",
        lambda **kw: dict(
            prompt_eval_count=1, eval_count=9, done_reason="length", message={"content": GOOD}
        ),
    )
    assert session.ask("candidate", "hello", 9) is None
    assert not session.receipt["calls"][0]["complete"]
    session.client._process = object()
    with pytest.raises(metal.InferencePaused, match="reload"):
        session.ask("candidate", "hello", 9)


def test_reject_incomplete_or_ambiguous_reply():
    assert flow.candidate("```python\n" + GOOD + "```", "tool.py") == GOOD
    for bad in ("", None, "print(", "return 1", "```python\npass", "# nothing", "x" * 24001):
        assert flow.candidate(bad, "tool.py") is None


def test_device_enumeration_is_not_offload():
    from modai.models.llamacpp import metal_stats

    assert not metal_stats("MTL0: Apple M1 Pro (free)")["layers_offloaded"]
    assert not metal_stats("file metal.gguf\n offloaded 2/33 layers to GPU")["metal_detected"]
    assert metal_stats(
        "load_tensors: MTL0 model buffer size = 4400 MiB\n" "load_tensors: offloaded 33/33 layers to GPU"
    ) == {"metal_detected": True, "layers_offloaded": 33}


def test_cli_needs_applicable_flags(monkeypatch):
    from orchestrator import build_parser

    parser = build_parser()
    required = "--metal --auto-mode --gguf m.gguf --allow-write --trust-project-commands --cli-contract c.json --no-internet".split()
    for remove in (
        "--allow-write",
        "--trust-project-commands",
        "--no-internet",
        "--metal",
        "--auto-mode",
    ):
        with pytest.raises(ValueError):
            flow.dispatch(
                parser.parse_args([w for w in required if w != remove]), parser.parse_args([]), None
            )
    with pytest.raises(ValueError, match="separately"):
        flow.dispatch(parser.parse_args(required + ["--auto-model"]), parser.parse_args([]), None)


def test_pressure_releases_only_owned_child(tmp_path, monkeypatch):
    session = measured(tmp_path, monkeypatch)
    events = iter([False] * 3 + [True])
    monkeypatch.setattr(session.stop, "wait", lambda sec: next(events))
    monkeypatch.setattr(
        metal, "mac_resource_snapshot", lambda **_: NS(free_percent=40, swapout_pages_per_second=850)
    )
    monkeypatch.setattr(metal, "sample", lambda _: {"thermal": "nominal"})
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (1, 1, 1))
    killed = []
    session.client._process = NS(poll=lambda: None, kill=lambda: killed.append(True))
    session._watch()
    assert killed == [True] and len(session.receipt["pressure"]) == 3
    assert "pressure" in session.reason


@pytest.mark.parametrize("free, expected", [(38, True), (12, False)])
def test_cooldown_balances_signals(tmp_path, monkeypatch, free, expected):
    session = measured(tmp_path, monkeypatch)
    monkeypatch.setattr(session.stop, "wait", lambda t: False)
    monkeypatch.setattr(
        metal, "mac_resource_snapshot", lambda **_: NS(free_percent=free, swapout_pages_per_second=0)
    )
    monkeypatch.setattr(metal, "sample", lambda _: {"thermal": "nominal"})
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (0, 0, 0))
    signals = []
    proc = NS(poll=lambda: None, send_signal=signals.append)
    assert session._cool(proc) is expected
    assert session.receipt["cooldowns"][0]["resumed"] is expected
    assert signals == [metal.signal.SIGSTOP, metal.signal.SIGCONT]


def test_one_wrapped_code_block_only():
    block = "```python\n" + GOOD + "```"
    assert flow.candidate("Here is a solution:\n" + block + "\nDone.", "a.py") == GOOD
    assert flow.candidate(block + "\n" + block, "a.py") is None


def test_markdown_eos_requires_a_normal_stop_and_complete_python():
    body = "```\n" + GOOD
    assert flow.candidate(body, "a.py") is None
    assert flow.candidate(body, "a.py", stopped=True) == GOOD
    assert flow.candidate(body + "if True:", "a.py", stopped=True) is None
    assert flow.candidate(body + "\n```\n" + body, "a.py", stopped=True) is None


def test_digest_feedback_targets_optional_branch():
    spec = dict(kind="file-digest", target="check.py", algorithm="sha256")
    before = cli.prompt(spec, [])
    after = cli.prompt(spec, ["match", "one byte changed", "short hex"])
    assert "optional digest" not in before and "optional digest" in after
    assert "sys.argv[2]" in after


def test_cli_deadline_and_invalid_script(tmp_path):
    program = tmp_path / ARGV["target"]
    program.write_text(GOOD)
    with pytest.raises(TimeoutError):
        cli.check(program, ARGV, time.monotonic() - 1)


def test_case_output_and_wall_time_bounded(tmp_path):
    import sys

    with pytest.raises(ValueError, match="output limit"):
        cli._run_case([sys.executable, "-I", "-c", "print('x'*80000)"], tmp_path, time.monotonic() + 5)
    with pytest.raises(TimeoutError):
        cli._run_case(
            [sys.executable, "-I", "-c", "import time; time.sleep(60)"], tmp_path, time.monotonic() + 0.1
        )


def test_metal_preflight_refuses_oversized_model(monkeypatch):
    monkeypatch.setattr(metal, "host_overload", lambda: None)
    with pytest.raises(metal.InferencePaused, match="physical memory"):
        metal.wait_for_room(
            time.monotonic() + 60,
            size=200,
            probe=lambda **_: NS(total_bytes=150, free_percent=80, swapout_pages_per_second=0),
        )


def test_cli_resume_rechecks_accepted_program_without_loading_weights(project, monkeypatch):
    from modai.quality import delivery
    args, runs = project
    with monkeypatch.context() as m:
        def interrupt(*a, **kw):
            raise metal.InferencePaused("synthetic pressure after acceptance")
        m.setattr(delivery, "replay", interrupt)
        with pytest.raises(metal.InferencePaused):
            flow.execute(args, runs, Trial(GOOD))
    first = next(runs.glob("*/state.json"))
    data = json.loads(first.read_text())
    assert data["status"] == "paused" and data["checkpoint"]["stage"] == "accepted"
    saved = first.read_bytes()
    second = Trial()
    assert flow.execute(args, runs, second, prior=first.parent.name) == 0
    assert not second.prompts and not second.closed
    assert first.read_bytes() == saved and receipts(runs)[-1]["resumed_from"] == first.parent.name
    assert receipts(runs)[-1]["delivery"]["verdict"] == "PASS"
    (first.parent / "accepted.py.txt").write_text(BAD)
    with pytest.raises(ValueError, match="integrity"):
        flow.execute(args, runs, Trial(), prior=first.parent.name)
    assert len(list(runs.glob("*/changes.patch"))) == 1


def test_cli_resume_lost_candidate_and_changed_base(project):
    args, runs = project
    class Interrupted(Trial):
        def ask(self, *a):
            raise metal.InferencePaused("memory pressure during generation")
    with pytest.raises(metal.InferencePaused):
        flow.execute(args, runs, Interrupted())
    first = next(runs.glob("*/state.json")).parent
    assert not (first / "accepted.py.txt").exists()
    assert not (first / "changes.patch").exists()
    assert flow.execute(args, runs, Trial(GOOD), prior=first.name) == 0
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org",
                    "commit", "-q", "--allow-empty", "-m", "new base"], cwd=args.workspace, check=True)
    with pytest.raises(ValueError, match="base commit"):
        flow.execute(args, runs, Trial(), prior=first.name)


def test_cli_automatic_retry_preserves_deadline_and_is_bounded(monkeypatch):
    from orchestrator import build_parser
    parser = build_parser()
    args = parser.parse_args(("--metal --auto-mode --gguf m.gguf --allow-write --trust-project-commands "
                              "--cli-contract c.json --no-internet --resume-automatically").split())
    calls = []
    monkeypatch.setattr(flow, "ResidentGGUF", lambda path, ctx, deadline, **k: NS(deadline=deadline))
    def interrupt(args, runs, session, *, prior):
        calls.append((session.deadline, prior))
        exc = metal.InferencePaused("memory pressure")
        exc.cli_run = str(len(calls))
        raise exc
    monkeypatch.setattr(flow, "execute", interrupt)
    monkeypatch.setattr(flow.time, "sleep", lambda s: None)
    with pytest.raises(metal.InferencePaused):
        flow.dispatch(args, parser.parse_args([]), None)
    assert len({d for d, _ in calls}) == 1
    assert [name for _, name in calls] == [None, "1", "2"]


def test_predictive_lite_yields_early_and_waits_for_two_quiet_readings(tmp_path, monkeypatch):
    session = measured(tmp_path, monkeypatch)
    session.client.predictive = True
    session.stage = "candidate"
    session.receipt["ssd"] = {"architecture": "deepseek2"}
    rates = iter([950, 975, 0, 850, 0, 0])
    # Two monitoring ticks, four cooldown ticks, then stop the watcher.
    ticks = iter([False] * 6 + [True])
    monkeypatch.setattr(session.stop, "wait", lambda sec: next(ticks))
    monkeypatch.setattr(metal, "mac_resource_snapshot",
                        lambda **_: NS(free_percent=32, swapout_pages_per_second=next(rates)))
    monkeypatch.setattr(metal, "sample", lambda _: {"thermal": "fair"})
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (0, 0, 0))
    signals = []
    session.client._process = NS(poll=lambda: None, send_signal=signals.append)
    session._watch()
    assert session.receipt["pacing"][0]["resumed"]
    assert len(session.receipt["pressure"]) == 2 and not list(rates)
    assert signals == [metal.signal.SIGSTOP, metal.signal.SIGCONT]
    session.receipt["pacing"] *= 4
    assert not session._cool(session.client._process, early=True)
    assert len(signals) == 2


def test_predictive_lite_hard_stop_precedes_pacing(tmp_path, monkeypatch):
    session = measured(tmp_path, monkeypatch)
    session.client.predictive = True
    session.stage = "candidate"
    session.receipt["ssd"] = {"architecture": "deepseek2"}
    monkeypatch.setattr(session.stop, "wait", lambda sec: False)
    monkeypatch.setattr(metal, "mac_resource_snapshot",
                        lambda **_: NS(free_percent=33, swapout_pages_per_second=890))
    heat = iter(["nominal", "serious"])
    monkeypatch.setattr(metal, "sample", lambda _: {"thermal": next(heat)})
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (0, 0, 0))
    signals = []
    session.client._process = NS(poll=lambda: None, kill=lambda: signals.append("kill"),
                                 send_signal=signals.append)
    session._watch()
    assert "pacing" not in session.receipt
    assert signals == ["kill"]


def test_argv_feedback_includes_several_failures_within_utf8_budget():
    rows = [{"args": [s], "output": "bad", "exit": 2}
            for s in ("ok", "☀" * 100, "first", "two", "three", "four", "five")]
    spec = dict(ARGV, examples=rows)
    prompt = cli.prompt(spec, ["example " + str(i) for i in range(2, 8)])
    assert 'argv ["first"] -> stdout "bad", exit 2' in prompt
    assert 'argv ["three"]' in prompt and 'argv ["four"]' in prompt
    assert not any(s in prompt for s in ('"ok"', "☀", '"five"'))
    assert len(b"".join(b"\n" + s.encode() for s in prompt.splitlines() if s.startswith("argv "))) <= 240
    assert '["first"]' not in cli.prompt(spec, [])


def test_repeated_program_changes_approach_without_changing_examples(project):
    args, runs = project
    first = Trial(BAD, BAD)
    assert flow.execute(args, runs, first) == 1
    trial = Trial(BAD, GOOD)
    assert flow.execute(args, runs, trial) == 0
    assert [row["status"] for row in receipts(runs)[-1]["attempts"]] == ["duplicate", "accepted"]
    assert trial.prompts[0] != trial.prompts[1]
    for text in trial.prompts:
        assert 'argv ["abc"] -> stdout "ABC", exit 0' in text
        assert BAD.strip() not in text


def test_interrupted_retry_keeps_last_behavioral_checks(project):
    args, runs = project
    args.cycles = 3
    trial = Trial(BAD, None, GOOD)
    assert flow.execute(args, runs, trial) == 0
    assert "complete Python syntax" in trial.prompts[2]
    assert 'argv ["hi"] -> stdout "HI", exit 0' in trial.prompts[2]


def test_boundary_guidance_uses_only_failing_contract_rows():
    spec = dict(ARGV, examples=[dict(args=[], output="missing", exit=1),
                                dict(args=["-10"], output="low", exit=3),
                                dict(args=["-2"], output="OK", exit=0)])
    assert cli.boundary_feedback(spec["examples"], ["example 3"]) == ""
    direct = cli.prompt(spec, [])
    assert "sys.stderr" not in direct
    empty = cli.prompt(spec, ["example 1"], retry=1)
    assert "empty argument list" in empty and "Negative integers" not in empty
    numeric = cli.prompt(spec, ["example 2"], retry=2)
    assert "Negative integers" in numeric and "empty argument list" not in numeric
    assert "Never use sys.stderr" in numeric


def test_local_import_needed_by_module_entry_point_replays_cleanly(project):
    args, runs = project
    text = ('"""description"""\nfrom __future__ import annotations\n'
            'def main():\n    import sys\n    print(sys.argv[1].upper())\n'
            'if __name__ == "__main__":\n    sys.exit(main())\n')
    trial = Trial(text)
    assert flow.execute(args, runs, trial) == 0
    state, = receipts(runs)
    attempt, = state["attempts"]
    assert attempt["repair"]["module"] == "sys"
    assert attempt["repair"]["source_sha256"] != attempt["sha256"]
    assert state["delivery"]["cli_acceptance"]["passed"] == 2
    assert "from __future__ import annotations\n+import sys" in Path(state["patch"]).read_text()


@pytest.mark.parametrize("name, binding", [
    ("custom_io", ""), ("sys", "sys = object()\n"), ("sys", "import sys\n"),
    ("sys", "from module import *\n"), ("sys", "from os import path as sys\n"),
])
def test_import_repair_preserves_existing_bindings_and_project_imports(name, binding):
    text = f"{binding}def main():\n    import {name}\nprint({name})\n"
    row = {}
    assert flow.restore_cli_import(text, row) == text and not row


def test_evidence_repair_rechecks_every_case_before_delivery(project):
    args, runs = project
    args.cycles = 1
    trial = Trial('print(sys.argv[1].upper())\n')
    assert flow.execute(args, runs, trial) == 0
    state, = receipts(runs)
    row, = state["attempts"]
    assert row["execution_repair"]["kind"] == "missing_sys"
    assert len(row["execution_repair"]["previous_failed"]) == 2
    assert row["passed"] == state["delivery"]["cli_acceptance"]["passed"] == 2
    assert row["sha256"] != row["execution_repair"]["source_sha256"]


def test_wrong_behavior_after_execution_repair_cannot_export(project):
    args, runs = project
    args.cycles = 1
    trial = Trial('print(sys.argv[1])\n')
    assert flow.execute(args, runs, trial) == 1
    state, = receipts(runs)
    row, = state["attempts"]
    assert row["execution_repair"]["kind"] == "missing_sys"
    assert row["status"] == "rejected" and row["passed"] == 0
    assert not list(runs.glob("*/changes.patch"))


def test_internal_whitespace_feedback_only_on_relevant_cases():
    cases = [dict(args=["a b"], output="A B", exit=0), dict(args=["b"], output="B", exit=0)]
    assert "internal whitespace" in cli.boundary_feedback(cases, ["example 1"])
    assert "internal whitespace" not in cli.boundary_feedback(cases, ["example 2"])


@pytest.mark.parametrize("expired", [True, False])
def test_worker_eof_only_becomes_a_budget_pause_at_the_deadline(tmp_path, monkeypatch, expired):
    session = measured(tmp_path, monkeypatch)
    session.process = session.client._process = object()
    monkeypatch.setattr(session.client, "_running", lambda: True)

    def interrupted(**kwargs):
        if expired:
            session.deadline = time.monotonic() - .01
        raise OSError("peer closed")

    monkeypatch.setattr(session.client, "chat", interrupted)
    with pytest.raises(metal.InferencePaused if expired else OSError,
                       match="time limit reached" if expired else "peer closed"):
        session.ask("candidate", "hello", 12)
    call = session.receipt["calls"][-1]
    assert call["complete"] is False
    assert (call.get("stop") == "deadline") is expired
