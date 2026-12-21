import json
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from modai.core.contribution import contributors, BOT, LOGO
from modai.models import library, storage, llamacpp
from modai.models.slot_checkpoint import PromptSlot
from modai.quality import cli_acceptance, execution_repair


@pytest.fixture
def local_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_GGUF_DIR", raising=False)
    monkeypatch.setenv("MODAI_SPOTLIGHT", "0")
    return tmp_path


def test_alias_across_workspaces_without_copy(local_home, monkeypatch, capsys):
    directory = local_home/"outside"
    directory.mkdir()
    source = directory/"My Model.gguf"
    source.write_bytes(b"GGUF")
    assert storage.main(["pin", str(source), "--as", "Coder"]) == 0
    monkeypatch.chdir(directory)
    assert storage.model_path("@CODER") == str(source)
    assert storage.main(["list"]) == 0 and "@coder" in capsys.readouterr().out
    assert len(list(local_home.rglob("*.gguf"))) == 1
    assert not (local_home/".local/share/modai/models/My Model.gguf").exists()
    second = directory/"other.gguf"
    second.write_bytes(b"GGUF")
    with pytest.raises(ValueError, match="in use"):
        library.pin(second, alias="coder")
    with pytest.raises(ValueError):
        library.pin(second, alias="../../bad")
    moved = source.rename(directory/"moved.gguf")
    with pytest.raises(ValueError):
        storage.model_path("@coder")
    library.reconnect(source, moved)
    assert storage.model_path("@coder") == str(moved)
    moved.write_bytes(b"GGUF-changed")
    with pytest.raises(ValueError, match="changed"):
        storage.model_path("@coder")
    library.forget(moved)
    with pytest.raises(ValueError, match="Unknown"):
        storage.model_path("@coder")
    assert moved.exists()


def test_ssd_runtime_precedence_and_added_roots(local_home, monkeypatch):
    monkeypatch.delenv("MODAI_LLAMA_SERVER", raising=False)
    for engine in ("llama-b13513","llama-b13513-modai638"):
        path = local_home/".local/share/modai/runtimes"/engine/"llama-server"
        path.parent.mkdir(parents=True)
        path.touch()
        path.chmod(0o700)
        assert llamacpp.server_binary(ssd=True) == str(path)
    monkeypatch.setenv("MODAI_LLAMA_SERVER", "/bin/sh")
    assert llamacpp.server_binary(ssd=True) == "/bin/sh"
    for n, item in enumerate(("MODAI/Models", ".modai/models")):
        sub = local_home/item
        sub.mkdir(parents=True,exist_ok=True)
        (sub/f"q{n}.gguf").write_bytes(b"GGUF")
    assert len(library.inventory()) == 2


def test_contributor_stats_require_the_app(monkeypatch, capsys):
    def reply(data):
        monkeypatch.setattr("modai.core.contribution.subprocess.run",
                            lambda *a,**kw: NS(stdout=json.dumps(data)))
        return contributors("owner/repo")
    assert reply({}) == 2
    assert reply([dict(author=None)]) == 1
    account = dict(login=BOT,id=371922123,type="Bot",avatar_url=LOGO)
    assert reply([dict(author=dict(account,id=81),total=1)]) == 1
    assert reply([dict(author=account,total=4)]) == 0
    assert LOGO in capsys.readouterr().out
    with pytest.raises(ValueError):
        contributors("../foo/bar")


def fixture_slot(tmp_path, run, source=None, model_key="a"):
    directory = tmp_path/run
    directory.mkdir()
    def send(url,json,**kw):
        f = directory/json["filename"]
        info = dict(id_slot=0,filename=f.name)
        if "save" in url:
            f.write_bytes(b"snap")
            info.update(n_saved=5,n_written=4)
        else:
            assert f.read_bytes() == b"snap"
            info.update(n_restored=5,n_read=4)
        return NS(raise_for_status=lambda:None,json=lambda:info)
    client = NS(_directory=NS(name=str(directory)),http=NS(post=Mock(side_effect=send)),
                chat=Mock(return_value={"prompt_eval_count":5,"eval_count":1}))
    sess = NS(client=client,deadline=time.monotonic()+100,key=model_key,model="m",context=1024,receipt={})
    state = dict(workspace="repo",base_commit="sha",cli_contract={"target":"p.py"},resumed_from=source)
    return PromptSlot(sess,state,run,tmp_path/"cache")


def test_slot_restored_after_two_worker_restarts_and_removed(tmp_path):
    one = fixture_slot(tmp_path,"one")
    one.start(["test"])
    assert one.row["status"] == "saved"
    assert not one.file.stat().st_mode & 0o077
    one.finish(True)
    for pos, (run, source) in enumerate([("two","one"),("three","two")]):
        two = fixture_slot(tmp_path,run,source)
        two.start(["test"])
        assert two.row["status"] == "restored"
        two.session.client.chat.assert_not_called()
        two.finish(not pos)
    assert not list(one.root.iterdir())


@pytest.mark.parametrize("change", ["model","prompt","digest","expired","truncated"])
def test_slot_cannot_cross_tasks_or_accept_corruption(tmp_path,change):
    one = fixture_slot(tmp_path,"one")
    one.start(["q"])
    one.finish(True)
    if change == "digest":
        one.file.write_bytes(b"BAD!")
    if change == "expired":
        data = json.loads(one.meta.read_text())
        data["time"] = 0
        one.meta.write_text(json.dumps(data))
    if change == "truncated":
        one.file.write_bytes(b"")
    two = fixture_slot(tmp_path,"two","one","b" if change=="model" else "a")
    two.start(["y" if change=="prompt" else "q"])
    assert two.row["status"] in ("unavailable","saved")
    assert all("restore" not in call.args[0] for call in two.session.client.http.post.call_args_list)


@pytest.mark.parametrize("text,kind", [
    ("import sys\nprint('ERROR', file=sys.stderr)\n", "wrong_stream"),
    ("print(sys.argv[1])\n", "missing_sys")
])
def test_real_diagnostics_guide_recheck(tmp_path,text,kind):
    spec = dict(kind="argv", examples=[dict(args=["ERROR"],exit=0,output="ERROR")])
    program = tmp_path/"check.py"
    program.write_text(text)
    before = cli_acceptance.check(program,spec,time.monotonic()+15)
    assert before["failed"] == ["example 1"]
    proposed, evidence = execution_repair.propose(text, spec, before)
    assert evidence["kind"] == kind
    program.write_text(proposed)
    assert cli_acceptance.check(program,spec,time.monotonic()+15)["passed"] == 1
    assert execution_repair.propose(text,spec,dict(failed=["example 1"],diagnostics={"example 1":"exception"})) is None
