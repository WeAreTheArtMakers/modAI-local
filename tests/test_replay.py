import pytest

from scripts.replay_lab import classify, parse_tests, prompt
from scripts.endurance import exercise


@pytest.mark.parametrize(
    "script",
    [
        "pytest tests/test_core.py; env",
        "python -m unittest -q ../../a",
        "sh setup.sh",
        "pytest --override-ini=bad tests/test_x.py",
        "tox -e malicious",
    ],
)
def test_does_not_execute_shell_or_untrusted_runner_flags(script):
    with pytest.raises(ValueError):
        parse_tests(script)


def test_lab_accepts_only_evidence_of_actual_execution(tmp_path):
    assert parse_tests("tox tests/test_a.py::test_add")[0] == "pytest"
    assert classify(1, "ModuleNotFoundError\n1 failed") == "blocked"
    assert classify(1, "    except ImportError:\n1 failed") == "fail"
    assert classify(1, "1 failed") == "fail"
    assert classify(0, "1 passed") == "pass"
    assert classify(0, "1 skipped") == "skipped"
    assert classify(0, "1 passed, 1 skipped") == "skipped"
    assert classify(0, "Ran 0 tests\nOK") == "blocked"
    (tmp_path / "bug_patch.txt").write_text(
        "--- a/a.py\n+++ b/a.py\n@@ -7,2 +7,2 @@\n def add():\n-    return 0\n+    return 99\n"
    )
    log = tmp_path / "log"
    log.write_text("AssertionError")
    item, data = prompt(tmp_path, log)
    assert item["line"] == 8 and ">>>     return 0" in data and "return 99" not in data


def test_endurance_has_different_inputs_and_failing_baselines():
    cases = [exercise(i) for i in range(48)]
    assert len(set(cases)) == 48
    assert len(set(code for code, _ in cases)) == 5


@pytest.mark.parametrize(
    "original,expected",
    [
        ("    return sum(data[:1])", "return sum(data)"),
        ("    path = job.destination()", "path = job.destination"),
        ("    if result is not None:", "if result is None:"),
        ("    for key in ('a', 'b', 'c'):", "for key in ('a', 'c'):"),
        ("    bad = lambda a, b: not check", "bad = lambda a, b: not check(a, b)"),
    ],
)
def test_structural_candidates_come_only_from_input(original, expected):
    from scripts.replay_lab import options_for

    options = options_for(original)
    assert expected in options
    assert len(options) <= 6
    assert original.strip() not in options


def test_supervisor_recovers_without_reusing_an_interrupted_trial(
    tmp_path, monkeypatch
):
    import json
    from types import SimpleNamespace
    from scripts import endurance

    model = "lmstudio:fixture"
    state = dict(
        started=endurance.now(),
        updated=endurance.now(),
        status="running",
        model=model,
        revision="abc",
        interval=60,
        duration_target=360,
        elapsed=230,
        trials=[dict(index=0, started=endurance.now(), passed=True)],
    )
    (tmp_path / "trial-001").mkdir()
    report = tmp_path / "report.json"
    report.write_text(json.dumps(state))
    ticks = [0]
    monkeypatch.setattr(
        endurance,
        "time",
        SimpleNamespace(
            monotonic=lambda: ticks[0],
            sleep=lambda delay: ticks.__setitem__(0, ticks[0] + delay),
        ),
    )
    monkeypatch.setattr(endurance, "git", lambda *args: b"abc")
    monkeypatch.setattr(endurance, "mac_resource_snapshot", lambda: None)
    monkeypatch.setattr(endurance, "sample", lambda _: {"thermal": "nominal"})
    calls = []

    def trial(app, folder, model, index, timeout):
        calls.append(index)
        return {"passed": True}

    def gone(pid, sig):
        assert sig == 0
        raise ProcessLookupError()

    monkeypatch.setattr(endurance, "trial", trial)
    monkeypatch.setattr(endurance, "os", SimpleNamespace(kill=gone))
    endurance.supervise(tmp_path, 98765, model)
    final = json.loads(report.read_text())
    assert calls == [2] and final["passed"] == 2
    assert final["trials"][1]["passed"] is False
    assert len(final["recoveries"]) == 1 and final["status"] == "finished"
    assert ticks[0] == 130 and final["elapsed"] == 360
    endurance.supervise(tmp_path, 98765, model)
    assert calls == [2]


def test_supervisor_respects_stop_file(tmp_path, monkeypatch):
    import json
    from scripts import endurance

    model = "lmstudio:fixture"
    (tmp_path / "stop-supervisor").touch()
    (tmp_path / "report.json").write_text(
        json.dumps(
            dict(model=model, interval=60, duration_target=360, status="running")
        )
    )
    monkeypatch.setattr(
        endurance, "run", lambda *a, **kw: pytest.fail("should not restart")
    )
    endurance.supervise(tmp_path, 12345, model)
