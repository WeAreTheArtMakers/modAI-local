"""Offline documentation packs: Python from pydoc, JavaScript from TypeScript's lib files."""

from types import SimpleNamespace

import pytest

import orchestrator
from config import Settings
from modai import docs, interactive
from modai.conversation import conversation

LIB_ES5 = """interface Array<T> {
    /**
     * Calls a defined callback function on each element of an array, and returns an array that contains the results.
     * @param callbackfn A function that accepts up to three arguments.
     */
    map<U>(callbackfn: (value: T, index: number, array: T[]) => U, thisArg?: any): U[];
}
interface JSON {
    /**
     * Converts a JavaScript Object Notation (JSON) string into an object.
     */
    parse(text: string, reviver?: (this: any, key: string, value: any) => any): any;
}
"""
LIB_DOM = """interface EventTarget {
    /**
     * The **`addEventListener()`** method sets up a function that will be called whenever the event is delivered.
     *
     * [MDN Reference](https://developer.mozilla.org/docs/Web/API/EventTarget/addEventListener)
     */
    addEventListener(type: string, callback: any): void;
}
"""


@pytest.fixture
def ts_lib(tmp_path, monkeypatch):
    folder = tmp_path / "typescript" / "lib"
    folder.mkdir(parents=True)
    (folder / "lib.es5.d.ts").write_text(LIB_ES5, encoding="utf-8")
    (folder / "lib.dom.d.ts").write_text(LIB_DOM, encoding="utf-8")
    (folder.parent / "package.json").write_text('{"version": "9.9.9"}', encoding="utf-8")
    monkeypatch.setenv("MODAI_TS_LIB", str(folder))
    monkeypatch.setattr(docs, "_JS_CACHE", {})
    return tmp_path / "cache"


@pytest.mark.parametrize("question, name", [
    ("what is a tuple in Python?", "tuple"),
    ("Python'da liste nedir?", "list"),
    ("what does json.loads do in python?", "json.loads"),
])
def test_python_questions_use_the_interpreters_own_documentation(question, name):
    entries = docs.lookup(question)
    assert entries and entries[0].name == name
    assert entries[0].source.startswith("Python ") and "(pydoc)" in entries[0].source


def test_a_tuple_is_documented_as_immutable_not_single_typed():
    # A 1.5B model claimed tuples hold elements of one type only; the documentation says otherwise.
    assert "immutable" in docs.lookup("what is a tuple in python?")[0].text


@pytest.mark.parametrize("question, name", [
    ("what does Array.map do in JavaScript?", "Array.map"),
    ("JSON.parse nedir?", "JSON.parse"),
    ("what does addEventListener do in javascript?", "EventTarget.addEventListener"),
    ("javascript map", "Array.map"),
])
def test_javascript_questions_use_typescript_library_text(ts_lib, question, name):
    entries = docs.lookup(question, ts_lib)
    assert entries and entries[0].name == name
    assert entries[0].source == f"TypeScript 9.9.9 library reference · {name}"
    assert "MDN Reference" not in entries[0].text and "**" not in entries[0].text


@pytest.mark.parametrize("question", ["what is a list?", "who are you?", "weather in London", "fix the bug"])
def test_questions_without_an_api_get_no_documentation(ts_lib, question):
    assert docs.lookup(question, ts_lib) == []


def test_without_typescript_there_is_no_javascript_pack(monkeypatch, tmp_path):
    monkeypatch.setenv("MODAI_TS_LIB", str(tmp_path / "missing"))
    monkeypatch.setattr(docs, "TS_LIB_CANDIDATES", [])
    monkeypatch.setattr(docs, "_JS_CACHE", {})
    assert docs.lookup("what does Array.map do in JavaScript?", tmp_path) == []


class _UI:
    language = "en"

    def __init__(self):
        self.events, self.finals = [], []

    @staticmethod
    def t(tr, en):
        return en

    def event(self, kind, message):
        self.events.append((kind, message))

    def final(self, text, status=None):
        self.finals.append(text)


def test_the_answer_shows_its_local_sources_and_can_explain_them(monkeypatch):
    monkeypatch.setattr(orchestrator, "ensure_model", lambda *a, **k: True)
    monkeypatch.setattr(orchestrator, "ask_local", lambda *a, **k: pytest.fail("answered without the documentation"))
    seen = []
    monkeypatch.setattr(orchestrator, "answer_from_docs", lambda agent, ui, question, entries, history=():
                        seen.append([entry.name for entry in entries]) or SimpleNamespace(content="A tuple is immutable."))
    agent = SimpleNamespace(settings=Settings(model="lmstudio:qwen", language="en"), explicit_model=False,
                            cloud_coder=None, runs=[])
    ui = _UI()
    orchestrator.interactive_request(agent, ui, None, "what is a tuple in Python?")
    assert seen == [["tuple"]]
    assert ui.finals[0].startswith("A tuple is immutable.\n\nSources (local documentation)\n[1] Python ")
    assert ("hint", "Answered from local documentation · no internet, no files touched") in ui.events
    orchestrator.interactive_request(agent, ui, None, "where did that answer come from?")
    assert "from local documentation on this computer: Python " in ui.finals[1]
    assert conversation(agent).turns[0].meta["kind"] == "docs"


def test_the_model_receives_the_documentation_as_its_source(monkeypatch):
    sent = []
    monkeypatch.setattr(interactive, "_generate", lambda agent, ui, messages, max_tokens=1024:
                        sent.append(messages) or SimpleNamespace(content="ok"))
    entry = docs.Entry("tuple", "Built-in immutable sequence.", "Python 3.12 documentation (pydoc) · tuple")
    interactive.answer_from_docs(SimpleNamespace(), _UI(), "what is a tuple?", [entry])
    assert "[1] Python 3.12 documentation (pydoc) · tuple\nBuilt-in immutable sequence." in sent[0][-1]["content"]
    assert "Add nothing the excerpts do not support" in sent[0][0]["content"]
