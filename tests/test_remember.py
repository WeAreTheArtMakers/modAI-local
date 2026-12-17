"""A folder's conversation can outlive the session, only when the user asks for it there."""

import json
import os
import stat
import time
from types import SimpleNamespace

import orchestrator
from config import Settings
from modai.conversation import Conversation, ConversationStore, conversation
from runtime_context import get_workspace, set_workspace


class _UI:
    language = "tr"

    def __init__(self):
        self.events = []

    @staticmethod
    def t(tr, en):
        return tr

    def event(self, kind, message):
        self.events.append((kind, message))


def _agent(root, profile="guarded"):
    return SimpleNamespace(settings=Settings(model="lmstudio:qwen", privacy_profile=profile), conversation_root=root)


def test_nothing_is_written_until_the_user_turns_remembering_on(tmp_path):
    store = ConversationStore(tmp_path / "talk")
    talk = Conversation(str(tmp_path), store)
    talk.add("liste nedir", "Liste sıralı bir koleksiyondur.", "chat", "lmstudio:qwen")
    assert not (tmp_path / "talk").exists() and not talk.remembering


def test_a_remembered_folder_is_restored_redacted_and_owner_only(tmp_path):
    store = ConversationStore(tmp_path / "talk")
    talk = Conversation(str(tmp_path), store)
    talk.add("liste nedir", "Liste sıralı bir koleksiyondur.", "chat", "lmstudio:qwen")
    talk.remember(True)
    talk.add("anahtarım sk-proj-abcdefghijklmnopqrstuvwxyz0123456789 neden çalışmıyor", "Kontrol edin.", "chat")
    path = store.path(str(tmp_path))
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(tmp_path / "talk").st_mode) == 0o700
    assert "sk-proj-abcdefghijklmnopqrstuvwxyz0123456789" not in path.read_text(encoding="utf-8")
    again = Conversation(str(tmp_path), store)
    assert again.restored == 2 and again.turns[0].answer == "Liste sıralı bir koleksiyondur."
    assert again.messages(6000)[0] == {"role": "user", "content": "liste nedir"}


def test_another_folder_never_sees_the_conversation(tmp_path):
    store = ConversationStore(tmp_path / "talk")
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    talk = Conversation(str(tmp_path / "a"), store)
    talk.add("soru", "yanıt", "chat")
    talk.remember(True)
    assert Conversation(str(tmp_path / "b"), store).turns == []
    # A file copied under another folder's name is ignored, not shown.
    store.path(str(tmp_path / "a")).rename(store.path(str(tmp_path / "b")))
    assert Conversation(str(tmp_path / "b"), store).turns == []


def test_old_turns_are_not_restored(tmp_path):
    store = ConversationStore(tmp_path / "talk")
    talk = Conversation(str(tmp_path), store)
    talk.add("eski", "yanıt", "chat")
    talk.turns[0].at = time.time() - 40 * 86400
    talk.remember(True)
    assert Conversation(str(tmp_path), store).turns == []


def test_forget_empties_and_off_deletes(tmp_path):
    store = ConversationStore(tmp_path / "talk")
    talk = Conversation(str(tmp_path), store)
    talk.add("soru", "yanıt", "chat")
    talk.remember(True)
    talk.clear()
    assert json.loads(store.path(str(tmp_path)).read_text(encoding="utf-8"))["turns"] == []
    talk.remember(False)
    assert not store.path(str(tmp_path)).exists() and not talk.remembering


def test_the_command_saves_restores_and_announces(tmp_path):
    previous = get_workspace()
    set_workspace(str(tmp_path))
    try:
        agent, ui = _agent(tmp_path / "talk"), _UI()
        conversation(agent).add("Python'da liste nedir?", "Sıralı koleksiyon.", "chat", "lmstudio:qwen")
        orchestrator.remember_command(agent, ui, "aç")
        assert ("ok", "Bu klasörün sohbeti hatırlanacak · 1 soru kaydedildi") in ui.events
        fresh, ui = _agent(tmp_path / "talk"), _UI()  # modai opened again in the same folder
        orchestrator.announce_restored(fresh, ui)
        assert ui.events[0][0] == "hint" and ui.events[0][1].startswith(
            "Önceki sohbet geri yüklendi · 1 soru · son soru 1 dk önce: \"Python'da liste nedir?\"")
        orchestrator.announce_restored(fresh, ui)
        assert len(ui.events) == 1  # once
    finally:
        set_workspace(previous)


def test_strict_privacy_never_writes_the_conversation(tmp_path):
    previous = get_workspace()
    set_workspace(str(tmp_path))
    try:
        agent, ui = _agent(tmp_path / "talk", profile="strict"), _UI()
        conversation(agent).add("soru", "yanıt", "chat")
        orchestrator.remember_command(agent, ui, "aç")
        assert ui.events[0][0] == "warn" and not (tmp_path / "talk").exists()
    finally:
        set_workspace(previous)


def test_changing_folders_starts_that_folders_conversation(tmp_path):
    previous = get_workspace()
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    try:
        agent = _agent(tmp_path / "talk")
        set_workspace(str(tmp_path / "a"))
        conversation(agent).add("a sorusu", "yanıt", "chat")
        set_workspace(str(tmp_path / "b"))
        assert conversation(agent).turns == []
    finally:
        set_workspace(previous)
