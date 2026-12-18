"""`modai --selftest`: the same code paths as real requests, in a throwaway folder, as a report card."""

from types import SimpleNamespace

from config import Settings
from modai import interactive, selftest
from runtime_context import get_workspace


class _UI:
    language = "en"

    def __init__(self):
        self.events = []

    @staticmethod
    def t(tr, en):
        return en

    def event(self, kind, message):
        self.events.append((kind, message))


def _agent(run_task):
    agent = SimpleNamespace(settings=Settings(model="lmstudio:qwen", internet_enabled=False), conversation="talk",
                            explicit_model=False, cloud_coder=None, _last_harness_status="completed")
    agent.run_task = run_task
    agent.list_runs = lambda limit=20, workspace=None: []
    return agent


def test_a_model_that_cannot_answer_stops_the_model_steps_and_says_what_to_do(monkeypatch, tmp_path):
    before = get_workspace()
    monkeypatch.setattr(interactive, "ask_local", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("connection refused")))
    agent = _agent(lambda *a, **k: None)
    report = selftest.run(agent, _UI(), report_dir=tmp_path)
    steps = {row["step"]: row["verdict"] for row in report["steps"]}
    assert steps == {"Who are you (no model)": "PASS", "Write guard": "PASS", "General question": "FAIL",
                     "Live facts": "SKIP"}
    assert any("check LM Studio with /connect" in line for line in report["advice"])
    assert get_workspace() == before and agent.conversation == "talk"
    assert len(list(tmp_path.glob("selftest-*.json"))) == 1


def test_a_task_that_leaves_no_file_is_a_failure_with_model_advice(monkeypatch, tmp_path):
    monkeypatch.setattr(interactive, "ask_local", lambda *a, **k: SimpleNamespace(content="A list is ordered.", truncated=False))
    monkeypatch.setattr(interactive, "ask_project", lambda *a, **k: (SimpleNamespace(content="A coffee shop site."), ["README.md"]))
    agent = _agent(lambda *a, **k: None)
    agent._last_harness_status = "needs_attention"
    report = selftest.run(agent, _UI())
    steps = {row["step"]: row for row in report["steps"]}
    assert steps["File task"]["verdict"] == "FAIL" and "needs_attention" in steps["File task"]["detail"]
    assert steps["Undo"]["verdict"] == "SKIP"
    assert any("not reliable for file tasks" in line for line in report["advice"])
    text = selftest.render(report, _UI())
    assert text.startswith("MODAI SELF-TEST · lmstudio:qwen") and "× File task" in text


def test_every_installed_model_is_tested_ranked_and_the_machine_restored(monkeypatch):
    from modai import selftest as module
    from modai.orchestration.scheduler import ResourceSnapshot
    GB = 1_000_000_000
    monkeypatch.setattr(interactive, "catalog", lambda agent: [
        {"model": "lmstudio:qwen2.5-coder-1.5b-instruct", "loaded": True, "size_bytes": 1.1 * GB, "context": 8192},
        {"model": "lmstudio:google/gemma-4-e2b", "loaded": False, "size_bytes": 5.9 * GB},
        {"model": "lmstudio:huge-70b", "loaded": False, "size_bytes": 40 * GB},
        {"model": "lmstudio:gemma-4-e4b-it-ultra-uncensored-heretic", "loaded": False, "size_bytes": 4 * GB},
        {"model": "lmstudio:text-embedding-nomic-embed-text-v1.5", "loaded": False, "size_bytes": 0.1 * GB}])
    monkeypatch.setattr(module, "_installed", lambda agent: [(row["model"], row["size_bytes"]) for row in interactive.catalog(agent)])
    monkeypatch.setattr(interactive, "memory_models", lambda agent: [("lmstudio:qwen2.5-coder-1.5b-instruct", 1.1 * GB)])
    unloaded = []
    monkeypatch.setattr(interactive, "unload_models", lambda agent, ui, names=None: unloaded.append(names) or [])
    monkeypatch.setattr("modai.models.residency.lms_binary", lambda: None)

    def fake_run(agent, ui, report_dir=None):
        fast = "gemma" in agent.settings.model
        return {"steps": [{"step": "File task", "key": "task", "verdict": "PASS" if fast else "FAIL", "seconds": 9.0},
                          {"step": "General question", "key": "chat", "verdict": "PASS", "seconds": 1.0}]}

    monkeypatch.setattr(module, "run", fake_run)
    agent = _agent(lambda *a, **k: None)
    agent.settings.model = "lmstudio:qwen2.5-coder-1.5b-instruct"
    chosen = []
    agent.select_model = lambda name: chosen.append(name) or setattr(agent.settings, "model", name)
    agent.resource_probe = lambda: ResourceSnapshot(total_bytes=16 * GB, free_percent=30)
    summary = module.run_all(agent, _UI())
    ranking = [(entry["model"], entry.get("score"), entry.get("skipped", "")[:24]) for entry in summary["ranking"]]
    assert [model for model, score, _ in ranking if score] == ["lmstudio:google/gemma-4-e2b",
                                                               "lmstudio:qwen2.5-coder-1.5b-instruct"]
    skipped = {model: reason for model, score, reason in ranking if not score}
    assert skipped["lmstudio:huge-70b"].startswith("does not fit in memory")
    assert skipped["lmstudio:gemma-4-e4b-it-ultra-uncensored-heretic"].startswith("its name marks safety")
    assert "lmstudio:text-embedding-nomic-embed-text-v1.5" not in dict((m, 1) for m, *_ in ranking)
    assert chosen[-1] == "lmstudio:qwen2.5-coder-1.5b-instruct" and agent.settings.model == chosen[-1]
    assert unloaded and unloaded[-1] is None
    text = module.render_all(summary, _UI())
    assert "1. lmstudio:google/gemma-4-e2b" in text
    assert text.rstrip().endswith("switch with /model lmstudio:google/gemma-4-e2b")
