"""Staged web app building without a model. Browser parts skip when Chromium is missing."""
import json

import pytest

from modai.core import web_app as web
from modai.quality.web_page import JSC, inspect

SPEC = dict(kind="web", target="index.html", task="A counter with one button that adds one.",
            elements={"add": "button", "count": "number"},
            checks=[dict(name="add", steps=[["click", "add"], ["text", "count", "1"]])])
MARKUP = '<main><h1>Counter</h1><button id="add">Add</button><p id="count">0</p></main>'
GOOD = """let n = 0;
function show() {
  document.getElementById('count').textContent = n;
}
function bump() {
  n += 1;
  show();
}
document.getElementById('add').addEventListener('click', bump);"""


def write(tmp_path, **change):
    (tmp_path / "web.json").write_text(json.dumps({**SPEC, **change}))
    return tmp_path


def fake(*replies):
    replies, seen = list(replies), []

    def ask(stage, prompt, limit, temperature, start="", keep=None):
        seen.append((stage, prompt))
        return dict(text=replies.pop(0), tokens=1, seconds=0.1, stop="stop")
    return ask, seen


def test_contract_is_strict(tmp_path):
    assert web.load(write(tmp_path), "web.json")["target"] == "index.html"
    for change in (dict(kind="argv"), dict(target="../x.html"), dict(extra=1), dict(task="x"),
                   dict(checks=[dict(name="a", steps=[["click", "other"]])]),
                   dict(checks=[dict(name="a", steps=[["run", "add"]])]),
                   dict(checks=[dict(name="a", steps=[["fill", "add"]])]),
                   dict(elements={"a b": "x"})):
        with pytest.raises(ValueError):
            web.load(write(tmp_path, **change), "web.json")
    with pytest.raises(ValueError, match="missing"):
        web.load(tmp_path, "none.json")


def test_replies_are_cleaned():
    assert web.clean_markup("```html\n<html><head><style>p{}</style></head><body><p>x</p><script>1</script></body></html>\n```") == "<p>x</p>"
    assert web.clean_style("<style>a{color:red}@media print{b{x:y}}\nc{unfinished:") == "a{color:red}@media print{b{x:y}}"
    assert "http" not in web.clean_style("@import 'http://x';a{background:url(http://x)}")
    assert web.clean_script("Here:\n```js\nlet a = 1;\n```\nDone") == "let a = 1;"


def test_splice_replaces_only_named_functions():
    fixed = web.splice(GOOD, "```js\nfunction bump() {\n  n += 2;\n}\nfunction extra() {\n}\n```")
    assert fixed.count("function bump") == 1 and "n += 2" in fixed and "function extra" in fixed
    assert "function show" in fixed and fixed.rstrip().endswith("bump);")
    assert web.splice(GOOD, "I cannot help") is None


def test_splice_replaces_an_anonymous_listener():
    script = GOOD.replace("'click', bump);", "'click', function() {\n  bump();\n});\nshow();")
    fixed = web.splice(script, 'document.getElementById("add").addEventListener("click", () => {\n  bump(); bump();\n});')
    assert fixed.count("addEventListener") == 1 and "bump(); bump();" in fixed and fixed.endswith("show();")
    single = web.splice(GOOD, "document.getElementById('add').addEventListener('click', show);")
    assert single.count("addEventListener") == 1 and single.endswith("'click', show);")
    added = web.splice(GOOD, "document.getElementById('count').addEventListener('click', show);")
    assert added.count("addEventListener") == 2 and added.startswith("let n")


def test_a_wrong_text_on_the_untouched_page_is_fixed_in_the_html(tmp_path, monkeypatch):
    spec = dict(SPEC, checks=[dict(name="start", steps=[["text", "count", "$0"], ["click", "add"]])])
    assert web.opening(spec) == ['text #count "$0"'] and 'text #count "$0"' in web.markup_prompt(spec)
    wrong = "Content 'start', step 1 (text count $0): #count should contain $0. It shows '0'"
    monkeypatch.setattr(web, "evaluate", lambda f, s, parts: dict(
        passed=1, total=2, browser=True, problems=[] if "$0" in parts["markup"] else [wrong]))
    ask, seen = fake(MARKUP, GOOD, "p{}", '```html\n<p id="count">$0</p>\n```')
    builder = web.Builder(spec, tmp_path, ask, say=lambda *_: None)
    assert not builder.run()["problems"]
    assert '<p id="count">$0</p>' in builder.state["parts"]["markup"] and builder.state["parts"]["script"] == GOOD
    assert "This part of the HTML is wrong" in seen[-1][1]


def test_an_element_is_replaced_with_its_ids():
    nested = '<div id="a"><div><b id="x">1</b></div></div><p id="b">2<br>3</p><input id="c">'
    assert web.element(nested, "a") == '<div id="a"><div><b id="x">1</b></div></div>'
    assert web.element(nested, "c") == '<input id="c">' and web.element(nested, "z") is None
    assert web.replace_element(nested, "b", '<p id="b">4</p>').count('<p id="b">4</p><input') == 1
    assert web.replace_element(nested, "a", '<div id="a">lost x</div>') is None


def test_interview_writes_a_valid_contract(tmp_path):
    answers = iter(["", "A counter that adds one on each click.", "Calm and dark", "add: button", "count: number", "",
                    "bad: click nothing", "adds: click add; text count 1 item", ""])
    web.interview(tmp_path, "web.json", lambda tr, en: en, lambda _: next(answers))
    spec = web.load(tmp_path, "web.json")
    assert spec["target"] == "index.html" and spec["design"] == "Calm and dark"
    assert spec["checks"] == [dict(name="adds", steps=[["click", "add"], ["text", "count", "1 item"]])]


@pytest.mark.parametrize("broken", [False, True])
def test_polish_is_kept_only_if_the_page_still_works(tmp_path, monkeypatch, broken):
    monkeypatch.setattr(web, "evaluate", lambda f, s, parts: dict(passed=2, total=2, browser=True, problems=(
        ["Layout: x"] if broken and "gold" in parts["style"] else [])))
    ask, seen = fake(MARKUP, GOOD, "p{color:red}", "h1{color:gold}")
    builder = web.Builder(dict(SPEC, design="Gold"), tmp_path, ask, say=lambda *_: None)
    assert not builder.run()["problems"] and [s for s, _ in seen][-1] == "polish"
    assert ("gold" in builder.state["parts"]["style"]) is not broken


def test_page_source_cannot_close_the_script():
    page = web.assemble(SPEC, dict(markup=MARKUP, script="const s = '</script><b>';"))
    assert page.count("</script>") == 1 and "<title>Counter</title>" in page


def test_static_problems_are_named():
    good = web.assemble(SPEC, dict(markup=MARKUP, script=GOOD))
    assert inspect(good)[1] == []
    text = "\n".join(inspect(good.replace("ById('count')", "ById('total')").replace(
        "<main>", '<main><img src="https://x.org/a.png"><i id="add" onclick="nope()"></i>'))[1])
    assert "#total" in text and "https://x.org" in text and "'add' is used more" in text and "nope()" in text
    assert "cut off" in inspect(good[:-20])[1][0]


@pytest.mark.skipif(not JSC.is_file(), reason="needs the macOS JavaScript engine")
def test_syntax_is_parsed_but_never_run():
    page = web.assemble(SPEC, dict(markup=MARKUP, script=GOOD + "\nlet x = ;"))
    assert any("syntax error" in p for p in inspect(page)[1])
    assert inspect(web.assemble(SPEC, dict(markup=MARKUP, script="throw new Error('ran');")))[1] == []


def test_stages_are_saved_and_failures_are_repaired(tmp_path, monkeypatch):
    results = iter([dict(passed=1, total=2, browser=True, problems=["Check 'add': wrong"]),
                    dict(passed=2, total=2, browser=True, problems=[]),
                    dict(passed=2, total=2, browser=True, problems=[])])
    monkeypatch.setattr(web, "evaluate", lambda *a: next(results))
    ask, seen = fake("<p>no ids</p>", MARKUP, GOOD, "p{color:red}", "function bump() {\n  n += 1; show();\n}")
    builder = web.Builder(SPEC, tmp_path, ask, say=lambda *_: None)
    assert not builder.run()["problems"]
    assert [s for s, _ in seen] == ["markup", "markup", "script", "style", "repair"]
    assert "#add is missing" in seen[1][1] and "Check 'add': wrong" in seen[4][1]
    # A new process continues from the saved stages without asking the model.
    monkeypatch.setattr(web, "evaluate", lambda *a: dict(passed=2, total=2, browser=True, problems=[]))
    ask, seen = fake()
    assert not web.Builder(SPEC, tmp_path, ask, say=lambda *_: None).run()["problems"] and not seen


def test_a_worse_repair_is_discarded(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "REPAIRS", 1)
    monkeypatch.setattr(web, "evaluate", lambda f, s, parts: dict(
        passed=0 if "worse" in parts["script"] else 1, total=2, browser=True, problems=["Check 'add': wrong"]))
    ask, _ = fake(MARKUP, GOOD, "p{}", "function bump() {\n  worse();\n}")
    builder = web.Builder(SPEC, tmp_path, ask, say=lambda *_: None)
    assert builder.run()["problems"] and "worse" not in builder.state["parts"]["script"]


def test_browser_steps_decide(tmp_path):
    spec = web.load(write(tmp_path), "web.json")
    report = web.evaluate(tmp_path, spec, dict(markup=MARKUP, script=GOOD, style=""))
    if not report["browser"]:
        pytest.skip("Chromium is not installed")
    assert report["passed"] == 2 and not report["problems"]
    report = web.evaluate(tmp_path, spec, dict(markup=MARKUP, script=GOOD.replace("n += 1", "n += 5"), style=""))
    assert report["passed"] == 1 and "It shows '5'" in report["problems"][0]


def test_overflowing_button_text_is_a_layout_problem(tmp_path):
    spec = web.load(write(tmp_path), "web.json")
    style = "#add{width:20px;min-width:0;height:20px;min-height:0;padding:0;overflow-wrap:anywhere}"
    report = web.evaluate(tmp_path, spec, dict(markup=MARKUP, script=GOOD, style=style))
    if not report["browser"]:
        pytest.skip("Chromium is not installed")
    assert report["problems"][0].startswith("Layout: the text of the button")
    assert not web.evaluate(tmp_path, spec, dict(markup=MARKUP, script=GOOD, style="#add{width:20px}"))["problems"]


def test_text_before_a_pause_is_continued(tmp_path):
    def stops(stage, prompt, limit, temperature, start, keep):
        keep("let n")
        raise RuntimeError("pause")
    with pytest.raises(RuntimeError):
        web.Builder(SPEC, tmp_path, stops).call("script", "p", 9)
    seen = []

    def goes_on(stage, prompt, limit, temperature, start, keep):
        seen.append(start)
        return dict(text=start + " = 1;", tokens=1, seconds=0, stop="stop")
    builder = web.Builder(SPEC, tmp_path, goes_on, say=lambda *_: None)
    assert builder.call("script", "p", 9) == "let n = 1;" and "partial" not in builder.state
    builder.call("script", "other prompt", 9)
    assert seen == ["let n", ""]


def test_existing_file_is_never_overwritten(tmp_path):
    write(tmp_path)
    (tmp_path / "index.html").write_text("mine")
    with pytest.raises(ValueError, match="already exists"):
        web.build(tmp_path, "web.json", "model.gguf", tmp_path / "web")
    assert (tmp_path / "index.html").read_text() == "mine" and not (tmp_path / "web").exists()


# Prebuilt worker and menu -------------------------------------------------
URL = "https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v9/worker.tar.gz"


def package(tmp_path, body="#!/bin/sh\nexit 0\n", name="llama-server"):
    import hashlib
    import tarfile
    source = tmp_path / "llama-server"
    source.write_text(body)
    source.chmod(0o755)
    archive = tmp_path / "worker.tar.gz"
    with tarfile.open(archive, "w:gz") as out:
        out.add(source, name)
    data = archive.read_bytes()
    return data, dict(url=URL, sha256=hashlib.sha256(data).hexdigest(), size=len(data))


def test_worker_is_installed_only_after_its_checksum_matches(tmp_path):
    import io
    from modai import ssd_cli
    data, info = package(tmp_path)

    def fetch(_url, timeout):
        return io.BytesIO(data)

    def tx(_turkish, english):
        return english
    target = tmp_path / "runtimes" / "worker"
    for change, message in ((dict(sha256="0" * 64), "checksum"), (dict(size=info["size"] - 1), "checksum"),
                            (dict(url="https://example.org/x"), "address")):
        with pytest.raises(ValueError, match=message):
            ssd_cli.install(tx, target, dict(info, **change), fetch)
        assert not target.exists()
    ssd_cli.install(tx, target, info, fetch)
    assert (target / "llama-server").is_file() and list(target.parent.iterdir()) == [target]
    with pytest.raises(ValueError, match="already exists"):
        ssd_cli.install(tx, target, info, fetch)


def test_a_worker_that_does_not_start_is_removed(tmp_path):
    import io
    from modai import ssd_cli
    data, info = package(tmp_path, "#!/bin/sh\nexit 9\n")
    with pytest.raises(ValueError, match="--build"):
        ssd_cli.install(lambda _tr, en: en, tmp_path / "r" / "w", info, lambda *a, **k: io.BytesIO(data))
    assert not list((tmp_path / "r").iterdir())


def test_archive_cannot_write_outside_its_folder(tmp_path):
    import io
    import tarfile
    from modai import ssd_cli
    data, info = package(tmp_path, name="../escape")
    with pytest.raises(tarfile.TarError):
        ssd_cli.install(lambda _tr, en: en, tmp_path / "r" / "w", info, lambda *a, **k: io.BytesIO(data))
    assert not (tmp_path / "r" / "escape").exists()


def test_menu_runs_the_same_command(monkeypatch, tmp_path):
    from types import SimpleNamespace
    import orchestrator
    from modai import ssd_cli
    seen = []
    monkeypatch.setattr(ssd_cli, "main", lambda argv, **kw: seen.append((argv, kw["runs"])))
    monkeypatch.setattr("builtins.input", lambda *_: "")
    monkeypatch.setattr(orchestrator, "RUNS", tmp_path)
    board = SimpleNamespace(choose=lambda *a, **k: 4, clear=lambda: None)
    agent = SimpleNamespace()
    orchestrator.ssd_menu(agent, SimpleNamespace(t=lambda tr, en: en, language="en"), board)
    assert seen == [(["web"], tmp_path)]


class PausingModel:
    """A worker that is paused by memory pressure at every start."""
    starts = 0

    def __init__(self, *_a, **_k):
        self.receipt = dict(ssd=dict(architecture="qwen4exp", adaptive_cache=dict(selected_mib=128, free_percent=30)),
                            pressure=[])

    def __enter__(self):
        type(self).starts += 1
        return self

    def __exit__(self, *_a):
        return False


@pytest.mark.parametrize("grows, starts", [(True, 21), (False, web.RESTARTS + 1)])
def test_a_build_continues_as_long_as_each_restart_adds_text(tmp_path, monkeypatch, capsys, grows, starts):
    from modai.models import metal
    from modai.orchestration.scheduler import InferencePaused

    class Model(PausingModel):
        starts = 0

    def run(self):
        if Model.starts > 20:
            return dict(problems=["stop here"], passed=0, total=1, browser=True)
        if grows or Model.starts == 1:
            self.state["partial"] = dict(key="k", text="x" * Model.starts)
        raise InferencePaused("SSD capacity unavailable after loading")
    monkeypatch.setattr(metal, "ResidentGGUF", Model)
    monkeypatch.setattr(web.Builder, "run", run)
    monkeypatch.setattr(web, "asker", lambda _s: None)
    (tmp_path / "web.json").write_text(json.dumps(SPEC))
    assert web.build(tmp_path, "web.json", "m.gguf", tmp_path / "state") == 1
    assert Model.starts == starts
    assert ("Paused" in capsys.readouterr().out) is not grows


def test_paging_waves_freeze_the_worker_and_only_a_stuck_one_is_closed(monkeypatch):
    from types import SimpleNamespace as NS
    from modai.models import metal
    session = object.__new__(metal.ResidentGGUF)
    session.receipt, session.stop, session.deadline, session.stage = {}, None, 0, "candidate"
    assert session._pause_limit() == 4
    seen = []
    monkeypatch.setattr(metal, "cool_owned_server", lambda proc, **k: seen.append(k) or True)
    session.saved()
    session.notice = lambda: seen.append("notice")
    assert session._cool(NS())
    assert seen[0] == "notice" and seen[1]["limit"] == 24 and seen[1]["window"] == 60
    session.receipt["cooldowns"] = [{}] * 23
    assert session._pause_limit() == 24
    session.saved()  # new text was stored, so 24 more pauses are allowed
    assert session._pause_limit() == 47


def test_streamed_text_is_reported_as_saved():
    calls = []

    def chat(**_k):
        for n in range(70):
            yield dict(message=dict(content="x"), **({"done_reason": "stop"} if n == 69 else {}))
    from types import SimpleNamespace as NS
    session = NS(client=NS(chat=chat), model="m", context=8192, reason="", saved=lambda: calls.append(1))
    kept = []
    reply = web.asker(session)("style", "p", 100, 0.2, "", kept.append)
    assert len(reply["text"]) == 70 and [len(k) for k in kept] == [32, 64] and len(calls) == 3


def test_a_designed_page_gets_more_css_when_the_context_has_room():
    assert web.room("x" * 6000, 2600) == 2600
    assert web.room("x" * 18000, 2600) == web.CONTEXT - 6300
    assert web.room("x" * 30000, 2600) == 1200


def page_problems(tmp_path, markup, style="", script="let n = 0;"):
    pytest.importorskip("playwright")
    spec = dict(SPEC, checks=[])
    path = tmp_path / "p.html"
    path.write_text(web.assemble(spec, dict(markup=markup, style=style, script=script)))
    report = web.try_page(path, spec)
    if report is None:
        pytest.skip("no Chromium")
    return report["problems"]


def test_text_squeezed_on_a_phone_is_a_layout_problem(tmp_path):
    markup = '<main><div id="g"><div><p>Day of the lunar cycle</p></div><div>Moon</div></div></main>'
    found = page_problems(tmp_path, markup, "#g{display:grid;grid-template-columns:1fr 330px}")
    assert len(found) == 1 and found[0].startswith("Layout") and "squeezed" in found[0]
    assert page_problems(tmp_path, markup, "@media(min-width:641px){#g{display:grid;grid-template-columns:1fr 330px}}") == []


def test_a_stretched_canvas_is_named_and_the_bleed_class_fits(tmp_path):
    markup = '<main><section class="bleed"><canvas id="sky"></canvas></section></main>'
    style = "#sky{width:100%;height:400px;display:block}"
    sized = "const c = document.getElementById('sky');\nfunction fit() {\n  c.width = c.clientWidth;\n  c.height = c.clientHeight;\n}\nfit();"
    assert "stretched" in page_problems(tmp_path, markup, style)[0]
    assert page_problems(tmp_path, markup, style, sized) == []


def test_a_missing_browser_is_said_before_the_model_starts(tmp_path, monkeypatch, capsys):
    from modai.models import metal

    def started(*_a, **_k):
        raise RuntimeError("model")
    monkeypatch.setattr(metal, "ResidentGGUF", started)
    monkeypatch.setattr(web, "browser_ready", lambda: False)
    with pytest.raises(RuntimeError):
        web.build(write(tmp_path), "web.json", "m.gguf", tmp_path / "state")
    assert "No browser is installed" in capsys.readouterr().out


def finished(tmp_path, monkeypatch, *replies):
    """A delivered counter page and a model that answers with the given replies."""
    work = tmp_path / "work"
    work.mkdir()
    write(work)
    spec, target, folder = web.place(work, "web.json", "m.gguf", tmp_path / "state")
    folder.mkdir(parents=True)
    parts = dict(markup=MARKUP, script=GOOD, style="h1{color:red}")
    (folder / "state.json").write_text(json.dumps(dict(parts=parts, calls=[], repairs=0)))
    web.deliver(folder, spec, target)
    ask, seen = fake(*replies)
    monkeypatch.setattr(web, "browser_ready", lambda: True)
    monkeypatch.setattr(web, "with_model", lambda model, spec, folder, deadline, minutes, job, tx:
                        job(web.Builder(spec, folder, ask)))
    monkeypatch.setattr(web, "evaluate", lambda folder, spec, parts: dict(
        passed=1, total=2, browser=True, problems=["Check broke"] if "bad" in parts["style"] + parts["script"] else []))
    return (work, "web.json", "m.gguf", tmp_path / "state"), target, seen


def test_a_change_is_delivered_and_can_be_undone(tmp_path, monkeypatch, capsys):
    where, target, seen = finished(tmp_path, monkeypatch, "css", "h1{color:blue}")
    first = target.read_text()
    assert web.change(*where, "Make the title blue") == 0
    assert "h1{color:blue}" in target.read_text() and "PASS" in capsys.readouterr().out
    assert [s for s, _ in seen] == ["choose", "change"]
    assert web.undo(*where) == 0
    assert target.read_text() == first
    with pytest.raises(ValueError, match="no change to undo"):
        web.undo(*where)


def test_a_change_that_breaks_the_page_is_not_written(tmp_path, monkeypatch, capsys):
    where, target, _ = finished(tmp_path, monkeypatch, "javascript", *["function bump() {\n  bad();\n}"] * 3)
    first = target.read_text()
    assert web.change(*where, "Count in steps of two") == 1
    assert target.read_text() == first and "not changed" in capsys.readouterr().out


def test_a_change_never_overwrites_your_own_edits(tmp_path, monkeypatch):
    where, target, seen = finished(tmp_path, monkeypatch, "css")
    target.write_text(target.read_text() + "<!-- mine -->")
    with pytest.raises(ValueError, match="other edits"):
        web.change(*where, "Make the title blue")
    assert not seen


def test_a_broken_word_is_a_layout_problem(tmp_path):
    markup = '<main><p id="t">19:30</p><p>Golden Hour at the Dome</p></main>'
    found = page_problems(tmp_path, markup, "#t{width:58px;font-size:32px}")
    assert found and "'19:30' is broken" in found[0]
    assert page_problems(tmp_path, markup, "#t{width:158px;font-size:32px}") == []


COMPACT = """function load(){try{return JSON.parse(localStorage.getItem('h')||'[]')}catch(e){return[]}}
function row(h){var a=document.createElement('span');a.textContent=h.streak;return a}
const last = 1;
window.addEventListener('resize',row);
document.getElementById('form').addEventListener('submit',function(e){e.preventDefault();row({streak:2})});
row({streak:1});"""


def test_a_small_repair_of_a_one_line_function_is_used():
    reply = "```js\nfunction row(h){var a=document.createElement('span');a.textContent=h.streak+' day';return a}\n```"
    fixed = web.splice(COMPACT, reply)
    assert fixed == COMPACT.replace("h.streak;", "h.streak+' day';")
    assert list(web.blocks(COMPACT)) == ["load", "row", "window.addEventListener('resize'",
                                             "document.getElementById('form').addEventListener('submit'"]


@pytest.mark.parametrize("body", [
    "return '}'", 'return "{("', "return `a } ${b[0]}`", "return x.replace(/[}/]\\}/g, '')", "/* } */ return 1",
    "// }\n  return a / b / c", "return {a: {b: [1, (2)]}}"])
def test_brackets_in_text_do_not_end_a_function(body):
    code = "function f(a = {b: 1}, c = ')') { " + body + " }"
    script = "let before = 1;\n" + code + "\nfunction g() {}\n"
    found = web.blocks(script)
    a, b = found["f"]
    assert script[a:b] == code and set(found) == {"f", "g"}


def test_an_unfinished_function_is_not_a_block():
    assert web.blocks("function f() { if (a) { return 1; }") == {}
    assert web.splice("let a = 1;", "function f() { if (a) {") is None


def test_the_model_reads_checks_as_sentences():
    check = dict(name="done", steps=[["fill", "habit", "Read"], ["press", "list", "Done"], ["text", "list", "1 day"], ["reload"]])
    told = web.plain(check)
    assert '#list must now contain exactly this text: "1 day"' in told and told.endswith("reload the page")
    assert set(web.PLAIN) == set(web.STEPS)


def test_repeated_rules_are_kept_once_and_the_last_one_wins():
    from modai.core.web_app import clean_style
    phone = "@media (max-width: 640px) {\n  #list li { gap: 1rem; }\n}\n"
    css = clean_style("p { color: red; }\n" + phone * 5 + "p { color: blue; }\np { color: red; }\n@media (max-width: 640px) {\n  #li")
    assert css.count("@media") == 1 and css.count("color: red") == 1
    assert css.index("blue") < css.index("red")


def test_a_css_correction_sees_the_elements_that_the_script_adds():
    from modai.core.web_app import builders
    script = ("function draw() {\n  var li = document.createElement('li');\n  li.className = 'row';\n}\n"
              "function add(a, b) { return a + b; }\n")
    assert "className = 'row'" in builders(script) and "add(" not in builders(script)


def test_a_long_script_still_shows_the_style_step_its_elements():
    from modai.core.web_app import polish_prompt, style_prompt
    script = ("function rows() {\n  var li = document.createElement('li');\n  li.className = 'time';\n}\n"
              + "function other() {\n" + "  count += 1;\n" * 600 + "}\n")
    spec = dict(task="A page", design="Calm")
    for prompt in (style_prompt(spec, "<ul></ul>", script), polish_prompt(spec, "<ul></ul>", "p{}", script)):
        assert "className = 'time'" in prompt and "count += 1" not in prompt


def test_several_changes_share_one_model_and_each_can_be_undone(tmp_path, monkeypatch, capsys):
    where, target, seen = finished(tmp_path, monkeypatch, "css", "h1{color:blue}", "javascript",
                                   *["function bump() {\n  bad();\n}"] * 3, "css", "p{margin:0}")
    loads, single = [], web.with_model
    monkeypatch.setattr(web, "with_model", lambda *args: loads.append(1) or single(*args))
    assert web.change(*where, ["Make the title blue", "Count in steps of two", "Remove the margins"]) == 1
    page, out = target.read_text(), capsys.readouterr().out
    assert len(loads) == 1 and "color:blue" in page and "p{margin:0}" in page and "bad()" not in page
    assert out.count("PASS") == 2 and out.count("not changed") == 1
    assert web.undo(*where) == 0 and "p{margin:0}" not in target.read_text()
    assert web.undo(*where) == 0 and "color:blue" not in target.read_text()


def test_a_correction_without_a_visible_effect_is_asked_again_and_never_called_pass(tmp_path, monkeypatch, capsys):
    same = "h1{margin:0}"
    where, target, seen = finished(tmp_path, monkeypatch, "css", same, "h1{color:blue}", "css", *["h1{padding:0}"] * 3,
                                   "css", "h1:hover{color:green}")
    monkeypatch.setattr(web, "evaluate", lambda folder, spec, parts: dict(
        passed=2, total=2, browser=True, problems=[], looks="blue" if "color:blue" in parts["style"] else "red"))
    assert web.change(*where, "Make the title blue") == 0
    page, out = target.read_text(), capsys.readouterr().out
    assert "color:blue" in page and same not in page and "asking again" in out and "PASS" in out
    assert same in seen[2][1] and "older rule" in seen[2][1]
    assert web.change(*where, "Remove the space around the title") == 0
    out = capsys.readouterr().out
    assert "nothing changed on the screen" in out and "PASS" not in out
    assert web.change(*where, "Make the title green under the mouse") == 0  # the checks cannot see this
    assert "PASS" in capsys.readouterr().out


def test_the_browser_sees_which_rules_change_the_screen(tmp_path):
    spec = dict(checks=[dict(name="add", steps=[["click", "add"]])], elements={"add": "", "list": ""}, target="i.html", task="x")
    script = ("document.getElementById('add').addEventListener('click',()=>{const li=document.createElement('li');"
              "li.innerHTML='<span>Name</span><button>Done</button>';document.getElementById('list').append(li)})")
    old = "@media(max-width:640px){#list li{display:flex;flex-direction:column}}"

    def looks(style):
        path = tmp_path / "p.html"
        path.write_text(f"<!DOCTYPE html><html><head><title>t</title><style>{style}</style></head><body><button id=add>Add"
                        f"</button><ul id=list></ul><script>{script}</script></body></html>")
        report = web.try_page(path, spec)
        if report is None:
            pytest.skip("no browser")
        assert not report["problems"]
        return report["looks"]
    first = looks(old)
    assert looks(old) == first
    assert looks(old + "@media(max-width:640px){#list li{flex-wrap:nowrap}}") == first
    assert looks(old + "@media(max-width:640px){#list li{flex-direction:row}}") != first
    assert looks(old + "li span{color:red}") != first


def test_a_cut_script_is_written_again_before_any_style(tmp_path, monkeypatch):
    spec = SPEC
    if not JSC.is_file():  # this test is about the retry. The engine itself has its own test on macOS
        monkeypatch.setattr("modai.quality.web_page.syntax_error",
                            lambda script: None if script.strip().endswith(";") else "line 9: Unexpected end of script")
    calls = []

    def ask(stage, prompt, limit, temperature, start="", keep=None):
        calls.append((stage, prompt, start))
        if len(calls) == 3:
            keep("var kept = 1;")
            raise RuntimeError("pause")
        text = {"markup": MARKUP, "style": "p{margin:0}"}.get(stage, GOOD[:-9] if len(calls) == 2 else GOOD)
        return dict(text=text, tokens=5, seconds=1, stop="length" if len(calls) == 2 else "stop")
    monkeypatch.setattr(web, "evaluate", lambda f, s, parts: dict(passed=2, total=2, browser=True, problems=[]))
    with pytest.raises(RuntimeError):
        web.Builder(spec, tmp_path, ask).run()
    report = web.Builder(spec, tmp_path, ask).run()
    assert not report["problems"] and [c[0] for c in calls] == ["markup", "script", "script", "script", "style"]
    assert "ended in the middle" in calls[2][1] and calls[3][1] == calls[2][1] and calls[3][2] == "var kept = 1;"


def test_only_the_code_of_a_whole_page_is_kept():
    page = "<!DOCTYPE html><html><body><p>x</p><script>\nlet a = 1;\n</script></body></html>"
    assert web.clean_script(page) == "let a = 1;"
    assert web.clean_script("let a = 1;\n</script>\n</body></html>") == "let a = 1;"
    assert web.clean_script("<script>\nlet a = 1;") == "let a = 1;"
    assert web.clean_script("let a = '<b>';") == "let a = '<b>';"


def test_a_new_script_after_the_style_gets_a_new_style(tmp_path, monkeypatch):
    spec = SPEC
    calls = []

    def ask(stage, prompt, limit, temperature, start="", keep=None):
        calls.append(stage)
        text = {"markup": MARKUP, "style": f"p{{margin:{len(calls)}px}}", "repair": "nothing useful"}.get(
            stage, GOOD if calls.count("script") == 1 else GOOD + "\nlet fixed = 1;")
        return dict(text=text, tokens=5, seconds=1, stop="stop")
    monkeypatch.setattr(web, "evaluate", lambda f, s, parts: dict(
        passed=2 if "fixed" in parts["script"] else 1, total=2, browser=True,
        problems=[] if "fixed" in parts["script"] else ["Check 'count', step 2: wrong"]))
    builder = web.Builder(spec, tmp_path, ask)
    assert not builder.run()["problems"]
    assert calls == ["markup", "script", "style", "repair", "script", "style"]
    assert builder.state["parts"]["style"] == "p{margin:6px}" and not builder.state["restyle"]


@pytest.mark.parametrize("body, touches", [
    ("<li><span>Read 20 pages</span><span>1 day</span></li>", True),
    ("<li><span>Read 20 pages</span> <span>1 day</span></li>", False),
    ("<li style='display:flex;gap:9px'><span>Read 20 pages</span><span>1 day</span></li>", False),
    ("<h1><span>Pol</span><span>aris</span></h1>", False)])
def test_touching_texts_are_a_layout_problem(tmp_path, body, touches):
    found = page_problems(tmp_path, f"<ul>{body}</ul>", "")
    assert any("touch each other" in p for p in found) is touches, found


def test_a_reply_that_repeats_itself_is_stopped():
    rules = "".join(f".c{i}{{margin:{i}px;color:red}}\n" for i in range(14))
    assert web.finished("style", rules) is None
    kept, why = web.finished("style", rules + rules)
    assert why == "loop" and kept.count("{") <= 18
    line = "ctx.lineTo(centerX + radius, centerY - radius);\n"
    assert web.finished("script", GOOD + line * 20) is None
    kept, why = web.finished("script", GOOD + "\n" + line * 40)
    assert why == "loop" and kept.count("lineTo") == 1
    assert web.finished("script", GOOD + "\n" + GOOD) == (GOOD, "loop")
    assert web.finished("script", GOOD) is None
    assert web.finished("script", "<script>" + GOOD + "</script>\n<p>more") == ("<script>" + GOOD + "</script>", "stop")
    assert web.finished("style", "```css\na{b:c}\n```\nThis page")[1] == "stop"


def test_the_stream_ends_when_the_model_repeats_itself(capsys):
    from types import SimpleNamespace as NS
    closed, line = [], "ctx.lineTo(centerX + radius, centerY - radius);\n"

    def stream(**_k):
        try:
            for _ in range(5000):
                yield dict(message=dict(content=line))
        finally:
            closed.append(1)
    session = NS(client=NS(chat=stream), model="m", context=8192, reason="", saved=lambda: None)
    reply = web.asker(session)("script", "p", 3600, 0.2)
    assert closed == [1] and reply["stop"] == "loop" and reply["tokens"] == 32 and reply["text"] == line
    assert "repeated itself" in capsys.readouterr().out


def test_raw_replies_are_kept(tmp_path):
    ask, _ = fake("one", "two")
    builder = web.Builder(SPEC, tmp_path, ask)
    builder.call("script", "p", 10)
    builder.call("script", "p", 10, 1)
    log = tmp_path / "replies.jsonl"
    assert [json.loads(x)["text"] for x in log.read_text().splitlines()] == ["one", "two"]
    assert log.stat().st_mode & 0o077 == 0


def test_light_on_a_canvas_can_be_compared(tmp_path):
    with pytest.raises(ValueError, match="Put drawn"):
        web.check_steps(dict(name="m", steps=[["brighter", "c"]]), {"c": ""})
    page = """<!DOCTYPE html><html><head><title>t</title></head><body><input id=day><canvas id=c width=200 height=200></canvas><script>
const x=document.getElementById('c').getContext('2d');function draw(d){x.fillStyle='#113';x.fillRect(0,0,200,200);x.fillStyle='#eed';
if(d==15){x.beginPath();x.arc(100,100,90,0,7);x.fill()}if(d==7)x.fillRect(100,20,80,160)}
document.getElementById('day').addEventListener('input',e=>draw(+e.target.value));draw(0)</script></body></html>"""
    (tmp_path / "p.html").write_text(page)
    day = lambda n: ["fill", "day", str(n)]

    def problems(*steps):
        spec = dict(checks=[dict(name="moon", steps=list(steps))], elements={"day": "", "c": ""}, target="p.html", task="x")
        web.check_steps(spec["checks"][0], spec["elements"])
        report = web.try_page(tmp_path / "p.html", spec)
        if report is None:
            pytest.skip("no browser")
        return report["problems"]
    assert not problems(["drawn", "c"], day(7), ["brighter", "c"], day(15), ["brighter", "c"], ["symmetric", "c"], day(7), ["darker", "c"])
    assert "larger bright area" in problems(day(15), ["drawn", "c"], day(7), ["brighter", "c"])[0]
    assert "mirrored" in problems(day(7), ["symmetric", "c"])[0]


@pytest.mark.parametrize("style, covered", [
    ("#veil{position:absolute;inset:0;background:#fff}", True), ("#veil{display:none}", False),
    ("#veil{position:absolute;inset:0;pointer-events:none}", False)])
def test_a_covered_button_is_a_layout_problem(tmp_path, style, covered):
    found = page_problems(tmp_path, '<main style="position:relative"><button>Send</button><div id="veil"></div></main>', style)
    assert any("covered by #veil" in p for p in found) is covered, found


def every_length(stage, text):
    return [web.finished(stage, text[:n]) for n in range(1, len(text) + 1, 7) if web.finished(stage, text[:n])]


def test_correct_code_with_repetition_is_not_stopped():
    """Cases from a review by another model. Each length of the reply is tried, because the check runs at any time."""
    stars = "function sky() {\n  box.innerHTML = `\n" + '<span class="star"></span>\n' * 20 + "`;\n}\n"
    cards = "function wait() {\n  box.innerHTML = `\n" + ('<div class="card skeleton"><p class="line"></p><p class="line short"></p>'
                                                            '<p class="line"></p></div>\n') * 6 + "`;\n}\n"
    parts = "".join("(()=>{\nfunction draw(){ box.textContent = '%s'; }\nfunction update(){ draw(); }\nupdate();\n})();\n" % n
                    for n in ("clock", "chart", "map"))
    for script in (stars, cards, parts):
        assert not every_length("script", script)
    rules = "".join(f".c{i}{{margin:{i}px}}\n" for i in range(12))
    assert not every_length("style", rules + "@media (max-width:600px){\n" + rules + "}\n@media print{\n" + rules + "}\n")
    assert web.finished("change", '<script src="chart.js"></script>\n') is None


def test_empty_loops_are_stopped():
    assert web.finished("script", GOOD + "\n});" * 300)[1] == "loop"
    assert web.finished("script", GOOD + "\n            });" * 90)[1] == "loop"
    numbered = "".join(f".star:nth-child({i}){{left:{i * 7 % 100}%;top:{i * 3 % 100}%}}\n" for i in range(90))
    assert web.finished("style", numbered)[1] == "loop"
    assert web.finished("style", numbered[:1500]) is None


@pytest.mark.parametrize("style, wanted", [
    ("#wide{width:1300px}", "#wide ends at 1308px"), ("#wide{width:100%}", None),
    ("li span{display:block;width:12px;overflow:hidden;white-space:nowrap}", "is cut off"),
    ("@media(max-width:640px){li span{display:block;width:12px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}}", "380px width most of the text 'Morning walk'")])
def test_wide_pages_and_cut_names_are_layout_problems(tmp_path, style, wanted):
    spec = dict(checks=[dict(name="add", steps=[["click", "add"]])], elements={"add": "", "list": ""}, target="p.html", task="x")
    (tmp_path / "p.html").write_text(
        f"<!DOCTYPE html><html><head><title>t</title><style>{style}</style></head><body><div id=wide>x</div><button id=add>Add</button>"
        "<ul id=list></ul><script>document.getElementById('add').addEventListener('click',()=>{const li=document.createElement('li');"
        "li.innerHTML='<span>Morning walk</span>';document.getElementById('list').append(li)})</script></body></html>")
    report = web.try_page(tmp_path / "p.html", spec)
    if report is None:
        pytest.skip("no browser")
    assert any(wanted in p for p in report["problems"]) if wanted else not report["problems"], report


@pytest.mark.parametrize("draw, wanted", [
    ("x.fillStyle='#7a7';for(let i=0;i<12;i++)for(let j=0;j<7;j++)x.fillRect(i*20,j*20,16,16)", "cut off"),
    ("x.fillStyle='#7a7';for(let i=0;i<12;i++)for(let j=0;j<7;j++)x.fillRect(i*20,j*14,12,12)", None),
    ("x.fillStyle='#fefefe';for(let i=0;i<12;i++)for(let j=0;j<7;j++)x.fillRect(i*20,j*14,12,12)", "almost the same color")])
def test_a_drawing_must_fit_and_be_seen(tmp_path, draw, wanted):
    spec = dict(checks=[dict(name="chart", steps=[["drawn", "c"]])], elements={"c": ""}, target="p.html", task="x")
    (tmp_path / "p.html").write_text("<!DOCTYPE html><html><head><title>t</title></head><body style='background:#fff'><canvas id=c width=300 height=120>"
                                     f"</canvas><script>const x=document.getElementById('c').getContext('2d');{draw}</script></body></html>")
    report = web.try_page(tmp_path / "p.html", spec)
    if report is None:
        pytest.skip("no browser")
    assert any(wanted in p for p in report["problems"]) if wanted else not report["problems"], report


def test_a_full_width_section_cannot_be_shifted(tmp_path):
    parts = dict(markup='<main><section class="bleed" id="hero"><h1>Polaris</h1></section></main>', script="", style="section{margin:0;width:100%}")
    report = web.evaluate(tmp_path, dict(SPEC, elements={}, checks=[]), parts)
    if not report["browser"]:
        pytest.skip("no browser")
    assert not report["problems"], report


MOON = """function phase(day) {
  return day === 15 ? 'Full' : 'Other';
}
function drawMoon() {
  const c = document.getElementById('sky'), x = c.getContext('2d'), day = +document.getElementById('day').value;
  x.clearRect(0, 0, c.width, c.height);
  x.beginPath();
  x.arc(50, 50, 40, 0, 7);
  x.fillStyle = '#223';
  x.fill();
  const lit = LIT;
  x.fillStyle = '#eee';
  x.fillRect(50 - 40 * lit, 20, 80 * lit, 60);
}
document.getElementById('day').addEventListener('input', drawMoon);
drawMoon();"""
MOONS = dict(kind="web", target="index.html", task="A moon that shows the light of the chosen day.",
             elements={"sky": "canvas", "day": "range"}, checks=[dict(name="light", steps=[
                 ["fill", "day", "0"], ["drawn", "sky"], ["fill", "day", "7"], ["brighter", "sky"],
                 ["fill", "day", "15"], ["brighter", "sky"], ["fill", "day", "22"], ["darker", "sky"]])])
MOONPAGE = '<main><h1>Moon</h1><canvas id="sky" width="100" height="100" style="width:100px"></canvas><input id="day" type="range" min="0" max="29" value="0" aria-label="Day"></main>'
WRONG, RIGHT = "day === 7 ? 0.9 : 0.2", "1 - Math.abs(15 - day) / 15"


def test_a_failed_light_step_reports_every_measurement(tmp_path):
    report = web.evaluate(tmp_path, MOONS, dict(markup=MOONPAGE, script=MOON.replace("LIT", WRONG), style=""))
    if not report["browser"]:
        pytest.skip("Chromium is not installed")
    text = report["problems"][0]
    assert "step 6" in text and "fill day 7:" in text and "fill day 22:" in text and "must be more than" in text
    assert "Measured" not in web.core(text) and web.subject(text) == "light" and report["steps"]["light"] == 5
    assert not web.evaluate(tmp_path, MOONS, dict(markup=MOONPAGE, script=MOON.replace("LIT", RIGHT), style=""))["problems"]


def test_another_method_is_asked_without_showing_the_failed_code():
    problem = "Check 'light', step 6 (brighter sky): #sky should have a larger bright area than at the step before"
    assert web.suspects(MOON, problem) == ["drawMoon"]
    prompt = web.renewal_prompt(MOONS, MOONPAGE, MOON, [problem], ["drawMoon"], 2)
    assert "x.arc" not in prompt and "missing, write it" in prompt and "function phase" in prompt
    assert "Go through the rows" in prompt and "different and simpler method" in prompt
    # A helper that paints for the function is found, a function that only calls it is not blanked.
    split = "function all() {\n  paint(document.getElementById('sky').getContext('2d'));\n}\nfunction paint(x) {\n  x.arc(1, 1, 1, 0, 7);\n}"
    assert web.suspects(split, problem) == ["paint"]
    assert web.suspects("(() => { draw('sky'); })();", problem) == []


def test_repeated_repairs_lead_to_another_method(tmp_path, monkeypatch):
    problem = "Check 'light', step 6 (brighter sky): #sky should have a larger bright area than at the step before"
    monkeypatch.setattr(web, "evaluate", lambda f, s, parts: dict(passed=1 + ("0.75" in parts["script"]), total=2, browser=True,
                        problems=[] if "0.75" in parts["script"] else [problem], steps={}))
    code = lambda lit: MOON.replace("LIT", lit).split("document.getElementById('day').add")[0]
    ask, seen = fake(MOONPAGE, MOON.replace("LIT", "0.5"), "p{}", code("0.6"), code("0.6"), code("0.75"))
    said = []
    builder = web.Builder(MOONS, tmp_path, ask, say=said.append)
    assert not builder.run()["problems"]
    prompts = [p for s, p in seen if s == "repair"]
    assert len(prompts) == 3 and "0.6" in prompts[1] and "x.arc" not in prompts[2]
    assert any("repeated an earlier answer" in s for s in said) and any("another one · drawMoon" in s for s in said)


def test_progress_inside_a_check_counts_but_no_check_may_fall_back():
    base = dict(browser=True, passed=1, problems=["x"], steps={"a": 3, "b": 1})
    assert web.score(dict(base, steps={"a": 5, "b": 1})) > web.score(base)
    assert web.lost(base, dict(base, steps={"a": 9, "b": 0})) == ["b"] and not web.lost(base, dict(base, steps={}))


def grid(cell, label="", extra=""):
    return ("function draw() {\n  const c = document.getElementById('sky'), x = c.getContext('2d');\n  c.width = c.clientWidth;\n  c.height = c.clientHeight;\n"
            f"  const w = {cell};\n  x.fillStyle = '#c33';\n  x.font = '10px sans-serif';\n  {label}\n  for (let i = 0; i < 12; i++) for (let j = 0; j < 7; j++) x.fillRect(LEFT + i * w, j * 16, w - 2, 14);\n  {extra}\n}}\n"
            "document.getElementById('day').addEventListener('input', draw);\nwindow.addEventListener('resize', draw);\ndraw();")


@pytest.mark.parametrize("cell,left,label,fault", [
    ("Math.floor(c.width / 84)", 0, "", "squeezed"),
    ("(c.width - 34) / 12", 34, "x.fillText('Mon', 2, 27);", None),
    ("c.width / 12", 0, "x.fillText('Mon', 20, 27);", "covered by boxes"),
    ("c.width / 12", 0, "x.textAlign = 'right'; x.fillText('Sun', 0, 11);", "outside the canvas"),
    ("16", 0, "", None)])
def test_squeezed_grids_and_hidden_labels_are_found(tmp_path, cell, left, label, fault):
    spec = dict(MOONS, checks=[dict(name="grid", steps=[["fill", "day", "3"], ["drawn", "sky"]])])
    page = MOONPAGE.replace('style="width:100px"', 'style="width:100%;height:112px"')
    report = web.evaluate(tmp_path, spec, dict(markup=page, script=grid(cell, label).replace("LEFT", str(left)), style=""))
    if not report["browser"]:
        pytest.skip("Chromium is not installed")
    assert (fault in " ".join(report["problems"])) if fault else not report["problems"], report["problems"]


def test_scattered_stars_and_labels_inside_boxes_are_no_grid_fault(tmp_path):
    spec = dict(MOONS, checks=[dict(name="grid", steps=[["fill", "day", "3"], ["drawn", "sky"]])])
    page = MOONPAGE.replace('style="width:100px"', 'style="width:100%;height:112px"')
    stars = grid("9").split("for (let i")[0] + "for (let i = 0; i < 200; i++) x.fillRect((i * 97) % c.width, (i * 53) % 110, 1.5, 1.5);\n}\ndocument.getElementById('day').addEventListener('input', draw);\nwindow.addEventListener('resize', draw);\ndraw();"
    inside = grid("c.width / 12", extra="x.fillStyle = '#fff'; for (let i = 0; i < 12; i++) x.fillText('1', i * w + 6, 11);").replace("LEFT", "0")
    for script in (stars.replace("LEFT", "0"), inside):
        report = web.evaluate(tmp_path, spec, dict(markup=page, script=script, style=""))
        if not report["browser"]:
            pytest.skip("Chromium is not installed")
        assert not report["problems"], report["problems"]


def test_the_brighter_half_is_checked_and_measured(tmp_path):
    spec = dict(MOONS, checks=[dict(name="side", steps=[["fill", "day", "3"], ["drawn", "sky"], ["bright_right", "sky"], ["fill", "day", "20"], ["bright_left", "sky"]])])
    script = MOON.replace("50 - 40 * lit, 20, 80 * lit, 60", "SIDE, 20, 30, 60").replace("LIT", "1")
    good = web.evaluate(tmp_path, spec, dict(markup=MOONPAGE, script=script.replace("SIDE", "day < 15 ? 55 : 15"), style=""))
    if not good["browser"]:
        pytest.skip("Chromium is not installed")
    assert not good["problems"]
    bad = web.evaluate(tmp_path, spec, dict(markup=MOONPAGE, script=script.replace("SIDE", "55"), style=""))["problems"][0]
    assert "step 5" in bad and "must be less than half" in bad and web.suspects(script, bad) == ["drawMoon"]


@pytest.mark.parametrize("end,fault", [
    ("window.addEventListener('resize', () => { c.width = c.clientWidth; });", "disappears when the window"),
    ("window.addEventListener('resize', () => { c.width = c.clientWidth; draw(); });", None),
    ("const x2 = c.getContext('2d'); x2.fillText('First', 40, 111);", "cut off at the edge"),
    ("const x2 = c.getContext('2d'); x2.fillText('First', 40, 60);", None)])
def test_a_drawing_survives_a_resize_and_keeps_its_labels(tmp_path, end, fault):
    spec = dict(MOONS, checks=[dict(name="plain", steps=[["fill", "day", "3"], ["drawn", "sky"]])])
    page = MOONPAGE.replace('style="width:100px"', 'style="width:100%;height:100px"')
    script = ("const c = document.getElementById('sky');\nc.width = c.clientWidth;\nfunction draw() {\n  const x = c.getContext('2d');\n"
              "  x.fillStyle = '#c33';\n  x.fillRect(5, 5, 60, 60);\n}\ndraw();\n" + end)
    report = web.evaluate(tmp_path, spec, dict(markup=page, script=script.replace("111", "104"), style=""))
    if not report["browser"]:
        pytest.skip("Chromium is not installed")
    assert (fault in " ".join(report["problems"])) if fault else not report["problems"], report["problems"]


def test_a_correction_knows_which_pictures_the_script_draws(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "evaluate", lambda *a: dict(passed=2, total=2, browser=True, problems=[]))
    for spec, page, script, named in ((MOONS, MOONPAGE, MOON, True), (SPEC, MARKUP, GOOD, False)):
        ask, seen = fake("javascript", "function extra() {\n}")
        builder = web.Builder(spec, tmp_path, ask, say=lambda *_: None)
        builder.state["parts"] = dict(markup=page, script=script, style="p{}")
        assert builder.change("Move it to the middle")[0] == "javascript"
        assert ("CSS cannot change what is inside them: #sky (canvas)" in seen[0][1]) is named


@pytest.mark.parametrize("ready,yes,answer,works,code,asked", [
    (True, False, "", True, 0, 0), (False, True, "", True, 0, 1), (False, True, "", False, 1, 1),
    (False, False, "n", True, 0, 0), (False, False, "y", True, 0, 1)])
def test_setup_also_installs_the_test_browser(monkeypatch, capsys, ready, yes, answer, works, code, asked):
    from modai import ssd_cli
    calls = []
    monkeypatch.setattr(web, "browser_ready", lambda: ready)
    monkeypatch.setattr(web, "install_browser", lambda: calls.append(1) or works)
    monkeypatch.setattr(ssd_cli, "setup_worker", lambda *a: 0)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda *_: answer)
    assert ssd_cli.setup(lambda tr, en: en, yes) == code and len(calls) == asked
    assert ("Next · modai ssd" in capsys.readouterr().out) == (code == 0)


def test_ready_functions_are_offered_added_and_never_doubled():
    assert "already exist" not in web.script_prompt(SPEC, MARKUP)
    text = web.script_prompt(dict(SPEC, checks=[dict(name="keep", steps=[["reload"]])]), MARKUP)
    assert "storedValue(key, fallback)" in text and "downloadFile" not in text
    page = web.assemble(SPEC, dict(markup=MARKUP, script="let n = storedValue('n', 0);\nstoreValue('n', n);"))
    assert page.count("function storedValue(") == page.count("function storeValue(") == 1 and "function fitCanvas(" not in page
    own = "function storedValue(key) { return 1; }\nstoredValue('n');"
    assert "try {" not in web.assemble(SPEC, dict(markup=MARKUP, script=own))
    assert web.helpers("let a = 1;") == "" and "storeValue(key, value)" in web.repair_prompt(SPEC, MARKUP, "storeValue('n', 1);", ["x"])
    drawing = dict(SPEC, task="Draw a chart on a canvas.")
    assert "fitCanvas" in web.script_prompt(drawing, MARKUP) and "clientWidth" not in web.script_prompt(drawing, MARKUP)


def test_the_ready_functions_work_in_a_browser(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    script = """let calls = 0;
const again = fitCanvas(document.getElementById('c'), (x, w, h) => { calls += 1; x.fillRect(0, 0, w / 2, h); });
storeValue('n', {a: [1]});
again();
document.title = JSON.stringify([storedValue('n', 0).a[0], storedValue('none', 7), calls, dayKey(0) > dayKey(-1), dayKey(0).length]);
document.getElementById('b').addEventListener('click', () => downloadFile('a.txt', 'hello'));"""
    page_file = tmp_path / "p.html"
    page_file.write_text(web.assemble(SPEC, dict(markup="<h1>x</h1><canvas id='c' style='width:50%;height:40px'></canvas><button id='b'>b</button>", script=script)))
    with playwright.sync_playwright() as play:
        try:
            browser = play.chromium.launch()
        except playwright.Error:
            pytest.skip("no browser")
        page = browser.new_page(viewport=dict(width=800, height=600))
        page.goto(page_file.as_uri())
        assert json.loads(page.title()) == [1, 7, 2, True, 10]
        before = page.evaluate("document.getElementById('c').width")
        page.set_viewport_size(dict(width=400, height=600))
        page.wait_for_function(f"document.getElementById('c').width < {before}")
        assert page.evaluate("calls") == 3
        assert page.evaluate("[...document.getElementById('c').getContext('2d').getImageData(1, 1, 1, 1).data][3]") == 255
        # A second call replaces the first one and does not draw twice after every resize.
        page.evaluate("fitCanvas(document.getElementById('c'), () => { calls = 100; }); calls = 0")
        page.set_viewport_size(dict(width=500, height=600))
        page.wait_for_function("calls > 0")
        assert page.evaluate("calls") == 100
        with page.expect_download() as got:
            page.click("#b")
        assert open(got.value.path()).read() == "hello"
        browser.close()


@pytest.mark.skipif(not JSC.is_file(), reason="needs the macOS JavaScript engine")
@pytest.mark.parametrize("head", ["let a = 1;", "let a = storedValue('a', 0);\nstoreValue('a', a);"])
def test_a_broken_script_is_shown_with_its_line(head):
    script = head + "\nfunction f() {\n  a = (a + 1;\n}\nf();"
    _, problems = inspect(web.assemble(SPEC, dict(markup=MARKUP, script=script)))
    note = web.mend_note(script, next(p for p in problems if "syntax" in p))
    assert script in note and note.split("above it:\n")[1].startswith("a = (a + 1;\n")
    assert "above it" not in web.mend_note(script, "JavaScript syntax error, line 900: x")


def test_a_broken_script_is_mended_once_then_written_again(tmp_path, monkeypatch):
    calls = []

    def ask(stage, prompt, limit, temperature, start="", keep=None):
        calls.append(prompt)
        return dict(text={"markup": MARKUP, "style": "p{margin:0}"}.get(stage, GOOD if len(calls) == 4 else GOOD[:-2]),
                    tokens=5, seconds=1, stop="stop")
    monkeypatch.setattr("modai.quality.web_page.syntax_error", lambda script: None if script.strip().endswith(";") else "line 9: Unexpected end")
    monkeypatch.setattr(web, "evaluate", lambda f, s, parts: dict(passed=2, total=2, browser=True, problems=[]))
    assert not web.Builder(SPEC, tmp_path, ask).run()["problems"]
    assert "does not parse" in calls[2] and "does not parse" not in calls[3] and "A previous version failed" in calls[3]


@pytest.mark.parametrize("line, safe", [("li.innerHTML = '<span>' + name + '</span>';", False), ("li.textContent = name;", True)])
def test_typed_text_must_not_become_markup(tmp_path, line, safe):
    spec = web.validate(dict(kind="web", target="index.html", task="A list of names.", elements={"name": "text field", "add": "button", "list": "names"},
                             checks=[dict(name="add", steps=[["fill", "name", "Ada"], ["click", "add"], ["text", "list", "Ada"]])]))
    script = """function add() {
  const name = document.getElementById('name').value;
  const li = document.createElement('li');
  LINE
  document.getElementById('list').append(li);
}
document.getElementById('add').addEventListener('click', add);""".replace("LINE", line)
    markup = '<main><h1>Names</h1><label>Name <input id="name"></label><button id="add">Add</button><ul id="list"></ul></main>'
    report = web.evaluate(tmp_path, spec, dict(markup=markup, script=script, style=""))
    if not report["browser"]:
        pytest.skip("Chromium is not installed")
    assert report["passed"] == 2
    assert not report["problems"] if safe else "#name becomes HTML" in report["problems"][0]


@pytest.mark.parametrize("top,first,fit", [("2", "2", "15"), ("-5", "-5", "16")])
def test_a_grid_that_is_cut_off_gets_the_exact_room_for_one_row(tmp_path, top, first, fit):
    spec = dict(MOONS, checks=[dict(name="grid", steps=[["fill", "day", "3"], ["drawn", "sky"]])])
    page = MOONPAGE.replace('style="width:100px"', 'style="width:100%;height:112px"')
    # Seen in real builds: the size of a box was the height divided by 7, and the gap came on top.
    # A centred grid of that kind also starts above the canvas.
    script = grid("16").replace("LEFT", "0").replace("j * 16, w - 2, 14", f"{top} + j * (Math.floor(c.height / 7) + 2), 14, Math.floor(c.height / 7)")
    report = web.evaluate(tmp_path, spec, dict(markup=page, script=script, style=""))
    if not report["browser"]:
        pytest.skip("Chromium is not installed")
    found = report["problems"][0]
    assert "cut off" in found
    assert f"7 rows, the first starts at y={first}, and each next one starts 18px further. Only {fit}px per row fit" in found
