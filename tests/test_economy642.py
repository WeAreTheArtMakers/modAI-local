"""Dependency, cost, integrity and version gates without GPU inference."""
from types import SimpleNamespace as NS

import pytest

from modai.core import cli_dependencies as deps
from modai.models import (
    inference_economy as economy,
    io_governor,
    llamacpp,
    expert_trace,
)

SPEC = dict(kind="argv", target="program.py", examples=[dict(exit=0)])


def test_function_projection_includes_transitive_calls(tmp_path):
    module = tmp_path / "pricing.py"
    module.write_text(
        "def tax(x): return x+2\ndef total(x): return tax(x)\ndef help_text(): return 1\n"
    )
    text = "from pricing import total\nprint(total(1))"
    first = deps.snapshot(tmp_path, SPEC, text)
    assert first and first["files"] == 1
    module.write_text(module.read_text().replace("return 1", "return 3"))
    assert deps.snapshot(tmp_path, SPEC, text) == first
    module.write_text(module.read_text().replace("x+2", "x+4"))
    assert deps.snapshot(tmp_path, SPEC, text) != first


def test_conservative_for_defaults_and_aliased_module(tmp_path):
    path = tmp_path / "lib.py"
    path.write_text("def f(x=1): return x\ndef peer(): return 2\n")
    text = "from lib import f as main\nprint(main())"
    before = deps.snapshot(tmp_path, SPEC, text)
    path.write_text(path.read_text().replace("return 2", "return 3"))
    assert before != deps.snapshot(tmp_path, SPEC, text)
    path.write_text("from utils import g\ndef f(): return g()\n")
    child = tmp_path / "utils.py"
    child.write_text("def g(): return 10\n")
    before = deps.snapshot(tmp_path, SPEC, text)
    assert before["files"] == 2
    child.write_text("def g(): return 11\n")
    assert before != deps.snapshot(tmp_path, SPEC, text)
    child.write_text("def g(): return open('x').read()\n")
    assert deps.snapshot(tmp_path, SPEC, text) is None


@pytest.mark.parametrize(
    "text",
    [
        "from x import *",
        "import importlib",
        "exec('x')",
        "open('a')",
        "import os as alt",
        "import sys\nprint(sys.modules)",
        "from pathlib import Path",
        "import a\nprint(getattr(a,'fn'))",
        "this is !!!",
    ],
)
def test_unknown_inputs_disable_cross_revision(tmp_path, text):
    assert deps.snapshot(tmp_path, SPEC, text) is None


@pytest.mark.parametrize(
    "change",
    [
        "M\0pyproject.toml\0",
        "M\0setup.py\0",
        "A\0module.py\0",
        "M\0data.bin\0",
        "D\0helper.py\0",
        "M\0README.md\0" * 65,
    ],
)
def test_unknown_diffs_do_not_reuse(tmp_path, change, monkeypatch):
    text = "print(1)"
    old = dict(
        base_commit="a" * 40, cli_dependencies=deps.snapshot(tmp_path, SPEC, text)
    )
    new = dict(
        base_commit="b" * 40, workspace=tmp_path, checkout=tmp_path, cli_contract=SPEC
    )
    monkeypatch.setattr(deps, "git", lambda root, *args, **kw: change.encode())
    assert not deps.compatible(old, new, text)


def test_cost_learning_counts_failures_and_skips_repeats():
    good = dict(route="expression", passed=True, reads=50, seconds=4.0, tokens=30)
    rows = [
        good,
        good,
        dict(good, passed=False, reads=140),
        dict(route="dependencies", passed=True),
    ]
    data = economy.summary(rows)
    assert data["measured"]["expression"]["per_delivery"]["reads"] == 120
    assert data["rechecks"] == {"dependencies": 1}
    assert economy.prefer(data["measured"]) == "expression"
    rows += [dict(good, route="program", reads=75)] * 2
    assert economy.prefer(economy.summary(rows)["measured"]) == "program"
    assert economy.prefer(economy.summary([good])["measured"]) is None


def test_economy_uses_real_cost_only_for_eligible_first_prompts(monkeypatch):
    monkeypatch.setattr(
        economy,
        "observations",
        lambda *a: [
            dict(route="expression", passed=True, reads=50, seconds=4.0, tokens=30)
        ]
        * 2,
    )
    session = NS(client=NS(), engine_key="k")
    plan = dict(compact_first=True, storage={"readers": 8})
    state = dict(
        metal=dict(io_governor=plan),
        workspace="root",
        cli_contract=SPEC,
        no_project_memory=False,
    )
    economy.choose(state, None, session, [], None, fresh=True)
    assert state["economy"]["route"] == "program"
    economy.choose(state, None, session, ["example 1"], None)
    assert state["economy"]["reason"] == "failure_feedback"
    economy.choose(state, None, session, [], None)
    assert plan["expression"] and plan["storage"]["readers"] == 4
    assert state["economy"]["reason"] == "verified_cost"


def test_native_tier_counts_bounded(tmp_path):
    p = tmp_path / "modai-tier"
    p.write_text("MHT1 4194304 4000000 100 50000000 10 5 7000000 0")
    assert io_governor.native_metrics(tmp_path)["host_tier"]["served_bytes"] == 7000000
    for line in [
        "MHT1 4194304 5000000 100 50000000 10 5 0 0",
        "MHT1 4194304 0 100 0 10 105 128 0",
        "MHT1 1 2",
        "MHT1 4194304 2 100 90 10 2 120 0",
    ]:
        p.write_text(line)
        assert "host_tier" not in io_governor.native_metrics(tmp_path)


def test_642_prefers_new_binary_but_retains_641_replay_policy(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_LLAMA_SERVER", raising=False)
    for name in ("641", "642"):
        d = expert_trace.runtime(name)
        d.mkdir(parents=True)
        (d / "llama-server").touch(mode=0o700)
        (d / "modai-expert-replay").touch(mode=0o700)
    assert llamacpp.server_binary(ssd=True) == str(d / "llama-server")
    assert expert_trace.companion().parent == d


def test_rejections_advise_without_silent_model_switch(monkeypatch):
    rejected = dict(
        route="program", reads=100, tokens=120, seconds=4, rejected=True, passed=False
    )
    monkeypatch.setattr(economy, "observations", lambda *a: [rejected, rejected])
    plan = dict(compact_first=True, storage={"readers": 8})
    state = dict(
        metal=dict(io_governor=plan),
        workspace="root",
        cli_contract=SPEC,
        no_project_memory=False,
    )
    session = NS(engine_key="same")
    economy.choose(state, None, session, ["example 1"], None)
    assert state["economy"]["recommendation"] == "review_model_or_contract"
    assert session.engine_key == "same" and not plan.get("expression")
    state["no_project_memory"] = True
    economy.choose(state, None, session, [], None)
    assert "recommendation" not in state["economy"]


@pytest.mark.parametrize(
    "arch,cache,count,expected",
    [
        ("deepseek2", 128, 8, 4),
        ("deepseek2", 128, 2, 2),
        ("deepseek2", 256, 8, 8),
        ("other", 128, 8, 8),
    ],
)
def test_calibration_respects_tight_queue_ceiling(arch, cache, count, expected):
    plan = dict(readers=count, demand_only=False)
    result = io_governor.worker_profile(plan, arch, cache)
    assert result["readers"] == expected and plan["readers"] == count
    if arch == "deepseek2" and cache == 128:
        assert result["demand_only"]


def test_ancestor_gate_uses_real_changed_function_and_ignores_only_its_peer(tmp_path):
    import subprocess

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path).decode().strip()

    git("init", "-q")

    def update(text):
        (tmp_path / "helpers.py").write_text(text)
        git("add", "helpers.py")
        git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-qm",
            "revision",
        )
        return git("rev-parse", "HEAD")

    text = "from helpers import price\nprint(price(10))"
    baseline = "def price(n): return n+1\ndef other(n): return n+2\n"
    original = update(baseline)
    old = dict(
        base_commit=original, cli_dependencies=deps.snapshot(tmp_path, SPEC, text)
    )
    new = dict(
        workspace=tmp_path,
        checkout=tmp_path,
        cli_contract=SPEC,
        base_commit=update(baseline.replace("n+2", "n+3")),
    )
    assert deps.compatible(old, new, text)
    new["base_commit"] = update(baseline.replace("n+1", "n+4"))
    assert not deps.compatible(old, new, text)
    assert not deps.compatible(dict(old, base_commit="c" * 40), new, text)
