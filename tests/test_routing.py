"""Talk is answered as talk. Observed on 29 December 2026 with a Gemma 4 model: a question about an app installer
started a read-only run, and "let's fix this" with the error from macOS wrote an index.html."""
from types import SimpleNamespace

import pytest

import orchestrator
from modai import interactive
from modai.conversation import conversation
from modai.routing import confirms, route
from test_about_routing import _UI, _agent

FIRST = ("bir uygulama çalıştırıcam ama setup dosyasını uygulama açmıyor setup yüklerken dosya yolu burada "
         "/Volumes/Example_Installer.pkg/Example_Installer.pkg bunu sorunsuz kurmama yardımcı ol")
SECOND = ("installer: Error - the package path specified was invalid: '/Volumes/Example_Installer.pkg'. ↵ (base) me@mac ~ % "
          " hatası verdi dosyaya çift tıklayınca hata alıyorum Apple could not verify “Example_Installer.pkg” is free of "
          "malware that may harm your Mac or compromise your privacy. bunu düzeltelim")


@pytest.mark.parametrize("text, previous, expected", [
    (FIRST, None, "chat"), (SECOND, "chat", "chat"), (SECOND, "change", "chat"),
    ("bunu düzeltelim", "chat", "chat"), ("bunu düzelt", "change", "change"), ("bunu duzelt", "inspect", "change"),
    ("make it blue", "change", "change"), ("make it shorter", "chat", "chat"),
    ("şimdi bluetooth'umu düzelt", "change", "chat"), ("neden değiştirdin", "change", "chat"),
    ("uygulama açılmıyor", None, "chat"), ("the app keeps crashing on my mac, fix it", None, "chat"),
    ("bana bir şiir yaz", None, "chat"), ("şu maili ingilizceye çevir: merhaba", None, "chat"),
    ("bu fonksiyonu nasıl düzeltirim", None, "inspect"), ("bu fonksiyonu düzeltebilir misin", None, "change"),
    ("okay, implement that function", "chat", "change"), ("mac için bir menü çubuğu uygulaması yap", None, "change"),
    ("README.md dosyasına kurulum adımlarını ekle", "chat", "change"), ("menuye iletisim butonu ekle", None, "change"),
    ("README'de lisans için ne yazıyor", None, "inspect"), ("bunu style.css olarak kaydet", "chat", "change"),
    ("ana sayfaya arama kutusu koy", None, "change"),
    ("burada örnek bir css kodu ver, projeye dokunma", None, "chat"),
    ("projede hangi testler var, hiçbir şeyi değiştirme", None, "inspect"), ("bir hesap makinesi yap", "chat", "change"),
])
def test_talk_is_the_default_and_work_needs_an_object(text, previous, expected):
    assert interactive.request_intent(text, previous) == expected


def test_a_path_outside_the_folder_is_no_project_question(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    assert route(f"{tmp_path}/a.py dosyası ne yapıyor", None, tmp_path)[0] == "inspect"
    assert route("/opt/other/a.py dosyası ne yapıyor", None, tmp_path)[0] == "chat"


@pytest.fixture
def chat(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(interactive, "_generate", lambda agent, ui, messages, **k: asked.append(messages)
                        or SimpleNamespace(content="Şöyle yapabilirsin.", tool_calls=[], truncated=False))
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    monkeypatch.setattr(orchestrator, "get_workspace", lambda: str(tmp_path))
    return asked


def test_the_reported_conversation_is_answered_with_its_context(chat):
    agent, ui = _agent(), _UI()
    for text in (FIRST, SECOND):
        orchestrator.interactive_request(agent, ui, None, text, write_allowed=True)
    assert agent.runs == [] and [turn.kind for turn in conversation(agent).turns] == ["chat", "chat"]
    assert chat[1][1]["content"] == FIRST and chat[1][-1]["content"].endswith("bunu düzeltelim")
    orchestrator.interactive_request(agent, ui, None, "yap", write_allowed=True)
    assert agent.runs == []  # a problem of the computer never becomes a project by saying "do it"


def test_unclear_work_is_answered_and_started_by_a_word(chat):
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "bana haftalık bir çizelge hazırla", write_allowed=True)
    assert agent.runs == [] and any("bunu projede yapmam için: yap" in text for _, text in ui.events)
    orchestrator.interactive_request(agent, ui, None, "yap", write_allowed=True)
    assert agent.runs == ["bana haftalık bir çizelge hazırla"]
    assert confirms("Do it.") and not confirms("yap ama mavi olsun")


def test_a_project_question_in_an_empty_folder_is_talk(chat, tmp_path):
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "bu proje neden çalışmıyor", write_allowed=True)
    assert agent.runs == [] and conversation(agent).last.kind == "chat"
    (tmp_path / "app.py").write_text("x = 1\n")
    assert interactive.readable_project(tmp_path)
