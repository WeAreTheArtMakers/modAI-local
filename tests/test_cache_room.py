"""The cache follows the memory that is really free, not the free percentage of macOS."""
from pathlib import Path

import pytest

from modai.models import expert_cache, gguf_info, live_cache
from modai.orchestration import scheduler


@pytest.mark.parametrize("room,cache", [(None, 2048), (5200, 2048), (4800, 1024), (3700, 512), (3000, 128), (900, 128)])
def test_start_size_fits_the_room(monkeypatch, tmp_path, room, cache):
    info = dict(architecture="qwen4exp", supports_ssd=True, model_bytes=10, tensor_bytes=dict(ngram=1, experts=9), routed_bytes_per_token=0)
    path = tmp_path / "m.gguf"
    path.write_bytes(b"x")
    monkeypatch.setattr("modai.models.llamacpp.server_binary", lambda **_: "/bin/echo")
    monkeypatch.setattr("subprocess.check_output", lambda *a, **k: "--load-mode --lazy-mode --override-tensor --moe-cache-mib")
    monkeypatch.setattr(gguf_info, "draft_tokens", lambda *_: 0)
    monkeypatch.setattr(gguf_info, "copy_tokens", lambda *_: 0)
    monkeypatch.setattr(gguf_info, "fit_estimate", lambda server, first, context, mib, *a: dict(metal_mib=2950 + mib))
    monkeypatch.setattr(expert_cache, "probe_spans", lambda spans: dict(p95_ms=1))
    monkeypatch.setattr("modai.models.io_governor.profile", lambda *a: {})
    monkeypatch.setattr(scheduler, "mac_resource_snapshot",
                        lambda **_: scheduler.ResourceSnapshot(16 << 30, 75, swapout_pages_per_second=0))
    monkeypatch.setattr(expert_cache, "room_mib", lambda: room)
    row = gguf_info.plan(path, 16384, "auto", _model=(info, [Path(path)]), _spans=[])
    assert row["expert_cache_mib"] == cache and row["adaptive_cache"]["selected_mib"] == cache
    assert ("real_room" in row["adaptive_cache"]["reasons"]) == (cache < 2048)


def test_running_cache_grows_only_into_real_room(monkeypatch, tmp_path):
    calm = scheduler.ResourceSnapshot(16 << 30, 80, swapout_pages_per_second=0)
    for room, want in ((100, None), (600, 256)):
        cache = live_cache.LiveCache(128, tmp_path)
        monkeypatch.setattr(live_cache, "room_mib", lambda room=room: room)
        cache.step(calm, 0)
        assert cache.step(calm, 60) == want


@pytest.mark.parametrize("value,size", [("", 2048), ("512", 512), ("700", 512), ("1", 128), ("x", 2048)])
def test_the_user_can_lower_the_largest_size(monkeypatch, tmp_path, value, size):
    monkeypatch.setenv("MODAI_EXPERT_CACHE_MAX", value)
    calm = scheduler.ResourceSnapshot(16 << 30, 80, swapout_pages_per_second=0)
    assert expert_cache.choose(calm, {"p95_ms": 1})["selected_mib"] == size
    cache = live_cache.LiveCache(size, tmp_path)
    cache.step(calm, 0)
    assert cache.step(calm, 9999) is None
