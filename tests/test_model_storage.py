"""Exercise removable GGUF media without user data, a model load or real mounts."""

from pathlib import Path
import shutil
import struct
from types import SimpleNamespace

import pytest

import orchestrator
from modai.models import llamacpp, storage


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("MODAI_GGUF_DIR", raising=False)


@pytest.fixture
def drive(tmp_path):
    disk = tmp_path / "Portable HDD"
    disk.mkdir()
    return disk


@pytest.fixture
def pair(tmp_path):
    def text(s):
        return struct.pack("<Q", len(s)) + s.encode()

    files = []
    for i in range(2):
        path = tmp_path / f"Qwen Sample-{i + 1:05}-of-00002.gguf"
        blob = b"GGUF" + struct.pack("<IQQ", 3, 1, 2 if i else 3)
        blob += text("split.no") + struct.pack("<II", 4, i)
        blob += text("split.count") + struct.pack("<II", 4, 2)
        if not i:
            blob += text("general.architecture") + struct.pack("<I", 8) + text("qwen4exp")
        blob += text("blk.0.weight" if not i else "per_layer_token_embd.weight")
        blob += struct.pack("<IQIQ", 1, 8, 0, 0)
        path.write_bytes(blob.ljust(((len(blob)+31)//32)*32+32, b"\0"))
        files.append(path)
    return files


def test_copy_model_and_remove_only_registration(pair, drive, capsys):
    assert orchestrator.main(["storage", "copy", str(pair[0]), str(drive)]) == 0
    model = Path(capsys.readouterr().out.strip())
    assert model.parent.name == "Qwen Sample"
    assert storage.registered_roots() == [model.parent]
    for path in pair:
        assert (model.parent / path.name).read_bytes() == path.read_bytes()
    assert llamacpp.catalog() == [(llamacpp.PREFIX + str(model), "llama.cpp · GGUF")]
    assert orchestrator.main(["--workspace", str(drive), "storage", "path", "qwEN"]) == 0
    assert capsys.readouterr().out.strip() == str(model)
    with pytest.raises(ValueError, match="exists"):
        storage.copy_model(pair[0], drive)
    assert storage.main(["remove", str(model.parent)]) == 0
    assert not storage.registered_roots() and model.exists() and pair[0].exists()


def test_no_implicit_fallback_to_replacement_drive(drive, monkeypatch):
    device = {"uuid": "original"}
    monkeypatch.setattr(storage, "_volume", lambda p: device)
    assert storage.main(["add", str(drive)]) == 0
    assert storage.main(["add", str(drive)]) == 0
    assert storage.registered_roots() == [drive]
    device["uuid"] = "replaced"
    assert storage.registered_roots() == []
    assert list(storage.libraries())[0][1] == "different disk"
    assert storage.main(["add", str(drive)]) == 1
    drive.rmdir()
    assert list(storage.libraries())[0][1] == "offline"
    assert storage.main(["remove", str(drive)]) == 0
    assert not drive.exists()


def test_folder_lookup_ignores_partial_copies_and_ambiguous_names(drive):
    assert storage.main(["add", str(drive)]) == 0
    stage = drive / ".modai-copy-test"
    stage.mkdir()
    for name in ("alpha.GGUF", "alpha 2.gguf", "._alpha.gguf", "model-patch.gguf"):
        (drive / name).write_bytes(b"GGUF")
    (stage / "unsafe.gguf").write_bytes(b"GGUF")
    assert len(llamacpp.catalog()) == 2
    assert storage.model_path("alpha.") == str(drive / "alpha.GGUF")
    with pytest.raises(ValueError, match="More than one"):
        storage.model_path("alpha")
    with pytest.raises(ValueError, match="No matching"):
        storage.model_path("unsafe")


def test_copy_low_space_and_missing_disk_never_create_folders(pair, drive, monkeypatch):
    monkeypatch.setattr(shutil, "disk_usage", lambda p: SimpleNamespace(free=storage.RESERVE))
    with pytest.raises(ValueError, match="Insufficient"):
        storage.copy_model(pair[0], drive)
    assert not list(drive.iterdir())
    drive.rmdir()
    assert storage.main(["copy", str(pair[0]), str(drive)]) == 1
    assert not drive.exists()


def test_failed_copy_does_not_publish_or_delete_source(pair, drive, monkeypatch):
    verify = storage._copy_verified
    def interrupted(src, dest):
        if src == pair[1]:
            raise OSError("disk disconnected")
        return verify(src, dest)

    monkeypatch.setattr(storage, "_copy_verified", interrupted)
    with pytest.raises(OSError, match="disconnected"):
        storage.copy_model(pair[0], drive)
    assert not storage.registered_roots()
    assert not list((drive / "MODAI" / "Models").iterdir())
    assert all(path.exists() for path in pair)


def test_incomplete_source_and_linked_destinations(pair, drive):
    elsewhere = drive.parent / "User files"
    elsewhere.mkdir()
    (drive / "MODAI").symlink_to(elsewhere)
    with pytest.raises(ValueError, match="linked"):
        storage.copy_model(pair[0], drive)
    assert not list(elsewhere.iterdir())
    pair[1].unlink()
    with pytest.raises(ValueError, match="Incomplete"):
        storage.copy_model(pair[0], drive)
