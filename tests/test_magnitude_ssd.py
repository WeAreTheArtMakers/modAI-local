"""Tests for provider isolation and the split GGUF index, with no real model."""

import json
import struct
from types import SimpleNamespace

import httpx
import pytest

from modai.models import gguf_info, llamacpp
from modai.models.local import local_client, local_http
from modai.models.magnitude import MagnitudeClient


def test_magnitude_loopback_catalog_and_chat(monkeypatch):
    monkeypatch.setenv("LM_API_TOKEN", "unused")
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    seen = []

    def server(request):
        assert request.url.host == "127.0.0.1" and request.url.port == 10100
        assert "authorization" not in request.headers
        seen.append(request.url.path)
        if request.method == "GET":
            return httpx.Response(
                200, json={"data": [{"id": "local/a"}, {"id": "local/a"}, {"id": ""}, {"id": "bad\n"}]}
            )
        body = json.loads(request.content)
        assert body["model"] == "local/a" and body["max_tokens"] == 40
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
        )

    name = "magnitude:local/a"
    client = MagnitudeClient(name, 5, transport=httpx.MockTransport(server))
    with local_http(client):
        assert client.list() == {"models": [{"model": name}]}
        result = client.chat(
            model=name, messages=[{"role": "user", "content": "hello"}], options={"num_predict": 40}
        )
        assert result["message"]["content"] == "ok"
        with pytest.raises(ValueError):
            client.chat(model="magnitude:wrong", messages=[], options={})
    assert seen == ["/inference/v1/models", "/inference/v1/chat/completions"]


def test_no_redirects_or_provider_fallback():
    def redirect(request):
        return httpx.Response(307, headers={"location": "https://example.org/"})

    client = MagnitudeClient(None, 5, transport=httpx.MockTransport(redirect))
    with local_http(client), pytest.raises(RuntimeError):
        client.list()
    settings = SimpleNamespace(model_timeout_seconds=10)
    with pytest.raises(ValueError):
        local_client(settings, "magnitude:")
    configured = local_client(settings, "magnitude:example")
    with local_http(configured):
        assert isinstance(configured, MagnitudeClient)


def fixture(path, part, kind="qwen4exp", count=2):
    def string(s):
        return struct.pack("<Q", len(s)) + s.encode()

    props = [("split.count", 4, count), ("split.no", 4, part)]
    if part == 0 and kind:
        props.extend(
            [
                ("general.architecture", 8, kind),
                ("qwen4exp.expert_count", 4, 256),
                ("qwen4exp.expert_used_count", 4, 8),
            ]
        )
    blob = b"GGUF" + struct.pack("<IQQ", 3, 1, len(props))
    for key, typ, value in props:
        blob += (
            string(key)
            + struct.pack("<I", typ)
            + (string(value) if typ == 8 else struct.pack("<I", value))
        )
    name = "per_layer_token_embd.weight" if part else "blk.0.ffn_down_exps.weight"
    blob += string(name) + struct.pack("<IQQIQ", 2, 2, 256, 0, 0)
    path.write_bytes(blob + b"\x00" * ((-len(blob)) % 32) + b"\x00" * 2048)


@pytest.fixture
def shards(tmp_path):
    a, b = [tmp_path / f"tiny-{i:05d}-of-00002.gguf" for i in (1, 2)]
    fixture(a, 0)
    fixture(b, 1)
    return a, b


def test_ssd_shards_and_cache_change(shards, monkeypatch):
    import shutil
    import subprocess

    monkeypatch.setattr(shutil, "which", lambda _: "/dummy")
    monkeypatch.setattr(gguf_info, "fit_estimate", lambda *a: {"metal_mib": 2048})
    monkeypatch.setattr(
        subprocess, "check_output", lambda *a, **kw: "--lazy-mode --load-mode --override-tensor"
    )
    a, b = shards
    info, key = gguf_info.ssd_settings(a, "base")
    assert info["ssd_profile_available"] and not info["runtime_flags"]["--moe-cache-mib"]
    assert info["tensor_bytes"] == {"shared": 0, "experts": 2048, "ngram": 2048}
    b.write_bytes(b.read_bytes() + b"\x00" * 16)
    assert key != gguf_info.ssd_settings(a, "base")[1]
    assert "per_layer_token_embd=CPU" in gguf_info.SSD_FLAGS
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "--load-mode")
    with pytest.raises(ValueError):
        gguf_info.ssd_settings(a, "base")


def test_missing_or_wrong_shard(shards):
    a, b = shards
    with pytest.raises(ValueError):
        gguf_info.inspect_model(b)
    fixture(b, 0)
    with pytest.raises(ValueError):
        gguf_info.inspect_model(a)
    b.unlink()
    with pytest.raises(ValueError):
        gguf_info.inspect_model(a)


@pytest.mark.parametrize("name", ["model-patch-Q2-1.gguf", "model-engram.gguf", "example-mmproj.gguf"])
def test_auxiliary_gguf_is_not_a_model(tmp_path, name):
    file = tmp_path / name
    fixture(file, 0, kind=None, count=1)
    with pytest.raises(ValueError):
        llamacpp.identifier(str(file))
    with pytest.raises(ValueError):
        gguf_info.inspect_model(file)


def test_bad_header_never_allocates_declared_array(tmp_path):
    path = tmp_path / "bad.gguf"
    path.write_bytes(b"GGUF" + struct.pack("<IQQQ", 3, 1, 1, 2**55))
    with pytest.raises(ValueError):
        gguf_info.index(path)


def test_fit_uses_matching_companion_and_separates_host(tmp_path, monkeypatch):
    import subprocess

    tool = tmp_path / "llama-fit-params"
    tool.touch()
    input_file = tmp_path / "q.gguf"

    def synth(cmd, **options):
        assert cmd[0] == str(tool) and "--offline" in cmd and "--fit-print" in cmd
        assert cmd[cmd.index("--moe-cache-mib") + 1] == "1024"
        assert "--cpu-moe" in cmd and options["timeout"] <= 60
        return SimpleNamespace(returncode=0, stdout="MTL0 1698 1118 129 \nHost 20139 0 10 \n")

    monkeypatch.setattr(subprocess, "run", synth)
    result = gguf_info.fit_estimate(tmp_path / "llama-server", input_file, 2048, 1024)
    assert result["metal_mib"] == 2945
    assert result["devices"]["Host"]["weights_mib"] == 20139
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=-1, stderr="unknown pre-tokenizer type: 'qwen4'"),
    )
    with pytest.raises(ValueError, match="tokenizer"):
        gguf_info.fit_estimate(tmp_path / "llama-server", input_file, 2048, 1024)


def test_unsupported_cache_and_tokenizer_prevent_admission(shards, monkeypatch):
    import shutil
    import subprocess

    monkeypatch.setattr(shutil, "which", lambda _: "/dummy")
    monkeypatch.setattr(
        subprocess, "check_output", lambda *a, **kw: "--lazy-mode --load-mode --override-tensor"
    )
    assert not gguf_info.plan(shards[0], 2048, 1024)["ssd_profile_available"]
    with pytest.raises(ValueError):
        gguf_info.ssd_settings(shards[0], "base", 2048, -50)

    def reject(*a):
        raise ValueError("unknown tokenizer")

    monkeypatch.setattr(gguf_info, "fit_estimate", reject)
    with pytest.raises(ValueError, match="tokenizer"):
        gguf_info.ssd_settings(shards[0], "base", 2048, 0)


def test_ssd_timing_requires_visible_output_and_a_stop(monkeypatch):
    from modai.models import metal

    row = {}
    stream = [
        {"message": {"content": ""}},
        {"message": {"content": "a"}},
        {"message": {"content": "b"}, "done_reason": "stop"},
    ]
    monkeypatch.setattr(metal.time, "monotonic", lambda: 4.5)
    reply = metal.measure_stream(stream, row, 3.0)
    assert reply["message"]["content"] == "ab" and row["first_content_s"] == 1.5
    with pytest.raises(metal.InferencePaused):
        metal.measure_stream(stream[:-1], {}, 3.0)


def test_pinned_runtime_only_applies_to_ssd(monkeypatch, tmp_path):
    import shutil

    b = tmp_path / ".local/share/modai/runtimes/llama-b13513/llama-server"
    b.parent.mkdir(parents=True)
    b.touch(mode=0o700)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_LLAMA_SERVER", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: "/ordinary/" + name)
    assert llamacpp.server_binary() == "/ordinary/llama-server"
    assert llamacpp.server_binary(ssd=True) == str(b)
    monkeypatch.setenv("MODAI_LLAMA_SERVER", "custom")
    assert llamacpp.server_binary(ssd=True) == "/ordinary/custom"


def test_ssd_capacity_is_based_on_working_set_not_file_sum(monkeypatch):
    from modai.models import metal

    monkeypatch.setattr(metal.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(metal.platform, "machine", lambda: "arm64")
    info = {
        "expert_cache_mib": 1024,
        "estimate": {"metal_mib": 2945},
        "non_ngram_file_bytes": 11876524320,
    }
    monkeypatch.setattr(gguf_info, "ssd_settings", lambda *a: (info, "key"))
    monkeypatch.setenv("MODAI_LLAMA_GPU_LAYERS", "auto")
    client = llamacpp.LlamaCppClient("llamacpp:/test.gguf", 5, 2048)
    _, key, needed = metal.configure_ssd(client, 2048, 1024, "base")
    assert client.ssd_profile and client.metal_profile and key == "key"
    assert needed == 3969 << 20 and client.expert_cache_mib == 1024
    info["expert_cache_mib"] = 0
    assert metal.configure_ssd(client, 2048, 0, "base")[-1] >= 11876524320


def test_ssd_cli_rejects_ambiguous_provider_requests(capsys):
    import orchestrator

    for flags in (
        ["--expert-cache-mib", "512"],
        ["--ssd", "--metal", "--model", "magnitude:other"],
        ["--ssd-plan", "demo.gguf", "--magnitude-models"],
    ):
        assert orchestrator.main(flags) == 1
    capsys.readouterr()


def test_ssd_auto_project_keeps_one_offline_model_and_respects_capacity(tmp_path, monkeypatch):
    import orchestrator
    from config import Settings
    from modai.models import metal

    path = tmp_path / "local.gguf"
    path.write_bytes(b"GGUF")
    cfg = Settings(workspace=str(tmp_path), fallback_model="old", review_model="unrelated")
    monkeypatch.setattr(orchestrator, "load_settings", lambda: cfg)
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    seen = []

    def attempt(agent, run_dir, state, resume):
        assert not resume
        assert state["offline"] and agent.low_memory and not state["cloud_allowed"]
        assert state["ssd_request"] == dict(model=llamacpp.identifier(str(path)), context=2048, cache_mib=512)
        assert state["context_cap"] == 2048
        assert not state["model_plan"]["fallback"] and not state["model_plan"]["review"]
        with pytest.raises(ValueError, match="offline GGUF"):
            agent._execute_attempt(run_dir, {**state, "cloud_allowed": True}, True)
        with pytest.raises(metal.InferencePaused, match="simulated"):
            agent._execute_attempt(run_dir, state, False)
        return "ok"

    def preflight(client, context, cache):
        seen.append((context, cache))
        return {}, "key", 3333333

    def unavailable(deadline, **kwargs):
        assert kwargs["size"] == 3333333 and kwargs["continuous"]
        raise metal.InferencePaused("simulated")

    monkeypatch.setattr(metal, "configure_ssd", preflight)
    monkeypatch.setattr(metal, "wait_for_room", unavailable)
    monkeypatch.setattr(orchestrator.Orchestrator, "_execute_harness", attempt)
    flags = ["--ssd", "--metal", "--auto-mode", "--gguf", str(path), "--allow-write",
             "--no-internet", "--num-ctx", "2048", "--expert-cache-mib", "512"]
    assert orchestrator.main(flags + ["Fix the date parser"]) == 0
    assert seen == [(2048, 512)]


def test_plan_cli_does_not_start_models_even_if_binary_is_broken(shards, monkeypatch, capsys):
    import orchestrator
    import subprocess

    monkeypatch.setattr(llamacpp, "server_binary", lambda **kw: "/unusable")
    def broken(*args, **kwargs):
        raise subprocess.CalledProcessError(2, args[0])
    monkeypatch.setattr(subprocess, "check_output", broken)
    flags = ["--ssd-plan", str(shards[0]), "--no-internet"]
    assert orchestrator.main(flags) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["shards"] == 2 and info["runtime_error"] and not info["ssd_profile_available"]
    assert orchestrator.main(flags + ["--calibrate"]) == 1


@pytest.mark.parametrize("lookup", [False, True])
@pytest.mark.parametrize("eco", [False, True])
def test_ssd_server_arguments_are_scoped_to_its_process(shards, monkeypatch, eco, lookup):
    from unittest.mock import Mock
    import os
    import subprocess

    child = Mock()
    child.poll.return_value = None
    popen = Mock(return_value=child)
    selection = []
    def binary(*, ssd):
        selection.append(ssd)
        return "/local/llama-server"
    monkeypatch.setattr(llamacpp, "server_binary", binary)
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(httpx, "HTTPTransport", lambda uds: httpx.MockTransport(lambda req: httpx.Response(200)))
    monkeypatch.delenv("LLAMA_MOE_CACHE_DIRECT_IO", raising=False)
    client = llamacpp.LlamaCppClient(llamacpp.identifier(str(shards[0])), 10, 2048)
    client.metal_profile = client.ssd_profile = True
    client.ssd_eco = eco
    client.ssd_lookup = lookup
    client.expert_cache_mib = 512
    try:
        client.start(2048)
        command = popen.call_args.args[0]
        assert selection == [True]
        assert command[command.index("--moe-cache-mib")+1] == "512"
        assert command[command.index("--threads")+1] == ("1" if eco else "2")
        assert command[command.index("--ubatch-size")+1] == "512"
        assert ("--poll" in command) == eco
        assert ("--spec-type" in command) == lookup
        if lookup:
            assert command[command.index("--spec-type")+1] == "ngram-simple"
            assert command[command.index("--spec-ngram-simple-size-m")+1] == "2"
        if eco:
            assert command[command.index("--poll")+1] == "0"
        assert "per_layer_token_embd=CPU" in command and "--offline" in command
        assert popen.call_args.kwargs["env"]["LLAMA_MOE_CACHE_DIRECT_IO"] == "1"
        assert "LLAMA_MOE_CACHE_DIRECT_IO" not in os.environ
        assert not client.stats["direct_io_confirmed"]
    finally:
        client.close()


def test_auto_cache_probe_and_runtime_support(shards, monkeypatch):
    import subprocess
    import orchestrator
    from modai.orchestration import scheduler
    from modai.models import expert_cache

    monkeypatch.setattr(llamacpp, "server_binary", lambda **kw: "/engine")
    flags = ("--load-mode --lazy-mode --override-tensor --moe-cache-mib --spec-type ngram-simple "
             "--spec-draft-n-max --spec-ngram-simple-size-m")
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: flags)
    monkeypatch.setattr(scheduler, "mac_resource_snapshot", lambda **kw:
                        scheduler.ResourceSnapshot(32 << 30, 60, swapout_pages_per_second=0))
    captured = []
    monkeypatch.setattr(gguf_info, "fit_estimate", lambda *a: captured.append(a[-1]) or {"metal_mib": 2048})
    monkeypatch.setattr(expert_cache, "probe_spans", lambda spans: {"p95_ms": .5, "spans": len(spans)})
    info, key = gguf_info.ssd_settings(shards[0], "base", 2048, "auto")
    assert info["adaptive_cache"]["probe"]["spans"] == 1 and info["lookup_supported"]
    assert key != gguf_info.ssd_settings(shards[0], "base", 2048, "auto", cache_cap=256)[1]
    monkeypatch.setattr(expert_cache, "probe_spans", lambda spans: pytest.fail("fixed cache performed I/O"))
    assert gguf_info.ssd_settings(shards[0], "base", 2048, 128)[0]["expert_cache_mib"] == 128
    assert captured == [2048, 256, 128]
    # The bank shrinks until the memory gate accepts the whole estimate.
    captured.clear()
    monkeypatch.setattr(expert_cache, "probe_spans", lambda spans: {"p95_ms": .5})
    monkeypatch.setattr(gguf_info, "fit_estimate", lambda *a: captured.append(a[3]) or {"metal_mib": 14000 + a[3]})
    info, _ = gguf_info.ssd_settings(shards[0], "base", 2048, "auto")
    assert captured == [2048, 1024] and info["expert_cache_mib"] == 1024
    assert info["adaptive_cache"]["ceiling_mib"] == 1024 and "admission" in info["adaptive_cache"]["reasons"]
    assert orchestrator.main(["--ssd-lookup", "task"]) == 1
    assert orchestrator.main(["--strata-models", "--magnitude-models"]) == 1


def test_ssd_waiting_uses_original_deadline_only_when_requested(monkeypatch):
    from modai.models import metal

    now = [0]
    messages = []
    monkeypatch.setattr(metal, "host_overload", lambda: None)
    monkeypatch.setattr(metal, "sample", lambda _: {"thermal": "fair" if now[0] <= 364 else "nominal"})
    def probe(**kwargs):
        return SimpleNamespace(free_percent=44, swapout_pages_per_second=0)
    def sleep(delay):
        now[0] += delay

    opts = dict(probe=probe, clock=lambda: now[0], sleep=sleep, continuous=True, report=messages.append)
    with pytest.raises(metal.InferencePaused, match="quiet window"):
        metal.wait_for_room(400, **opts)
    assert now[0] == 360 and "thermal fair" in messages[-1]
    now[0] = 0
    assert metal.wait_for_room(400, **opts, wait_until_deadline=True) == 366
    now[0] = 0
    with pytest.raises(metal.InferencePaused):
        metal.wait_for_room(7, **opts, wait_until_deadline=True)
    assert now[0] == 7


def test_project_wait_does_not_override_runtime_load_guard(monkeypatch):
    from modai.models import metal

    now = [0]
    monkeypatch.setattr(metal, "host_overload", lambda: "system pressure")
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (22.5, 28.9, 20))
    monkeypatch.setattr(metal.os, "cpu_count", lambda: 10)
    with pytest.raises(metal.InferencePaused, match="quiet window"):
        metal.wait_for_room(5, continuous=True, clock=lambda: now[0],
                            sleep=lambda delay: now.__setitem__(0, now[0] + delay),
                            probe=lambda **kw: pytest.fail("host is already overloaded"))


@pytest.mark.parametrize("heat,free,rate,idle,accepted", [
    ("nominal", 34, 0, 80, False), ("nominal", 50, 0, 45, True),
    ("fair", 35, 0, 45, True), ("fair", 34, 0, 70, False), ("fair", 50, 2, 80, False),
    ("fair", 41, 0, 44, False), ("serious", 42, 0, 90, False), ("critical", 42, 0, 90, False),
])
def test_eco_profile_needs_three_idle_and_quiet_readings(monkeypatch, heat, free, rate, idle, accepted):
    from modai.models import metal

    now = [0]
    monkeypatch.setattr(metal, "host_overload", lambda: None)
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (1, 1, 1))
    monkeypatch.setattr(metal, "sample", lambda _: {"thermal": heat})
    monkeypatch.setattr(metal, "idle_cpu", lambda: idle)

    def sleep(sec):
        now[0] += sec

    def probe(**kwargs):
        return SimpleNamespace(free_percent=free, swapout_pages_per_second=rate)

    opts = dict(probe=probe, clock=lambda: now[0], sleep=sleep, continuous=True, eco=True)
    if accepted:
        assert metal.wait_for_room(10, **opts) == 2
    else:
        with pytest.raises(metal.InferencePaused):
            metal.wait_for_room(10, **opts)
