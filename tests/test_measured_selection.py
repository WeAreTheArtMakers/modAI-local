import json
from pathlib import Path

import pytest

import orchestrator
from config import Settings
from modai.models.capabilities import cloud_plan, observations
from modai.models.scores import measured_ranking, task_category


@pytest.mark.parametrize("task,category", [
    ("Add unit tests for model.py", "tests"), ("Ödeme için testler yaz", "tests"),
    ("Optimize data loading", "performance"), ("Aramayı hızlandır", "performance"),
    ("Refactor invoice.py", "refactor"), ("Akışı yeniden düzenle", "refactor"),
    ("Implement an invoice form", "feature"), ("Grafik ekle", "feature"),
    ("Fix a failing test", "repair"), ("Fix a.py and b.py", "multi"),
    ("Keep backward compatibility", "compat"), ("Explain suffix and prefix", "other"),
])
def test_category(task, category):
    assert task_category(task) == category


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    root = tmp_path.resolve() / "project"
    root.mkdir()
    return root


def record(root, model, results, category="tests", duration=7, **extra):
    cloud = model.startswith("cloud:")
    for ok in results:
        runs = orchestrator.RUNS
        path = runs / str(len(list(runs.glob("*"))))
        path.mkdir(parents=True)
        verdict = "PASS" if ok else "FAIL"
        state = dict(verification=dict(verdict=verdict, checks=[dict(name="pytest", verdict=verdict)]),
                     workspace=str(root), model=model, model_plan=dict(category=category),
                     engine="coding-harness", cloud_allowed=cloud, cloud_coder=cloud, isolated=True,
                     status="completed" if ok else "needs_attention", elapsed_seconds=duration,
                     changed_paths=["lib/data.py"], write_allowed=True, delivery=dict(verdict=verdict))
        state.update(extra)
        (path / "state.json").write_text(json.dumps(state), encoding="utf-8")


def test_project_sample_scopes_and_quality_first(project):
    record(project, "fast", [True,False], duration=2)
    record(project, "best", [True,True,True], duration=8)
    record(project, "slow", [True,True,True], duration=15)
    record(project, "unknown", [True])
    record(project, "best", [False]*3, category="performance")
    record(project, "best", [False]*3, delivery={"pytest_timed_out": True})
    record(project, "best", [True]*2, delivery={})
    record(project, "mixed", [True,True], cloud_allowed=True)
    record(project, "cloud:openai:other", [True,True])
    data, scope, seconds = observations(project, orchestrator.RUNS, "tests", "python", ["lib/data.py"])
    assert set(data) == {"fast", "best", "slow", "unknown"} and data["best"] == [True]*3
    assert scope["best"] == "file" and seconds["fast"] == 2
    ranking = measured_ranking(data, "tests", data, durations=seconds)
    assert [r["model"] for r in ranking] == ["best","slow","fast"]


def test_cloud_pool_is_explicit_and_explain_is_offline(project, monkeypatch, capsys):
    pool = ["openai:alpha", "anthropic:beta"]
    assert cloud_plan(project, orchestrator.RUNS, "write tests", pool)["selection"] == "first_allowed"
    record(project, "cloud:openai:alpha", [True,False])
    record(project, "cloud:anthropic:beta", [True,True])
    record(project, "cloud:google:excluded", [True]*6)
    record(project, "local", [True]*6)
    monkeypatch.setattr(orchestrator, "load_settings", Settings)
    monkeypatch.setattr(orchestrator, "Orchestrator", lambda *a, **kw: pytest.fail("preview created client"))
    args = ["--workspace", str(project), "--cloud-candidate", pool[0], "--cloud-candidate", pool[1]]
    assert orchestrator.main(args+["--explain-model", "write tests"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["primary"] == "cloud:anthropic:beta" and plan["selection"] == "measured"
    assert set(plan["project_results"]) == {"cloud:"+name for name in pool}
    assert orchestrator.main(args+["--auto-model", "write tests"]) == 1
    assert orchestrator.main(args+["--cloud-coder","--auto-model","--allow-write","write tests"]) == 1


def test_cloud_selected_model_reaches_writer_only_with_consent(project, monkeypatch):
    record(project, "cloud:anthropic:beta", [True,True])
    monkeypatch.setattr(orchestrator, "load_settings", lambda: Settings(
        workspace=str(project), cloud_enabled=True, cloud_provider="openai", cloud_model="alpha"))
    called = []
    def run(agent, task, write_allowed, allow_cloud):
        called.append(agent._model_plan(task, write_allowed))
        assert agent.cloud_coder and allow_cloud and write_allowed
        assert agent.settings.cloud_provider == "anthropic" and agent.settings.cloud_model == "beta"
        return "ok"
    monkeypatch.setattr(orchestrator.Orchestrator, "run_task", run)
    args = ["--cloud-candidate", "openai:alpha", "--cloud-candidate", "anthropic:beta",
            "--cloud-coder", "--auto-model", "--allow-write", "--internet"]
    assert orchestrator.main(args+["write tests"]) == 1 and not called
    assert orchestrator.main(args+["--allow-cloud", "write tests"]) == 0
    assert called[0]["primary"] == "cloud:anthropic:beta"


@pytest.mark.parametrize("pool", [[], ["unknown:beta"], ["openai:bad model"], ["openai:../bad"]])
def test_reject_invalid_cloud_candidates(project, pool):
    with pytest.raises(ValueError):
        cloud_plan(project, orchestrator.RUNS, "test", pool)
