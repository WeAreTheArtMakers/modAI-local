"""Reproducible checks for route replay, verified memory and low-memory indexing."""

import hashlib
import json
from pathlib import Path
import struct
import subprocess
from types import SimpleNamespace as NS

import pytest

from modai.models import (
    expert_cache,
    expert_memory as memory,
    expert_trace as trace,
    gguf_info,
    llamacpp,
)


@pytest.mark.parametrize(
    "rows,limit,want,reason",
    [
        ([], 256, 128, "static_probe"),
        (
            [dict(pressure=False, verified=True, cache_mib=128, gain=0.02)],
            256,
            256,
            "replay_gain",
        ),
        (
            [dict(pressure=False, verified=True, cache_mib=128, gain=0.0199)],
            256,
            128,
            "static_probe",
        ),
        (
            [dict(pressure=False, verified=False, cache_mib=128, gain=0.1)],
            256,
            128,
            "static_probe",
        ),
        (
            [dict(pressure=False, verified=True, cache_mib=128, gain=0.1)],
            128,
            128,
            "host_limit",
        ),
        (
            [dict(pressure=False, verified=True, cache_mib=256)],
            1024,
            256,
            "confirmed_budget",
        ),
        (
            [dict(pressure=True, verified=False, cache_mib=128)],
            512,
            128,
            "recent_pressure",
        ),
    ],
)
def test_budget_never_crosses_host_and_only_grows_by_one_step(
    rows, limit, want, reason
):
    assert memory.budget(dict(selected_mib=128, ceiling_mib=limit), rows) == (
        want,
        reason,
    )


def test_previous_pressure_beats_history_and_never_changes_fixed_setting():
    decision = memory.budget(
        dict(selected_mib=512, ceiling_mib=1024),
        [dict(pressure=True, cache_mib=512), dict(verified=True, gain=0.5)],
    )
    assert decision == (256, "recent_pressure")
    session = NS(engine_key="a" * 64, receipt={})
    memory.prepare(session, None, None, "argv", 512)
    assert session.receipt == {"engine_key": session.engine_key}


def test_dynamic_cache_can_only_recover_the_probe_discount():
    host = NS(total_bytes=16 << 30, free_percent=60, swapout_pages_per_second=0)
    gain = [dict(verified=True, pressure=False, gain=0.08, cache_mib=128)]
    assert memory.budget(expert_cache.choose(host, {"p95_ms": 0.5}), gain)[0] == 256
    assert (
        memory.budget(expert_cache.choose(host, {"p95_ms": 0.5}, 128), gain)[0] == 128
    )
    host.swapout_pages_per_second = 1
    assert memory.budget(expert_cache.choose(host, {"p95_ms": 0.5}), gain)[0] == 128


TRACE = b"MTR1 1 27 64 35 1 1 0 1024 1 2 3 4 5 6\n"
RUN = "20261221-125958-000980"


def mock_tool(tmp_path, monkeypatch, diff=0):
    binary = tmp_path / "replay"
    binary.touch()
    monkeypatch.setattr(trace, "companion", lambda: binary)

    def run(cmd, **opts):
        assert opts["input"] == TRACE and opts["timeout"] <= 10
        if cmd[1] == "half":
            return NS(returncode=3)
        return NS(returncode=0, stdout=f"1 6 0 0 {diff} 35 1024".encode())

    monkeypatch.setattr(subprocess, "run", run)


def test_replay_validates_observed_hit_sequence_and_digest(tmp_path, monkeypatch):
    mock_tool(tmp_path, monkeypatch)
    run = tmp_path / RUN
    run.mkdir()
    (tmp_path / "modai-trace").write_bytes(TRACE)
    data = trace.collect(tmp_path, run)
    assert data["status"] == "verified" and "unavailable" in data["policies"]["half"]
    assert (run / trace.TRACE).stat().st_mode & 0o077 == 0
    (run / "state.json").write_text(json.dumps({"metal": {"expert_trace": data}}))
    assert trace.inspect(tmp_path, RUN) == data
    (run / trace.TRACE).write_bytes(TRACE * 2)
    with pytest.raises(ValueError, match="differs"):
        trace.inspect(tmp_path, RUN)
    mock_tool(tmp_path, monkeypatch, 1)
    assert trace.collect(tmp_path, run)["status"] == "unavailable"


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        TRACE[:-1],
        b"MTR1 ../../task\n",
        TRACE * 8193,
        b"MTR1 " + b"1" * 513 + b"\n",
    ],
)
def test_untrusted_route_streams_are_rejected(bad):
    with pytest.raises(ValueError):
        trace.replay(bad)


def test_never_follow_symlinks(tmp_path):
    (tmp_path / RUN).symlink_to(tmp_path)
    for value in (RUN, "../" + RUN, "not-a-run"):
        with pytest.raises(ValueError):
            trace.inspect(tmp_path, value)


def test_local_evidence_requires_clean_delivery_and_same_project(tmp_path):
    runs = tmp_path / "runs"
    folder = runs / RUN
    folder.mkdir(parents=True)
    (folder / "changes.patch").write_bytes(b"patch")
    (folder / trace.TRACE).write_bytes(TRACE)
    evidence = dict(
        status="verified",
        sha256=hashlib.sha256(TRACE).hexdigest(),
        routes=1200,
        policies={"639": {"hit_rate": 0.1}, "double": {"hit_rate": 0.15}},
    )
    state = dict(
        workspace=str(tmp_path),
        engine="cli-contract",
        cli_contract={"kind": "argv"},
        offline=True,
        cloud_allowed=False,
        auto_mode=True,
        isolated=True,
        no_project_memory=False,
        model="llamacpp:/models/test.gguf",
        status="completed",
        verification={"verdict": "PASS"},
        delivery=dict(
            verdict="PASS",
            sha256=hashlib.sha256(b"patch").hexdigest(),
            cli_acceptance=dict(total=5, passed=5, failed=[]),
            checks=[
                dict(name=k, verdict="PASS")
                for k in ("cli_acceptance", "test_integrity")
            ],
        ),
        metal=dict(
            engine_key="f" * 64,
            context=1024,
            ssd=dict(expert_cache_mib=128),
            server=dict(direct_io_confirmed=True),
            expert_trace=evidence,
            calls=[dict(stage="candidate", complete=True, seconds=1.2)],
        ),
    )

    def save():
        (folder / "state.json").write_text(json.dumps(state))

    save()
    assert list(memory.evidence(runs, tmp_path, "argv"))[0]["gain"] == 0.05
    assert memory.report(runs, tmp_path, "argv")["profiles"][0]["deliveries"] == 1
    assert not memory.report(runs, tmp_path, "file-digest")["profiles"]
    assert not memory.report(runs, folder, "argv")["profiles"]
    (folder / "changes.patch").write_bytes(b"changed")
    assert not memory.report(runs, tmp_path, "argv")["profiles"]
    state.update(
        status="paused", reason="Metal paused under resource pressure during candidate"
    )
    save()
    assert list(memory.evidence(runs, tmp_path, "argv"))[0]["verified"] is False
    state["no_project_memory"] = True
    save()
    assert not memory.report(runs, tmp_path, "argv")["profiles"]


def test_index_skips_large_metadata_with_bounded_reads(tmp_path, monkeypatch):
    path = tmp_path / "model.gguf"

    def string(b):
        return struct.pack("<Q", len(b)) + b

    data = (
        struct.pack("<4sIQQ", b"GGUF", 3, 1, 2)
        + string(b"general.architecture")
        + struct.pack("<I", 8)
        + string(b"demo")
        + string(b"tokenizer.ggml.scores")
        + struct.pack("<IIQ", 9, 6, 1_000_000)
        + bytes(4_000_000)
        + string(b"layer")
        + struct.pack("<IQIQ", 1, 4, 0, 0)
    )
    path.write_bytes(data + bytes(80))
    sizes = []
    handle = path.open("rb", buffering=0)
    raw = handle.read

    def bounded(n):
        sizes.append(n)
        return raw(n)

    monkeypatch.setattr(handle, "read", bounded)
    monkeypatch.setattr(Path, "open", lambda *a, **k: handle)
    info = gguf_info.inspect_indexes([path])
    assert info["architecture"] == "demo" and info["index_bytes"] >= len(data)
    assert max(sizes) <= 65536 and sum(sizes) < 131072


def test_priority_of_new_worker_and_explicit_override(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_LLAMA_SERVER", raising=False)
    for name in ["638", "639"]:
        exe = (
            tmp_path
            / f".local/share/modai/runtimes/llama-b13513-modai{name}/llama-server"
        )
        exe.parent.mkdir(parents=True)
        exe.touch(mode=0o700)
        assert llamacpp.server_binary(ssd=True) == str(exe)
        assert llamacpp.bundled_residency()
    monkeypatch.setenv("MODAI_LLAMA_SERVER", "/bin/sh")
    assert not llamacpp.bundled_residency()


@pytest.mark.parametrize(
    "size,bank,decode", [(128, 11534336, 1), (256, 11534336, 2), (128, 3514368, 2)]
)
def test_select_batch_by_weight_geometry(size, bank, decode):
    info = dict(
        expert_cache_mib=size,
        expert_bank_bytes_per_route=bank,
        expert_count=64,
        experts_used=6,
        tensor_bytes={"experts": 9527361536},
        estimate={"metal_mib": 840},
    )
    policy = gguf_info.predictive_admission(info)
    # 6.43 evaluates prompts in wide passes. The bank geometry limits generation.
    assert (policy["ubatch"], policy["policy"]) == (128, "layer_pass")
    assert policy["decode_banks"] == ("single_token" if decode == 1 else "bounded_pair")
    assert policy["two_token_min_bytes"] == 12 * bank
    if decode == 1:
        assert (
            policy["admission_mib"] < gguf_info.lite_admission(info, 2)["admission_mib"]
        )
