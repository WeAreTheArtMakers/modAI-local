"""Installing a model that is already on the computer: menus, places, moving, short names. No model is loaded."""
import json
import os
from pathlib import Path
import struct
from types import SimpleNamespace

import pytest

import orchestrator
from modai import interactive, model_install as m
from modai.models import library, storage
from modai.models.llamacpp import PREFIX


def text(s):
    return struct.pack("<Q", len(s)) + s.encode()


def gguf(path, kind="model", part=0, parts=1, arch="gemma4"):
    meta = [text("general.architecture") + struct.pack("<I", 8) + text(arch),
            text("general.type") + struct.pack("<I", 8) + text(kind)] if not part else []
    if parts > 1:
        meta += [text("split.no") + struct.pack("<II", 4, part), text("split.count") + struct.pack("<II", 4, parts)]
    blob = b"GGUF" + struct.pack("<IQQ", 3, 1, len(meta)) + b"".join(meta) + text(f"blk.{part}.weight") + struct.pack("<IQIQ", 1, 8, 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob.ljust((len(blob) + 31) // 32 * 32 + 32, b"\0"))
    return path


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    root = (tmp_path / "home").resolve()
    root.mkdir()
    monkeypatch.setenv("HOME", str(root))
    monkeypatch.setenv("MODAI_SPOTLIGHT", "0")
    monkeypatch.delenv("MODAI_GGUF_DIR", raising=False)
    monkeypatch.setattr(library, "mounted_volumes", lambda: [])
    monkeypatch.setattr(orchestrator, "DEFAULT_CONFIG", root / ".modai/config.json")
    # the disks of the real computer do not belong in a test
    monkeypatch.setattr(m.sys, "platform", "test")
    return root


UI = SimpleNamespace(language="tr", t=lambda tr, en: tr, event=lambda *a: None)


class Screen:
    """Answers menus by the start of a label, and remembers what was shown."""

    def __init__(self, *answers, typed=(), folder=None):
        self.answers, self.typed, self.folder, self.seen = list(answers), list(typed), folder, []

    def choose(self, title, options, **more):
        self.seen.append((title, options, more))
        answer = self.answers.pop(0)
        if answer is None:
            return None
        found = [i for i, o in enumerate(options) if o[0].startswith(answer)]
        assert found, (answer, [o[0] for o in options])
        return found[0]

    def edit_task(self, **more):
        return self.typed.pop(0)

    def select_directory(self, start):
        return self.folder

    def message(self, title, lines):
        self.seen.append((title, lines, {}))

    def clear(self):
        pass


def test_from_downloads_left_in_place(home):
    path = gguf(home / "Downloads/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive-Q8_K_P.gguf")
    screen = Screen("Gemma-4-E4B", "Olduğu yerde", "Şimdi kullan")
    result = m.run(UI, screen)
    assert result["action"] == "use" and result["model"] == PREFIX + str(path)
    assert result["name"] == "gemma-4-e4b-uncensored" and storage.model_path("@" + result["name"]) == str(path)
    assert "gemma4" in screen.seen[1][2]["footer"][0] and "Bellek" in screen.seen[1][2]["footer"][1]
    # now it is installed and no longer offered as new
    screen = Screen("▸ Yüklü modeller (1)", "Gemma", "Kısa adı", "Daha sonra", None, None, typed=["Gemma"])
    assert m.run(UI, screen) is None
    assert library.alias_of(path) == "gemma" and not any(o[0].startswith("Gemma") for o in screen.seen[0][1])


@pytest.mark.parametrize("how,stays", [("Taşı", False), ("Kopyala", True)])
def test_split_model_to_a_chosen_folder(home, how, stays):
    files = [gguf(home / f"Downloads/Big Model-Q4_K_M-{i + 1:05}-of-00002.gguf", part=i, parts=2) for i in range(2)]
    content = [f.read_bytes() for f in files]
    target = home / "Benim Modellerim"
    target.mkdir()
    screen = Screen("Big Model", "Başka bir klasör", how, "Daha sonra", folder=target)
    result = m.run(UI, screen)
    new = target / "Big Model-Q4_K_M"
    assert result["model"] == PREFIX + str(new / files[0].name) and result["name"] == "big-model"
    assert [(new / f.name).read_bytes() for f in files] == content
    assert [f.exists() for f in files] == [stays] * 2
    assert result["moved_from"] == ("" if stays else str(files[0]))
    assert not list(target.glob(".modai-copy-*"))


def test_cancel_and_failure_leave_the_original(home, monkeypatch):
    path = gguf(home / "Downloads/A.gguf")
    real = storage._copy_verified

    def stopped(*args):
        real(*args)
        raise KeyboardInterrupt
    monkeypatch.setattr(storage, "_copy_verified", stopped)
    screen = Screen("A", "MODAI klasörü", "Kopyala", None)
    assert m.run(UI, screen) is None
    assert screen.seen[3][0] == "VAZGEÇİLDİ" and path.exists() and not list(m.model_home().iterdir())
    monkeypatch.setattr(storage, "_change", lambda *a, **k: (_ for _ in ()).throw(OSError("registry")))
    monkeypatch.setattr(storage, "_copy_verified", real)
    for how in ("Kopyala", "Taşı"):
        assert m.run(UI, Screen("A", "MODAI klasörü", how, None)) is None
        assert path.exists() and not list(m.model_home().iterdir())


def test_an_interrupted_move_puts_the_files_back(home, monkeypatch):
    files = [gguf(home / f"Downloads/B-{i + 1:05}-of-00002.gguf", part=i, parts=2) for i in range(2)]
    rename, calls = os.rename, []

    def broken(a, b):
        calls.append(a)
        if len(calls) == 2:
            raise OSError("disk")
        return rename(a, b)
    monkeypatch.setattr(storage.os, "rename", broken)
    with pytest.raises(OSError, match="disk"):
        storage.copy_model(files[0], home, root=home / "x", move=True)
    assert all(f.exists() for f in files) and not list((home / "x").iterdir())


def test_a_move_from_another_disk_deletes_only_an_unchanged_original(home, monkeypatch):
    real = storage._copy_verified
    stat = Path.stat

    def two_disks(self, **more):
        row = stat(self, **more)
        fields = {k: getattr(row, k) for k in dir(row) if k.startswith("st_")}
        return SimpleNamespace(**{**fields, "st_dev": 1 if "Downloads" in str(self) else 2})
    for name, changed in (("C", False), ("D", True)):
        path = gguf(home / f"Downloads/{name}.gguf")

        def copy(src, dest, step=None, touch=changed):
            digest = real(src, dest, step)
            if touch:
                os.utime(src, ns=(1, 1))
            return digest
        with monkeypatch.context() as patch:
            patch.setattr(storage, "_copy_verified", copy)
            patch.setattr(Path, "stat", two_disks)
            new = storage.copy_model(path, home, root=home / "x", move=True, step=lambda *a: None)
        assert new.exists() and path.exists() == changed


def test_browse_type_and_refuse(home):
    gguf(home / "Downloads/deep/model/X-Q8_0.gguf")
    screen = Screen("▸ Klasörlerde", "▸ deep", "▸ model", "● X-Q8_0", "Olduğu yerde", "Daha sonra")
    assert m.run(UI, screen)["name"] == "x"
    odd = gguf(home / "Başka Yer/My Model.gguf")
    for raw in (str(odd).replace(" ", "\\ "), f"'{odd}'", "file://" + str(odd).replace(" ", "%20"), "~/Başka Yer/My Model.gguf"):
        assert m.typed_path(raw) == odd
    patch = gguf(home / "Downloads/coder.gguf", kind="adapter")
    screen = Screen(None)
    assert m.run(UI, screen, str(patch)) is None
    assert screen.seen[0][0] == "MODEL YÜKLENEMEDİ" and "adapter" in screen.seen[0][1][1] and patch.exists()
    screen = Screen("▸ Yolu yaz", None, typed=["/yok/a.gguf"])
    assert m.run(UI, screen) is None and "bulunamadı" in screen.seen[1][2]["footer"][0]


def test_patches_and_vocabularies_are_not_offered(home):
    gguf(home / "Downloads/coder.gguf", kind="adapter")
    (home / "Downloads/ggml-vocab-x.gguf").write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, 0))
    gguf(home / "Downloads/real.gguf")
    screen = Screen(None)
    m.run(UI, screen)
    assert [o[0] for o in screen.seen[0][1] if o[0][0] != "▸"] == ["real"]
    assert m.title(home / "gemma3-4b/model.gguf") == "gemma3-4b-model"


def test_files_of_other_programs_are_only_copied(home):
    path = gguf(home / ".lmstudio/models/me/L.gguf")
    screen = Screen("L", "MODAI klasörü", "Kopyala", "Daha sonra")
    m.run(UI, screen)
    assert [o[0] for o in screen.seen[2][1]] == ["Kopyala"] and path.exists()


def test_short_names_are_unique_and_checked(home):
    a, b = gguf(home / "Downloads/one/Same-Q4_K_M.gguf"), gguf(home / "Downloads/two/Same-Q8_0.gguf", arch="llama")
    library.pin(a, alias=m.short_name(a))
    library.pin(b, alias=m.short_name(b))
    assert (library.alias_of(a), library.alias_of(b)) == ("same", "same-2")
    screen = Screen("Kısa adı", "Daha sonra", typed=["same"])
    m.finish(UI, screen, b)
    assert "başka bir modelde" in screen.seen[1][2]["footer"][0] and library.alias_of(b) == "same-2"


def test_default_and_a_moved_default_are_saved(home, monkeypatch):
    path = gguf(home / "Downloads/G-Q8_0.gguf")
    chosen = []

    def switch(agent, ui, dashboard, name):
        chosen.append(name)
        agent.settings.model = name
    monkeypatch.setattr(orchestrator, "switch_model", switch)
    agent = SimpleNamespace(settings=SimpleNamespace(model="qwen"))
    assert orchestrator.install_model(agent, UI, Screen("G", "Olduğu yerde", "Kullan ve varsayılan"))
    config = json.loads(orchestrator.DEFAULT_CONFIG.read_text())
    assert config["model"] == PREFIX + str(path) == chosen[0]
    # moving the default model to another place keeps the setting valid
    assert orchestrator.install_model(agent, UI, Screen("MODAI klasörü", "Taşı", "Daha sonra"), str(path))
    new = str(m.model_home() / "G-Q8_0/G-Q8_0.gguf")
    assert json.loads(orchestrator.DEFAULT_CONFIG.read_text())["model"] == PREFIX + new == chosen[1]
    assert library.alias_of(new) == "g" and not path.exists()


def test_model_command_accepts_the_short_name(home, monkeypatch):
    path = gguf(home / "Downloads/H.gguf")
    library.pin(path, alias="hh")
    seen = []
    agent = SimpleNamespace(settings=SimpleNamespace(model="x", auto_model=True), client=None, select_model=seen.append)
    monkeypatch.setattr(interactive, "claude_active", lambda a: False)
    monkeypatch.setattr(interactive, "memory_models", lambda a: [])
    monkeypatch.setattr(interactive, "conversation", lambda a: SimpleNamespace(turns=[]))
    interactive.switch_model(agent, UI, None, "@hh")
    assert seen == [PREFIX + str(path)]


def test_progress_line_ends_at_100(capsys):
    step = m.progress(UI, 100)
    step(100, False)
    step(100, True)
    assert "100% · doğrulanıyor" in capsys.readouterr().out
