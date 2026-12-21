import subprocess

import pytest

from modai.core import contribution as c
from modai.models.experience import ProjectExperience, delivery_cost, local_evidence


def test_staged_only_identity_and_idempotent_trailers(tmp_path):
    def git(*args):
        return c.git(tmp_path, *args).strip()
    git("init", "-q", "-b", "test-modai")
    git("config", "user.name", "Test")
    git("config", "user.email", "user@example.com")
    with pytest.raises(ValueError, match="staged"):
        c.commit(tmp_path, "test")
    (tmp_path / "mine").write_text("unrelated")
    (tmp_path / "a").write_text("stage me")
    git("add", "a")
    c.commit(tmp_path, "work\n\nCo-authored-by: Existing <prior@example.com>")
    assert git("log", "-1", "--format=%ae") == "user@example.com"
    message = git("log", "-1", "--format=%B")
    assert "prior@example.com" in message and message.count(c.EMAIL) == 1
    assert git("status", "--short") == "?? mine"
    assert git("ls-files") == "a" and c.branch(tmp_path) == "test-modai"
    git("add", "mine")
    c.commit(tmp_path, message)
    assert git("log", "-1", "--format=%B").count(c.EMAIL) == 1
    assert c.main(["push", "--remote", "other"], tmp_path) == 1
    assert not c.credited(tmp_path, f"Text {c.TRAILER}\n\nAn unrelated paragraph.")


def test_branded_pr_uses_explicit_target_no_extra_shell(monkeypatch, tmp_path):
    monkeypatch.setattr(c, "branch", lambda r: "demo")
    captured = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: captured.append((argv, kw)))
    assert c.main(["pr", "--repo", "owner/repo", "--title", "Example", "--body", c.BADGE], tmp_path) == 0
    argv, options = captured[0]
    assert "--draft" in argv and "--head" in argv and "owner/repo" in argv
    assert not options.get("shell") and options["input"] == c.BADGE
    assert c.pr_body("original").count(c.LOGO) == 1


def test_learning_keeps_missing_signals_unknown_and_tracks_route_misses():
    host = ["Darwin", "arm64", 10, 16 << 30]
    sample = dict(hardware=host, prediction=dict(active=True, routes=20, cache_hits=8))
    costs = delivery_cost(sample, host)
    assert local_evidence([(True, 1, costs)] * 2)["expert_miss_ratio"] == .6
    assert "expert_routes" not in delivery_cost(sample, None)
    sample["prediction"]["cache_hits"] = 30
    assert "expert_routes" not in delivery_cost(sample, host)
    assert local_evidence([(True, 1, costs), (True, 1, {})]) == {}


def test_learning_prefers_less_spiky_peer_only_at_equal_quality():
    host = ["Darwin", "arm64", 10, 16 << 30]
    scoring = ProjectExperience("fix orders.py", ["a", "z"], hardware=host)
    for model, rates in [("a", [0, 1000]), ("z", [550, 550])]:
        for peak in rates:
            scoring.observe(dict(model=model, isolated=True, auto_mode=True, status="completed",
                                 verification={"verdict":"PASS"}, delivery={"seconds":1}, elapsed_seconds=5,
                                 hardware=host, inference_guard={"sampled_peak_swap_pages_s":peak}), ["orders.py"])
    assert scoring.decision()["selected"] == "z"


def test_bounded_prefill_waits_for_three_stable_readings(monkeypatch):
    from modai.models import metal
    from modai.orchestration.scheduler import ResourceSnapshot
    monkeypatch.setattr(metal, "host_overload", lambda: False)
    monkeypatch.setattr(metal, "sample", lambda s: {"thermal": "nominal"})
    monkeypatch.setattr(metal, "idle_cpu", lambda: 70)
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (0, 0, 0))
    readings = iter([(29, 0), (33, 0), (33, 512), (33, 0), (33, 0), (33, 0)])
    clock = [0]

    def probe(**kwargs):
        free, rate = next(readings)
        return ResourceSnapshot(total_bytes=16 << 30, free_percent=free, swapout_pages_per_second=rate)

    def sleep(t):
        clock[0] += t

    assert metal.wait_for_room(
        10, size=2798 << 20, clock=lambda: clock[0], sleep=sleep, probe=probe,
        eco=True, continuous=True, bounded_prefill=True
    ) == 5
