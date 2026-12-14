"""Exercise actual worker processes and fail closed on missing evidence."""

import os
import json
from pathlib import Path

import pytest

from modai.orchestration.durable import build_patch, git, isolated_copy
from modai.quality import delivery
from modai.quality.independent import snapshot
from modai.quality.worker_controller import Ledger
from modai.quality.worker_pool import estimates, digest


@pytest.fixture
def many_files(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(delivery, "delivery_workers", lambda *_: (2, "loadfile"))
    for key in ("PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT", "MODAI_DELIVERY_ISOLATION"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MODAI_PYTEST_TIMEOUT", "90")
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k nothing")
    project = tmp_path.resolve() / "a source tree"
    project.mkdir()
    git(project, "init", "-q")
    (project / "total.py").write_text("result = 1\n")
    for i in range(8):
        (project / f"test_{i}.py").write_text("""
import os
from pathlib import Path
import total
def test_correct():
    assert total.result == 2
    assert Path(total.__file__).parent == Path.cwd()
    assert Path.cwd().parent.name.startswith("process-")
    # A shared checkout would mix the two worker identifiers.
    stamp = Path("marker")
    if not stamp.exists():
        stamp.write_text(os.environ["PYTEST_XDIST_WORKER"])
    assert stamp.read_text() == os.environ["PYTEST_XDIST_WORKER"]
""")
    git(project, "add", ".")
    git(project, "-c", "user.name=Tests", "-c", "user.email=t@example.org", "commit", "-qm", "base")

    def execute(extra=""):
        if extra:
            with (project / "test_7.py").open("a") as f:
                f.write(extra)
            git(project, "add", "test_7.py")
            git(
                project, "-c", "user.name=Tests", "-c", "user.email=t@example.org", "commit", "-qm", "extra"
            )
        state = dict(
            task="fix total.py",
            isolated=True,
            auto_mode=True,
            status="completed",
            changed_paths=["total.py"],
            verification=dict(verdict="PASS"),
            test_baseline=snapshot(project, "guarded"),
        )
        root = isolated_copy(project, tmp_path / str(len(list(tmp_path.iterdir()))), state)
        (root / "total.py").write_text("result = 2\n")
        patch = build_patch(root, state, "guarded")
        report = delivery.replay(project, patch, state, "guarded", trusted=True)
        assert not git(project, "status", "--porcelain")
        return report

    return execute


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups")
def test_separate_checkouts_read_only_timing_history_and_no_result_cache(many_files):
    report = many_files()
    assert report["verdict"] == "PASS", report
    assert report["module_timings_saved"] and report["learned_files"] == 0
    proof = report["distribution"]
    assert proof["complete"] and proof["collected"] == 8
    assert len(proof["workers"]) == 2 and sum(w["tests"] for w in proof["workers"]) == 8
    assert all(w["tests"] for w in proof["workers"])
    again = many_files()
    assert again["learned_files"] == 8
    assert again["distribution"]["manifest"] == proof["manifest"]
    assert again["pytest_counts"] == {"passed": 8}
    failed = many_files("\ndef test_regression(): assert False\n")
    assert failed["verdict"] == "FAIL" and failed["learned_files"] == 7
    assert not failed.get("module_timings_saved")


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups")
@pytest.mark.parametrize(
    "extra",
    [
        '\ndef test_write(): Path("total.py").write_text("result = 99")\n',
        '\nif os.getenv("PYTEST_XDIST_WORKER") == "gw0":\n    def test_only_here(): pass\n',
        "\ndef test_crash(): os._exit(1)\n",
    ],
)
def test_mutation_different_collections_and_crashes_block_delivery(many_files, extra):
    result = many_files(extra)
    assert result["verdict"] == "FAIL" and not result.get("module_timings_saved")


def test_manifest_rejects_duplicate_or_missing_case():
    ledger = Ledger(["/a", "/b"], {})
    ledger.started = dict(a="/a", b="/b")
    ledger.collected = dict(a=("x", "y"), b=("x", "y"))
    for phase in ("setup", "call", "teardown"):
        ledger.phases[phase].update(["x", "y"])
    assert ledger.summary()["complete"]
    ledger.phases["call"].update(["x"])
    assert not ledger.summary()["complete"]
    ledger.phases["call"].clear()
    assert not ledger.summary()["complete"]


def test_invalid_or_stale_duration_cannot_control_selection(tmp_path):
    file = tmp_path / "times"
    key = digest("test.py")
    for sample in ("bad", "null", json.dumps({key: ["old", 2]}), json.dumps({key: ["new", -1]})):
        file.write_text(sample)
        assert estimates(file, {"test.py": "new"}) == {}


def test_rejects_inconsistent_or_untrusted_report():
    from modai.quality.worker_pool import valid_proof

    proof = dict(
        complete=True,
        collected=2,
        manifest=digest("ids"),
        workers=[dict(tests=1, seconds=0.3), dict(tests=1, seconds=1)],
        modules={digest("file"): 1.3},
    )
    assert valid_proof(proof, 2)
    for bad in (
        None,
        [],
        dict(proof, extra="bad"),
        dict(proof, complete=False),
        dict(proof, collected=1),
        dict(proof, manifest="bad"),
        dict(proof, modules={"bad": 12}),
        dict(proof, workers=[dict(tests=True, seconds=0), dict(tests=1, seconds=0)]),
        dict(proof, workers=[dict(tests=1, seconds=float("nan"))] * 2),
    ):
        assert not valid_proof(bad, 2)


def test_not_enough_disk_for_private_copies(tmp_path, monkeypatch):
    from modai.quality import worker_pool
    from types import SimpleNamespace

    (tmp_path / "file").write_bytes(b"x")
    monkeypatch.setattr(
        worker_pool.shutil, "disk_usage", lambda _: SimpleNamespace(free=256 * 1024**2 + 8192)
    )
    assert not worker_pool.have_space(tmp_path, 3)
