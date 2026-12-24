"""Does a repair use another method? Without a model and without a browser."""
import json

from modai.core import method, web_app as web
from tests.test_web_app646 import MOON, MOONPAGE, MOONS, fake

ARCS = """function drawMoon(day) {
  const x = c.getContext('2d'), p = day / 30;
  x.beginPath();
  x.arc(50, 50, 40, -Math.PI / 2, Math.PI / 2, false);
  x.arc(50 + 40 * Math.cos(p * 6), 50, 40, Math.PI / 2, -Math.PI / 2, true);
  x.fill();
}"""
RESHUFFLED = """function drawMoon(theDay) {
  // now with the other direction
  const pen = c.getContext("2d"), part = theDay / 29.5;
  pen.beginPath();
  pen.arc(48, 50, 42, -Math.PI / 2, Math.PI / 2, true);
  pen.arc(48 + 42 * Math.cos(part * 3), 50, 42, Math.PI / 2, -Math.PI / 2, false);
  pen.fill();
}"""
ROWS = """function drawMoon(day) {
  const x = c.getContext('2d');
  for (let y = -40; y < 40; y++) {
    const half = Math.sqrt(1600 - y * y), edge = half * Math.cos(day / 15 * Math.PI);
    x.fillRect(50 + (day < 15 ? edge : -half), 50 + y, half - edge, 1);
  }
}"""


def test_a_reshuffled_method_is_recognized():
    assert method.verdict(method.likeness(ARCS, RESHUFFLED)) == "same"
    assert method.verdict(method.likeness(ARCS, ROWS)) == "new"
    assert method.likeness(ARCS, ARCS) == 1 and method.likeness("", "") == 1
    assert method.closest({"drawMoon": RESHUFFLED}, [{"drawMoon": ROWS}, {"drawMoon": ARCS}]) >= method.SAME
    assert method.closest({"other": ROWS}, [{"drawMoon": ARCS}]) is None and method.verdict(None) is None


def test_a_renewal_with_the_old_method_is_asked_again_and_everything_is_counted(tmp_path, monkeypatch):
    problem = "Check 'light', step 6 (brighter sky): #sky should have a larger bright area than at the step before"
    good = lambda parts: "for (let y" in parts["script"]
    monkeypatch.setattr(web, "evaluate", lambda f, s, parts: dict(passed=1 + good(parts), total=2, browser=True,
                        problems=[] if good(parts) else [problem], steps=dict(light=8 if good(parts) else 5)))
    code = lambda lit: MOON.replace("LIT", lit).split("document.getElementById('day').add")[0]
    rows = ROWS.replace("(day)", "()").replace("c.getContext", "document.getElementById('sky').getContext")
    folder = tmp_path / "web" / "one"
    folder.mkdir(parents=True)
    # Two repairs, a renewal that only changes a number, and at once another renewal.
    ask, seen = fake(MOONPAGE, MOON.replace("LIT", "0.5"), "p{}", code("0.6"), code("0.65"), code("0.7"), rows)
    said = []
    assert not web.Builder(MOONS, folder, ask, say=said.append).run()["problems"]
    assert len([1 for s, _ in seen if s == "repair"]) == 4 and any("still uses the failed method" in s for s in said)
    log = [json.loads(line) for line in (folder / "repairs.jsonl").read_text().splitlines()]
    assert [(r["kind"], r["reason"], r["method"], r["solved"]) for r in log] == [
        ("repair", "", "same", False), ("repair", "", "same", False), ("renewal", "count", "same", False), ("renewal", "same method", "new", True)]
    assert log[-1]["before"] == 5 and log[-1]["after"] == 8
    (folder / "repairs.jsonl").open("a").write("cut li")
    found = method.summary(tmp_path / "web")
    assert found["renewal"] == dict(count=2, solved=1, further=0, same=1, new=1, unclear=0, switched=1, pages=1)
    assert found["repair"]["count"] == 2 and found["repair"]["solved"] == 0


def test_stats_command(tmp_path, capsys):
    from modai.ssd_cli import main
    run = lambda: main(["stats"], workspace=tmp_path, runs=tmp_path / "runs", run_main=None)
    assert run() == 0 and "No web repairs recorded" in capsys.readouterr().out
    folder = tmp_path / "web" / "one"
    folder.mkdir(parents=True)
    (folder / "repairs.jsonl").write_text(json.dumps(dict(kind="renewal", method="new", solved=True, before=1, after=3)) + "\n")
    assert run() == 0 and "passed with a new method 1" in capsys.readouterr().out
