"""Verify dispatch, admission, shard accounting and portable links without real weights."""

from types import SimpleNamespace as NS
import struct
import time
from unittest.mock import Mock

import pytest

from modai import benchmark
from modai.core import intelligence_router as router, small_ranker, repair_cli
from modai.models import library, gguf_info, storage, llamacpp
from modai.orchestration.governor import MemoryGovernor
from modai.orchestration.scheduler import ResourceSnapshot, InferencePaused


def snap(free, swap=0):
    return ResourceSnapshot(
        free_percent=free, swapout_pages_per_second=swap, thermal="nominal"
    )


def test_trend_backoff_and_recovery():
    record = {}
    gov = MemoryGovernor(record, iter([snap(38), snap(32)]).__next__)
    assert gov.budget(time.monotonic() + 1, 512) == (64, 64)
    assert record["early_backoffs"] == 1
    assert [gov.observe(snap(32)) for _ in range(3)] == ["lean", "lean", "normal"]
    assert gov.observe(snap(32, 64)) == "wait"
    with pytest.raises(InferencePaused):
        gov.observe(snap(13))


def test_portable_confirm_and_guard(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / "Downloads"
    folder.mkdir()
    model = folder / "m.gguf"
    model.write_bytes(b"GGUF123")
    library.pin(model)
    saved = library.read()["recent"]
    new = model.rename(folder / "m copy.gguf")
    assert library.relocations(library.inventory(), saved) == [(str(model), str(new))]
    assert library.read()["recent"] == saved
    other = folder / "unexpected.gguf"
    other.write_bytes(new.read_bytes())
    with pytest.raises(ValueError):
        library.reconnect(model, other)
    assert library.read()["recent"] == saved
    assert storage.main(["reconnect", str(model), str(new)]) == 0
    assert library.read()["recent"] == [library.reference(new)]
    assert not model.exists() and new.read_bytes() == b"GGUF123"


def test_remount_suggestion_respects_volume(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "drive renamed"
    root.mkdir()
    model = root / "model.gguf"
    model.write_bytes(b"GGUF")
    monkeypatch.setattr(storage, "_volume", lambda p: {"uuid": "A"})
    old = "/Volumes/test636-disk/model.gguf"
    row = dict(library.reference(model), path=old)
    monkeypatch.setattr(library, "mounted_volumes", lambda: [(root, "B")])
    assert not library.relocations([], [row])
    monkeypatch.setattr(library, "mounted_volumes", lambda: [(root, "A")])
    assert library.relocations([], [row]) == [(old, str(model))]
    model.write_bytes(b"GGUF-not-the-same")
    assert not library.relocations([], [row])


def test_hidden_auxiliary_parts_and_hint(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / "Downloads" / "DeepSeek"
    folder.mkdir(parents=True)
    for n in ("DSpark", "patch-Q2-1", "mmproj", "mtp"):
        path = folder / (n + ".gguf")
        path.write_bytes(b"GGUF")
        with pytest.raises(ValueError):
            llamacpp.identifier(str(path))
    assert not library.inventory()
    assert storage.main(["scan"]) == 0
    assert "Auxiliary files only (4)" in capsys.readouterr().out


def header(path, part, metadata):
    def word(s):
        return struct.pack("<Q", len(s)) + s.encode()

    fields = {"split.count": 2, "split.no": part, **metadata}
    buf = b"GGUF" + struct.pack("<IQQ", 3, 1, len(fields))
    for k, v in fields.items():
        buf += word(k) + (
            struct.pack("<I", 8) + word(v)
            if isinstance(v, str)
            else struct.pack("<II", 4, v)
        )
    buf += word(f"blk.{part}.ffn_gate_exps.weight") + struct.pack(
        "<IQQIQ", 2, 2, 64, 0, 0
    )
    path.write_bytes(buf + bytes(-len(buf) % 32) + bytes(512))


def test_renamed_model_keeps_ssd_detection(monkeypatch):
    monkeypatch.setattr(library.sys, "platform", "darwin")
    model = NS(name="my-local-coder.gguf", is_file=lambda: True, stat=lambda: NS(st_size=1 << 30))
    inspect = Mock(return_value=({"supports_ssd": True}, [model]))
    monkeypatch.setattr(gguf_info, "inspect_model", inspect)
    assert library.ssd_candidate(model)
    inspect.assert_called_once_with(model)
    inspect.return_value = ({"supports_ssd": False}, [model])
    assert not library.ssd_candidate(model)


def test_missing_geometry_in_shard_two(tmp_path):
    a, b = [tmp_path / f"DeepSeek-{i:05d}-of-00002.gguf" for i in (1, 2)]
    header(
        a,
        0,
        {
            "general.architecture": "deepseek41",
            "deepseek41.expert_count": 64,
            "deepseek41.expert_used_count": 6,
            "deepseek41.block_count": 2,
        },
    )
    header(b, 1, {})
    spans = []
    info, _ = gguf_info.inspect_model(a, expert_spans=spans)
    assert len(spans) == 2 and info["tensor_bytes"]["experts"] == 1024
    assert info["expert_bytes_per_token_no_cache"] == 96
    assert not info["supports_ssd"]
    sizes = [f.stat().st_size + 128 for f in (a, b)]
    assert gguf_info.inspect_indexes([a, b], full_sizes=sizes)["index_only"]
    with pytest.raises(ValueError):
        gguf_info.inspect_indexes([a, b], full_sizes=sizes, expert_spans=[])
    header(b, 1, {"deepseek41.expert_count": 80})
    with pytest.raises(ValueError, match="Conflicting"):
        gguf_info.inspect_model(a)


def test_compute_preserves_passed_prefix_and_call_limit():
    def spec(n):
        return NS(node=n, options=[NS(key=x, family=str(x)) for x in range(4)])

    specs = [spec("a"), spec("b"), spec("c")]
    budget = dict(limit_s=200, forecast_s=100)
    record = router.plan("auto", specs, False, budget, None)
    tried = []

    def attempt(s, item, family):
        tried.append((s.node, item.key))
        return s.node == "a" or s.node == "b" and item.key == 3

    def hint(s, f):
        record["small"] = {}
        return f[-1]

    seen = router.probe(
        specs, record, lambda s, f: s.options, attempt, budget, None, hint
    )
    assert record["route"] == "model" and record["solved"] == 2
    assert record["small"]["focused_pass"]
    assert seen == {"a": {0}, "b": {0, 1, 3}, "c": {0, 1}}
    assert len(tried) == len(set(tried)) == 6


@pytest.mark.parametrize(
    "reply,expected", [("A", "guard"), ("A. More", None), ("a", None)]
)
def test_small_hint_is_advisory(tmp_path, monkeypatch, reply, expected):
    model = tmp_path / "tiny.gguf"
    model.write_bytes(b"GGUF")
    monkeypatch.setenv("HOME", str(tmp_path))
    c = Mock()
    c.chat.return_value = dict(
        eval_count=1,
        prompt_eval_count=4,
        done_reason="stop",
        message={"content": reply},
    )
    monkeypatch.setattr(small_ranker, "LlamaCppClient", lambda *a: c)
    monkeypatch.setattr(small_ranker, "mac_resource_snapshot", lambda **kw: snap(45))
    monkeypatch.setattr(small_ranker, "host_overload", lambda: None)
    monkeypatch.setattr(small_ranker, "CallGuard", lambda *a: NS(run=lambda f: f()))
    h = NS(
        session=NS(pending=lambda: False, aborted=False),
        deadline=time.monotonic() + 300,
        _record_usage=Mock(),
        _model_calls=0,
    )
    budget = dict(limit_s=200, forecast_s=100)
    s = NS(inference=NS(record=budget), small_gguf=str(model))
    d = {}
    assert (
        small_ranker.advise(
            s, h, d, NS(signature="value", shape=""), ["guard", "member"]
        )
        == expected
    )
    assert (
        d["small"]["called"] and h._model_calls == 1 and budget["small_elapsed_s"] >= 0
    )
    c.close.assert_called_once()
    h._record_usage.assert_called_once()
    budget["read_limit_bytes"] = 1
    assert not small_ranker.advise(s, h, {}, None, [])
    assert c.chat.call_count == 1


def test_no_small_hint_as_large_proof():
    state = dict(
        auto_mode=True,
        metrics=dict(model_calls=1),
        usage=dict(output_tokens=1),
        task="fix",
        compact_options=dict(repo_repair=True),
        project_intelligence=dict(
            router=dict(
                small=dict(called=True, tokens=1, status="hint", focused_pass=True)
            )
        ),
    )
    assert benchmark.profile(state, False)["role"] == "small_hint"
    with pytest.raises(ValueError):
        benchmark.profile(state, True)
    with pytest.raises(SystemExit):
        repair_cli.arguments(
            ["--small-gguf", "a", "--allow-write", "--trust-project-commands"]
        )
    assert "per_layer_token_embd=CPU" not in gguf_info.ssd_flags(128, "deepseek2")


def test_actual_lite_geometry_and_guard(tmp_path, monkeypatch, capsys):
    import json

    monkeypatch.setenv("HOME", str(tmp_path))
    file = tmp_path / "DeepSeek-test.gguf"

    def word(s):
        return struct.pack("<Q", len(s)) + s.encode()

    props = {
        "general.architecture": "deepseek2",
        "deepseek2.block_count": 27,
        "deepseek2.expert_count": 64,
        "deepseek2.expert_used_count": 6,
    }
    buf = b"GGUF" + struct.pack("<IQQ", 3, 78, len(props))
    for k, v in props.items():
        buf += word(k) + (
            struct.pack("<I", 8) + word(v)
            if isinstance(v, str)
            else struct.pack("<II", 4, v)
        )
    for i in range(78):
        expr = ("up", "down", "gate")[i % 3]
        buf += word(f"blk.{i//3+1}.ffn_{expr}_exps.weight") + struct.pack(
            "<IQQIQ", 2, 2, 64, 0, 512 * i
        )
    file.write_bytes(buf + bytes((-len(buf)) % 32 + 512 * 78))
    assert storage.main(["inspect", str(file)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["supports_ssd"] and report["expert_tensors"] == 78
    assert (
        report["tensor_bytes"]["ngram"] == 0
        and report["expert_bytes_per_token_no_cache"] == 3744
    )
    monkeypatch.setattr(llamacpp, "server_binary", lambda **kw: "/not-a-real-binary")
    # A layout match alone is insufficient for live SSD support.
    assert not gguf_info.plan(file, 1024, 128)["ssd_profile_available"]


def test_lite_prefill_admission_includes_cold_routes(monkeypatch):
    from modai.models import metal

    info = dict(
        architecture="deepseek2",
        expert_cache_mib=128,
        estimate={"metal_mib": 777},
        expert_count=64,
        experts_used=6,
        tensor_bytes={"experts": 5847908352},
    )
    info["prefill_policy"] = gguf_info.lite_admission(info)
    assert info["prefill_policy"] == dict(
        ubatch=16, cold_experts_mib=4423, admission_mib=6224
    )
    monkeypatch.setattr(metal.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(metal.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(gguf_info, "ssd_settings", lambda *a: (info, "key"))
    client = NS(gpu_layers="auto", model="llamacpp:/test.gguf", _running=lambda: False)
    _, _, needed = metal.configure_ssd(client, 1024, 128, "base")
    assert needed == 6224 << 20 and client.ssd_architecture == "deepseek2"
    now = [0]

    def delay(seconds):
        now[0] += seconds

    monkeypatch.setattr(metal, "host_overload", lambda: False)
    monkeypatch.setattr(metal, "idle_cpu", lambda: 80)
    monkeypatch.setattr(metal, "sample", lambda snap: {"thermal": "nominal"})
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (0, 0, 0))
    # ceil(6224 / 16384 * 100) + two percentage points of headroom.
    readings = iter([35, 39, 39, 39, 40, 40, 40])

    def measure(**kwargs):
        return ResourceSnapshot(
            total_bytes=16 << 30,
            free_percent=next(readings),
            swapout_pages_per_second=0,
        )

    assert (
        metal.wait_for_room(
            20,
            clock=lambda: now[0],
            sleep=delay,
            probe=measure,
            size=needed,
            continuous=True,
            eco=True,
        )
        == 6
    )


def test_supplemental_rank_replay_does_not_inflate_proof():
    row = dict(
        auto_mode=True,
        metrics=dict(model_calls=2),
        usage=dict(output_tokens=4),
        task="fix",
        compact_options=dict(repo_repair=True),
        inference_readiness=dict(
            ranking_probe=dict(expected=2, echoed=2, status="verified")
        ),
        repo_repair=dict(failures=[{}, {}], proposal=["member", "guard"]),
        project_intelligence=dict(
            router=dict(small=dict(called=True, tokens=2, status="rejected"))
        ),
    )
    assert benchmark.profile(row, True)["output_tokens"] == 4
    row["usage"]["output_tokens"] = 3
    with pytest.raises(ValueError):
        benchmark.profile(row, True)
