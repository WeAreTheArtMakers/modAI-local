"""Wrong inputs are derived from the project's own tests, and correct code is not blamed."""
import textwrap

import pytest

from modai.quality.input_probe import demand, probe

APP = '''
class Shop:
    def __init__(self):
        self.orders = []

    def call(self, method, path, body):
        {check}
        self.orders.append(int(body["count"]))
        return 201, {{"id": len(self.orders)}}
'''
TESTS = '''
from app import Shop

def test_order():
    status, reply = Shop().call("POST", "/orders", {"name": "Tea", "count": 2})
    assert status == 201 and reply["id"] == 1
'''
GOOD = '''if type(body.get("count")) is not int or not isinstance(body.get("name"), str):
            return 400, {"error": "count and name"}'''
WISH = "Orders are saved. Invalid input gets a 400 answer."


def project(folder, check="", app=APP, tests=TESTS):
    (folder / "tests").mkdir(parents=True)
    (folder / "app.py").write_text(app.replace("{check}", check).replace("{{", "{").replace("}}", "}"))
    (folder / "tests/test_app.py").write_text(tests)
    return folder


def test_correct_code_has_no_finding(tmp_path):
    result = probe(project(tmp_path, GOOD), WISH)
    assert result["cases"] == 8 and result["failures"] == result["notes"] == []


def test_crash_names_the_place_and_changes_nothing(tmp_path):
    before = sorted(p.relative_to(tmp_path) for p in project(tmp_path).rglob("*"))
    result = probe(tmp_path, WISH)
    assert len(result["failures"]) == 1
    text = result["failures"][0]
    assert "ValueError leaves the program at app.py:8: `self.orders.append(int(body" in text and "Invalid input gets" in text
    assert "count missing" in text and "count as an object" in text
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before


def test_without_a_sentence_a_crash_is_only_a_note_and_text_is_no_finding(tmp_path):
    result = probe(project(tmp_path / "a"), "Orders are saved.")
    assert not result["failures"] and len(result["notes"]) == 1
    loose = APP.replace('int(body["count"])', 'body["count"] or 0')
    assert probe(project(tmp_path / "b", 'if "count" not in body: return 400, {}', loose), "Orders are saved.")["notes"] == []
    accepted = probe(project(tmp_path / "c", 'if "count" not in body: return 400, {}', loose), WISH)["failures"]
    assert len(accepted) == 1 and "count as text: it is accepted with 201" in accepted[0]


def test_response_objects_functions_and_project_without_status(tmp_path):
    app = textwrap.dedent('''
        class Reply:
            def __init__(self, status_code): self.status_code = status_code
        def book(headers, data=None):
            return Reply(200 if data["seats"] + 1 else 400)
        def plain(data):
            return data["seats"] + 1
    ''')
    tests = ("import app\nfrom app import plain\n\ndef test_a():\n    assert app.book({'Authorization': 'x'}, data={'seats': 2}).status_code == 200\n"
             "    assert plain({'seats': 1}) == 2\n")
    result = probe(project(tmp_path, app=app, tests=tests), WISH)
    assert result["cases"] == 4 and len(result["failures"]) == 1 and "book(" in result["failures"][0]


def test_failing_or_missing_tests_give_nothing(tmp_path):
    assert probe(tmp_path, WISH)["cases"] == 0
    assert probe(project(tmp_path / "x", tests=TESTS.replace("== 1", "== 5")), WISH)["failures"] == []


@pytest.mark.parametrize("task,found", [
    ("Wrong input gets a 4xx answer.", True), ("Invalid values are refused.", True), ("Geçersiz veri reddedilsin.", True),
    ("Yanlış girdi 400 döndürür.", True), ("Reject requests whose amount field is negative.", True),
    ("Fix the wrong colour of the button.", False), ("Correct the invalid link in the menu.", False), ("Save the data.", False)])
def test_demand(task, found):
    assert bool(demand(task)) == found


@pytest.mark.parametrize("on", [True, False])
def test_the_run_repairs_a_finding_before_it_ends(tmp_path, on):
    from modai.models.base import ModelResponse
    from test_harness import call, harness

    project(tmp_path, app=APP.replace("{check}", "pass"))
    first = ModelResponse(tool_calls=[call(1, "edit", path="app.py", edits=[{"old": "        pass", "new": "        # orders"}])])
    fix = ModelResponse(tool_calls=[call(2, "edit", path="app.py", edits=[{"old": "        # orders", "new": "        " + GOOD}])])
    agent = harness(tmp_path, [first, ModelResponse(content="Done."), fix, *[ModelResponse(content="Done.")] * 3],
                    task="Repair app.py. " + WISH, allow_project_commands=True)
    agent.wrong_inputs = on
    agent.run()
    assert ("return 400" in (tmp_path / "app.py").read_text()) == on
    if on:
        assert any("ValueError leaves the program" in str(r["messages"]) for r in agent.runtime.requests)


@pytest.mark.parametrize("text,wanted", [
    ("Malformed reservation data gets 400 and changes nothing.", True),
    ("Return 400 with an error message when a required input is missing.", True),
    ("A quantity that is not a whole number raises ValueError.", True),
    ("Negative weights are rejected.", True),
    ("Eksik alan varsa 400 döner.", True),
    ("A missing order gets 404.", False),
    ("Return 401 when the header is missing.", False),
    ("A missing caption means an empty caption.", False),
    ("The list is empty at the start.", False),
])
def test_other_wordings_of_the_sentence(text, wanted):
    assert bool(demand("The service stores orders. " + text)) == wanted


def test_a_refusal_by_raise_is_no_crash(tmp_path):
    guard = '''if type(body.get("count")) is not int or not isinstance(body.get("name"), str):
            raise ValueError(
                "count and name")'''
    result = probe(project(tmp_path / "a", guard), WISH)
    assert result["cases"] == 8 and result["failures"] == result["notes"] == []
    # an error of a library that the task names is an answer too, another one stays a finding
    assert probe(project(tmp_path / "b"), "Invalid input raises ValueError, KeyError or TypeError.")["failures"] == []
    assert len(probe(project(tmp_path / "c"), "Invalid input raises LookupError.")["failures"]) == 1
