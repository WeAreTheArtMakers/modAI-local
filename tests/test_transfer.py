"""Real Git/pytest boundaries, with a deterministic learner for CI."""
from pathlib import Path
import json
import sqlite3
from contextlib import closing

import pytest

import orchestrator as app
from modai.core import transfer
from modai.core.harness import CodingHarness
from modai.core.long_memory import LongMemory
from modai.models.base import ModelResponse, ToolCall
from modai.models.fake import ScriptedRuntime
from modai.orchestration.durable import git
from modai.quality.project import CheckResult, VerificationReport

KEY = "20261215-090229-800329"
SYMBOL = "price.py:order"
NODE = "test_price.py::test_order"
ORIGINAL = 'def order(raw):\n    return tuple(raw.split("."))\n'
TASK = 'Fix price.py. Change only the return expression of order(tag).'
GOOD = 'tuple(map(int, raw.split(".")))'


def commit(root):
    git(root, "add", ".")
    git(root, "-c", "user.name=Pilot", "-c", "user.email=pilot@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "Fixture")


@pytest.fixture
def example(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    root = tmp_path.resolve() / "source"
    root.mkdir()
    git(root, "init", "-q")
    source = root / "price.py"
    source.write_text(ORIGINAL)
    (root / "test_price.py").write_text(
        "from price import order\nimport pytest\n"
        "def test_order(): assert order('5.10') > order('5.9')\n"
        "def test_green(): assert order('1.2')\n"
        "def test_unrelated(): assert False\n"
        "def test_skip(): pytest.skip()\n"
        "def test_error(): order('1.2'); raise RuntimeError('oops')\n"
        "def test_always(): order('1.2'); assert False\n")
    commit(root)
    source.write_text("def order(raw):\n    return " + GOOD + "\n")
    patch = git(root, "diff", "--binary")
    source.write_text(ORIGINAL)
    base = git(root, "rev-parse", "HEAD").decode().strip()
    stamp = transfer.digest(patch)
    runs = tmp_path.resolve() / "runs"
    p = runs / KEY
    p.mkdir(parents=True)
    (p / "changes.patch").write_bytes(patch)
    record = dict(status="completed", phase="complete", engine="coding-harness", auto_mode=True,
                  isolated=True, base_commit=base, workspace=str(root), model="cloud:openai:demo",
                  changed_paths=["price.py"], verification={"verdict": "PASS"},
                  delivery_ticket=dict(profile="guarded", base=base, sha256=stamp),
                  delivery=dict(sha256=stamp, verdict="PASS", base_commit=base, pytest_counts={"passed": 1},
                                checks=[dict(name=k, verdict="PASS") for k in ("test_integrity", "pytest")]))
    (p / "state.json").write_text(json.dumps(record))
    return LongMemory(root, "guarded"), runs, root, "guarded", KEY


def test_transfer_cli_and_input_rename(example, monkeypatch, capsys):
    archive, runs, root, profile, key = example
    monkeypatch.setattr(app, "RUNS", runs)
    args = ["--workspace", str(root), "--learn-repair", key, "--symbol", SYMBOL, "--decision-test", NODE]
    assert app.main(args) == 1
    assert app.main(args + ["--trust-project-commands"]) == 0
    assert 'tuple(items) -> tuple(map(int, items))' in capsys.readouterr().out
    (root / "price.py").write_text(ORIGINAL.replace("raw", "tag"))
    commit(root)
    args = ["--workspace", str(root), "--transfer-status", KEY]
    assert app.main(args) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["match"] == "equivalent" and not receipt["confirmed"]
    assert "raw" not in str(receipt) and "files" not in receipt
    prepared = transfer.prepare(archive, runs, root, root, profile, key, TASK, trusted=True)
    assert prepared["status"] == "ready"
    assert prepared["rehearsal"]["tests"] == [NODE, "test_price.py::test_green"]
    assert (root/"price.py").read_text() == ORIGINAL.replace("raw", "tag")
    assert not git(root, "status", "--porcelain")
    for task in ("Fix price.py", "Fix other.py order(tag)", "Fix price.py other.py order(tag)"):
        with pytest.raises(ValueError):
            transfer.prepare(archive, runs, root, root, profile, key, task, trusted=True)
    for name in ("test_price.py", "price.py"):
        p = root / name
        old = p.read_text()
        p.write_text(old.replace("5.10", "5.12").replace('split(".")', 'split("-")'))
        assert app.main(args) == 1
        assert json.loads(capsys.readouterr().out)["changed"] == [name]
        p.write_text(old)
    (runs / KEY / "changes.patch").write_bytes(b"unrelated")
    assert app.main(args) == 1


@pytest.mark.parametrize("case", ["green", "unrelated", "error", "skip", "always"])
def test_transfer_rejects_irrelevant_red_or_missing_green(example, case):
    with pytest.raises(ValueError, match="Transfer test refused"):
        transfer.learn(*example, SYMBOL, "test_price.py::test_" + case, trusted=True)


def test_transfer_does_not_cross_trust_boundaries(example):
    archive, runs, root, profile, key = example
    with pytest.raises(ValueError):
        transfer.learn(*example, SYMBOL, NODE)
    for args in ((runs, "../" + key, root, profile), (runs, key, root.parent, profile),
                 (runs, key, root, "legacy")):
        with pytest.raises(ValueError):
            transfer._run(*args)
    p = runs / key / "state.json"
    data = json.loads(p.read_text())
    for change in ({"status": "paused"}, {"transfer_from": KEY}, {"isolated": False},
                   {"delivery": {}}, {"verification": {"verdict": "FAIL"}}):
        p.write_text(json.dumps({**data, **change}))
        with pytest.raises(ValueError):
            transfer._run(runs, key, root, profile)
    args = ["--workspace", str(root), "--transfer-from", key, "--auto-mode", "--no-internet",
            "--low-memory", "--trust-project-commands", "--allow-write", TASK]
    for conflict in ("--allow-cloud", "--cloud-coder", "--no-project-memory", "--long-memory"):
        assert app.main([conflict, *args]) == 1


def test_no_literals_arbitrary_calls_or_extra_code_in_hint():
    render = lambda new: transfer._pattern(ORIGINAL, "def order(raw):\n    return " + new + "\n", "order")
    assert render('tuple(int(x) for x in raw.split("."))') == 'tuple(items) -> tuple(int(item) for item in items)'
    assert render('sorted(raw.split("."))') == "tuple(items) -> sorted(items)"
    for replacement in ("custom(raw)", '("user text",)', 'tuple(raw.split("."))', GOOD + "\n    pass"):
        with pytest.raises(ValueError):
            render(replacement)


def test_local_runtime_gets_bounded_pattern_and_stops_on_actual_test(example, tmp_path, monkeypatch):
    archive, runs, root, profile, key = example
    info = transfer.learn(*example, SYMBOL, NODE, trusted=True)
    (root / "price.py").write_text(ORIGINAL.replace("raw", "tag"))
    commit(root)
    runtime = ScriptedRuntime([ModelResponse(tool_calls=[ToolCall("e", "edit", {
        "path": "price.py", "edits": [{"old": 'tuple(tag.split("."))', "new": GOOD.replace("raw", "tag")}]
    })])])
    agent = CodingHarness(runtime=runtime, workspace=root, run_dir=tmp_path / "learner", task=TASK,
                          allow_project_commands=True, max_turns=2)
    agent.focus_local = True
    agent.transfer = info
    def verify():
        checks = [CheckResult(n, "PASS") for n in ("pytest", "test_integrity")]
        checks.append(transfer.validate_candidate(agent))
        return VerificationReport(checks[-1].verdict, checks, 1, ["price.py"])
    monkeypatch.setattr(agent, "_verify", verify)
    result = agent.run()
    assert result.status == "completed" and info["verified_stop"]
    assert info["prompt_count"] == 1 and info["hint_bytes"] < 350
    hint = runtime.requests[0]["messages"][-1]["content"]
    assert 'tuple(map(int, tag.split(".")))' in hint and "order(tag)" in hint and "raw.split" not in hint
    assert "items" not in hint
    (root / "price.py").write_text(ORIGINAL.replace("raw", "tag").replace("tuple(", "list("))
    assert transfer.validate_candidate(agent).verdict == "FAIL"


def test_rank_uses_only_clean_exports_from_matching_learner(example):
    archive, runs, root, profile, key = example
    record = transfer.learn(*example, SYMBOL, NODE, trusted=True)
    choose = lambda: transfer.choose(archive, runs, root, root, profile, TASK, "student")
    assert choose() == dict(run=key, ready=1, verified=0, rollbacks=0, median_seconds=None)
    with pytest.raises(ValueError):
        transfer.choose(archive, runs, root, root, profile, "another.py total(x)", "student")
    for i in range(5):
        folder = runs / str(i)
        folder.mkdir()
        (folder / "changes.patch").write_bytes(b"altered" if i == 2 else b"test")
        digest = transfer.digest(b"test")
        checks = [dict(name=n, verdict="PASS") for n in ("pytest", "test_integrity", "transfer_test")]
        state = dict(engine="coding-harness", status="completed", workspace=str(root), isolated=True,
                     model="student" if i != 3 else "different", transfer_from=key, transfer=record,
                     delivery_ticket=dict(profile=profile, sha256=digest),
                     delivery=dict(verdict="PASS", sha256=digest), elapsed_seconds=2+i,
                     verification=dict(verdict="PASS", checks=checks))
        if i == 4:
            state.update(status="needs_attention", rollback={"restored": ["price.py"]})
        (folder / "state.json").write_text(json.dumps(state))
    assert choose() == dict(run=key, ready=1, verified=2, rollbacks=1, median_seconds=2.5)
    (root / "price.py").write_text(ORIGINAL.replace("tuple", "list"))
    with pytest.raises(ValueError):
        choose()


def test_rehearsal_rejects_a_counterexample_before_an_edit(example, tmp_path):
    archive, runs, root, profile, key = example
    info = transfer.learn(*example, SYMBOL, NODE, trusted=True)
    with (root/"test_price.py").open("a") as stream:
        stream.write("def test_strings(): assert order('1.2') == ('1', '2')\n")
    commit(root)
    stamps = transfer.snapshot(root, profile, SYMBOL, NODE)[1]
    with pytest.raises(ValueError, match="Transfer test refused"):
        transfer._rehearse(root, tmp_path / "trial", info, stamps, profile)
    assert (root/"price.py").read_text() == ORIGINAL
    assert not git(root, "status", "--porcelain")


def test_bound_example_does_not_leave_an_undefined_placeholder():
    pattern = transfer._pattern(ORIGINAL, 'def order(raw):\n    return tuple(int(x) for x in raw.split("."))\n', "order")
    assert pattern == "tuple(items) -> tuple(int(item) for item in items)"
    receipt = {"symbol": SYMBOL, "pattern": pattern}
    assert transfer.example_for(receipt, ORIGINAL.replace("raw", "tag")) == (
        'tuple(tag.split(".")) -> tuple(int(item) for item in tag.split("."))')
    with pytest.raises(ValueError):
        transfer.example_for(receipt, ORIGINAL.replace("raw", "item"))


def test_interrupted_index_build_is_persisted_on_inspection(example):
    archive, runs, root, profile, key = example
    with closing(sqlite3.connect(archive.path)) as db, db:
        db.execute("CREATE TABLE repair_transfer(run TEXT PRIMARY KEY, data TEXT, symbol TEXT)")
        data = dict(files={}, shape="", symbol=SYMBOL, run=key, sha256="old", base="old")
        db.execute("INSERT INTO repair_transfer VALUES(?,?,NULL)", (key, json.dumps(data)))
    assert transfer.inspect(archive, runs, root, root, profile, key)["status"] == "stale"
    with closing(sqlite3.connect(archive.path)) as db:
        assert db.execute("SELECT symbol FROM repair_transfer").fetchone() == (SYMBOL,)


def test_resumed_transfer_reserves_room_for_live_example_without_altering_history():
    from types import SimpleNamespace
    from modai.core.context import ContextManager, estimated_tokens

    harness = object.__new__(CodingHarness)
    harness.context = ContextManager(4096, 768)
    harness.task = TASK
    harness.focused_source = ("price.py", ORIGINAL)
    harness.transfer = {"symbol": SYMBOL, "pattern": "tuple(items) -> tuple(map(int, items))"}
    harness.coding_tools = SimpleNamespace(mutated_paths=[])
    prefix = f"OBJECTIVE\n{TASK}\n\nCURRENT PROJECT TREE\n"
    original = prefix + 'price.py\n' + 'other.py\n' * 1280 + '\nTests are protected.'
    harness._messages = [{"role": "system", "content": "Policy"},
                         {"role": "system", "content": "Session checkpoint " + "x" * 1100},
                         {"role": "user", "content": original}]
    harness._with_context = lambda schemas: [*harness._messages, {"role": "system", "content": "history" * 500}]
    messages = harness._prompt([])
    assert estimated_tokens(messages) + estimated_tokens([]) <= 3328
    assert messages[:2] == harness._messages[:2]
    assert messages[2]["content"].startswith(prefix) and messages[2]["content"].endswith("Tests are protected.")
    assert 'tuple(map(int, raw.split(".")))' in messages[-1]["content"]
    assert harness._messages[2]["content"] == original
    harness._messages[0]["content"] = "policy" * 3000
    with pytest.raises(ValueError, match="Insufficient context"):
        harness._prompt([])


def test_cold_model_waits_out_one_burst_but_never_runs_under_pressure(monkeypatch):
    from modai.orchestration import scheduler, telemetry
    monkeypatch.setattr(telemetry, "host_overload", lambda: None)

    def settle(rates, free):
        samples = iter(rates)
        elapsed = [0]
        def probe(*, sample_swap):
            return scheduler.ResourceSnapshot(free_percent=free, swapout_pages_per_second=next(samples))
        return scheduler.settle_loaded_model(
            32, lambda: False, probe=probe, clock=lambda: elapsed[0],
            sleep=lambda n: elapsed.__setitem__(0, elapsed[0] + n))

    assert settle([0, 9128, 0, 0, 0], 38) == 20
    with pytest.raises(scheduler.InferencePaused, match="swap pressure"):
        settle([9128, 6728], 38)
    with pytest.raises(scheduler.InferencePaused, match="swap pressure"):
        settle([9128], 22)
    with pytest.raises(scheduler.InferencePaused, match="stable window"):
        settle([9128, 0, 0, 512, 0, 0], 38)
