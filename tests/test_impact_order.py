"""Impact order can fail fast in the writer, never select a clean suite."""
from pathlib import Path
import sys

import pytest

from modai.orchestration.durable import git
from modai.quality.independent import snapshot
from modai.quality.impact import prioritize
from modai.quality.project import ProjectVerifier


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "project"
    root.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    git(root, "init", "-q")
    for path, text in {
        "numberset.py": "def count(xs): return len(xs)\ndef unused(): return 1\n",
        "report.py": "from numberset import count\ndef rows(xs): return count(xs)\n",
        "test_a.py": "from report import rows\ndef test_view(): assert rows([])==0\n",
        "test_b.py": ("from numberset import count, unused\n"
                      "def test_count(): assert count([])==0\ndef test_old(): assert unused()==1\n"),
        "test_else.py": "def test_other(): assert True\n",
    }.items():
        (root / path).write_text(text, encoding="utf-8")
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "fixture")
    (root / "numberset.py").write_text(
        "def count(xs): return len(xs) + 1\ndef unused(): return 1\n", encoding="utf-8")
    return root


def test_priority_is_symbol_sensitive_transitive_and_bounded(checkout):
    baseline = snapshot(checkout, "guarded")
    args = checkout, ["numberset.py"], baseline, "guarded"
    nodes = prioritize(*args)
    assert nodes == ["test_b.py::test_count", "test_a.py::test_view"]
    assert prioritize(*args, limit=1) == nodes[:1]
    assert prioritize(*args, exclude=nodes[:1]) == nodes[1:]
    del baseline["test_b.py"]
    assert prioritize(*args) == nodes[1:]
    assert not prioritize(checkout, ["numberset.py"], {}, "guarded")


@pytest.mark.parametrize("preflight", [0, 1, 4, 5, -9])
def test_priority_failure_skips_work_success_never_skips_full_suite(checkout, preflight):
    calls = []

    def execute(argv, timeout):
        calls.append(argv)
        return {"exit_code": preflight if "-x" in argv else 1, "output": "failing behavior"}

    verifier = ProjectVerifier(checkout, "Fix numberset.py", execute)
    priority = ["test_b.py::test_count"]
    result = verifier.verify(["numberset.py"], priority=priority)
    assert result.verdict == "FAIL"
    assert calls[0][-2:] == ["-x", *priority]
    if preflight in (1, -9):
        assert len(calls) == 1 and result.checks[-1].name == "pytest_impact"
    else:
        assert calls[1] == [sys.executable, "-m", "pytest", "-q"]
    calls.clear()
    verifier.full_suite = True
    assert verifier.verify(["numberset.py"], priority=priority, pytest_node=priority[0]).verdict == "FAIL"
    assert calls == [[sys.executable, "-m", "pytest", "-q"]]


def test_untrusted_review_skips_priority_commands(checkout):
    verifier = ProjectVerifier(checkout, "Fix numberset.py", lambda *args: pytest.fail("executed"),
                               allow_project_commands=False)
    assert verifier.verify(["numberset.py"], priority=["test_b.py::test_count"]).verdict == "FAIL"
