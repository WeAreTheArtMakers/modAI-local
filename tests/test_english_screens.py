"""English screens stay English.

Observed while recording the 6.8 commands tour in English: "↳ Kod Virtüözü: write · hello.txt" (an
untranslated f-string), "Following the previous question: Ankara 3 günlük hava durumu" (a rewrite built
in Turkish) and LM Studio errors such as "LM Studio yanıt akışı hata ile kesildi" raised below the UI.
"""

import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import orchestrator
import runtime_context
from config import Settings
from modai import interactive, live, selftest
from modai.models.lmstudio import LMStudioClient, LMStudioError, overflow

ROOT = Path(__file__).resolve().parents[1]
TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
# Proper nouns and the language switch itself may keep their letters.
ALLOWED = re.compile(r"Kadıköy|İstanbul|Çankaya|Türkiye|Türkçe")
FILES = ["orchestrator.py", "modai/interactive.py", "modai/selftest.py", "modai/model_fit.py",
         "modai/conversation.py", "modai/models/lmstudio.py"]


def _clean(text):
    return TURKISH.search(ALLOWED.sub("", text)) is None


def _call_name(node):
    return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")


@pytest.mark.parametrize("name", FILES)
def test_translated_pairs_and_printed_text(name):
    tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}

    def wrapped(node):
        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, ast.Call) and _call_name(parent) in ("t", "tx", "say"):
                return True
            parent = parents.get(parent)
        return False

    problems = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name_ = _call_name(node)
        if name_ in ("t", "tx", "say") and len(node.args) >= 2:
            for constant in ast.walk(node.args[1]):
                if isinstance(constant, ast.Constant) and isinstance(constant.value, str) and not _clean(constant.value):
                    problems.append(f"{name}:{constant.lineno} English side has Turkish: {constant.value[:60]!r}")
        if name_ in ("event", "final", "request", "print"):
            for argument in node.args:
                for constant in ast.walk(argument):
                    if (isinstance(constant, ast.Constant) and isinstance(constant.value, str)
                            and not _clean(constant.value) and not wrapped(constant)
                            and constant.value != "Arayüz dili: Türkçe"):
                        problems.append(f"{name}:{constant.lineno} printed untranslated: {constant.value[:60]!r}")
    if name == "modai/models/lmstudio.py":
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and node.exc is not None:
                for constant in ast.walk(node.exc):
                    if (isinstance(constant, ast.Constant) and isinstance(constant.value, str)
                            and not _clean(constant.value) and not wrapped(constant)):
                        problems.append(f"{name}:{constant.lineno} raised untranslated: {constant.value[:60]!r}")
    assert problems == []


class _UI:
    language = "en"

    def __init__(self):
        self.shown = []

    @staticmethod
    def t(tr, en):
        return en

    def event(self, kind, message):
        self.shown.append(str(message))

    def final(self, text, status=None):
        self.shown.append(str(text))


@pytest.fixture
def english():
    token = runtime_context._language_context.set("en")
    yield
    runtime_context._language_context.reset(token)


def _agent():
    agent = SimpleNamespace(settings=Settings(model="lmstudio:qwen", language="en", internet_enabled=True),
                            explicit_model=False, cloud_coder=None, runs=[])
    agent.run_task = lambda task, **kwargs: agent.runs.append(task) or "ok"
    return agent


def test_a_conversation_in_english_shows_no_turkish(monkeypatch, english):
    monkeypatch.setattr(live, "locate", lambda query: (live.Place(query, 1.0, 2.0), []))
    monkeypatch.setattr(live, "forecast", lambda place, days: {"days": days})
    monkeypatch.setattr(live, "render_weather", lambda place, data, lang, unresolved=(): f"{place.name} forecast")
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    monkeypatch.setattr(orchestrator, "ask_local", lambda *a, **k: SimpleNamespace(content="A list is ordered."))
    monkeypatch.setattr(orchestrator, "work_on_text", lambda *a, **k: SimpleNamespace(content="Ordered list."))
    monkeypatch.setattr(orchestrator, "answer_from_docs", lambda *a, **k: SimpleNamespace(content="A list is mutable."))
    agent, ui = _agent(), _UI()
    for question in ("who are you?", "where did that answer come from?", "what time is it?",
                     "weather in London", "what about Ankara?", "what is a list in Python?", "summarise that"):
        orchestrator.interactive_request(agent, ui, None, question)
    shown = "\n".join(ui.shown)
    assert "Following the previous question: Ankara 3-day weather forecast" in shown
    assert "Sources (local documentation)" in shown and "Answered from local documentation" in shown
    assert _clean(shown), [line for line in ui.shown if not _clean(line)]


def test_engine_errors_follow_the_interface_language(english):
    import httpx
    assert str(overflow({"message": "request (9000 tokens) exceeds the available context size (8192 tokens)"})) == (
        "The request did not fit the model's loaded context (9,000 > 8,192 tokens). LM Studio generated nothing.")
    client = LMStudioClient("http://127.0.0.1:9", 1, transport=httpx.MockTransport(
        lambda request: (_ for _ in ()).throw(httpx.ConnectError("refused"))))
    with pytest.raises(LMStudioError) as caught:
        client.list()
    assert str(caught.value) == "Could not connect to the LM Studio server (http://127.0.0.1:9)."
    assert interactive.failed_before_inference({
        "status": "needs_attention", "phase": "needs_attention", "engine": "coding-harness", "usage": {},
        "final": "Could not connect to the LM Studio server (http://127.0.0.1:1234)."})


def test_help_and_report_card_are_english():
    assert _clean(orchestrator.help_text("en"))
    report = {"model": "lmstudio:qwen", "at": "2026-12-17 09:00:00", "advice": ["Ready."], "steps": [
        {"step": "General question", "verdict": "PASS", "seconds": 1.0, "detail": "A list is ordered."}]}
    assert _clean(selftest.render(report, _UI()))
