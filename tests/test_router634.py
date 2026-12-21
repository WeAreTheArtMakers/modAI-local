"""Resource routing, proof accounting, and the constrained Metal read window."""
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest

import orchestrator
from modai import benchmark
from modai.core import intelligence_router as router, adaptive_edits
from modai.models.ssd_residency import finish
from modai.orchestration.durable import git
from modai.orchestration.scheduler import ResourceSnapshot

SPEC = NS(options=[NS(family="guard"), NS(family="fallback")])
BUDGET = dict(forecast_s=100, limit_s=200, pressure=False)


@pytest.mark.parametrize("mode,warm,changes,count,expected", [
    ("cpu", False, {}, 1, "cpu"),
    ("model", True, {}, 1, "model"),
    ("auto", True, {}, 2, "skills"),
    ("auto", False, {"estimate_read_bytes": 2, "read_limit_bytes": 1}, 2, "cpu"),
    ("auto", False, {"estimate_read_bytes": 2, "read_limit_bytes": 2}, 2, "probe"),
    ("auto", False, {"pressure": True}, 2, "cpu"),
    ("auto", False, {"limit_s": 1}, 2, "cpu"),
    ("auto", False, {"limit_s": 0}, 2, "cpu"),
    ("auto", False, {}, 1, "probe"),
    ("auto", False, {}, 2, "probe"),
    ("auto", False, {"forecast_s": 20}, 2, "model"),
])
def test_admission(mode, warm, changes, count, expected):
    result = router.plan(mode, [SPEC] * count, warm, BUDGET | changes, None)
    assert result["route"] == expected


def test_reject_then_escalate_or_stay_local():
    decision = router.plan("auto", [SPEC], False, BUDGET, None)
    router.after_probe(decision, False, 3, .2, BUDGET, None)
    assert decision["route"] == "probe"
    for passed, remaining, deadline, route in [(False, 2, None, "model"), (True, 1, None, "cpu"),
                                               (False, 0, None, "cpu"), (False, 1, 0, "cpu")]:
        copy = decision.copy()
        router.after_probe(copy, passed, remaining, .2, BUDGET, deadline)
        assert copy["route"] == route and copy["tested"] == 2


def test_stream_window_telemetry(tmp_path):
    data = ("MODAI residency: seeded=0\n"
            "MODAI predictive: issued=2 used=2 discarded=0 failed=0 bytes=4194304\n"
            "MODAI window: staged=4194304 partial=2 wait_us=19 up=1 down=0 skipped=1 limit=4194304\n"
            "MODAI predictive: issued=2 used=1 discarded=1 failed=0 bytes=1048576\n"
            "MODAI window: staged=3145728 partial=1 wait_us=33 up=0 down=2 skipped=3 limit=1048576\n")
    (tmp_path / "native.log").write_text(data)
    obj = NS(lab=tmp_path, log_start=0, residency={"learn": False})
    finish(obj)
    assert obj.residency["window"] == dict(staged_bytes=7340032, partial=3, wait_us=52,
                                          up=1, down=2, skipped=4, last_limit=1048576)
    (tmp_path / "native.log").write_text(data[:-10])
    obj.residency = {"learn": False}
    finish(obj)
    assert "window" not in obj.residency


def test_nested_branch_evidence():
    src = "def item(a):\n    if len(a) == 1:\n        return 5\n    else:\n        return a[-1]\n"
    edits = list(adaptive_edits.guards("lib.py", src, {5: 1}, "index", [("lib.py", 1, 0)]))
    assert edits and all(i.edits[0][0] == 5 for i in edits)
    assert not list(adaptive_edits.guards("lib.py", src, {2: 1}, "index", [("lib.py", 1, 0)]))


def test_incomplete_ranking_is_not_counted():
    row = dict(auto_mode=True, metrics=dict(model_calls=1), usage=dict(output_tokens=1), task="repair",
               compact_options=dict(repo_repair=True), repo_repair=dict(failures=[{}], proposal=["guard"]),
               inference_readiness=dict(ranking_probe=dict(status="verified", expected=1, echoed=1)))
    assert benchmark.profile(row, True)["role"] == "ranking"
    row["inference_readiness"]["ranking_probe"]["echoed"] = 0
    with pytest.raises(ValueError):
        benchmark.profile(row, True)


def test_duplicate_cases_are_not_extra_evidence(tmp_path):
    case = ["--case", "project", str(tmp_path), "state", "holdout", "sha", sys.executable]
    with pytest.raises(SystemExit):
        benchmark.main(["--trust-project-commands", *case, *case])


def test_independent_auto_lab(tmp_path, monkeypatch, capsys):
    root = tmp_path.resolve()
    project, runs = root / "project", root / "runs"
    (project / "demo").mkdir(parents=True)
    runs.mkdir()
    (project / "demo/__init__.py").write_text("def clear(text):\n    return text.strrip()\n")
    (project / "test_demo.py").write_text(
        "from demo import clear\ndef test_whitespace():\n    assert clear(' x ') == 'x'\n")
    git(project, "init", "-q")
    git(project, "add", ".")
    git(project, "-c", "user.name=Lab", "-c", "user.email=lab@example.org", "commit", "-qm", "base")
    held = root / "outside.py"
    held.write_text("def test_independent():\n    import demo\n    assert demo.clear('\\ty') == 'y'\n")
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(Path, "home", lambda: root)
    monkeypatch.setattr(orchestrator, "mac_resource_snapshot",
                        lambda: ResourceSnapshot(free_percent=37, thermal="nominal", swapout_pages_per_second=0))
    assert orchestrator.main(["--workspace", str(project), "--mode", "solo", "--auto-mode",
                              "--allow-write", "--no-internet", "--low-memory", "--trust-project-commands",
                              "--repair-repo", "--no-project-memory", "--adaptive-solver", "cpu", "Repair failing tests"]) == 0
    state = next(runs.glob("*/state.json"))
    capsys.readouterr()
    args = ["--trust-project-commands", "--case", "demo", str(project), str(state), str(held),
            hashlib.sha256(held.read_bytes()).hexdigest(), sys.executable]
    assert benchmark.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["passed"] == 1 and report["runs"][0]["role"] == "deterministic"
    assert benchmark.main([*args, "--require-model"]) == 2
    assert "Expected measured model work" in capsys.readouterr().out
    held.write_text("raise AssertionError\n")
    assert benchmark.main(args) == 2
    assert "digest mismatch" in capsys.readouterr().out
    assert git(project, "status", "--porcelain") == b""


def test_ranking_does_not_starve_shared_fix():
    shared = NS(key="fix", family="arithmetic")
    options = [shared] + [NS(key=i, family="boundary") for i in range(12)]
    normal = router.candidates(options, "boundary", lambda item: (), [])
    assert normal.index(shared) == 2
    assert router.candidates(options, "boundary", lambda item: (), [shared])[0] is shared
    assert router.candidates(options, "boundary", lambda item: (item is shared,), [shared])[-1] is shared



def test_repair_shortcut_keeps_trust_explicit():
    from modai.core.compact_create import validate
    from modai.core.repair_cli import arguments, DEFAULT_TASK
    base = ["--allow-write", "--trust-project-commands"]
    lab = ["--strata-lab", "/lab", "--checkpoint", "/private/image"]
    for extra, expected in [([], "cpu"), (lab, "auto"), (lab + ["--require-model"], "model")]:
        args = orchestrator.build_parser().parse_args(arguments(base + extra))
        validate(args)
        assert args.adaptive_solver == expected and args.task == [DEFAULT_TASK]
        assert args.no_internet and args.no_project_memory and args.auto_mode and args.low_memory
    constrained = orchestrator.build_parser().parse_args(arguments(
        base + lab + ["--ssd-read-budget-gib", "8"]))
    assert constrained.ssd_read_budget_gib == 8 and constrained.adaptive_solver == "auto"
    for invalid in [base + lab + ["--ssd-read-budget-gib", "8", "--require-model"],
                    base + ["--ssd-read-budget-gib", "8"], base[:1], base[1:], base + ["--share-repair-strategies"],
                    base + lab[:2], base + lab + ["--inference-budget", "0", "--require-model"]]:
        with pytest.raises(SystemExit):
            arguments(invalid)
