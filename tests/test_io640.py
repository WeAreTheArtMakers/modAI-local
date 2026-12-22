"""Storage profiles, worker budgets and cross-version replay without weights."""

from types import SimpleNamespace as NS
import subprocess
import time

import pytest

from modai.models import io_governor as io, expert_trace, llamacpp, metal
from modai.orchestration.scheduler import InferencePaused


@pytest.mark.parametrize(
    "volume,latency,kind,readers",
    [
        ({}, 0.2, "local", 8),
        ({}, 5, "local", 2),
        ({}, None, "local", 4),
        ({"medium": "SSD", "bus": "USB"}, 0.5, "external_ssd", 8),
        ({"medium": "HDD", "bus": "USB"}, 0.5, "rotating", 2),
        ({"medium": "HDD", "bus": "Secure Digital"}, 0.1, "card", 2),
        ({"medium": "disk", "bus": "SDXC"}, 0.1, "card", 2),
        ({"medium": "disk", "bus": "USB"}, 0.1, "external", 4),
        ({"medium": "SSD"}, 1.5, "external_ssd", 4),
    ],
)
def test_probe_selects_native_depth_and_never_persists_ids(
    monkeypatch, volume, latency, kind, readers
):
    monkeypatch.setattr(
        io, "_volume", lambda p: dict(volume, uuid="private") if volume else {}
    )
    plan = io.profile("model.gguf", {"p95_ms": latency}, 512)
    assert (plan["medium"], plan["readers"]) == (kind, readers)
    assert "private" not in str(plan)
    opts = io.native_options(plan)
    assert opts["MODAI_IO_READERS"] == str(readers)
    assert ("MODAI_IO_DEMAND_ONLY" in opts) == (readers < 8)


def test_tight_cache_disables_file_advice():
    assert io.profile("demo", {"p95_ms": 0.1}, 128)["demand_only"]
    with pytest.raises(ValueError):
        io.native_options({"readers": 32})


@pytest.mark.parametrize(
    "low,slot,kind,brief",
    [
        (True, False, "argv", True),
        (False, False, "argv", False),
        (True, True, "argv", False),
        (True, False, "file-digest", False),
    ],
)
def test_governor_preserves_user_text_retry_hints_and_slot_prompts(
    low, slot, kind, brief
):
    spec = dict(kind=kind, task="Print a single π. Keep case and embedded whitespace.")
    s = NS(
        receipt=dict(
            calls=[{"stage": "probe1"}],
            ssd=dict(
                storage_profile=io.profile("test", {}, 128),
                architecture="deepseek2",
                expert_bytes_per_token_no_cache=500 << 20,
            ),
        )
    )
    io.setup(s, spec, low_memory=low, persistent=slot, limit=20)
    assert io.instruction(s.receipt, spec, []) == (spec["task"] if brief else None)
    assert io.instruction(s.receipt, spec, ["example 1"]) is None
    s.receipt["calls"].append({"stage": "candidate"})
    assert io.instruction(s.receipt, spec, []) is None
    assert s.receipt["io_governor"]["limit_bytes"] == 20 << 30


def test_read_limit_checks_whole_worker_and_only_estimates_repeat_cost():
    r = dict(
        io_governor={"limit_bytes": 100},
        calls=[dict(stage="probe1", child_read_bytes=80)],
    )
    assert "unavailable" in io.stop_reason(r, require_sample=True)
    r["io"] = {"child_read_bytes": 80}
    assert io.stop_reason(r, before_trial=True) is None
    r["calls"].append(dict(stage="candidate", child_read_bytes=25))
    assert io.stop_reason(r) is None
    assert "retry" in io.stop_reason(r, before_trial=True)
    r["io"]["child_read_bytes"] = 100
    assert "reached" in io.stop_reason(r)
    r["io_governor"]["limit_bytes"] = None
    assert io.stop_reason(r, before_trial=True) is None


def test_budget_exhaustion_cannot_accept_an_unverified_reply(monkeypatch):
    worker = metal.ResidentGGUF.__new__(metal.ResidentGGUF)
    worker.deadline = time.monotonic() + 90
    worker.reason = None
    worker.process = object()
    worker.context = 1024
    worker.model = "llamacpp:demo.gguf"
    worker.receipt = dict(calls=[], io={}, io_governor=dict(limit_bytes=100))
    readings = iter([1, 110])
    worker._measure = lambda: worker.receipt["io"].update(
        child_read_bytes=next(readings)
    )
    worker.client = NS(
        _running=lambda: True,
        _process=worker.process,
        ssd_profile=True,
        chat=lambda **kw: [
            dict(
                done_reason="stop",
                prompt_eval_count=1,
                eval_count=1,
                message=dict(content="print(1)"),
            )
        ],
    )
    monkeypatch.setattr(metal, "observe_child", lambda *a: None)
    with pytest.raises(InferencePaused, match="budget"):
        worker.ask("candidate", "task", 32)
    assert worker.receipt["calls"][-1]["stop"] == "io_budget"
    assert not worker.receipt["calls"][-1]["complete"]


def test_pressure_and_io_must_coincide_twice():
    plan = {}
    for i in range(4):
        assert not io.pace(plan, i << 30, i, 40, 250)
    assert not io.pace(plan, 4 << 30, 4, 28, 250)
    assert io.pace(plan, 5 << 30, 5, 28, 250)
    assert not io.pace(plan, None, 6, 28, 250)
    assert not io.pace(plan, 7 << 30, 7, 28, 250)
    assert not io.pace(plan, 8 << 30, 8, 28, 900)
    assert not io.pace(plan, 8 << 30, 9, 28, 250)


def test_cross_version_replay_validates_the_recorded_policy(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_LLAMA_SERVER", raising=False)
    for version in ("639", "640"):
        root = expert_trace.runtime(version)
        root.mkdir(parents=True)
        (root / "llama-server").touch(mode=0o700)
        (root / "modai-expert-replay").touch(mode=0o700)
    assert llamacpp.server_binary(ssd=True) == str(root / "llama-server")
    assert llamacpp.bundled_residency()
    assert expert_trace.companion().parent == root
    seen = []

    def run(cmd, **kwargs):
        mode = cmd[1]
        seen.append(mode)
        diff = int(mode != "640")
        return NS(returncode=0, stdout=f"1 6 1 {1-diff} {diff} 20 1024".encode())

    monkeypatch.setattr(subprocess, "run", run)
    trace = b"MTR1 1 27 64 20 1 1 1 1024 2 4 6 8 10 12\n"
    result = expert_trace.replay(trace, "640")
    assert result["policies"]["639"]["hits"] == 0
    assert {"640-half", "640-double"} <= set(seen)
    with pytest.raises(ValueError, match="reproduce"):
        expert_trace.replay(trace, "639")
    with pytest.raises(ValueError):
        expert_trace.replay(trace, "invalid")
    (root / "modai-expert-replay").unlink()
    with pytest.raises(ValueError, match="6.40"):
        expert_trace.replay(trace, "640")


@pytest.mark.parametrize(
    "flags",
    [
        "--io-budget-gib -1",
        "--io-budget-gib 10",
        "--expert-history argv --io-budget-gib 128",
        "--io-budget-gib 8 --metal --ssd --predictive-cache --auto-mode --no-internet --cli-contract c.json --resume-automatically",
    ],
)
def test_budget_is_never_silently_ignored(flags):
    import orchestrator

    assert orchestrator.main(flags.split()) != 0


def test_history_counts_reads_spent_on_pauses_only_when_measured(monkeypatch):
    from modai.models import expert_memory

    base = dict(model="m", signature="s", context=1024, cache_mib=128, pressure=False)
    rows = [
        dict(base, verified=False, io_stop=True, worker_bytes=20),
        dict(base, verified=True, seconds=2, worker_bytes=100),
    ]
    monkeypatch.setattr(expert_memory, "evidence", lambda *a, **kw: iter(rows))
    report = expert_memory.report(None, None, "argv")
    assert report["recommended"] is None
    assert report["profiles"][0]["io_budget_stops"] == 1
    assert report["profiles"][0]["sampled_worker_bytes_per_delivery"] == 120
    del rows[0]["worker_bytes"]
    assert (
        expert_memory.report(None, None, "argv")["profiles"][0][
            "sampled_worker_bytes_per_delivery"
        ]
        is None
    )


def test_predictive_calibration_is_available_only_offline(monkeypatch):
    import orchestrator
    from modai.core import cli_contract

    calls = []
    monkeypatch.setattr(cli_contract, "dispatch", lambda *a: calls.append(a[0]) or 0)
    flags = "--metal --ssd --calibrate --gguf model.gguf --predictive-cache".split()
    assert orchestrator.main(flags) != 0 and not calls
    assert orchestrator.main(flags + ["--no-internet"]) == 0
    assert len(calls) == 1 and calls[0].predictive_cache and calls[0].calibrate


def test_counter_loss_is_not_free_io():
    r = dict(
        io_governor={"limit_bytes": 100},
        calls=[],
        io={"child_read_bytes": 1, "counter_missing": True},
    )
    assert "unavailable" in io.stop_reason(r, require_sample=True)


def test_only_bounded_public_examples_enter_a_compact_prompt():
    spec = dict(
        task="Keep order",
        examples=[
            dict(args=["x", "x"], output="x", exit=0),
            dict(args=["z", "b", "z"], output="z,b", exit=0),
            dict(args=["z", "a", "b", "z"], output="not for a success", exit=1),
            dict(args=["x", "x", "a", "b"], output="long" * 100, exit=0),
        ],
    )
    r = {"calls": [], "io_governor": {"compact_first": True}}
    assert io.instruction(r, spec, []) == 'Keep order\nargv ["z","b","z"] -> "z,b"'
    assert r["io_governor"]["public_example"] == 2


def test_an_example_without_repeats_still_shows_what_args_holds():
    spec = dict(task="Reverse", examples=[dict(args=["a"], output="a", exit=0), dict(args=["a", "b"], output="b a", exit=0)])
    r = {"calls": [], "io_governor": {"compact_first": True}}
    assert io.instruction(r, spec, []) == 'Reverse\nargv ["a","b"] -> "b a"'


@pytest.mark.parametrize("source,output", [
    ("total = sum(map(int, sys.argv[1:]))\nprint(total)", "3"),
    ("def f():\n    return math.prod(map(int, args))\nprint(f())", "2"),
    ("for a in args:\n    if re.match('2', a):\n        print(a)", "2"),
])
def test_names_promised_by_the_instruction_are_bound(tmp_path, source, output):
    import sys
    details = {}
    path = tmp_path / "app.py"
    path.write_text(io.render_expression(source, details))
    result = subprocess.run([sys.executable, "-I", str(path), "1", "2"], text=True, capture_output=True, check=True)
    assert result.stdout == output + "\n" and details["bound_names"]


@pytest.mark.parametrize("source", [
    "import sys\nargs = sys.argv[1:]\nprint(args)", "def f(args):\n    return args\nprint(f(1))",
    "import json as j\nx = j.dumps(1)\nprint(x)", "x = other\nprint(x)", "from sys import *\nx = 1\nprint(argv)",
])
def test_defined_or_unknown_names_are_never_bound(source):
    details = {}
    assert io.render_expression(source, details) == source and not details


def test_recovery_limits_new_workers_only_on_a_confirmed_pause():
    plan = dict(compact_first=True, storage=dict(readers=8, demand_only=False))
    session = NS(receipt={"io_governor": plan}, client=NS())
    spec = dict(examples=[{"exit": 0}])
    io.recovery_plan(session, spec, False)
    assert plan["storage"]["readers"] == 8 and "expression" not in plan
    io.recovery_plan(session, spec, True)
    assert plan["expression"] and session.client.storage_profile["readers"] == 4
    assert session.client.storage_profile["demand_only"]
    card = dict(compact_first=True, storage=dict(readers=2))
    session.receipt["io_governor"] = card
    io.recovery_plan(session, dict(examples=[{"exit": 1}]), True)
    assert card["storage"]["readers"] == 2 and "expression" not in card


@pytest.mark.parametrize(
    "source,expected",
    [
        ("len(args)", "2"),
        ("print(len(args))", "2"),
        ("json.dumps(args)", '["a", "b"]'),
        ("sys.argv[1].upper()", "A"),
        ("sum(1 for a in args)", "2"),
    ],
)
def test_only_complete_model_expression_gets_cli_entry_point(
    tmp_path, source, expected
):
    import sys

    details = {}
    code = io.render_expression(source, details)
    assert details["entry_point"]["kind"] == "expression"
    path = tmp_path / "app.py"
    path.write_text(code)
    result = subprocess.run(
        [sys.executable, "-I", str(path), "a", "b"],
        text=True,
        capture_output=True,
        check=True,
    )
    assert result.stdout == expected + "\n" and not result.stderr


def test_expression_adapter_does_not_invent_missing_code():
    assert io.render_expression(None, {}) is None
    for script in ("import sys\nprint(sys.argv)", "'just text'", "x=0"):
        assert io.render_expression(script, {}) == script


def test_verified_json_output_repair_is_specific_to_direct_mapping(tmp_path):
    import json
    import sys
    from modai.quality.execution_repair import serialize_mapping

    keys = ['t"est', "bar\\baz", "ı"]
    src = '''import sys
data = dict.fromkeys(sys.argv[1:], 3)
print(f"""{{
{', '.join(f'"{k}": {data[k]}' for k in data)}
}}""")
'''.replace("{{\n{", "{{{").replace("}\n}}", "}}}")
    spec = {
        "kind": "argv",
        "task": "Print a JSON object",
        "examples": [{"output": "{}", "exit": 0}, {"output": '{"a": 3}', "exit": 0}],
    }
    result = serialize_mapping(src, spec)
    assert result and result[1]["kind"] == "json_mapping"
    script = tmp_path / "test.py"
    script.write_text(result[0])
    assert (
        subprocess.check_output([sys.executable, "-I", str(script), *keys], text=True)
        == json.dumps(dict.fromkeys(keys, 3)) + "\n"
    )
    for variant in ("for k in data if k", "for k in sorted(data)", "for k in items"):
        assert not serialize_mapping(src.replace("for k in data", variant), spec)
    assert not serialize_mapping(src.replace("data[k]", "data[k] + 1"), spec)
    assert not serialize_mapping(src, dict(spec, task="normal table"))
    assert not serialize_mapping(
        src, dict(spec, examples=[dict(output='{"a":3}', exit=0)])
    )


def test_retry_cannot_reuse_failed_delivery_or_changed_checkpoint(tmp_path):
    import hashlib
    import json
    from modai.core.cli_continuity import recover

    old = "20261222-122420-112200"
    d = tmp_path / old
    d.mkdir()
    spec = dict(
        kind="argv", task="Print JSON", examples=[dict(output='{"x": 1}', exit=0)]
    )
    state = dict(
        engine="cli-contract",
        workspace="p",
        model="m",
        base_commit="git",
        cli_spec_name="task.json",
        cli_contract=spec,
    )
    text = 'print("x")\n'
    digest = hashlib.sha256(text.encode()).hexdigest()
    checks = [
        dict(name=k, verdict="PASS") for k in ("cli_acceptance", "test_integrity")
    ]
    checks.append(dict(name="pytest", verdict="FAIL"))
    receipt = dict(
        state,
        offline=True,
        phase="delivery_failed",
        status="needs_attention",
        delivery=dict(verdict="FAIL", checks=checks),
        attempts=[dict(status="accepted", failed=[], sha256=digest)],
        checkpoint=dict(stage="accepted", sha256=digest),
    )
    (d / "state.json").write_text(json.dumps(receipt))
    target = d / "accepted.py.txt"
    target.write_text(text)
    with pytest.raises(ValueError, match="No supported"):
        recover(tmp_path, old, state.copy(), [])
    target.write_text(text + "# changed")
    with pytest.raises(ValueError, match="integrity"):
        recover(tmp_path, old, state.copy(), [])
    checks[1]["verdict"] = "FAIL"
    (d / "state.json").write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="isolated"):
        recover(tmp_path, old, state.copy(), [])
