"""The pre-release terminal tour judges MODAI's own markers, never the model's wording."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "tour"))
import run_tour  # noqa: E402


def _shot(label, text):
    return {"label": label, "text": text, "seconds": 1.0}


def test_markers_tracebacks_and_turkish_letters_are_judged():
    rows = [("x", True, "prompt", "task", ["Goal met", "1 file changed: hello.txt"]),
            ("y", True, "prompt", "about", ["MODAI answer · no model used"]),
            ("z", True, "prompt", "weather", []), ("w", True, "prompt", "chat", [])]
    shots = [_shot("start", ""),
             _shot("task", "✓ Goal met · hello.txt\nReceipt · network: none · 1 file changed: hello.txt"),
             _shot("about", "Traceback (most recent call last):"),
             _shot("weather", "Kadıköy, İstanbul, Türkiye · 3-day forecast"),
             _shot("chat", "↳ Kod Virtüözü: write · hello.txt")]
    verdicts = {label: (verdict, note) for label, verdict, note in run_tour.judge(rows, shots)}
    assert verdicts["task"][0] == "PASS"
    assert verdicts["about"][0] == "FAIL" and "traceback" in verdicts["about"][1]
    assert verdicts["weather"][0] == "PASS"  # place names keep their letters
    assert verdicts["chat"][0] == "FAIL" and "Turkish on an English screen" in verdicts["chat"][1]


def test_the_tour_covers_the_commands_users_need():
    labels = [label for *_rest, label, _markers in run_tour.TOUR + run_tour.REOPEN]
    for needed in ("about", "source", "project", "docs", "ask", "keep", "network", "picker", "task", "undo",
                   "unload", "selftest", "restored", "forget", "keep-off"):
        assert needed in labels
