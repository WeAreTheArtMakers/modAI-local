import plistlib
from unittest.mock import Mock

import pytest

import orchestrator
from modai.core import checkpoints
from modai.core.budget import adapt_resources
from modai.orchestration import background
from modai.orchestration.durable import git
from modai.orchestration.patch_search import diagnose
from modai.orchestration.scheduler import LocalInferenceScheduler, ResourceSnapshot
from modai.quality.contracts import infer
from modai.quality.failure_memory import FailureMemory, fingerprint
from modai.quality.search import Evidence, search
from scripts.autonomous_lab import proposals
from scripts.replay_lab import split_trace, classify


def test_unittest_trace_order_and_scope():
    trace = '\nMODAI_TRACE=[["calc.py",2,"f",1,"    return x-y"]]\n'
    log = "Ran 1 test\nFAILED (failures=1)\n"
    for raw in (log + trace, trace + log):
        output, rows = split_trace(raw)
        assert classify(1, output) == "fail"
        options = proposals(
            rows
            + [
                [p, 2, "g", 1, "    return x+y"]
                for p in ("test_a.py", "tests/x.py", "../x.py", "/x.py")
            ],
            output,
            ["unittest"],
        )
        assert {o["path"] for o in options} == {"calc.py"}
        assert all(o["after"].startswith("    ") for o in options)


def test_contracts_are_literal_and_scoped(tmp_path):
    path = tmp_path / "test_calc.py"
    path.write_text("""class Example:
    def test_sum(self):
        assert total([2,-1]) == 1
        self.assertEqual(0, total([]))
        assert f('private') == 'secret'
        assert f(open('sensitive')) == 3
    def test_else(self):
        assert calc(3) == 1
""")
    assert infer(
        [
            ("test_calc.py::Example::test_sum[4]", True, []),
            ("test_calc.py::Example::test_else", False, []),
        ],
        tmp_path,
        "guarded",
    ) == ["total([2, -1]) == 1", "total([]) == 0"]


def test_group_write_failure_and_restart(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    before = {"one.py": b"original", "two.py": b"other"}
    after = {k: b"new" for k in before}
    for name, data in before.items():
        (root / name).write_bytes(data)

    def journal():
        return checkpoints.Checkpoints(root, root, "guarded")

    real = checkpoints.replace_bytes

    def fail(path, data, mode):
        if path.name == "two.py" and data == b"new":
            raise OSError("disk")
        return real(path, data, mode)

    monkeypatch.setattr(checkpoints, "replace_bytes", fail)
    with pytest.raises(OSError, match="disk"):
        journal().apply_group(after, before)
    assert all((root / k).read_bytes() == v for k, v in before.items())
    partial = journal()
    partial.data["applying"] = True
    for k, v in after.items():
        partial.before_write(root / k, v)
    (root / "one.py").write_bytes(b"new")
    assert journal().recover_group() == ["one.py"]
    assert not journal().data["pending"]
    monkeypatch.setattr(checkpoints, "replace_bytes", real)
    journal().apply_group(after, before)
    assert len(journal().restore()) == 2
    assert all((root / k).read_bytes() == v for k, v in before.items())


def test_persistent_rejections_do_not_block_pairs_or_transients(tmp_path):
    def memory(base):
        book = FailureMemory(tmp_path, "commit", sorted(base.failed))
        known = book.known()
        return lambda p: known.get(fingerprint(p)), lambda p, r: book.record(
            fingerprint(p), r
        )

    def assess(p):
        if len(p) == 2:
            return Evidence({"a", "b"}, set())
        if "y" in p:
            return None
        if "x" in p:
            return Evidence(set(), {"a", "b"})
        return Evidence({"a"}, {"b"})

    for count in (0, 1):
        result = search({"x": ["1"], "y": ["2"]}, assess, memory=memory)
        assert result["passed"] and len(result["skipped"]) == count
    assert result["skipped"][0]["reason"] == "regression"
    assert not FailureMemory(tmp_path, "changed", ["b"]).known()
    with pytest.raises(ValueError):
        FailureMemory(tmp_path, "changed").record("x", "timeout")


def test_repair_reuses_only_identical_failures(tmp_path):
    root = tmp_path.resolve() / "project"
    root.mkdir()
    runs = tmp_path / "runs"
    git(root, "init", "-q")
    (root / "calc.py").write_text("def f(x):\n    return x+5\n")
    (root / "test_calc.py").write_text(
        "from calc import f\ndef test_f(): assert f(2)==99\n"
    )
    git(root, "add", ".")
    git(
        root,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qm",
        "demo",
    )
    first = diagnose(root, runs, "guarded", True, budget=1)
    second = diagnose(root, runs, "guarded", True, budget=1)
    assert second["trace"]["examples"] == ["f(2) == 99"]
    assert first["trials"][0]["selection"] == second["skipped"][0]["selection"]
    assert not git(root, "status", "--porcelain")


def test_adaptive_pacing_and_recovery(monkeypatch):
    state = {}
    low = ResourceSnapshot(free_percent=23, swapout_pages_per_second=35)
    ok = ResourceSnapshot(free_percent=40)
    policy = adapt_resources(low, state)
    assert (policy["cap"], policy["delay"]) == (4096, 4)
    scheduler = LocalInferenceScheduler(Mock(), probe=lambda: low, pace=policy)
    wait = Mock(return_value=False)
    monkeypatch.setattr(scheduler._condition, "wait_for", wait)
    scheduler.generate([], [])
    scheduler.generate([], [])
    assert 0 < wait.call_args.kwargs["timeout"] <= 4
    assert adapt_resources(ok, state)["cap"] == 4096
    assert adapt_resources(ok, state)["delay"] == 0


def test_background_private_job(tmp_path, monkeypatch):
    monkeypatch.setattr(background.sys, "platform", "darwin")
    launch = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(background.subprocess, "run", launch)
    row = background.submit(tmp_path, tmp_path, ["--auto-mode", "private text"])
    folder = tmp_path / row["id"]
    plist = plistlib.loads((folder / "task.plist").read_bytes())
    assert "private text" not in str(plist)
    assert not plist["KeepAlive"] and "bootstrap" in launch.call_args.args[0]
    assert (folder / "args.json").stat().st_mode & 0o077 == 0
    monkeypatch.setattr(orchestrator, "main", lambda argv, on_run: on_run("run-1") or 1)
    assert background.worker(folder) == 1
    assert not (folder / "args.json").exists()
    assert background.jobs(tmp_path, tmp_path)[0]["status"] == "needs_attention"
    assert not background.jobs(tmp_path, tmp_path / "different")


def test_background_rejects_mixed_actions(tmp_path, monkeypatch):
    launch = Mock(return_value={})
    monkeypatch.setattr(background, "submit", launch)
    base = [
        "--workspace",
        str(tmp_path),
        "--background",
        "--auto-mode",
        "--allow-write",
    ]
    for option in ("--panel", "--allow-cloud", "--internet", "--jobs"):
        assert orchestrator.main(base + [option, "fix"]) == 1
    launch.assert_not_called()
    assert (
        orchestrator.main(
            base + ["--low-memory", "--model", "lmstudio:google/gemma-4-e2b", "fix"]
        )
        == 0
    )
    assert "--background" not in launch.call_args.args[-1]


def test_two_file_discovery_and_full_rollback(tmp_path):
    import time
    from modai.orchestration.durable import isolated_copy
    from modai.orchestration.recovery import search_stage
    from modai.quality.independent import snapshot

    root = tmp_path.resolve() / "repo"
    root.mkdir()
    runs = root.parent / "runs"
    folder = runs / "batch"
    folder.mkdir(parents=True)
    (root / "left.py").write_text("def inc(a,b):\n    return a-b\n")
    (root / "right.py").write_text("def dec(a,b):\n    return a+b\n")
    (root / "test_balance.py").write_text(
        "from left import inc\nfrom right import dec\ndef test_inc(): assert inc(10,3)==13\ndef test_dec(): assert dec(10,3)==7\n"
    )
    git(root, "init", "-q")
    git(root, "add", ".")
    git(
        root,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qm",
        "linked",
    )
    trace = diagnose(root, runs, "guarded")
    state = dict(
        task="Repair failing tests",
        test_baseline=snapshot(root, "guarded"),
        fault_sites=trace["sites"],
        cycles_left=1,
    )
    checkout = isolated_copy(root, folder, state)
    assert search_stage(
        root, checkout, runs, folder, state, "guarded", time.monotonic() + 600
    )
    assert set(state["changed_paths"]) == {"left.py", "right.py"}
    assert not git(root, "status", "--porcelain")
    journal = checkpoints.Checkpoints(checkout, folder, "guarded")
    assert set(journal.restore()) == set(state["changed_paths"])
    assert not git(checkout, "diff", "HEAD")


@pytest.mark.parametrize(
    "answer", ['{"decision":"complete"}', '{"decision":"continue"}', "{}"]
)
def test_explicit_completion_keeps_full_verification(tmp_path, answer):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    from modai.models.base import ModelResponse, ToolCall
    from modai.quality.independent import snapshot
    from modai.quality.probes import compile_contract

    root = tmp_path.resolve() / "proj"
    root.mkdir()
    (root / "prices.py").write_text("def total(items):\n    return sum(items[:1])\n")
    (root / "test_prices.py").write_text(
        "from prices import total\ndef test_f(): assert total([1,2])==3\n"
    )
    runtime = ScriptedRuntime(
        [
            ModelResponse(
                tool_calls=[
                    ToolCall(
                        "1",
                        "edit",
                        dict(
                            path="prices.py",
                            edits=[dict(old="sum(items[:1])", new="sum(items)")],
                        ),
                    )
                ]
            ),
            ModelResponse(tool_calls=[ToolCall("2", "verify", {})]),
            ModelResponse(content=answer),
            ModelResponse(content="Final summary after continuing."),
        ]
    )
    harness = CodingHarness(
        runtime=runtime,
        workspace=root,
        run_dir=root.parent / "run",
        task="Fix total in prices.py",
        allow_project_commands=True,
    )
    harness.coding_tools.protected = snapshot(root, "guarded")
    harness.test_baseline = harness.coding_tools.protected
    harness.probes = compile_contract(
        root, "prices.py:total", harness.task, "guarded", "sum"
    )
    harness.confirm_repair = True
    result = harness.run()
    assert runtime.requests[2].get("response_format")
    assert not runtime.requests[2]["tools"]
    assert result.status == "completed" and result.verification["verdict"] == "PASS"
    assert len(runtime.requests) == (3 if "complete" in answer else 4)


def test_checkpoint_recovery_ignores_later_failed_edits(tmp_path):
    import json
    from modai.orchestration.durable import isolated_copy
    from modai.orchestration.patch_search import combine
    from modai.quality.independent import snapshot
    from modai.quality.probes import compile_contract

    root = tmp_path.resolve() / "src"
    runs = root.parent / "runs"
    folder = runs / "lost"
    folder.mkdir(parents=True)
    root.mkdir()
    (root / "prices.py").write_text("def total(items): return 0\n")
    (root / "test_prices.py").write_text(
        "from prices import total\ndef test_price(): assert total([3,2])==5\n"
    )
    git(root, "init", "-q")
    git(root, "add", ".")
    git(
        root,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qm",
        "cart",
    )
    state = dict(
        status="needs_attention",
        isolated=True,
        task="repair",
        workspace=str(root),
        changed_paths=["prices.py"],
        engine="coding-harness",
        test_baseline=snapshot(root, "guarded"),
        probes=compile_contract(root, "prices.py:total", "repair", "guarded", "sum"),
    )
    checkout = isolated_copy(root, folder, state)
    (folder / "state.json").write_text(json.dumps(state))
    target = checkout / "prices.py"
    target.write_bytes(b"def total(items): return sum(items)\n")
    journal = checkpoints.Checkpoints(checkout, folder, "guarded")
    journal.verified(["prices.py"])
    rejected = b"def total(items): return -1\n"
    journal.before_write(target, rejected)
    target.write_bytes(rejected)
    from modai.orchestration.recovery import salvage

    state.update(auto_mode=True, write_allowed=True)
    patch = salvage(root, runs, folder, state, "guarded")
    assert state["status"] == "needs_attention"
    assert state["recovery"]["status"] == "verified_candidate"
    git(root, "apply", "--check", patch)
    assert target.read_bytes() == rejected and not git(root, "status", "--porcelain")
    (journal.folder / journal.data["hashes"]["prices.py"]).write_text("tampered")
    with pytest.raises(ValueError, match="missing or changed"):
        combine(root, runs, ["lost"], "guarded", 1, checkpoint=True)


def test_no_progress_after_writing_does_not_demand_more_edits(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    from modai.models.base import ModelResponse, ToolCall

    root = tmp_path.resolve()
    runtime = ScriptedRuntime(
        [
            ModelResponse(
                tool_calls=[
                    ToolCall("0", "write", dict(path="result.txt", content="ok"))
                ]
            ),
            *(
                ModelResponse(
                    tool_calls=[ToolCall(str(i), "read", dict(path="result.txt"))]
                )
                for i in range(1, 4)
            ),
            ModelResponse(content="Done."),
        ]
    )
    agent = CodingHarness(
        runtime=runtime,
        workspace=root,
        run_dir=root / ".run",
        task="Create result.txt containing ok",
    )
    result = agent.run()
    assert result.status == "completed"
    assert "changes already exist" in str(runtime.requests[-1]["messages"])
