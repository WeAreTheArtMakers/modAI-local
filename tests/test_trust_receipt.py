"""Trust receipt: every interactive request says what reached the network, which
files changed, and how to take the change back.

Observed on 2026-12-16: a weather question became a coding run that wrote an
unrelated index.html into a folder without Git. auto_rollback was off, so MODAI
kept no copy and offered no way back. Undo now covers every direct run in any
folder, and it never overwrites a file the user changed after the run.
"""

import json
import socket
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import orchestrator
from config import Settings
from modai import egress, interactive
from modai.core.checkpoints import UndoConflict, UndoJournal
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy
from runtime_context import set_workspace


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path / "runs")
    root = tmp_path / "workspace"
    root.mkdir()
    return root


def _tools(root, run_dir):
    tools = CodingTools(root, ToolPolicy(Capabilities(write=True)), run_dir / "logs")
    tools.undo = UndoJournal(root, run_dir, "guarded")
    return tools


def test_undo_restores_edits_and_removes_created_files(tmp_path):
    root, run = tmp_path / "ws", tmp_path / "run"
    root.mkdir(), run.mkdir()
    (root / "app.py").write_text("print('original')\n")
    (root / "app.py").chmod(0o640)
    tools = _tools(root, run)
    tools.write("app.py", "print('changed')\n")
    tools.edit("app.py", [{"old": "changed", "new": "changed twice"}])
    tools.write("site/index.html", "<!doctype html>")
    journal = UndoJournal(root, run, "guarded")  # reloaded from disk, as /undo does later
    assert journal.changes() == [("app.py", "modified", "ours"), ("site/index.html", "created", "ours")]
    assert journal.undo() == [("app.py", "modified"), ("site/index.html", "created")]
    assert (root / "app.py").read_text() == "print('original')\n"
    assert (root / "app.py").stat().st_mode & 0o777 == 0o640
    assert not (root / "site/index.html").exists()
    assert UndoJournal(root, run, "guarded").changes() == []


def test_undo_never_overwrites_a_later_user_edit(tmp_path):
    root, run = tmp_path / "ws", tmp_path / "run"
    root.mkdir(), run.mkdir()
    (root / "a.py").write_text("a = 1\n")
    tools = _tools(root, run)
    tools.write("a.py", "a = 2\n")
    tools.write("b.py", "b = 2\n")
    (root / "b.py").write_text("b = 'mine'\n")  # the user kept working
    with pytest.raises(UndoConflict) as caught:
        UndoJournal(root, run, "guarded").undo()
    assert caught.value.paths == ["b.py"]
    assert (root / "a.py").read_text() == "a = 2\n", "all or nothing: no file was restored"


def test_journal_never_blocks_a_write_after_a_command_changed_the_file(tmp_path):
    root, run = tmp_path / "ws", tmp_path / "run"
    root.mkdir(), run.mkdir()
    (root / "a.py").write_text("x = 1\n")
    tools = _tools(root, run)
    tools.write("a.py", "x = 2\n")
    (root / "a.py").write_text("x = 2  # formatted\n")  # e.g. a formatter run through bash
    tools.write("a.py", "x = 3\n")
    UndoJournal(root, run, "guarded").undo()
    assert (root / "a.py").read_text() == "x = 1\n"


def test_a_file_the_user_already_deleted_counts_as_undone(tmp_path):
    root, run = tmp_path / "ws", tmp_path / "run"
    root.mkdir(), run.mkdir()
    _tools(root, run).write("stray.html", "x")
    (root / "stray.html").unlink()
    journal = UndoJournal(root, run, "guarded")
    assert journal.changes() == [("stray.html", "created", "restored")]
    assert journal.undo() == []


class _UI:
    language = "tr"

    def __init__(self):
        self.events, self.finals = [], []

    @staticmethod
    def t(tr, en):
        return tr

    def event(self, kind, message):
        self.events.append((kind, message))

    def final(self, text, status=None):
        self.finals.append((text, status))


def test_direct_run_is_undoable_and_receipt_names_the_files(home, monkeypatch):
    (home / "total.py").write_text("def total():\n    return 1\n")
    client = Mock(spec=["chat"])
    client.chat.side_effect = [
        {"message": {"content": "", "tool_calls": [{"id": "a", "function": {
            "name": "write", "arguments": {"path": "total.py", "content": "def total():\n    return 2\n"}}}]}},
        {"message": {"content": "", "tool_calls": [{"id": "b", "function": {
            "name": "write", "arguments": {"path": "notes.txt", "content": "done\n"}}}]}},
        {"message": {"content": "Done"}}]
    agent = orchestrator.Orchestrator(Settings(model="mock", workspace=str(home), stream_output=False,
                                               repair_rounds=0, internet_enabled=False), client=client)
    set_workspace(home)
    ui = _UI()
    orchestrator.interactive_request(agent, ui, None, "total.py dosyasını düzelt", write_allowed=True)
    run_id = next((home.parent / "runs").iterdir()).name
    note = [message for kind, message in ui.events if message.startswith("Makbuz")][-1]
    assert note == f"Makbuz · ağ: yok · 2 dosya değişti: notes.txt, total.py · geri al: /geri-al {run_id}"
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: False)
    interactive.undo_run(agent, ui, None)  # no terminal: the plan is shown, nothing changes
    assert "Hiçbir dosya değişmedi" in ui.finals[-1][0] and (home / "notes.txt").exists()
    interactive.undo_run(agent, ui, None, confirm=True)
    assert (home / "total.py").read_text() == "def total():\n    return 1\n"
    assert not (home / "notes.txt").exists()
    state = json.loads((home.parent / "runs" / run_id / "state.json").read_text())
    assert sorted(state["undo"]["paths"]) == ["notes.txt", "total.py"]
    interactive.undo_run(agent, ui, None, confirm=True)
    assert ui.finals[-1][0] == "Bu klasörde geri alınacak görev değişikliği yok."


def test_answers_without_side_effects_still_get_a_receipt(monkeypatch):
    agent = SimpleNamespace(settings=Settings(model="fake-local", auto_model=False), explicit_model=False,
                            cloud_coder=None)
    monkeypatch.setattr(orchestrator, "ask_local", lambda a, u, q, history=(): SimpleNamespace(content="Merhaba!"))
    ui = _UI()
    orchestrator.interactive_request(agent, ui, None, "merhaba")
    assert ui.events[-1] == ("hint", "Makbuz · ağ: yok · dosya: değişmedi")


def test_ledger_records_where_and_why_but_never_loopback(monkeypatch):
    monkeypatch.setitem(egress._state, "log", None)
    egress.install()
    opened = []
    monkeypatch.setitem(egress._state, "original", lambda address, *a, **k: opened.append(address) or "socket")
    position = egress.mark()
    with egress.purpose("weather"):
        assert socket.create_connection(("api.open-meteo.com", 443)) == "socket"
    socket.create_connection(("127.0.0.1", 1234))
    socket.create_connection(("192.168.1.20", 1234))
    entries = egress.since(position)
    assert opened == [("api.open-meteo.com", 443), ("127.0.0.1", 1234), ("192.168.1.20", 1234)]
    assert [(e["host"], e["scope"], e["purpose"]) for e in entries] == [
        ("api.open-meteo.com", "internet", "weather"), ("192.168.1.20", "lan", "")]
    text = interactive.render_ledger(_UI(), entries)
    assert "api.open-meteo.com:443" in text and "hava durumu" in text and "yerel ağ" in text
    assert "içerik kaydedilmez" in text
    receipt = interactive.receipt(_UI(), entries)
    assert receipt == "Makbuz · ağ: api.open-meteo.com, 192.168.1.20 · dosya: değişmedi · ayrıntı: /ağ"


def test_ledger_history_is_owner_only_and_holds_no_content(tmp_path, monkeypatch):
    log = tmp_path / "egress.jsonl"
    monkeypatch.setitem(egress._state, "log", log)
    with egress.purpose("update check"):
        egress.record("api.github.com", 443)
    row = json.loads(log.read_text().splitlines()[-1])
    assert set(row) == {"time", "host", "port", "scope", "purpose"} and row["purpose"] == "update check"
    assert log.stat().st_mode & 0o777 == 0o600


def test_empty_ledger_says_so():
    assert interactive.render_ledger(_UI(), []).startswith("Bu oturumda MODAI bu bilgisayarın dışına hiç")
