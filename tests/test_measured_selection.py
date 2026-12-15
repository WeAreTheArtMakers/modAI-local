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


def clean_run(project, model="a", patch=b"first", *, seconds=14, delivery_time=10,
              problem="KeyError", path="lib/data.py", **overrides):
    import hashlib

    folder = orchestrator.RUNS / f"{len(list(orchestrator.RUNS.glob('*'))):03}"
    folder.mkdir(parents=True)
    artifact = folder / "changes.patch"
    artifact.write_bytes(patch)
    checks = [{"name": key, "verdict": "PASS"} for key in ("pytest", "test_integrity")]
    cloud = model.startswith("cloud:")
    state = dict(
        workspace=str(project), model=model, model_plan=dict(category="repair", primary=model),
        engine="coding-harness", status="completed", auto_mode=True, mode="solo",
        write_allowed=True, isolated=True, elapsed_seconds=seconds, base_commit="base",
        low_memory=not cloud, effective_context=4096, cloud_coder=cloud, cloud_allowed=cloud,
        cloud_model_confirmed=cloud,
        review_case=dict(exception=problem, path=path, node="test.py::test_name"),
        changed_paths=[path], patch=str(artifact),
        delivery=dict(verdict="PASS", checks=checks, base_commit="base", seconds=delivery_time,
                      sha256=hashlib.sha256(patch).hexdigest()),
        verification=dict(verdict="PASS", checks=checks),
    )
    state.update(overrides)
    (folder/"state.json").write_text(json.dumps(state))
    return artifact


def test_duplicate_replays_and_tampered_proofs_do_not_inflate_scores(project):
    clean_run(project)
    clean_run(project)
    clean_run(project, patch=b"changed").write_bytes(b"tampered")
    clean_run(project, patch=b"removed").unlink()
    clean_run(project, patch=b"advisors", advisors={"requested": 2})
    clean_run(project, patch=b"timeout", delivery={"verdict":"PASS","pytest_timed_out":True})
    clean_run(project, patch=b"none", delivery={"verdict":"PASS"})
    results, _, _ = observations(project, orchestrator.RUNS, "repair", "python", [])
    assert results == {"a": [True]}


def test_transferred_patch_does_not_rank_a_writer_as_unassisted(project):
    from modai.core.project_history import performance
    from modai.orchestration.scheduler import ResourceSnapshot
    clean_run(project, transfer_from="teacher")
    assert observations(project, orchestrator.RUNS, "repair", "python", [])[0] == {}
    assert any("with transfer" in row for row in
               performance(project, orchestrator.RUNS, ResourceSnapshot(), "en"))


def test_failed_protected_replay_survives_rollback_but_timeouts_are_neutral(project):
    for error in ("Same exception in the selected test", "Operation timed out"):
        failure = dict(verdict="FAIL", changed_paths=["lib/data.py"], checks=[
            dict(name="pytest_replay", verdict="FAIL", errors=[error])])
        clean_run(project, status="needs_attention", changed_paths=[], delivery={},
                  verification={"verdict":"MISSING"}, rollback={"failed_checks":failure})
    results, _, _ = observations(project, orchestrator.RUNS, "repair", "python", [])
    assert results == {"a": [False]}


def live_plan(project, monkeypatch, task="Fix KeyError in lib/data.py", *, pinned=False,
              models=("a", "b")):
    from modai.models import calibration
    from modai.orchestration.scheduler import ResourceSnapshot

    monkeypatch.setattr(orchestrator, "get_workspace", lambda: project)
    settings = Settings(workspace=str(project), model="a", auto_model=True,
                        trust_project_commands=True, context_size=4096)
    agent = orchestrator.Orchestrator(settings, resource_probe=ResourceSnapshot)
    agent.auto_mode = agent.low_memory = True
    agent.explicit_model = pinned
    monkeypatch.setattr(agent, "model_names", lambda: list(models))
    monkeypatch.setattr(calibration, "recommended", lambda *a, **kw: [
        dict(model=m, context=4096, role="writer") for m in models
    ])
    return agent._model_plan(task, True, quiet=True)


def test_same_issue_prioritizes_proven_writer_then_excludes_delivery_time(project, monkeypatch):
    clean_run(project, "a", seconds=15, delivery_time=2)
    assert not live_plan(project, monkeypatch)["experience"]["selected"]
    clean_run(project, "b", seconds=100, delivery_time=96)
    clean_run(project, "a", patch=b"other", seconds=3, delivery_time=1, problem="ValueError")
    plan = live_plan(project, monkeypatch)
    assert plan["primary"] == "b" and plan["selection"] == "verified_experience"
    assert plan["experience"]["scope"] == "file"
    assert plan["experience"]["models"][0]["median_non_delivery_seconds"] == 4
    assert plan["calibration"]["model"] == "b"
    assert live_plan(project, monkeypatch, pinned=True)["primary"] == "a"
    assert live_plan(project, monkeypatch, models=("a",))["primary"] == "a"
    assert "test.py" not in str(plan["experience"])


def test_repeated_stall_does_not_outvote_verified_success(project, monkeypatch):
    clean_run(project, "a", patch=b"good")
    failure = dict(verdict="FAIL", changed_paths=["lib/data.py"], checks=[
        dict(name="pytest_replay", verdict="FAIL", errors=["Same exception"])])
    for _ in range(3):
        clean_run(project, "a", status="needs_attention", changed_paths=[], delivery={},
                  verification={"verdict":"MISSING"}, rollback={"failed_checks":failure})
    clean_run(project, "b", seconds=200, delivery_time=5)
    plan = live_plan(project, monkeypatch)
    assert plan["primary"] == "b"
    assert [(r["model"],r["passed"],r["attempts"]) for r in plan["experience"]["models"]] == [
        ("b",1,1), ("a",1,2)]


@pytest.mark.parametrize("mismatch", [
    {"effective_context":8192}, {"low_memory":False}, {"path":"client.ts"},
    {"problem":"ValueError"}, {"mode":"orchestra"}, {"advisors":{"workers":1}},
    {"model_plan":{"category":"repair","switched":True}},
    {"model_plan":{"category":"tests"}}, {"search_stage":{"trials":1}},
    {"model":"cloud:openai:outside"}, {"status":"paused"},
])
def test_mismatched_experience_does_not_promote_a_writer(project, monkeypatch, mismatch):
    clean_run(project, patch=b"one", **mismatch)
    clean_run(project, patch=b"two", **mismatch)
    assert live_plan(project, monkeypatch)["experience"]["models"] == []


def test_cloud_experience_only_uses_named_pool_and_stays_offline(project):
    clean_run(project, "cloud:anthropic:beta")
    clean_run(project, "cloud:anthropic:beta", patch=b"second")
    clean_run(project, "cloud:google:unlisted")
    clean_run(project, "local")
    plan = cloud_plan(project, orchestrator.RUNS, "Fix KeyError in lib/data.py",
                      ["openai:alpha","anthropic:beta"])
    assert plan["primary"] == "cloud:anthropic:beta"
    assert plan["selection"] == "verified_experience"
    assert "unlisted" not in str(plan) and "local" not in str(plan)


def test_foreign_workspace_cache_never_reuses_proof_or_hides_replaced_states(project):
    from modai.core.project_history import tested_runs

    foreign = project.parent / "foreign"
    foreign.mkdir()
    artifact = clean_run(foreign)
    assert not list(tested_runs(project, orchestrator.RUNS))
    state_file = artifact.with_name("state.json")
    state = json.loads(state_file.read_text())
    state["workspace"] = str(project)
    state_file.write_text(json.dumps(state))
    assert len(list(tested_runs(project, orchestrator.RUNS))) == 1
    artifact.write_bytes(b"changed")
    assert not list(tested_runs(project, orchestrator.RUNS))


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_cloud_missing_key_stops_before_checkout(project, monkeypatch, capsys, provider):
    import providers

    def missing(name):
        assert name == provider
        raise providers.MissingAPIKey("do not echo credential details")

    monkeypatch.setattr(providers, "api_key_for", missing)
    monkeypatch.setattr(orchestrator, "load_settings", lambda: Settings(
        workspace=str(project), cloud_enabled=True, cloud_provider=provider, cloud_model="demo"))
    rc = orchestrator.main(["--auto-mode","--cloud-coder","--internet","--allow-cloud",
                            "--allow-write","--trust-project-commands","Fix a bug"])
    output = capsys.readouterr()
    message = output.out + output.err
    assert rc == 1 and "missing_api_key" in message and provider in message
    assert "credential details" not in message
    assert not list(orchestrator.RUNS.glob("*/state.json"))


def test_unknown_cloud_identity_never_becomes_verified_experience(project):
    for flag in (False, None):
        clean_run(project, "cloud:openai:alpha", patch=str(flag).encode(), cloud_model_confirmed=flag)
    plan = cloud_plan(project, orchestrator.RUNS, "Fix KeyError in lib/data.py",
                      ["anthropic:beta","openai:alpha"])
    assert plan["primary"] == "cloud:anthropic:beta"
    assert not plan["experience"]["models"] and not plan["project_results"]


def test_performance_explains_last_verified_choice_in_both_languages(project):
    from modai.core.project_history import performance
    from modai.orchestration.scheduler import ResourceSnapshot

    clean_run(project, model_plan=dict(
        category="repair", selection="verified_experience",
        experience={"scope":"directory","selected":"a"}))
    assert any("Last verified selection · a · directory" in row for row in
               performance(project, orchestrator.RUNS, ResourceSnapshot(), "en"))
    assert any("Son proje deneyimi seçimi · a · klasör" in row for row in
               performance(project, orchestrator.RUNS, ResourceSnapshot(), "tr"))
