"""Questions must never start coding runs, and MODAI must answer questions about itself correctly.

Observed on a 16 GB Mac with qwen2.5-coder-1.5b and gemma-4-e2b:
"merhana sen kimsin seni nasıl kullanabilirim" and "seni kim yarattı" started
coding runs that rewrote index.html, styles.css and app.js for minutes. In chat,
the 1.5B model answered "Sen kendi kendini kullanabilirim." and "I'm using a
deep learning model". The settings editor offered a reply limit of 8192 next to
a context of 4096. The dashboard result screen did not show the question.
"""

from types import SimpleNamespace

import pytest

import orchestrator
from config import Settings
from modai import interactive
from tui import Dashboard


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


def _agent():
    agent = SimpleNamespace(settings=Settings(model="lmstudio:qwen2.5-coder-1.5b-instruct", auto_model=False),
                            explicit_model=False, cloud_coder=None, runs=[], _last_harness_status="completed")
    agent.run_task = lambda task, **kwargs: agent.runs.append(task) or "ok"
    return agent


@pytest.mark.parametrize("text", [
    "merhana sen kimsin seni nasıl kullanabilirim",
    "seni kim yarattı", "sen kimsin", "kimsin sen", "seni kim geliştirdi", "modai'yi kim geliştirdi",
    "ne yapabilirsin", "neler yapabilirsin", "nasıl kullanabilirim", "yardım", "modai nedir",
    "kendini tanıt", "adın ne", "hangi modelsin",
    "who are you", "who made you", "what can you do", "how do I use you", "help",
])
def test_questions_about_modai_are_answered_by_modai(text):
    assert interactive.request_intent(text) == "about"


@pytest.mark.parametrize("text, expected", [
    # A greeting with a typo is still a greeting.
    ("merhana", "chat"), ("meraba nasılsın", "chat"), ("selam modai", "chat"), ("iyi akşamlar", "chat"),
    # Work after the greeting or the question still runs.
    ("sen kimsin? app.py içindeki hatayı düzelt", "change"),
    ("merhaba, app.py içindeki hatayı düzelt", "change"),
    ("seni kim yaptı, bir hesap makinesi sayfası oluştur", "change"),
    ("bir hesap makinesi yap", "change"),
    ("kahve dükkanı için landing page", "change"),
    ("hello world programı yaz", "change"),
    # A statement without a verb or anything to build is answered, never run.
    ("todo list with dark mode", "chat"), ("teşekkürler", "chat"), ("tamam", "chat"),
    ("sen ne düşünüyorsun python mu go mu", "chat"), ("web sitesi kim yapar", "chat"),
    ("numpy nasıl kullanılır", "chat"),
    ("bu fonksiyonu nasıl kullanabilirim", "inspect"),
    ("Kadıköy hava durumu", "live"),
])
def test_only_work_starts_a_run(text, expected):
    assert interactive.request_intent(text) == expected


def test_greeting_tolerates_one_typo_but_not_other_words():
    assert interactive.greeting("merhana") and interactive.greeting("Selm!")
    assert not interactive.greeting("merhem") and not interactive.greeting("help")
    assert interactive.without_greeting("merhana sen kimsin") == "sen kimsin"
    assert interactive.without_greeting("Hello.py dosyasını düzelt") == "Hello.py dosyasını düzelt"


def test_identity_question_is_answered_instantly_without_a_model_or_a_run(monkeypatch):
    monkeypatch.setattr(interactive, "_generate", lambda *a, **k: pytest.fail("model used"))
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: pytest.fail("model check"))
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "merhana sen kimsin seni nasıl kullanabilirim",
                                     write_allowed=True)
    orchestrator.interactive_request(agent, ui, None, "seni kim yarattı", write_allowed=True)
    assert agent.runs == [] and len(ui.finals) == 2
    text, status = ui.finals[-1]
    assert status == "completed" and text.startswith("Ben MODAI")
    assert "We Are The Art Makers" in text and "LM Studio üzerindeki qwen2.5-coder-1.5b-instruct" in text
    assert "/geri-al" in text and "/görev GÖREV" in text
    assert ("hint", "MODAI yanıtı · model kullanılmadı · dosyalara dokunulmadı") in ui.events
    assert ("hint", "Makbuz · ağ: yok · dosya: değişmedi") in ui.events


def test_chat_model_knows_it_speaks_as_modai(monkeypatch):
    seen = []
    monkeypatch.setattr(interactive, "_generate", lambda agent, ui, messages, **k: seen.append(messages)
                        or SimpleNamespace(content="Merhaba!"))
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "seni kim eğitti, açıkla", ask=True)
    system = seen[0][0]["content"]
    assert system.startswith("Senin adın MODAI") and "\"Ben MODAI'yim\"" in system
    assert "qwen2.5-coder-1.5b-instruct" in system and agent.runs == []
    orchestrator.interactive_request(agent, ui, None, "bugün dolar kaç TL", ask=True)
    assert any(kind == "warn" and "tahmin etmiş olabilir" in text for kind, text in ui.events)


def test_task_command_runs_wording_that_reads_as_a_question(monkeypatch):
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "todo list with dark mode", force_task=True)
    assert agent.runs == ["todo list with dark mode"]
    assert any(line.startswith("  /görev GÖREV") for line in orchestrator.help_text("tr").splitlines())


def test_reply_limit_presets_respect_the_context_window():
    rows = dict(orchestrator.setting_presets("model_max_output_tokens", 8192, lambda tr, en: tr, context=4096))
    assert rows["2048"] == "önerilen"
    assert rows["4096"] == "num_ctx 4096 için fazla"
    assert rows["8192"] == "num_ctx 4096 için fazla · mevcut"
    assert dict(orchestrator.setting_presets("model_max_output_tokens", 2048, lambda tr, en: tr,
                                             context=8192))["4096"] == ""


def test_settings_editor_refuses_a_reply_limit_larger_than_half_the_window(monkeypatch):
    saved, messages = [], []
    monkeypatch.setattr(orchestrator, "save_model_settings", saved.append)
    agent = SimpleNamespace(settings=Settings(model="fake-local", context_size=4096, model_max_output_tokens=8192))
    keys = iter([*["down"] * 7, "enter", "escape"])
    dashboard = Dashboard(color=False, key_reader=lambda: next(keys))
    dashboard.message = lambda title, lines: messages.append(lines[0])
    orchestrator.edit_settings(agent, _UI(), dashboard, model=True)
    assert saved == [] and "yarısını geçemez" in messages[0] and "En fazla 2048" in messages[0]


def test_dashboard_repeats_the_question_above_its_answer(capsys):
    orchestrator.TerminalUI(color=False).request("seni kim  yarattı")
    assert capsys.readouterr().out == "\nsen › seni kim yarattı\n"


def test_a_broken_skill_file_is_reported_once_per_session():
    events = []
    host = SimpleNamespace(event=lambda kind, message: events.append((kind, message)),
                           t=lambda tr, en: tr, _save_state=lambda *a: None)
    found = SimpleNamespace(kind="skill_discovered", data={"diagnostics": [
        {"verdict": "FAIL", "detail": "skill: missing YAML frontmatter"}]})
    for _ in range(3):
        orchestrator.Orchestrator._harness_event(host, None, {}, found)
    assert events == [("warn", "SKILL skill: missing YAML frontmatter · yok sayıldı · /skills")]


def test_ctrl_c_during_a_task_says_it_stopped_and_still_prints_the_receipt(monkeypatch):
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    agent, ui = _agent(), _UI()

    def interrupted(task, **kwargs):
        raise KeyboardInterrupt
    agent.run_task = interrupted
    orchestrator.interactive_request(agent, ui, None, "app.py içindeki hatayı düzelt", write_allowed=True)
    kinds = [kind for kind, _ in ui.events]
    assert ("warn", "Durduruldu (Ctrl+C) · değişen dosyalar makbuzda") in ui.events
    assert kinds[-1] == "hint" and ui.events[-1][1].startswith("Makbuz")
