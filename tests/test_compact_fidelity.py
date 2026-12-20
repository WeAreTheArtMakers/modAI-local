"""No Metal or weights required. The release report covers the separate native tests."""
from io import BytesIO
import hashlib
import json
from pathlib import Path
import struct
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modai.core import compact_search
from modai.core.compact_create import validate
from modai.core.neural_memory import compact_scope, compact_history
from modai.models import compact, fidelity
from modai.models.base import ModelResponse
from modai.models.magnitude import StrataClient
from modai.models.readiness import check
from modai.orchestration.durable import git
from modai.orchestration.governor import MemoryGovernor
from modai.orchestration.scheduler import InferencePaused, ResourceSnapshot


def snapshot():
    return ResourceSnapshot(free_percent=35, swapout_pages_per_second=0, thermal="nominal")


def test_full_logits_even_when_winner_does_not_change(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(struct.pack("<fff", 1., 2., 0.))
    b.write_bytes(a.read_bytes())
    assert fidelity.compare_rows(a, b, 1, 3)["passed"]
    b.write_bytes(struct.pack("<fff", 1., 2., .3))
    d = fidelity.compare_rows(a, b, 1, 3)
    assert not d["passed"] and d["rows"][0]["top1"] == [1, 1]
    assert d["rows"][0]["max_abs"] == pytest.approx(.3)
    for raw in [a.read_bytes()[:-1], a.read_bytes() + b"x", struct.pack("<fff", 0., 2., float("nan"))]:
        b.write_bytes(raw)
        with pytest.raises(ValueError):
            fidelity.compare_rows(a, b, 1, 3)


def test_comparison_checks_receipts(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for root in (a, b):
        root.mkdir()
        (root / "requests.txt").write_text("1,2\n")
        (root / "record.json").write_text(json.dumps(dict(exit=0, input_sha256="wrong")))
    with pytest.raises(ValueError, match="receipt"):
        fidelity.compare_dumps(a, b)
    (a / "requests.txt").write_text("3,2\n")
    with pytest.raises(ValueError, match="identical"):
        fidelity.compare_dumps(a, b)


@pytest.mark.parametrize("end,match", [(248044, True), (248046, False), (10, False)])
def test_replay_requires_exact_tokens_and_stop_id(monkeypatch, tmp_path, end, match):
    class Engine:
        lab = tmp_path
        control = pack = None
        active = threading.Event()
        process = None

        def start(self, _):
            self.process = SimpleNamespace(pid=getattr(self.process, "pid", 0) + 1)

        def _segment(self, action, ids, limit):
            if limit == 8:
                return [1, 2], dict(stop_id=248044)
            if action == "SAVE":
                self.store.transfer.write(b"state")
                return [1], dict(saved=True)
            assert action == "NEXT" and ids == [5, 6, 1]
            return [10 if end == 10 else 2], dict(stop_id=end, prefill_ms=0)

        def _reap(self):
            pass

        def _restore(self, count, digest):
            assert count == 2
            self.store.verify_restored(digest)
            self.receipt["restores"] += 1

        def close(self):
            self.store.close()

    monkeypatch.setattr(compact, "codec", lambda *a: [5, 6])
    monkeypatch.setattr("modai.models.window_store.identity", lambda *a: "x")
    monkeypatch.setattr("modai.orchestration.inference_guard.CallGuard.run", lambda self, f: f())
    result = fidelity.replay(Engine())
    assert result["passed"] == match and result["restores"] == 1


def test_length_receipt_discards_probe_but_fails_closed_for_writer():
    raw = b"T 10\nDONE 1 3 1.0 2.0 length\n"
    ids, metrics = compact.receive(BytesIO(raw), 3, 1, threading.Event(), quality_probe=True)
    assert ids == [] and metrics["incomplete"]
    for probe, limit in [(False, 1), (True, 2)]:
        with pytest.raises(InferencePaused):
            compact.receive(BytesIO(raw), 3, limit, threading.Event(), quality_probe=probe)


@pytest.mark.parametrize("mode,text,admitted", [
    ("strict", "result = 7", True), ("strict", "result = 7\nextra()", False),
    ("report", "I cannot", True), ("strict", "", False)])
def test_quality_admission(mode, text, admitted):
    client = StrataClient(compact.MODEL, 60)
    engine = client.compact = Mock(language=".py", quality=mode, governor=MemoryGovernor({}, snapshot))
    engine.active.is_set.return_value = False
    engine.generate.side_effect = [("OK", {}), (text, {})]
    record = {}
    try:
        if admitted:
            check(client, compact.MODEL, record, 60, probe=snapshot)
        else:
            with pytest.raises(InferencePaused, match="coding challenge"):
                check(client, compact.MODEL, record, 60, probe=snapshot)
        assert record["code_quality"]["passed"] == (text == "result = 7")
        assert not engine.quality_probe and engine.generate.call_count == 2
    finally:
        client.http.close()


def test_history_is_opt_in_and_requires_verified_delivery(tmp_path):
    scope = dict(workspace="p", task="t", base_commit="a", compact_create="x.py", test_baseline={"abc": "1"})
    key = compact_scope(scope, "build")
    assert key != compact_scope(scope, "other")
    for field in scope:
        assert key != compact_scope({**scope, field: "different"}, "build")
    for i, (learn, verdict, sc) in enumerate([(True, "PASS", key), (True, "FAIL", key),
                                             (True, "PASS", "other"), (False, "PASS", key)]):
        path = tmp_path / str(i)
        path.mkdir()
        trials = [dict(strategy="direct", result="passed"),
                  dict(strategy="concise", result="syntax", digest="a" * 64)]
        (path / "state.json").write_text(json.dumps(dict(status="completed", patch="p",
            delivery=dict(verdict=verdict), compact_experience=dict(learn=learn, scope=sc, trials=trials))))
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad/state.json").write_text("null")
    failed, verified, rejected = compact_history(tmp_path, tmp_path / "now", key)
    assert failed == {"concise": 2} and verified == {"direct": 1} and rejected == {"a" * 64}


def test_candidate_flags():
    from orchestrator import build_parser
    base = ["--model", compact.MODEL, "--auto-mode", "--mode", "solo", "--trust-project-commands",
            "--no-internet", "--allow-write", "--low-memory", "--strata-lab", "/lab",
            "--compact-create", "x.py", "--compact-learn", "write it"]
    parser = build_parser()
    extra = ["--compact-checkpoint", "/checkpoint", "--compact-candidates", "3"]
    for opts in [[], extra[:-1]+["4"], extra[:2], extra+["--no-project-memory"], extra[2:]]:
        with pytest.raises(ValueError):
            validate(parser.parse_args(base + opts))
    args = parser.parse_args(base + extra)
    validate(args)
    assert args.no_project_memory and args.compact_learn


def test_real_candidate_rejection_retry_and_delivery(tmp_path, monkeypatch):
    import orchestrator
    root = tmp_path.resolve()
    runs, repo = root / "runs", root / "repo"
    runs.mkdir()
    repo.mkdir()
    monkeypatch.setattr(Path, "home", lambda: root)
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(orchestrator, "mac_resource_snapshot", snapshot)
    monkeypatch.setattr(compact_search, "identity", lambda *a: "build")
    test = repo / "test_check.py"
    test.write_text("def test_value():\n    import demo\n    assert demo.value == 21\n")
    git(repo, "init", "-q")
    git(repo, "add", "test_check.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "checks")
    engine = Mock(process=None, governor=MemoryGovernor({}, snapshot))
    engine.store.path = root / "slot"
    engine.active.is_set.return_value = False
    engine.generate.side_effect = [("OK", {}), ("result = 7", {}), ("value =", {}),
                                   ("value = 20", {}), ("value = 21", {})]
    monkeypatch.setattr(compact, "CompactEngine", lambda *a: engine)
    exit_code = orchestrator.main(["--workspace", str(repo), "--auto-mode", "--allow-write", "--mode", "solo",
        "--model", compact.MODEL, "--low-memory", "--no-internet", "--compact-learn", "--trust-project-commands",
        "--strata-lab", "/test", "--compact-checkpoint", str(root / "store"), "--compact-candidates", "3",
        "--compact-quality", "strict", "--compact-create", "demo.py", "Create demo"])
    state = json.loads(next(runs.glob("*/state.json")).read_text())
    trials = state["compact_experience"]["trials"]
    assert [t["result"] for t in trials] == ["syntax", "tests", "passed"], state.get("final")
    assert "failed tests" in engine.generate.call_args.args[0][0]["content"]
    assert exit_code == 0 and state["delivery"]["verdict"] == "PASS"
    assert not (repo / "demo.py").exists()
    git(repo, "apply", "--check", state["patch"])


def test_duplicate_rejection_and_scoped_order(tmp_path, monkeypatch):
    from collections import Counter
    engine = SimpleNamespace(language=".py", store=SimpleNamespace(path=tmp_path / "window.bin"), event=Mock())
    state = dict(workspace="repo", base_commit="sha", test_baseline={"test": "hash"}, task="task",
                 compact_create="demo.py")
    monkeypatch.setattr(compact_search, "identity", lambda *a: "build")
    monkeypatch.setattr(compact_search, "compact_history", lambda *a: (
        Counter(direct=2), Counter(concise=1), {hashlib.sha256(b"value = 1\n").hexdigest()}))
    verify = Mock(return_value=("syntax", []))
    monkeypatch.setattr(compact_search, "evaluate", verify)
    search = compact_search.CandidateSearch(engine, state, tmp_path, 3, True, Mock())
    assert search.plan == ["concise", "feedback", "direct"]
    h = Mock(deadline=None, workspace=tmp_path, task="task", compact_create="demo.py", _model_calls=1)
    h.session.aborted = False
    h.session.pending.return_value = False
    h.runtime.generate.side_effect = [ModelResponse(content="value = 1"), ModelResponse(content="value = "),
                                      ModelResponse(content="value = ")]
    assert search.choose(h, [{"content": "test"}], 128) is None
    assert [t["result"] for t in state["compact_experience"]["trials"]] == ["duplicate", "syntax", "duplicate"]
    assert verify.call_count == 1 and not (tmp_path / "demo.py").exists()


@pytest.mark.parametrize("result", ["repetition", "limit", "format"])
def test_controlled_rejection_never_writes_and_missing_receipt_stops(monkeypatch, tmp_path, result):
    engine = SimpleNamespace(language=".py", store=SimpleNamespace(path=tmp_path / "window.bin"), event=Mock())
    state = dict(workspace="repo", base_commit="sha", test_baseline={"test": "hash"}, task="task",
                 compact_create="demo.py")
    monkeypatch.setattr(compact_search, "identity", lambda *a: "build")
    h = Mock(deadline=None, workspace=tmp_path, task="task", compact_create="demo.py", _model_calls=1)
    h.session.aborted = False
    h.session.pending.return_value = False

    def generate(*a, **kw):
        if engine.candidate == "direct":
            engine.candidate_error = result
            return ModelResponse(error_code="EMPTY_VISIBLE_MODEL_RESPONSE")
        raise InferencePaused("Missing stop receipt")

    h.runtime.generate.side_effect = generate
    search = compact_search.CandidateSearch(engine, state, tmp_path, 3, False, Mock())
    with pytest.raises(InferencePaused, match="Missing stop"):
        search.choose(h, [{"content": "test"}], 128)
    assert [t["result"] for t in state["compact_experience"]["trials"]] == [result]
    assert h.runtime.generate.call_count == 2 and not (tmp_path / "demo.py").exists()
    assert engine.candidate is None


def test_cancelled_or_untrusted_checks_never_run(tmp_path):
    harness = Mock(deadline=None, workspace=tmp_path, allow_project_commands=False)
    with pytest.raises(InferencePaused, match="trust"):
        compact_search.evaluate(harness, "")
    harness.allow_project_commands = True
    harness.session.aborted = True
    with pytest.raises(InferencePaused, match="cancelled"):
        compact_search.evaluate(harness, "")
    assert not list(tmp_path.iterdir())


def test_restored_prose_is_checked_before_another_token(monkeypatch):
    engine = compact.CompactEngine.__new__(compact.CompactEngine)
    engine.candidate = "concise"
    engine.scope = {}
    engine.control = engine.pack = None
    engine.receipt = {}
    engine.store = Mock()
    engine.store.load.return_value = (list(range(57)), b"image")
    engine._segment = Mock()
    engine._restore = Mock()
    monkeypatch.setattr("modai.models.window_store.identity", lambda *a: "key")
    preview = Mock(return_value="This request is about")
    monkeypatch.setattr(compact, "codec", preview)
    ids, metrics = engine._durable([1, 2], 256)
    assert not ids and metrics["rejected"] == "format" and metrics["resumed_tokens"] == 57
    assert preview.call_args.args[-1] == {"ids": list(range(8)), "preview": True}
    engine._restore.assert_called_once_with(58, b"image")
    engine._segment.assert_not_called()


def test_failed_candidate_cannot_change_test_baseline(tmp_path, monkeypatch):
    from modai.quality.project import VerificationReport, CheckResult
    root = tmp_path.resolve()
    repo = root / "repo"
    repo.mkdir()
    test_file = repo / "test_app.py"
    test_file.write_text("def test_works(): pass\n")
    git(repo, "init", "-q")
    git(repo, "add", "test_app.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "test")
    h = Mock(deadline=None, workspace=repo, task="test", compact_create="demo.py", privacy_profile="guarded")
    h.session.aborted = False
    h.session.pending.return_value = False
    h.coding_tools.protected = {test_file.name: hashlib.sha256(test_file.read_bytes()).hexdigest()}

    def bad(verifier, paths):
        (verifier.workspace / test_file.name).write_text("")
        return VerificationReport("PASS", [CheckResult("pytest", "PASS", details={"exit_code": 0})], 1, paths)
    monkeypatch.setattr(compact_search.ProjectVerifier, "verify", bad)
    with pytest.raises(InferencePaused, match="protected"):
        compact_search.evaluate(h, "value = 1")
    assert git(repo, "status", "--porcelain") == b""


def test_wrong_transport_is_never_advisory():
    engine = SimpleNamespace(language=".swift", quality="report")
    runtime = Mock()
    runtime.generate.return_value = ModelResponse(content="let result = 7", error_code="BROKEN")
    with pytest.raises(InferencePaused, match="receipt"):
        fidelity.code_check(engine, runtime)
    assert not engine.quality_probe


def test_cli_diagnostics_reject_mixed_jobs_before_start(monkeypatch, tmp_path):
    import orchestrator
    run = Mock(return_value={"passed": True})
    monkeypatch.setattr(fidelity, "run_diagnostic", run)
    args = ["--strata-lab", str(tmp_path), "--compact-replay"]
    assert orchestrator.main(args + ["--compact-parity", "/ref"]) != 0
    assert orchestrator.main(args + ["--auto-mode", "task"]) != 0
    run.assert_not_called()
    assert orchestrator.main(args) == 0
    run.return_value = {"passed": False}
    assert orchestrator.main(args) == 1


def test_distinct_reference_and_shared_resources_required(monkeypatch, tmp_path):
    fake = SimpleNamespace(binary=tmp_path / "a", control=None, pack=None)
    second = tmp_path / "ref"
    second.mkdir()
    probe = second / "window_probe"
    monkeypatch.setattr(compact, "CompactEngine", lambda *args: fake)
    monkeypatch.setattr(compact, "codec", lambda *args: [1, 2])
    fake.binary.write_bytes(b"same")
    probe.write_bytes(b"same")
    with pytest.raises(ValueError, match="distinct"):
        fidelity.run_diagnostic(tmp_path, probe)
    probe.write_bytes(b"new")
    with pytest.raises(ValueError, match="resources"):
        fidelity.run_diagnostic(tmp_path, probe)


def test_scoped_bad_prompt_skips_inference_but_changed_budget_can_retry(tmp_path, monkeypatch):
    engine = SimpleNamespace(language=".py", store=SimpleNamespace(path=tmp_path / "window.bin"), event=Mock())
    state = dict(workspace="repo", base_commit="sha", test_baseline={"test": "hash"}, task="task",
                 compact_create="demo.py")
    monkeypatch.setattr(compact_search, "identity", lambda *a: "build")
    first = tmp_path / "first"
    first.mkdir()
    h = Mock(deadline=None, workspace=tmp_path, task="task", compact_create="demo.py", _model_calls=1)
    h.session.aborted = False
    h.session.pending.return_value = False
    h.runtime.generate.side_effect = lambda *a, **kw: ModelResponse(content="# only a comment")
    original = [{"role": "user", "content": "write demo"}]
    search = compact_search.CandidateSearch(engine, state, first, 3, True, Mock())
    assert search.choose(h, original, 128) is None and h.runtime.generate.call_count == 3
    (first / "state.json").write_text(json.dumps(state))
    for limit, calls in [(128, 3), (64, 6)]:
        new = compact_search.CandidateSearch(engine, state, tmp_path / "new", 3, True, Mock())
        assert new.choose(h, original, limit) is None
        assert h.runtime.generate.call_count == calls


@pytest.mark.parametrize("prefix,reject", [
    ("I can’t confirm", True), ("I can't confirm", True), ("def example():", False),
    ("# The user wants", False), ("-- This request is", False), ("let start =", False)])
def test_early_prose_preserves_source_and_comments(monkeypatch, prefix, reject):
    engine = compact.CompactEngine.__new__(compact.CompactEngine)
    engine.control = engine.pack = None
    monkeypatch.setattr(compact, "codec", lambda *a: prefix)
    assert engine._prose([1] * 8) == reject
