"""MLX models run through one process that MODAI owns."""
import json
from types import SimpleNamespace

import pytest

from modai.models import mlx


def model(tmp_path, name="m", **config):
    folder = tmp_path / name
    folder.mkdir()
    (folder / "config.json").write_text(json.dumps(dict({"quantization": {"bits": 4}}, **config)))
    (folder / "tokenizer.json").write_text("{}")
    (folder / "model.safetensors").write_bytes(b"0" * 1000)
    return folder


def test_only_complete_folders_without_own_code_are_accepted(tmp_path):
    good = model(tmp_path)
    assert mlx.identifier("mlx:" + str(good)) == "mlx:" + str(good.resolve()) and mlx.size("mlx:" + str(good)) == 1000
    with pytest.raises(ValueError, match="own Python code"):
        mlx.identifier(str(model(tmp_path, "code", model_file="x.py")))
    (good / "model.safetensors.index.json").write_text(json.dumps(dict(weight_map=dict(a="model-2.safetensors"))))
    with pytest.raises(ValueError, match="Incomplete"):
        mlx.identifier(str(good))
    with pytest.raises(ValueError, match="config.json"):
        mlx.identifier(str(tmp_path))


def test_a_model_that_does_not_fit_is_refused_before_it_loads(tmp_path):
    name = "mlx:" + str(model(tmp_path))
    mlx.room(name, SimpleNamespace(total_bytes=16 << 30, free_percent=50))
    with pytest.raises(ValueError, match="modai ssd"):
        mlx.room(name, SimpleNamespace(total_bytes=16 << 30, free_percent=10))


def test_catalog_lists_quantized_folders_when_the_runtime_is_ready(tmp_path, monkeypatch):
    folder = model(tmp_path)
    monkeypatch.setattr(mlx, "python", lambda: None)
    assert mlx.catalog(roots=[str(tmp_path)]) == []
    monkeypatch.setattr(mlx, "python", lambda: tmp_path)
    assert ("mlx:" + str(folder.resolve()), "MLX · 0.0 GB") in mlx.catalog(roots=[str(tmp_path)])


def test_the_client_is_chosen_and_starts_offline_on_loopback(tmp_path, monkeypatch):
    from modai.models.local import local_client, local_http
    name = mlx.identifier(str(model(tmp_path)))
    client = local_client(SimpleNamespace(model_timeout_seconds=5, context_size=4096), name)
    assert isinstance(client, mlx.MlxClient) and local_http(client) is client
    monkeypatch.setattr(mlx, "python", lambda: tmp_path / "python")
    monkeypatch.setattr(mlx, "room", lambda *_: None)
    monkeypatch.setattr("modai.orchestration.scheduler.mac_resource_snapshot", lambda: None)
    seen = {}

    def popen(cmd, **kw):
        seen.update(cmd=cmd, env=kw["env"])
        raise OSError("stop here")
    monkeypatch.setattr(mlx.subprocess, "Popen", popen)
    with pytest.raises(OSError, match="stop here"):
        client.start()
    assert "127.0.0.1" in seen["cmd"] and "--trust-remote-code" not in seen["cmd"] and seen["env"]["HF_HUB_OFFLINE"] == "1"
    assert not client._running() and client._directory is None


def test_setup_marks_the_runtime_only_after_a_working_import(tmp_path, monkeypatch):
    monkeypatch.setattr(mlx, "RUNTIME", tmp_path)
    monkeypatch.setattr(mlx.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(mlx.platform, "machine", lambda: "arm64")
    with pytest.raises(RuntimeError):
        mlx.setup(run=lambda cmd: SimpleNamespace(returncode=int("-c" in cmd)))
    assert mlx.python() is None
    mlx.setup(run=lambda cmd: SimpleNamespace(returncode=0))
    assert (tmp_path / "ready").is_file()


def test_a_fence_is_removed_only_when_json_was_asked_for(monkeypatch):
    client = mlx.MlxClient("mlx:/m", 5, 4096)
    monkeypatch.setattr(client, "start", lambda **_: None)
    seen = {}

    def chat(self, **kw):
        seen.update(kw)
        return self._chunk({"content": seen["reply"]}, "stop")
    monkeypatch.setattr(mlx.ChatCompletions, "chat", chat)

    def ask(reply, **kw):
        seen["reply"] = reply
        return client.chat(model="mlx:/m", messages=[], options={}, **kw)["message"]["content"]
    fenced = '```json\n{"a": 1}\n```'
    assert ask(fenced, format={"type": "object"}) == '{"a": 1}' and "format" not in seen
    assert "matching this schema" in seen["messages"][-1]["content"]
    assert ask(fenced) == fenced
    for reply in ("Here it is:\n" + fenced, fenced + "\n" + fenced, '{"a": 1}'):
        assert ask(reply, format="json") == reply
