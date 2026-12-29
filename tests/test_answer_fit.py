"""Answers that fit the model's real window, and errors that say what happened.

Observed in a lesson folder: after MODAI introduced itself, "bu verdiğim bilgileri
modelden okumadın bunun sebebi ne" was read as a project question because of
the word "bu". MODAI sent 24,000 characters of file excerpts sized for
num_ctx 32768 to a model LM Studio had loaded with 8,192 tokens. LM Studio
rejected the 10,073-token request, and the terminal only said "LM Studio
yanıt akışı hata ile kesildi."
"""

from types import SimpleNamespace

import httpx
import pytest

import orchestrator
from config import Settings
from modai import interactive
from modai.conversation import Conversation, conversation
from modai.models.lmstudio import ContextOverflow, LMStudioClient, overflow


@pytest.fixture(autouse=True)
def no_local_docs(monkeypatch):
    """These tests are about the conversation, not documentation answers (see test_docs.py)."""
    monkeypatch.setattr(orchestrator, "local_docs", lambda question: [])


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


LMSTUDIO_ERROR = {"code": 400, "message": "request (10073 tokens) exceeds the available context size "
                  "(8192 tokens), try increasing it", "type": "exceed_context_size_error",
                  "n_prompt_tokens": 10073, "n_ctx": 8192}


def _agent(context=32768, replies=()):
    """An agent whose runtime records every request and answers from `replies` (exceptions are raised)."""
    agent = SimpleNamespace(settings=Settings(model="lmstudio:qwen2.5-coder-1.5b-instruct", auto_model=False,
                                              context_size=context, model_max_output_tokens=2048),
                            explicit_model=False, cloud_coder=None, client=None, sent=[], runs=[])
    queue = list(replies)

    def generate(rows, tools, max_output_tokens=None, think_override=None):
        agent.sent.append((rows, max_output_tokens))
        item = queue.pop(0) if queue else SimpleNamespace(content="yanıt", tool_calls=[], truncated=False)
        if isinstance(item, Exception):
            raise item
        return item

    agent._harness_runtime = lambda: SimpleNamespace(generate=generate)
    agent._friendly_error = str
    agent.run_task = lambda task, **kwargs: agent.runs.append(task) or "ok"
    return agent


def test_the_engine_message_becomes_a_context_overflow_with_its_numbers():
    exc = overflow(LMSTUDIO_ERROR)
    assert isinstance(exc, ContextOverflow) and (exc.prompt_tokens, exc.context) == (10073, 8192)
    assert str(exc) == "İstek modelin yüklü bağlamına sığmadı (10.073 > 8.192 token). LM Studio hiçbir yanıt üretmedi."
    text = overflow("request (5000 tokens) exceeds the available context size (4096 tokens)", "llama.cpp")
    assert (text.prompt_tokens, text.context) == (5000, 4096)
    assert overflow("model not found") is None


def test_a_streamed_overflow_is_named_instead_of_a_broken_stream():
    def handler(request):
        return httpx.Response(200, text='data: {"error": ' + __import__("json").dumps(LMSTUDIO_ERROR) + "}\n\n")

    client = LMStudioClient("http://127.0.0.1:1234", 5, transport=httpx.MockTransport(handler))
    with pytest.raises(ContextOverflow) as caught:
        list(client.chat(model="qwen", messages=[{"role": "user", "content": "x"}], options={}, stream=True))
    assert caught.value.context == 8192


def test_any_other_stream_error_keeps_the_engine_reason():
    def handler(request):
        return httpx.Response(200, text='data: {"error": {"message": "Model unloaded while predicting"}}\n\n')

    client = LMStudioClient("http://127.0.0.1:1234", 5, transport=httpx.MockTransport(handler))
    with pytest.raises(Exception, match="yanıt akışı hata ile kesildi: Model unloaded while predicting"):
        list(client.chat(model="qwen", messages=[{"role": "user", "content": "x"}], options={}, stream=True))


def test_project_excerpts_are_sized_for_the_loaded_window_not_num_ctx(monkeypatch, tmp_path):
    for index in range(6):
        (tmp_path / f"part{index}.py").write_text(("def f():\n    return 'veri'\n" * 900), encoding="utf-8")
    monkeypatch.setattr(interactive, "get_workspace", lambda: str(tmp_path))
    monkeypatch.setattr(interactive, "loaded_context", lambda agent: 8192)
    agent, ui = _agent(), _UI()
    interactive.ask_project(agent, ui, "bu proje ne yapıyor?")
    rows, reply_tokens = agent.sent[0]
    sent = sum(len(row["content"]) for row in rows)
    assert reply_tokens == 1024 and sent <= (8192 - 1024 - 96) * interactive.CHARS_PER_TOKEN
    assert rows[-1]["content"].endswith("QUESTION\nbu proje ne yapıyor?")


def test_a_rejected_request_is_retried_once_with_the_window_the_engine_reported(monkeypatch, tmp_path):
    for index in range(6):
        (tmp_path / f"part{index}.md").write_text("Türkçe anlatım metni. " * 2000, encoding="utf-8")
    monkeypatch.setattr(interactive, "get_workspace", lambda: str(tmp_path))
    monkeypatch.setattr(interactive, "loaded_context", lambda agent: None)  # JIT: the window is unknown
    agent, ui = _agent(replies=[overflow(LMSTUDIO_ERROR)]), _UI()
    reply, used = interactive.ask_project(agent, ui, "bu proje ne yapıyor?")
    first, second = (sum(len(row["content"]) for row in rows) for rows, _ in agent.sent)
    assert reply.content == "yanıt" and used and second < first
    assert second <= (8192 - 1024 - 96) * first / 10073
    assert ("hint", "İstek modelin 8192 token bağlamına sığmadı · kısaltılıp yeniden gönderiliyor") in ui.events


def test_a_second_overflow_explains_what_to_do_without_a_connection_hint(monkeypatch):
    monkeypatch.setattr(interactive, "loaded_context", lambda agent: None)
    agent, ui = _agent(replies=[overflow(LMSTUDIO_ERROR), overflow(LMSTUDIO_ERROR)]), _UI()
    with pytest.raises(RuntimeError) as caught:
        interactive.ask_local(agent, ui, "uzun soru")
    assert "Sohbeti /unut ile kısaltın" in str(caught.value) and "/connect" not in str(caught.value)


def test_history_is_dropped_oldest_first_to_fit():
    rows = [{"role": "system", "content": "s"},
            {"role": "user", "content": "eski " * 400}, {"role": "assistant", "content": "a " * 400},
            {"role": "user", "content": "yeni"}, {"role": "assistant", "content": "b"},
            {"role": "user", "content": "soru"}]
    fitted = interactive.fit_messages(rows, 300)
    assert [row["content"] for row in fitted] == ["s", "yeni", "b", "soru"]


def test_an_answer_cut_at_its_limit_is_shown_and_can_be_continued(monkeypatch):
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    asked = []
    replies = [SimpleNamespace(content="Decorator bir fonksiyonu sarar ve", truncated=True),
               SimpleNamespace(content="davranışını değiştirir.", truncated=False)]
    monkeypatch.setattr(orchestrator, "ask_local", lambda a, u, q, history=(): asked.append((q, list(history)))
                        or replies.pop(0))
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "decorator nedir? uzun anlat")
    assert ui.finals[0][0] == "Decorator bir fonksiyonu sarar ve"
    assert ("warn", "Yanıt uzunluk sınırında kesildi · devamı için \"devam\" yazın") in ui.events
    orchestrator.interactive_request(agent, ui, None, "devam")
    assert asked[1][0] == "Önceki yanıtına kaldığın yerden devam et; baştan tekrar etme."
    assert asked[1][1][-1] == {"role": "assistant", "content": "Decorator bir fonksiyonu sarar ve"}
    assert ui.finals[1][0] == "davranışını değiştirir." and agent.runs == []


@pytest.mark.parametrize("text, expected", [
    ("bu verdiğim bilgileri modelden okumadın bunun sebebi ne", "chat"),
    ("bu bilgiler doğru mu", "chat"),
    ("bu uygulama ne işe yarar?", "inspect"),
    ("bu kod neden çalışmıyor", "inspect"),
    ("bu proje ne yapıyor?", "inspect"),
])
def test_a_bare_demonstrative_does_not_make_a_project_question(text, expected):
    assert interactive.request_intent(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("bu verdiğim bilgileri modelden okumadın bunun sebebi ne", True),
    ("bu bilgi nereden geldi?", True),
    ("neden model kullanılmadı", True),
    ("why didn't you use the model?", True),
    ("Python neden yavaş?", False),
    ("model nedir?", False),
    ("hangi modeli önerirsin", False),
    ("peki neden?", False),
])
def test_questions_about_where_an_answer_came_from(text, expected):
    talk = Conversation()
    talk.add("sen kimsin", "Ben MODAI", "about")
    assert bool(talk.asks_source(text)) is expected


def test_after_a_model_answer_only_a_pointed_question_asks_for_its_source():
    talk = Conversation()
    talk.add("liste nedir", "Liste…", "chat", "lmstudio:qwen")
    assert talk.asks_source("Python'da neden model sınıfı kullanılır") is None
    assert talk.asks_source("bu cevap nereden geldi") is talk.last


def test_the_reported_conversation_explains_itself_without_a_model(monkeypatch):
    monkeypatch.setattr(interactive, "_generate", lambda *a, **k: pytest.fail("model used"))
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: pytest.fail("model checked"))
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, None, "merhana sen kimsin seni nasıl kullanabilirim")
    orchestrator.interactive_request(agent, ui, None, "bu verdiğim bilgileri modelden okumadın bunun sebebi ne")
    text = ui.finals[-1][0]
    assert text.startswith("Bu yanıtı MODAI kendi bilgilerinden yazdı; model bilerek kullanılmadı.")
    assert ("hint", "MODAI'nin kendi kaydından · model kullanılmadı · dosyalara dokunulmadı") in ui.events
    assert agent.runs == [] and not [kind for kind, _ in ui.events if kind == "error"]
    # The explanation is not part of the subject the model sees next.
    assert conversation(agent).messages(6000) == [
        {"role": "user", "content": "merhana sen kimsin seni nasıl kullanabilirim"},
        {"role": "assistant", "content": "\n".join(ui.finals[0][0].splitlines()[:2])}]


@pytest.mark.parametrize("turn, expected", [
    (("saat kaç", "05:06", "live", "", {"kind": "clock"}), "bu bilgisayarın saatinden okundu"),
    (("hava", "…", "live", "", {"kind": "weather", "query": "Kadıköy", "days": 3}),
     "photon.komoot.io, api.open-meteo.com kaynağından canlı alındı"),
    (("bu proje", "…", "inspect", "lmstudio:qwen", {"paths": ["app.py"]}), "proje dosyalarını okuyarak yazdı: app.py"),
    (("liste", "…", "chat", "lmstudio:qwen", {}), "kendi eğitim bilgisinden yazdı"),
])
def test_each_answer_kind_names_its_real_source(turn, expected):
    talk = Conversation()
    talk.add(*turn)
    assert expected in interactive.provenance_text(_agent(), _UI(), talk.last)


def test_this_after_an_answer_means_the_answer_not_the_folder(monkeypatch):
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    monkeypatch.setattr(orchestrator, "ask_project", lambda *a, **k: pytest.fail("project read"))
    seen, worked = [], []
    monkeypatch.setattr(orchestrator, "ask_local", lambda a, u, q, history=(): seen.append(q)
                        or SimpleNamespace(content="Liste sıralı bir koleksiyondur."))
    monkeypatch.setattr(orchestrator, "work_on_text", lambda a, u, request, text: worked.append((request, text))
                        or SimpleNamespace(content="kısa özet"))
    agent, ui = _agent(), _UI()
    assert interactive.request_intent("bunu kısaca özetle") == "inspect"  # alone, it may mean the folder
    orchestrator.interactive_request(agent, ui, None, "Python'da liste nedir?")
    orchestrator.interactive_request(agent, ui, None, "bunu kısaca özetle")
    assert seen == ["Python'da liste nedir?"]
    assert worked == [("bunu kısaca özetle", "Liste sıralı bir koleksiyondur.")]
    assert ("hint", "Önceki yanıta uygulandı · dosyalara dokunulmadı · dosya için adını yazın") in ui.events


def test_rewriting_the_last_answer_never_starts_a_coding_run(monkeypatch):
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    monkeypatch.setattr(orchestrator, "ask_local", lambda *a, **k: SimpleNamespace(content="A long answer."))
    monkeypatch.setattr(orchestrator, "work_on_text", lambda *a, **k: SimpleNamespace(content="Short."))
    agent, ui = _agent(), _UI()
    assert interactive.request_intent("rewrite that shorter") == "chat"  # no object, so no run
    orchestrator.interactive_request(agent, ui, None, "what is a list?")
    orchestrator.interactive_request(agent, ui, None, "rewrite that shorter")
    orchestrator.interactive_request(agent, ui, None, "translate it to Turkish")
    assert agent.runs == [] and [text for text, _ in ui.finals][-2:] == ["Short.", "Short."]
    # A named file is a file task again.
    orchestrator.interactive_request(agent, ui, None, "rewrite app.py shorter")
    assert agent.runs == ["rewrite app.py shorter"]


@pytest.mark.parametrize("text, expected", [
    ("peki bunu nasıl test ederim? tek cümle", False),  # observed: started a run that looped on `ls .`
    ("how do I run the tests?", False),
    ("pytest nasıl kullanılır", False),
    ("testler neden başarısız?", True),
    ("bu projede testler geçiyor mu?", True),
    ("how do I fix the failing test?", True),
    ("testleri çalıştır ve hatayı söyle", True),
])
def test_asking_how_to_test_is_answered_from_the_files(text, expected):
    assert interactive.needs_execution(text) is expected


def test_cancelling_the_model_picker_is_not_a_usage_error(monkeypatch, capsys):
    feed = iter(["/model", None])
    monkeypatch.setattr(orchestrator, "interactive_terminal", lambda: True)
    monkeypatch.setattr(orchestrator.Dashboard, "edit_task", lambda self, **kwargs: next(feed))
    monkeypatch.setattr(orchestrator.Dashboard, "choose", lambda self, *a, **k: None)  # Esc
    monkeypatch.setattr(orchestrator, "model_advice", lambda agent, purpose: None)
    agent = _agent()
    agent.model_names = lambda: ["lmstudio:qwen2.5-coder-1.5b-instruct", "lmstudio:google/gemma-4-e2b"]
    orchestrator.command_shell(agent, orchestrator.TerminalUI(color=False), return_to_menu=True, opening="")
    out = capsys.readouterr().out
    assert "Model değişmedi · lmstudio:qwen2.5-coder-1.5b-instruct" in out and "Kullanım" not in out


def test_the_picker_marks_the_suggested_model_on_its_name(monkeypatch):
    shown = []
    feed = iter(["/model", None])
    monkeypatch.setattr(orchestrator, "interactive_terminal", lambda: True)
    monkeypatch.setattr(orchestrator.Dashboard, "edit_task", lambda self, **kwargs: next(feed))
    monkeypatch.setattr(orchestrator.Dashboard, "choose", lambda self, title, rows, **k: shown.extend(rows))
    monkeypatch.setattr(orchestrator, "model_advice", lambda agent, purpose: {
        "model": "lmstudio:qwen/qwen3.5-9b", "size": 5_977_257_833, "room": 6_100_000_000, "tight": True})
    agent = _agent()
    agent.model_names = lambda: ["lmstudio:qwen2.5-coder-1.5b-instruct", "lmstudio:qwen/qwen3.5-9b"]
    orchestrator.command_shell(agent, orchestrator.TerminalUI(color=False), return_to_menu=True, opening="")
    assert shown == [("lmstudio:qwen2.5-coder-1.5b-instruct", "aktif"),
                     ("lmstudio:qwen/qwen3.5-9b  ← önerilen", "önerilen · sohbet için · ≈6,0 GB · bellek sınırda"),
                     ("Model kitaplığı", "Ara · Downloads · harici disk ekle"),
                     ("＋ Model yükle", "Bilgisayardaki bir GGUF dosyasını seç, yerini belirle"),
                     ("claude", "bulut · Claude Code oturumun · önce onay ister")]  # last: cloud, asks first


def test_a_file_reached_by_two_spellings_is_cited_once(tmp_path):
    (tmp_path / "README.md").write_text("# Bean & Byte\nA coffee shop site.\n", encoding="utf-8")
    (tmp_path / "app.js").write_text("console.log('menu');\n", encoding="utf-8")
    import os
    alias = tmp_path / "readme.md"
    if not alias.exists():  # case-sensitive disk: make the second spelling a hard link
        os.link(tmp_path / "README.md", alias)
    _tree, _excerpts, used = interactive.project_context(str(tmp_path), "what does this project do?")
    assert [name.lower() for name in used].count("readme.md") == 1


def test_a_reply_that_repeats_its_instructions_is_not_shown(monkeypatch):
    """Observed: the fragment "oad" made Qwen2.5-Coder 1.5B print its whole system prompt."""
    def leak(agent, ui, messages, max_tokens=1024):
        text = messages[0]["content"].replace("Your name is MODAI", "I am MODAI")
        return SimpleNamespace(content=text, tool_calls=[], truncated=False)

    monkeypatch.setattr(interactive, "_generate", leak)
    with pytest.raises(RuntimeError, match="kendi talimatlarını tekrarladı"):
        interactive.ask_local(_agent(), _UI(), "oad")
    monkeypatch.setattr(interactive, "_generate", lambda *a, **k: SimpleNamespace(
        content="A list is an ordered collection.", tool_calls=[], truncated=False))
    assert interactive.ask_local(_agent(), _UI(), "liste nedir").content == "A list is an ordered collection."


INSTRUCTIONS = ("Your name is MODAI, a local coding assistant built by We Are The Art Makers, running on this computer; "
                "the qwen model on LM Studio writes your answers. When you speak about yourself, say \"I am MODAI\". "
                "Answer briefly in English. You have no files or tools. Today's date: Thursday, 17 December 2026. "
                "Never guess weather, prices, news or latest versions; suggest /web QUESTION.")


@pytest.mark.parametrize("answer, question, expected", [
    # observed reworded echo for the fragment "oad"
    ("I am MODAI, a local coding assistant built by We Are The Art Makers, running on this computer. I have no "
     "files or tools. Today's date: Thursday, 17 December 2026.", "oad", True),
    ("A tuple in Python is an ordered collection of elements that are immutable.", "what is a tuple?", False),
    ("I can't know today's weather; please use /web QUESTION to look it up from sources.", "weather today", False),
    ("To create a local coding assistant in Python you can use the LM Studio API on this computer and write a "
     "small script that sends your questions to the model.", "how do I build a local coding assistant with LM Studio?",
     False),
])
def test_a_reworded_echo_is_caught_and_real_answers_are_not(answer, question, expected):
    assert interactive.echoes_instructions(answer, INSTRUCTIONS, question) is expected


def test_asking_the_model_who_it_is_is_not_an_echo(monkeypatch):
    def identity(agent, ui, messages, max_tokens=1024):
        return SimpleNamespace(content="I am MODAI, a local coding assistant built by We Are The Art Makers, running "
                               "on this computer. I have no files or tools.", tool_calls=[], truncated=False)
    monkeypatch.setattr(interactive, "_generate", identity)
    assert interactive.ask_local(_agent(), _UI(), "who are you?").content.startswith("I am MODAI")


@pytest.mark.parametrize("text, expected", [
    ("how does addEventListener work in JavaScript?", "chat"),  # observed: started a coding run
    ("what does createElement do?", "chat"),
    ("how does the menu filter work?", "chat"),
    ("add a footer to index.html", "change"),
    ("rename getUser to fetchUser in api.js", "change"),
    ("updateUser fonksiyonunu düzelt", "change"),
])
def test_code_names_are_not_verbs(text, expected):
    assert interactive.request_intent(text) == expected
