"""The two-drive worker is used only with a partial copy of a model on a faster drive."""
import pytest

from modai.models import expert_trace, llamacpp


@pytest.mark.parametrize("copy", [None, "empty", "ready"])
def test_worker_and_setting(tmp_path, monkeypatch, copy):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_LLAMA_SERVER", raising=False)
    monkeypatch.delenv("MODAI_FAST_COPY", raising=False)
    if copy:
        (tmp_path / "fast").mkdir()
        monkeypatch.setenv("MODAI_FAST_COPY", str(tmp_path / "fast"))
        if copy == "ready":
            (tmp_path / "fast/m.gguf.map").write_bytes(b"MFC1")
    for version in ("646", "648"):
        expert_trace.runtime(version).mkdir(parents=True)
        server = expert_trace.runtime(version) / "llama-server"
        server.write_text("#!/bin/sh\nexit 3\n")
        server.chmod(0o700)
    model = tmp_path / "m.gguf"
    model.write_bytes(b"GGUF")
    client = llamacpp.LlamaCppClient(llamacpp.identifier(str(model)), 5, 1024)
    client.metal_profile = client.ssd_profile = client.predictive = client.live_cache = True
    client.expert_cache_mib, client.ssd_architecture, client.direct_bank = 128, "qwen4moe", True
    seen = {}

    def launch(cmd, **options):
        seen.update(options["env"], binary=cmd[0])
        raise OSError("stop here")

    monkeypatch.setattr(llamacpp.subprocess, "Popen", launch)
    with pytest.raises(OSError, match="stop here"):
        client.start(1024)
    assert ("modai648" in seen["binary"]) == (copy == "ready")
    assert seen.get("MODAI_FAST_COPY") == (str(tmp_path / "fast") if copy == "ready" else None)
    assert seen["MODAI_DIRECT_BANK"] == "1" and seen["GGML_OP_OFFLOAD_MIN_BATCH"] == "2" and seen["MODAI_LIVE_CACHE"] == "1"
