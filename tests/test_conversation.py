"""A conversation that continues: after an answer, across follow-ups, and across a model switch.

Observed: after one answer in "Yeni görev" the screen returned to the menu, the
next question had no memory of the previous one, and changing or unloading a
model was a separate errand with no way to keep the thread.
"""

from types import SimpleNamespace

import pytest

import orchestrator
from config import Settings
from modai import interactive, live
from modai.conversation import Conversation, conversation
from runtime_context import internet_enabled, set_internet_enabled


@pytest.fixture(autouse=True)
def no_local_docs(monkeypatch):
    """These tests are about the conversation, not documentation answers (see test_docs.py)."""
    monkeypatch.setattr(orchestrator, "local_docs", lambda question: [])


@pytest.fixture(autouse=True)
def online():
    previous = internet_enabled()
    set_internet_enabled(True)
    yield
    set_internet_enabled(previous)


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


class _Dashboard:
    def __init__(self, *answers):
        self.answers, self.titles = list(answers), []

    def choose(self, title, options, **kwargs):
        self.titles.append(title)
        return self.answers.pop(0)

    def clear(self):
        pass


def _agent(model="lmstudio:qwen2.5-coder-1.5b-instruct"):
    agent = SimpleNamespace(settings=Settings(model=model, auto_model=False, internet_enabled=True),
                            explicit_model=False, cloud_coder=None, runs=[], _last_harness_status="completed")
    agent.run_task = lambda task, **kwargs: agent.runs.append(task) or "ok"
    agent.select_model = lambda name: setattr(agent.settings, "model", name)
    return agent


def _weather(talk, query="Kadıköy", days=3):
    talk.add(f"{query} hava durumu", "…", "live", meta={"kind": "weather", "query": query, "days": days})


@pytest.mark.parametrize("text, expected", [
    ("peki Ankara?", "Ankara 3 günlük hava durumu"),
    ("ya yarın?", "Kadıköy 2 günlük hava durumu"),
    ("Ankara'da?", "Ankara 3 günlük hava durumu"),
    ("İzmir", "İzmir 3 günlük hava durumu"),
    ("5 günlük", "Kadıköy 5 günlük hava durumu"),
    ("peki İzmir yarın", "İzmir 2 günlük hava durumu"),
    # Only the place and the days reach the geocoder, never the rest of the sentence.
    ("şemsiye almalı mıyım?", "Kadıköy 3 günlük hava durumu"),
    ("yarın kar yağacak mı?", "Kadıköy 2 günlük hava durumu"),
    # Not follow-ups: thanks, a why, a file, a complete question, a long sentence.
    ("peki ankara?", "ankara 3 günlük hava durumu"), ("peki ya istanbul?", "istanbul 3 günlük hava durumu"),
    ("teşekkürler", None), ("peki neden?", None), ("peki o zaman", None), ("peki app.py'yi düzelt", None),
    # Seen live: this compared list and tuple, and was geocoded to a village in Sumatra.
    ("peki hangisi daha hızlı?", None), ("peki hangisi?", None), ("peki sonra?", None),
    ("Ankara'da yağmur yağacak mı", None), ("ne düşünüyorsun", None),
    ("bu konuda ne yapmam gerektiğini bana uzun uzun anlatır mısın", None),
])
def test_weather_follow_ups_are_rewritten_into_full_questions(text, expected):
    talk = Conversation()
    _weather(talk)
    result = talk.followup(text)
    assert (result[0] if result else None) == expected


@pytest.mark.parametrize("text, expected", [
    ("peki euro?", "1 EUR TRY kaç"), ("ya 250?", "250 USD TRY kaç"), ("sterlin", "1 GBP TRY kaç"),
    ("euro kaç TL", None), ("250", None), ("tamam", None),
])
def test_exchange_rate_follow_ups_keep_the_previous_currencies(text, expected):
    talk = Conversation()
    talk.add("100 dolar kaç TL", "…", "live", meta={"kind": "fx", "amount": 100.0, "base": "USD", "quotes": ["TRY"]})
    result = talk.followup(text)
    assert (result[0] if result else None) == expected


def test_follow_up_only_applies_to_a_recent_live_answer():
    talk = Conversation()
    talk.add("Python nedir?", "Bir dil.", "chat", "m")
    assert talk.followup("peki Ankara?") is None
    _weather(talk)
    talk.turns[-1].at -= 3600
    assert talk.followup("peki Ankara?") is None


def test_history_keeps_the_newest_turns_within_the_budget():
    talk = Conversation()
    for index in range(8):
        talk.add(f"soru {index}", "yanıt " * 60, "chat", "m")
    rows = talk.messages(1000)
    assert rows[-2]["content"] == "soru 7" and rows[-2]["role"] == "user" and rows[-1]["role"] == "assistant"
    assert sum(len(row["content"]) for row in rows) <= 1100
    assert len(talk.messages(100000)) == 12  # at most six turns by default


def test_follow_up_is_answered_from_sources_and_shows_how_it_was_read(monkeypatch):
    asked = []
    monkeypatch.setattr(live, "locate", lambda query: (asked.append(query) or live.Place(query, 1.0, 2.0), []))
    monkeypatch.setattr(live, "forecast", lambda place, days: {"days": days})
    monkeypatch.setattr(live, "render_weather", lambda place, data, lang, unresolved=(): f"{place.name} · {data['days']}")
    monkeypatch.setattr(interactive, "_generate", lambda *a, **k: pytest.fail("model used"))
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "Kadıköy hava durumu")
    orchestrator.interactive_request(agent, ui, None, "peki Ankara?")
    orchestrator.interactive_request(agent, ui, None, "ya yarın?")
    assert asked == ["Kadıköy", "Ankara", "Ankara"] and [text for text, _ in ui.finals] == [
        "Kadıköy · 3", "Ankara · 3", "Ankara · 2"]
    assert ("hint", "Önceki soruya göre: Ankara 3 günlük hava durumu") in ui.events
    talk = conversation(agent)
    assert [turn.question for turn in talk.turns] == ["Kadıköy hava durumu", "peki Ankara?", "ya yarın?"]
    assert agent.runs == []


def test_chat_sees_the_previous_answers_and_says_so(monkeypatch):
    seen = []
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    monkeypatch.setattr(orchestrator, "ask_local", lambda a, u, q, history=(): seen.append(list(history))
                        or SimpleNamespace(content=f"yanıt: {q}"))
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "Python'da liste nedir?")
    orchestrator.interactive_request(agent, ui, None, "peki neden?")
    assert seen[0] == [] and seen[1] == [{"role": "user", "content": "Python'da liste nedir?"},
                                         {"role": "assistant", "content": "yanıt: Python'da liste nedir?"}]
    assert any("bağlamda önceki 1 soru · /unut sıfırlar" in text for kind, text in ui.events if kind == "hint")


def test_a_new_model_continues_the_same_conversation(monkeypatch):
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    monkeypatch.setattr(orchestrator, "ask_local", lambda a, u, q, history=(): SimpleNamespace(content="tamam"))
    monkeypatch.setattr(interactive, "memory_models", lambda agent: [])
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "Python'da liste nedir?")
    interactive.switch_model(agent, ui, None, "lmstudio:google/gemma-4-e2b")
    assert ("ok", "Aktif model · lmstudio:google/gemma-4-e2b · sohbet korunuyor (1 soru)") in ui.events
    orchestrator.interactive_request(agent, ui, None, "peki neden?")
    assert ("hint", "Sohbet geçmişi lmstudio:google/gemma-4-e2b modeline aktarıldı · 1 soru bağlamda") in ui.events


def test_switching_offers_to_free_the_previous_model(monkeypatch):
    loaded = [("lmstudio:qwen2.5-coder-1.5b-instruct", 1_120_000_000)]
    commands = []
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: True)
    monkeypatch.setattr(interactive, "lms_binary", lambda: "/bin/lms")
    monkeypatch.setattr(interactive, "memory_models", lambda agent: list(loaded))
    monkeypatch.setattr(interactive.subprocess, "run", lambda argv, **k: commands.append(argv) or loaded.clear())
    agent, ui, dashboard = _agent(), _UI(), _Dashboard(0)
    interactive.switch_model(agent, ui, dashboard, "lmstudio:google/gemma-4-e2b")
    assert dashboard.titles == ["ÖNCEKİ MODEL BELLEKTE"]
    assert commands == [["/bin/lms", "unload", "qwen2.5-coder-1.5b-instruct"]]
    assert ("ok", "qwen2.5-coder-1.5b-instruct bellekten çıkarıldı · ≈1,1 GB boşaldı") in ui.events
    assert agent.settings.model == "lmstudio:google/gemma-4-e2b" and agent.explicit_model


def test_unload_reports_only_what_left_memory_and_ollama_uses_keep_alive(monkeypatch):
    state = {"rows": [("lmstudio:qwen2.5-coder-1.5b-instruct", 1_120_000_000), ("llama3:8b", 4_700_000_000)]}
    posts = []
    monkeypatch.setattr(interactive, "lms_binary", lambda: "/bin/lms")
    monkeypatch.setattr(interactive, "memory_models", lambda agent: list(state["rows"]))
    monkeypatch.setattr(interactive.subprocess, "run",
                        lambda argv, **k: state.update(rows=[r for r in state["rows"] if r[0] != "lmstudio:" + argv[2]]))
    monkeypatch.setattr(interactive.httpx, "post", lambda url, json, **k: posts.append((url, json)))
    agent, ui = _agent(), _UI()
    freed = interactive.unload_models(agent, ui)
    assert freed == [("lmstudio:qwen2.5-coder-1.5b-instruct", 1_120_000_000)]  # Ollama kept it: not reported
    assert posts == [("http://127.0.0.1:11434/api/generate", {"model": "llama3:8b", "keep_alive": 0})]
    assert interactive.unload_models(agent, ui, ["nothing"]) == []


def test_selected_model_not_in_memory_offers_to_swap_instead_of_stacking(monkeypatch):
    rows = [{"model": "lmstudio:qwen2.5-coder-1.5b-instruct", "loaded": True},
            {"model": "lmstudio:google/gemma-4-e2b", "loaded": False}]
    unloaded = []
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: True)
    monkeypatch.setattr(interactive, "catalog", lambda agent: rows)
    monkeypatch.setattr(interactive, "unload_models", lambda agent, ui, names: unloaded.append(names) or
                        [(names[0], 1_120_000_000)])
    agent, ui, dashboard = _agent("lmstudio:google/gemma-4-e2b"), _UI(), _Dashboard(0)
    assert interactive.ensure_model(agent, ui, dashboard, agent.settings.model)
    assert unloaded == [["lmstudio:qwen2.5-coder-1.5b-instruct"]]
    assert agent.settings.model == "lmstudio:google/gemma-4-e2b"


def test_menu_question_opens_a_conversation_on_the_same_screen(monkeypatch, capsys):
    feed = iter(["seni kim yarattı", "/unut", None])  # None: Esc on an empty line
    monkeypatch.setattr(orchestrator, "interactive_terminal", lambda: True)
    monkeypatch.setattr(orchestrator.Dashboard, "edit_task", lambda self, **kwargs: next(feed))
    agent = _agent()
    result = orchestrator.command_shell(agent, orchestrator.TerminalUI(color=False), return_to_menu=True,
                                        opening="sen kimsin")
    out = capsys.readouterr().out
    assert result == "menu"
    assert "sen › sen kimsin" in out and "MODAI v" not in out  # no banner: the question stays on screen
    assert out.count("Ben MODAI") == 2 and out.count("Sohbet sürüyor") == 1
    assert "Sohbet belleği temizlendi · 2 soru unutuldu" in out
    assert conversation(agent).turns == []


def test_without_a_terminal_the_menu_question_returns_to_the_menu(monkeypatch):
    monkeypatch.setattr(orchestrator, "interactive_terminal", lambda: False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")  # would loop forever if read
    assert orchestrator.command_shell(_agent(), orchestrator.TerminalUI(color=False), return_to_menu=True,
                                      opening="sen kimsin") == "menu"


def test_a_command_typed_in_full_is_not_replaced_by_a_longer_one():
    from tui import command_matches
    hints = orchestrator.command_hints("tr")
    assert command_matches("/model", hints)[0][0].startswith("/model ")
    assert [usage.split()[0] for usage, _ in command_matches("/mo", hints)][:2] == ["/models", "/model"]


def test_the_shown_rewrite_uses_the_interface_language():
    from modai import live as live_module
    talk = Conversation()
    _weather(talk, "Kadıköy", 3)
    question, kind = talk.followup("what about Ankara?", "en")
    assert (question, kind) == ("Ankara 3-day weather forecast", "weather")
    assert live_module.weather_request(question) == ("Ankara", 3)
    talk.add("100 dollars in euros", "…", "live", meta={"kind": "fx", "amount": 100, "base": "USD", "quotes": ["EUR"]})
    question, kind = talk.followup("and 250?", "en")
    assert question == "250 USD in EUR" and live_module.fx_request(question, "en")[:2] == (250.0, "USD")


def test_a_whole_question_after_a_forecast_is_not_a_follow_up():
    talk = Conversation()
    _weather(talk, "London", 3)
    assert talk.followup("what is a list in Python?", "en") is None  # observed: "list Python 3-day weather forecast"
    assert talk.followup("Python'da liste nasıl sıralanır?") is None
    assert talk.followup("what about Ankara?", "en") == ("Ankara 3-day weather forecast", "weather")
    assert talk.followup("İzmir?") == ("İzmir 3 günlük hava durumu", "weather")
