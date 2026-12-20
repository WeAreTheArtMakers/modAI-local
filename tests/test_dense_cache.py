"""Bounded, optional dense caching and the configuration actually sent to Strata."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts.compact.prepare import prepare

LAB = Path(__file__).resolve().parents[1] / "scripts" / "compact"


@pytest.mark.skipif(not shutil.which("c++"), reason="requires a C++ compiler")
def test_dense_cache_budget_and_read_through(tmp_path):
    flags = []
    if sys.platform == "darwin":
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        flags = ["-isystem", sdk + "/usr/include/c++/v1"]
    program = tmp_path / "dense"
    subprocess.run(["c++", "-std=c++17", *flags, "-I", LAB, Path(__file__).with_suffix(".cpp"),
                    "-o", program], check=True, timeout=60)
    subprocess.run([program], check=True, timeout=20)


@pytest.mark.parametrize("value", [True, -4, 3, 2049, 2052, 5.0, "", None])
def test_bad_budget_has_no_side_effects(tmp_path, value):
    with pytest.raises(ValueError, match="Dense cache"):
        prepare(tmp_path / "run", tmp_path, tmp_path, tmp_path, dense_cache_mib=value)
    assert not (tmp_path / "run").exists()


@pytest.mark.parametrize("limit", [None, 0, 64, 2048])
def test_cache_budget_reaches_staged_engine(tmp_path, limit):
    for rel in ("metal/compact/pack/tokenizer/tokenizer.json", "metal/compact/Compact.gguf",
                "Qwen4-35B-A3B-PLE-Q4.gguf", "Qwen4-35B-A3B-Compact.strata", "binary"):
        path = tmp_path / rel
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch()
    (tmp_path / "resources/kernels").mkdir(parents=True)
    opts = {} if limit is None else {"dense_cache_mib": limit}
    prepare(tmp_path / "run", tmp_path, tmp_path / "binary", tmp_path / "resources", port=18090, **opts)
    config = json.loads((tmp_path / "run/compact.json").read_text())
    assert config["port"] == 18090 and config["host"] == "127.0.0.1"
    assert config["env"]["MODAI_DENSE_STREAM"] == "1"
    assert config["env"]["MODAI_DENSE_CACHE_MIB"] == str(512 if limit is None else limit)


def test_local_read_report_ignores_incomplete_chunks(tmp_path, capsys):
    import orchestrator
    log = tmp_path / "native.log"
    dense = ("MODAI dense: bytes=90 max=80 hits=2 saved=10 reserved=8 peak=16 "
             "lost=1 dropped=3 failed=0\n")
    log.write_text("private prompt\n" + dense +
                   "MODAI timing: stage=prefill rows=25 ms=150.000 next=192\n" +
                   dense + "MODAI stream: cancelled by local server\n" +
                   dense + "MODAI timing: stage=decode rows=1 ms=100.700 next=128\n" +
                   dense + "MODAI timing: stage=decode rows=1 ms=100.700 next=128")
    args = ["--workspace", str(tmp_path), "--strata-cache-report", str(log)]
    assert orchestrator.main(args) == 0
    out = capsys.readouterr().out
    assert "private prompt" not in out
    assert json.loads(out) == dict(scope="completed dense blocks only", prefill_chunks=1, decode_steps=1,
                                  read_bytes=180, saved_bytes=20, hits=4, peak_reserved_bytes=16,
                                  lost=2, dropped=6, failed=0, cancellations=1, avoided_percent=10.0)
    assert orchestrator.main(args + ["--allow-write", "edit"]) == 1
    assert list(tmp_path.iterdir()) == [log]


def test_report_requires_a_bounded_regular_file(tmp_path):
    from modai.models.dense_report import summarize
    log = tmp_path / "log"
    log.write_text("MODAI dense: bytes=11 max=7\n")
    link = tmp_path / "link"
    link.symlink_to(log)
    for bad in (tmp_path, link, log):
        with pytest.raises(ValueError):
            summarize(bad)
    with log.open("wb") as f:
        f.truncate((64 << 20) + 1)
    with pytest.raises(ValueError):
        summarize(log)
