"""Regression checks for the optional 6.25 sequential lab."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modai.core import compact_orchestra as orchestra
from modai.core.neural_memory import compact_history
from modai.models import compact_oracle as oracle
from modai.models.base import ModelResponse
from modai.models.execution import Progress, fingerprint
from modai.orchestration.scheduler import InferencePaused


def test_independent_tolerance_and_winner(tmp_path):
    a, b = tmp_path / "cpu", tmp_path / "metal"
    a.write_bytes(struct.pack("<ff", 1, 1.00001))
    for left, right, expected in [(1, 1.000011, True), (1.00001, 1, False), (0.9, 1.00001, False)]:
        b.write_bytes(struct.pack("<ff", left, right))
        assert oracle.agreement(a, b, count=1, width=2)["passed"] is expected
    for bad in (b"", a.read_bytes() + b"\0", struct.pack("<ff", float("nan"), 1)):
        b.write_bytes(bad)
        with pytest.raises(ValueError):
            oracle.agreement(a, b, count=1, width=2)


@pytest.mark.parametrize("fault", [None, "model", "same_engine", "inputs", "sha", "nonfile", "truncated", "metadata"])
def test_external_rows_require_a_distinct_source_and_exact_inputs(tmp_path, monkeypatch, fault):
    monkeypatch.setattr(oracle, "VOCAB", 2)
    blob = tmp_path / "logits.f32"
    blob.write_bytes(b"X"*24)
    meta = dict(model="Qwen4-35B-A3B", input_sha256=sha256(b"abc").hexdigest(),
                logits_sha256=oracle.digest(blob), engine_sha256="c"*64)
    if fault == "model":
        meta["model"] = "other"
    if fault == "same_engine":
        meta["engine_sha256"] = "d"*64
    if fault == "inputs":
        meta["input_sha256"] = "2"*64
    if fault == "sha":
        blob.write_bytes(b"Y"*24)
    if fault == "truncated":
        blob.write_bytes(b"X"*23)
    if fault == "nonfile":
        blob.rename(tmp_path / "other")
        blob.symlink_to(tmp_path / "other")
    (tmp_path / "record.json").write_text(json.dumps([] if fault == "metadata" else meta))
    if fault:
        with pytest.raises(ValueError):
            oracle.reference(tmp_path, b"abc", "d"*64)
    else:
        assert oracle.reference(tmp_path, b"abc", "d"*64)[0] == blob


def test_export_is_exclusive_and_only_synthetic(tmp_path, monkeypatch):
    monkeypatch.setattr(oracle, "fixed_inputs", lambda _: [[1, 2], [3, 4], [5, 6]])
    out = tmp_path / "inputs"
    proof = oracle.export_inputs(None, out)
    assert out.read_bytes() == b"1,2\n3,4\n5,6\n" and proof["input_sha256"] == oracle.digest(out)
    with pytest.raises(FileExistsError):
        oracle.export_inputs(None, out)
    with pytest.raises(ValueError):
        oracle.export_inputs(None, "relative")


def test_cli_rejects_combined_diagnostics():
    import orchestrator
    base = ["--strata-lab", "/lab", "--compact-independent"]
    for extra in (["--internet"], ["--compact-grammar"], ["--compact-parity", "ref"],
                  ["--compact-export-inputs", "/tmp/test"], ["--allow-write"]):
        assert orchestrator.main(base + extra)
    assert orchestrator.main(["--compact-reference-rows", "/tmp"])
    assert orchestrator.main(["--compact-orchestra", "relative"])


def test_reference_input_layout():
    from modai.models.projection import hidden_rows
    raw = struct.pack("<I32fI32e", 4, *([1]*32), 2, *([2]*32))
    vectors = hidden_rows(BytesIO(raw), 2, 32)
    assert vectors == [(1.,)*32, (2.,)*32]
    for bad in [raw[:-1], raw+b"0", bytes(len(raw)), raw[:4]+struct.pack("<f", float("inf"))+raw[8:]]:
        with pytest.raises(ValueError):
            hidden_rows(BytesIO(bad), 2, 32)


@pytest.mark.parametrize("period", [1, 2, 3, 5, 8, 13, 32])
def test_progress_stops_short_and_long_cycles_after_resume(period):
    ids = list(range(period)) * 12
    s = Progress("task", ".py", set())
    s.reset(ids[:4])
    for index, token in enumerate(ids[4:], 4):
        result = s.observe(token, "test")
        if result:
            break
    assert result == "cycle" and index < max(12, period * 3)
    assert s.signature == fingerprint(ids[index-7:index+1])


@pytest.mark.parametrize("suffix,expected", [
    ("", "echo"), ('return "', None), ("-- ", None)])
def test_repeated_task_does_not_reject_quoted_text(suffix, expected):
    task = "Please create an example local program for converting units"
    p = Progress(task, ".applescript", set())
    p.reset(list(range(8)))
    assert p.observe(9, suffix+task) == expected


def test_history_only_learns_local_stops_and_delivered_alternatives(tmp_path):
    previous = tmp_path / "prev"
    previous.mkdir()
    mark = fingerprint(range(8))
    for i, (scope, verdict, role, win, learn) in enumerate([
        ("current", "cycle", "", False, True), ("other", "passed", "", True, True),
        ("other", "passed", "gguf", True, True), ("other", "passed", "", False, True),
        ("other", "passed", "", True, False), ("other", "cycle", "", False, True),
    ]):
        d = tmp_path / str(i)
        d.mkdir()
        trial = dict(strategy="concise", result=verdict, signature=mark, prompt_sha256="e"*64)
        data = dict(status="completed", patch="yes", compact_writer=role, delivery=dict(verdict="PASS" if win else "FAIL"),
                    compact_experience=dict(scope=scope, learn=learn, trials=[trial], project_key="family"))
        (d / "state.json").write_text(json.dumps(data))
    traces, prior, declined = set(), Counter(), {}
    failures, wins, _ = compact_history(tmp_path, previous, "current", declined, traces, "family", prior)
    assert failures == {"concise": 1} and not wins and prior == {"concise": 1}
    assert traces == {mark} and declined == {"e"*64: "cycle"}
    p = Progress("task", ".py", traces)
    p.reset(list(range(7)))
    assert p.observe(7, "x") == "known_failure"


@pytest.mark.parametrize("answer", [
    ModelResponse(content='{"source":"x","source":"y"}'),
    ModelResponse(content='{"source":"x","note":"y"}'),
    ModelResponse(content='{"source":"x"}', stop_reason="length"),
    ModelResponse(content='{"source":"x"}', truncated=True),
    ModelResponse(content='{"source":"x"}', thinking="unfinished"),
    ModelResponse(content='{"source":"x"}', tool_calls=[Mock()]),
    ModelResponse(content='{"source":"x"}', error_code="error"),
    ModelResponse(content='{"source":false}'),
    ModelResponse(content='{"lines":[]}'),
])
def test_invalid_secondary_answer_is_not_a_write(answer):
    assert orchestra.extract(answer, None) is None
    assert orchestra.extract(answer, "syntax") is None


def test_two_schemas_and_large_responses():
    assert orchestra.extract(ModelResponse(content='{"source":"def f(): pass"}'), None) == "def f(): pass"
    assert orchestra.extract(ModelResponse(content='{"lines":["x = 2","print(x)"]}'), "tests") == "x = 2\nprint(x)"
    for lines in (["a\nb"], [True], ["x"]*65, ["x"*2048]):
        assert orchestra.extract(ModelResponse(content=json.dumps({"lines": lines})), "format") is None


@pytest.mark.parametrize("learn,quality,verdict,mode,switch", [
    (True, False, "cycle", "report", True),
    (True, False, "duplicate", "report", True),
    (True, True, "cycle", "report", False),
    (True, False, "cycle", "strict", False),
    (False, False, "cycle", "report", False),
    (True, False, "passed", "report", False),
    (True, False, "unknown", "report", False),
])
def test_early_route_requires_quality_and_failure_evidence(learn, quality, verdict, mode, switch):
    s = SimpleNamespace(orchestra=True, handoff="gguf", history=dict(learn=learn, trials=[]),
                        state=dict(inference_readiness=dict(code_quality=dict(passed=quality, mode=mode))))
    assert not orchestra.switch_early(s)
    s.history["trials"].append(dict(result=verdict))
    assert orchestra.switch_early(s) == switch
    s.orchestra = False
    assert not orchestra.switch_early(s)


@pytest.mark.parametrize("case", ["repair", "repeat", "truncated", "changed", "cancelled", "deadline"])
def test_secondary_drafts_still_require_protected_evidence(case, monkeypatch, tmp_path):
    harness = Mock(task="Create demo", deadline=None, compact_create="demo.py", workspace=tmp_path, _model_calls=0)
    harness.session.aborted = case == "cancelled"
    harness.session.pending.return_value = False
    engine = Mock(language=".py")
    search = SimpleNamespace(engine=engine, rejected=set(), persist=Mock())
    scheduler, receipt = Mock(), {}
    second = "a" if case == "repeat" else "b"
    scheduler.generate.side_effect = [
        ModelResponse(content='{"source":"a"}', truncated=case == "truncated"),
        ModelResponse(content=json.dumps({"lines":[second]})),
    ]
    verify = Mock(side_effect=[("syntax", []), ("passed", [])])
    monkeypatch.setattr(orchestra, "evaluate", verify)
    intact = Mock()
    if case == "changed":
        intact.side_effect = [None, InferencePaused("inputs changed")]
    args = search, harness, scheduler, receipt, 256, time.monotonic() + (0 if case == "deadline" else 360), intact
    if case in ("changed", "cancelled", "deadline"):
        with pytest.raises(InferencePaused):
            orchestra.drafts(*args)
        verify.assert_not_called()
    else:
        answer = orchestra.drafts(*args)
        if case == "repair":
            assert answer.tool_calls[0].arguments == {"path": "demo.py", "content": "b\n"}
            assert receipt["status"] == "passed" and verify.call_count == 2
            assert "syntax" in scheduler.generate.call_args.args[0][0]["content"]
        elif case == "repeat":
            assert not answer and receipt["status"] == "duplicate" and verify.call_count == 1
        else:
            assert not answer and scheduler.generate.call_count == 1
            verify.assert_not_called()
    assert not (tmp_path / "demo.py").exists()


@pytest.mark.parametrize("other", ["matching", "changed", "strict", "pause", "partial", "missing", "other_writer"])
def test_avoid_a_reload_only_on_complete_history(other, tmp_path):
    root = tmp_path / "run"
    root.mkdir()
    trials = [dict(strategy=k, result="cycle", prompt_sha256="a"*64) for k in ("direct", "concise", "feedback")]
    if other == "partial":
        trials.pop()
    state = dict(status="needs_attention", inference_readiness=dict(
        status="paused" if other == "pause" else "ready",
        code_quality=dict(mode="strict" if other == "strict" else "report", passed=False)),
        compact_experience=dict(trials=trials, scope="two" if other == "changed" else "one", learn=True))
    if other == "missing":
        del state["inference_readiness"]
    (root / "state.json").write_text(json.dumps(state))
    routes = set()
    compact_history(tmp_path, tmp_path/"now", "one", routes=routes)
    search = SimpleNamespace(history=dict(learn=True), exhausted="exhausted" in routes,
                             orchestra=other != "other_writer", handoff="gguf")
    assert orchestra.reuse_failure(search) == (other == "matching")


@pytest.mark.parametrize("case", ["good", "other", "bad_hash", "outside", "symlink"])
def test_failing_contract_terms_only_from_protected_assertions(tmp_path, case):
    from modai.core.compact_contract import collect
    root = tmp_path / "repo"
    root.mkdir()
    code = b"""def test_title():
    reference = "do not copy this"
    assert text.count("item") == 2
    assert "valid text" in text and "other" not in text
    assert "more than three words in this" in text
    assert "arbitrary()" in text
    assert x == "answer"
"""
    path = root / "check.py"
    if case in ("outside", "symlink"):
        path = tmp_path / "check.py"
    path.write_bytes(code)
    if case == "symlink":
        (root / "check.py").symlink_to(path)
    name = "../check.py" if case == "outside" else "check.py"
    records = {name: "changed" if case == "bad_hash" else sha256(code).hexdigest()}
    matches = collect(root, records, {"other" if case == "other" else "test_title"})
    assert matches == ([("item", 2), ("valid text", None)] if case == "good" else [])


@pytest.mark.parametrize("kind,raw,line", [
    (".swift", b"demo.swift:2:7: error: private", 2),
    (".applescript", b"/private/path:2: error: syntax", 2),
    (".applescript", b"name:3:5: error: syntax", 2),
    (".applescript", b"name:155:160: error: syntax", None),
    (".py", b"private", None),
])
def test_only_verified_compiler_location_survives(kind, raw, line):
    from modai.core.compact_search import syntax_hint
    assert syntax_hint("aa\nother", kind, raw) == ({"line": line} if line else {})


def test_approval_does_not_transfer_to_another_writer():
    from modai.core.compact_create import validate
    import orchestrator
    parser = orchestrator.build_parser()
    for args in ([], ["--compact-learn"], ["--compact-quality", "report"],
                 ["--compact-learn", "--compact-quality", "strict"],
                 ["--compact-learn", "--compact-quality", "report", "--compact-handoff", "/extra.gguf"]):
        with pytest.raises(ValueError):
            validate(parser.parse_args(["--compact-orchestra", "/other.gguf", *args]))
