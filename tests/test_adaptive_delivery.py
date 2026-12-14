"""Adaptive scheduling and isolated bytecode must not reuse a checkout verdict."""
import os
import subprocess
import sys

import pytest

from modai.orchestration import scheduler
from modai.quality.pytest_policy import delivery_workers, warm_pytest_runtime


@pytest.mark.skipif(os.name != "posix", reason="POSIX workers")
@pytest.mark.parametrize("gib,free,load,expected", [
    (16, 40, 1, 3), (32, 35, 2, 4), (8, 40, 0, 1), (16, 12, 0, 1),
    (16, 40, 25, 2), (16, 40, 45, 1), (16, None, 1, 1), (None, 40, 1, 1),
])
def test_adaptive_is_opt_in_and_bounded(tmp_path, monkeypatch, gib, free, load, expected):
    for key in ("PYTEST_XDIST_WORKER", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "MODAI_DELIVERY_WORKERS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 10)
    monkeypatch.setattr(os, "getloadavg", lambda: (load, 0, 0))
    machine = scheduler.ResourceSnapshot(total_bytes=gib and gib * 1024**3, free_percent=free)
    monkeypatch.setattr(scheduler, "mac_resource_snapshot", lambda *, sample_swap: machine)
    (tmp_path / "pytest.ini").write_text("[modai]\ndelivery_workers = adaptive\n", encoding="utf-8")
    baseline = {"pytest.ini": "protected"}
    assert delivery_workers(tmp_path, {})[0] == 1
    assert delivery_workers(tmp_path, baseline)[0] == expected
    with monkeypatch.context() as busy:
        busy.setattr(scheduler, "mac_resource_snapshot", lambda *, sample_swap:
                     scheduler.ResourceSnapshot(16 * 1024**3, 40, swapout_pages_per_second=1024))
        assert delivery_workers(tmp_path, baseline) == (1, "system pressure")
    monkeypatch.setenv("MODAI_DELIVERY_WORKERS", "1")
    assert delivery_workers(tmp_path, baseline)[0] == 1
    monkeypatch.setenv("MODAI_DELIVERY_WORKERS", "adaptive")
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw2")
    assert delivery_workers(tmp_path, baseline)[0] == 1


def test_warm_cache_has_checked_hashes_and_never_imports_checkout(tmp_path, monkeypatch):
    project = tmp_path / "checkout"
    project.mkdir()
    (project / "pytest.py").write_text("raise RuntimeError('unexpected import')", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(project))
    monkeypatch.chdir(project)
    prefix = tmp_path / "runtime"
    assert warm_pytest_runtime(prefix)
    compiled = list(prefix.rglob("*.pyc"))
    assert compiled and all(int.from_bytes(path.read_bytes()[4:8], 'little') == 3 for path in compiled)
    assert not warm_pytest_runtime(prefix)  # No reuse between deliveries.
    assert not any("checkout" in path.relative_to(prefix).parts for path in compiled)
    file = project / "subject.py"
    file.write_text("value = 1\n", encoding="utf-8")
    stamp = file.stat().st_mtime
    subprocess.run([sys.executable, "-c", "import subject"], cwd=project, check=True,
                   env={k: v for k, v in os.environ.items() if k not in
                        ("PYTHONPYCACHEPREFIX", "PYTHONDONTWRITEBYTECODE")})
    assert list((project / "__pycache__").glob("subject.*.pyc"))
    file.write_text("value = 2\n", encoding="utf-8")
    os.utime(file, (stamp, stamp))
    subprocess.run([sys.executable, "-B", "-X", f"pycache_prefix={prefix}", "-c",
                    "import subject; assert subject.value == 2"], cwd=project, check=True)
    assert set(prefix.rglob("*.pyc")) == set(compiled)


def test_cache_failure_falls_back_to_cold_imports(tmp_path, monkeypatch):
    from modai.tools.coding import CodingTools
    from modai.tools.policy import Capabilities, ToolPolicy

    monkeypatch.setattr("modai.quality.pytest_policy.warm_pytest_runtime", lambda path: False)
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k absent")
    (tmp_path / "test_cold.py").write_text(
        "import sys\ndef test_ran():\n    assert sys.dont_write_bytecode and sys.pycache_prefix.endswith('.cold')\n",
        encoding="utf-8")
    runner = CodingTools(tmp_path, ToolPolicy(Capabilities()), tmp_path / "logs")
    result = runner.bash([sys.executable, "-m", "pytest", "-q", "-n", "2", "--dist=loadfile",
                          "--max-worker-restart=0"], timeout=45, clean_env=True)
    assert result["exit_code"] == 0 and "1 passed" in result["output"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file locks")
def test_adaptive_slot_has_a_deadline_and_releases_on_interruption(tmp_path, monkeypatch):
    from pathlib import Path
    import time
    from modai.quality.pytest_policy import delivery_slot

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("MODAI_DELIVERY_WORKERS", "adaptive")
    with pytest.raises(InterruptedError):
        with delivery_slot(tmp_path, {}, None):
            with pytest.raises(ValueError, match="waiting for"):
                with delivery_slot(tmp_path, {}, time.monotonic() + 0.05):
                    pytest.fail("two adaptive controllers ran concurrently")
            with monkeypatch.context() as nested:
                nested.setenv("PYTEST_XDIST_WORKER", "gw0")
                with delivery_slot(tmp_path, {}, time.monotonic() + 0.2):
                    pass
            raise InterruptedError()
    with delivery_slot(tmp_path, {}, time.monotonic() + 0.5):
        pass


@pytest.mark.parametrize("large,clean,warmed", [(True, True, True), (False, True, False), (True, False, False)])
def test_only_large_clean_serial_suites_share_checked_imports(tmp_path, monkeypatch, large, clean, warmed):
    from modai.tools.coding import CodingTools
    from modai.tools.policy import Capabilities, ToolPolicy

    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    root = tmp_path / "project"
    root.mkdir()
    (root / "test_parent.py").write_text(
        'import subprocess, sys\n'
        'def test_child():\n'
        '    assert sys.dont_write_bytecode\n'
        '    subprocess.run([sys.executable, "-c", "import sys; assert sys.dont_write_bytecode; '
        'import subject; assert subject.value == 3"], check=True)\n', encoding="utf-8")
    (root / "subject.py").write_text("value = 3\n", encoding="utf-8")
    runner = CodingTools(root, ToolPolicy(Capabilities()), tmp_path / "logs")
    runner.warm_large_suite = large
    result = runner.bash([sys.executable, "-m", "pytest", "-q"], timeout=45, clean_env=clean)
    assert result["exit_code"] == 0 and "1 passed" in result["output"]
    assert runner.pytest_runtime == ("checked_hash" if warmed else "cold")
    assert not list((tmp_path / "logs").rglob("subject.*.pyc"))
