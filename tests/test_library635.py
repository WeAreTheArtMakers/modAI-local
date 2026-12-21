"""No Mac, indexed folders, removable drives, or local model required."""
import os
from types import SimpleNamespace
import tempfile
from unittest.mock import Mock

import pytest

from modai import model_picker
from modai.core import repair_cli, verified_programs as programs
from modai.core.function_synthesis import Contract
from modai.models import compact, compact_session, library, llamacpp, storage
from modai.models.window_store import WindowStore


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    root = tmp_path / "home"
    root.mkdir()
    monkeypatch.setenv("HOME", str(root))
    monkeypatch.delenv("MODAI_GGUF_DIR", raising=False)
    monkeypatch.setenv("MODAI_SPOTLIGHT", "0")
    return root


def put(path, content=b"GGUF"):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(content)
    return path


def test_download_group_without_copies(home, monkeypatch, tmp_path):
    folder = home / "Downloads/Qwen"
    a, b = [put(folder / f"Qwen4-35B-{n:05}-of-00002.gguf") for n in (1, 2)]
    before = [p.stat() for p in (a, b)]
    put(folder / "Qwen4-PLE-q4.gguf")
    put(folder / "mmproj.gguf")
    put(folder / "metal/compact/Compact.gguf")
    put(folder / "broken.gguf", b"<html>")
    (folder / "loop").symlink_to(folder)
    (folder / "linked.gguf").symlink_to(a)
    assert library.inventory() == [("llamacpp:"+str(a), 8, 2, False)]
    assert storage.model_path("Qwen4 35B") == str(a)
    assert model_picker.label("llamacpp:"+str(a)) == "Qwen4-35B · GGUF"
    monkeypatch.setattr("modai.models.gguf_info.inspect_model", lambda first: (None, [first,b]))
    assert library.pin(b) == a
    monkeypatch.chdir(tmp_path)
    assert library.inventory()[0][3] and "2 shards" in library.detail(library.inventory()[0])
    assert library.registry().stat().st_mode & 0o077 == 0
    assert not list((home/".modai").rglob("*.gguf"))
    assert [p.stat().st_ino for p in (a,b)] == [s.st_ino for s in before]
    b.unlink()
    assert not library.inventory("llamacpp:"+str(a))
    with pytest.raises(ValueError):
        llamacpp.identifier(str(a))


def test_saved_reference_rechecks_volume_and_each_file(tmp_path, monkeypatch):
    volume = {"uuid": "A"}
    monkeypatch.setattr(storage, "_volume", lambda path: volume)
    path = put(tmp_path/"external"/"Agent.gguf")
    assert not library.inventory()
    assert storage.main(["pin", str(path)]) == 0
    assert len(library.inventory()) == 1
    volume["uuid"] = "B"
    assert not library.inventory("llamacpp:"+str(path))
    with pytest.raises(ValueError, match="changed"):
        library.pin(path)
    volume["uuid"] = "A"
    assert library.inventory()
    path.write_bytes(b"GGUF-new")
    assert not library.inventory()
    library.pin(path, confirm=True)
    assert library.inventory()[0][1] == 8
    assert storage.main(["forget", str(path)]) == 0
    assert not library.inventory() and path.exists()


def test_picker_filters_and_can_escape(home):
    a = put(home / "Models/Qwen4-35B.gguf")
    put(home / "Downloads/another.gguf")
    ui = SimpleNamespace(language="tr", t=lambda tr, en: tr)
    screen = SimpleNamespace(choose=Mock(side_effect=[2,0,None]), edit_task=lambda **k:"qwen4 35b")
    assert model_picker.pick(ui, screen) == "llamacpp:"+str(a)
    assert model_picker.pick(ui, screen) is None


def test_picker_adds_path_with_spaces(tmp_path):
    path = put(tmp_path / "Mobile SSD/Models/Q.gguf")
    ui = SimpleNamespace(language="en", t=lambda tr, en: en)
    screen = SimpleNamespace(choose=Mock(side_effect=[1,0]), edit_task=lambda **k:str(path.parent))
    assert model_picker.pick(ui, screen) == "llamacpp:"+str(path)
    assert storage.registered_roots() == [path.parent]


def test_group_scan_is_bounded_and_skips_links(tmp_path):
    root = tmp_path/"external"
    put(root/"deep/inside/model.gguf")
    put(root/".hidden/unsafe.gguf")
    put(root/"Trash/unsafe.gguf")
    put(root/"box.app/unsafe.gguf")
    os.mkfifo(root/"pipe.gguf")
    assert not list(library.walk([root], limit=1))
    assert len(list(library.walk([root]))) == 1


def test_missing_or_swapped_lab_stops_explicit_launch(monkeypatch, tmp_path):
    flags = ["--library","--learn","--allow-write","--trust-project-commands"]
    with pytest.raises(SystemExit):
        repair_cli.arguments(flags)
    monkeypatch.setattr(library,"compact_record",lambda p: dict(lab=str(p),identity="1"))
    library.register_compact(tmp_path)
    first, second = [repair_cli.arguments(flags) for _ in range(2)]
    assert str(tmp_path) in first
    assert first[first.index("--compact-checkpoint")+1] != second[second.index("--compact-checkpoint")+1]
    monkeypatch.setattr(library,"compact_record",lambda p: dict(lab=str(p),identity="2"))
    with pytest.raises(SystemExit):
        repair_cli.arguments(flags)


def test_batch_stops_before_next_checkout(tmp_path):
    for p in ("a", "b"):
        (tmp_path/p/".git").mkdir(parents=True)
    run = Mock(return_value=1)
    flags = ["--project",str(tmp_path/"a"),"--project",str(tmp_path/"b"),
             "--library","--learn","--allow-write","--trust-project-commands"]
    assert repair_cli.batch(flags, run) == 1 and run.call_count == 1
    assert compact_session.current.get() is None
    with pytest.raises(SystemExit):
        repair_cli.batch(flags+["--project",str(tmp_path/"a")], run)


def test_reuse_requires_reset_and_same_worker(tmp_path, monkeypatch):
    class Process:
        def __init__(self):
            self.stdout, self.reply = os.pipe()
            self.stdout = os.fdopen(self.stdout, "rb")
            self.stdin = tempfile.TemporaryFile()
            self.kill = Mock()
            self.wait = Mock()

        def poll(self):
            return None

    def engine(key):
        return SimpleNamespace(process=None, record=dict(holds=0,mode="normal"), pool_key=key,
                               rank_completed=True, features={"reset-v1"}, store=Mock(transfer=tempfile.TemporaryFile()),
                               active=Mock(is_set=lambda:False),stopped=Mock(is_set=lambda:False))

    monkeypatch.setattr(compact_session,"owned_usage",lambda p:(123,567))
    with compact_session.Batch() as batch:
        a, b, c = engine("A"), engine("A"), engine("B")
        p = a.process = Process()
        a.store.transfer.write(b"private")
        a.store.transfer.flush()
        def reset(cmd):
            assert cmd == "RESET"
            os.write(p.reply, b"RESET OK\n")
        a.send = b.send = reset
        a.record["holds"] = 1
        batch.park(a)
        assert batch.owner is None
        a.record["holds"] = 0
        batch.park(a)
        assert not a.process and batch.take(b)
        assert b.store.transfer.read() == b"" and b.process == p and b.read_offset == 567
        batch.park(b)
        assert not batch.take(c) and p.kill.called
        os.close(p.reply)
        for e in (a,b,c):
            e.store.transfer.close()


def test_session_replays_prefill_never_answer(monkeypatch, tmp_path):
    monkeypatch.setattr("modai.models.window_store.identity",lambda *a:"key")
    monkeypatch.setattr(compact,"codec",lambda *a:"OK")
    e = compact.CompactEngine.__new__(compact.CompactEngine)
    e.record = {}
    e.lab = e.control = e.pack = tmp_path
    verbs = []
    def segment(verb, ids, limit):
        verbs.append(verb)
        if verb == "SEED":
            e.store.transfer.seek(0)
            e.store.transfer.truncate()
            e.store.transfer.write(b"state")
        return [99], {}
    e._segment = segment
    e._restore = lambda cells, digest: e.store.verify_restored(digest)
    for i in range(3):
        if i == 2:
            (tmp_path/"readiness-v1.bin").write_bytes(b"truncated")
        e.store = WindowStore(tmp_path/"private",tmp_path/"checkout")
        try:
            e._probe_session([1,2,3],6)
            assert e.store.path.name == "window.bin" and not e.store.path.exists()
        finally:
            e.store.close()
    assert verbs == ["SEED","PROBE","SEED"]


def test_verified_recipes_need_behavior_and_two_opt_ins(monkeypatch, tmp_path):
    def specs(name, delta=0):
        return [Contract("maths",name,("arg1",),tuple(((x,),x*x+delta) for x in (2,3,4,5)))]
    _, receipt = programs.build(specs("square"),lambda:None,None)
    assert receipt["checked"] == 4 and not receipt["reused"]
    memory = dict(share=True, programs=[dict(id="candidate", **receipt)],
                  attempts=[dict(id="candidate",result="passed")])
    monkeypatch.setattr(programs, "verified", lambda search,shared: [{"project_intelligence":memory}] if shared else [])
    def recall(share, delta=0):
        prior = programs.history(tmp_path,{},True,share)
        return programs.build(specs("renamed",delta),lambda:None,prior)[1]["reused"]
    assert recall(True) == 1 and not recall(False) and not recall(True,1)
    memory["attempts"][0]["result"] = "failed"
    assert not recall(True)
    memory["attempts"][0]["result"] = "passed"
    memory["programs"][0]["recipes"] = [["exec","text","arbitrary"]]
    assert not recall(True)
