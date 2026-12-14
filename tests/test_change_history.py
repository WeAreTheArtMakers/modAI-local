"""Replay observed regressions only against the protected, current checkout."""

import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from modai.core.harness import CodingHarness
from modai.orchestration.durable import git
from modai.quality.change_history import ChangeHistory, DAY, rank_score
from modai.quality.independent import snapshot
from modai.quality.project import CheckResult

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX advisory locking")
TEST = "tests/test_cost.py::TestCart::test_total"
OTHER = "tests/test_cost.py::test_unused"
INITIAL = """class A:
    def total(self): return 1
class B:
    def total(self): return 2
"""


@pytest.fixture
def cart(tmp_path, monkeypatch):
    root = (tmp_path / "checkout").resolve()
    (root / "tests").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for key in ("MODAI_TEST_LEARNING", "PYTEST_ADDOPTS", "MODAI_REVIEW_MAX_TESTS"):
        monkeypatch.delenv(key, raising=False)
    (root / "price.py").write_text(INITIAL)
    (root / "tests/test_cost.py").write_text("""import pytest
from price import A
class TestCart:
    @pytest.mark.parametrize("amount",[1,2])
    def test_total(self,amount):
        assert getattr(A(), "total")() == 1
def test_unused(): pass
""")
    (root / "pytest.ini").write_text("[pytest]\n")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "one")
    (root / "price.py").write_text(INITIAL.replace("return 1", "return 9"))
    return root


def history(root, profile="guarded", project=None):
    return ChangeHistory(project or root, root, snapshot(root, profile), ["price.py"], profile)


def failure(node=TEST, code=1):
    return CheckResult(
        "pytest",
        "FAIL",
        [f"FAILED {node}[arbitrary input] - AssertionError\n1 failed in 0.02s"],
        {"exit_code": code},
    )


def test_parameter_groups_and_repeated_checks_are_one_observation(cart):
    h = history(cart)
    assert h.remember([failure(), failure()]) == 1
    assert history(cart).remember([failure()]) == 0
    row = history(cart).ranked()[0]
    assert row["node"] == TEST and row["changes"] == 1
    assert history(cart).ranked([TEST]) == []
    text = h.path.read_text()
    for marker in ("price.py", "TestCart", "test_total", "arbitrary", "AssertionError", "return 9"):
        assert marker not in text
    assert h.path.stat().st_mode & 0o077 == 0


def test_scope_class_test_config_and_profile(cart):
    history(cart).remember([failure()])
    assert not history(cart, "legacy").ranked()
    assert not history(cart, project=cart.parent).ranked()
    (cart / "price.py").write_text(INITIAL.replace("return 2", "return 9"))
    assert not history(cart).ranked()
    (cart / "price.py").write_text(INITIAL.replace("return 1", "return 3"))
    assert history(cart).ranked()
    (cart / "pytest.ini").write_text("[pytest]\naddopts = -ra\n")
    assert not history(cart).ranked()
    (cart / "pytest.ini").write_text("[pytest]\n")
    with (cart / "tests/test_cost.py").open("a") as f:
        f.write("# changed\n")
    assert not history(cart).ranked()


def test_history_is_advisory_and_ages_out(cart, monkeypatch):
    h = history(cart)
    h.remember([failure(), failure(OTHER)])
    (cart / "price.py").write_text(INITIAL.replace("return 1", "return 4"))
    h = history(cart)
    observed = h.remember([failure(OTHER)])
    assert observed == 1
    assert [r["node"] for r in h.ranked()] == [OTHER, TEST]
    assert rank_score([(0, 1), (7, 2)]) == 1.25
    import time

    future = time.time() + 31 * DAY
    monkeypatch.setattr(time, "time", lambda: future)
    assert history(cart).ranked() == []


def test_unchanged_and_invalid_evidence_is_ignored(cart, monkeypatch):
    h = history(cart)
    assert (
        h.remember(
            [
                failure("tests/test_cost.py::test_fake"),
                failure(code=5),
                failure(code=2),
                failure("../outside.py::test_name"),
                failure(code=-9),
            ]
        )
        == 0
    )
    assert not h.path.exists()
    h.remember([failure()])
    monkeypatch.setenv("MODAI_TEST_LEARNING", "0")
    assert not history(cart).ranked()
    assert not history(cart).remember([failure(OTHER)])
    monkeypatch.delenv("MODAI_TEST_LEARNING")
    h.path.write_text("invalid")
    assert not history(cart).ranked()
    h.path.write_text(json.dumps([["--collect-only"] * 6]))
    assert not history(cart).ranked()
    h.path.unlink()
    h.path.symlink_to(cart / "price.py")
    assert not h.remember([failure(OTHER)]) and not h.ranked()
    assert (cart / "price.py").read_text().startswith("class A")


def test_failed_candidate_survives_new_agent_success_does_not_skip_suite(cart, tmp_path):
    def run(i):
        harness = CodingHarness(
            runtime=Mock(),
            workspace=cart,
            run_dir=tmp_path / f"run-{i}",
            task="Fix price.py",
            allow_project_commands=True,
        )
        harness.review_project = cart
        harness.coding_tools.protected = snapshot(cart, "guarded")
        harness.coding_tools.mutated_paths.add("price.py")
        return harness._verify()

    assert run(1).verdict == "FAIL"
    assert history(cart).ranked()[0]["node"] == TEST
    (cart / "price.py").write_text(INITIAL.replace("return 1", "return 0 + 1"))
    report = run(2)
    assert report.verdict == "PASS"
    checks = {check.name: check for check in report.checks}
    assert checks["pytest_impact"].details["change_history"][0]["node"] == TEST
    assert checks["pytest"].verdict == "PASS" and checks["pytest"].details["argv"][-1] == "-q"
    assert "3 passed" in checks["pytest"].details["output"]


def test_scheduler_preserves_every_group_and_breaks_ties_by_duration():
    from collections import OrderedDict
    from modai.quality.worker_controller import order_files, digest

    queue = OrderedDict(
        (f"{name}.py", [n for n in range(3)]) for name in ("fast", "slow", "recent", "repeat")
    )
    original = dict(queue)
    order_files(
        queue,
        {digest("slow.py"): 60, digest("fast.py"): 1},
        {digest("recent.py"): 0.9, digest("repeat.py"): 1.5, digest("missing.py"): 100},
    )
    assert list(queue) == ["repeat.py", "recent.py", "slow.py", "fast.py"]
    assert dict(queue) == original


def test_delivery_failure_teaches_next_clean_run(cart, monkeypatch, tmp_path):
    from modai.orchestration.durable import isolated_copy, build_patch
    from modai.quality.delivery import replay

    (cart / "price.py").write_text(INITIAL)
    for i in range(7):
        (cart / f"test_mod_{i}.py").write_text("def test_control(): pass\n")
    git(cart, "add", ".")
    git(cart, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "more tests")
    monkeypatch.setattr("modai.quality.delivery.delivery_workers", lambda *_: (2, "loadfile"))
    for key in ("PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT", "MODAI_DELIVERY_ISOLATION"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "120")

    def deliver(value):
        state = dict(
            task="Fix price.py",
            isolated=True,
            auto_mode=True,
            status="completed",
            verification=dict(verdict="PASS"),
            changed_paths=["price.py"],
            test_baseline=snapshot(cart, "guarded"),
        )
        target = isolated_copy(cart, tmp_path / value, state)
        (target / "price.py").write_text(INITIAL.replace("return 1", "return " + value))
        patch = build_patch(target, state, "guarded")
        return replay(cart, patch, state, "guarded", trusted=True)

    failed = deliver("55")
    assert failed["verdict"] == "FAIL" and failed.get("learned_associations") == 1, failed
    good = deliver("0 + 1")
    assert good["verdict"] == "PASS", good
    assert good["change_history"][0]["node"] == TEST
    assert good["distribution"]["collected"] == 10
    assert good["pytest_counts"] == {"passed": 10}
    assert not git(cart, "status", "--porcelain")
