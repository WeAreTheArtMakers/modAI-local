"""Pre-release terminal tour: the real `modai` in a pseudo-terminal, step by step, with checked markers.

    python3 -m venv .tour && .tour/bin/pip install pyte
    .tour/bin/python scripts/tour/run_tour.py --model lmstudio:google/gemma-4-e2b [--online] [--keep DIR]

It creates a small website project in a throwaway folder and walks through what a user does: the menu,
a question about MODAI, a project question, the slash commands, a file task with its receipt and /undo,
memory and models, a documentation answer and /selftest, then reopens the folder to check the restored
conversation. Each step is judged only on MODAI's own deterministic markers ("Goal met", "undone",
"Answered from local documentation" …), never on the model's wording, and every English screen must stay
free of Turkish letters and Python tracebacks. --online adds the weather and exchange-rate steps.
The recorded screens (rows with colours) are kept for the video pipelines with --keep.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from capture import capture  # noqa: E402

PROJECT = {
    "README.md": "# Bean & Byte\n\nA one-page website for a small coffee shop: menu, filters and opening hours.\n",
    "index.html": ("<!doctype html>\n<html lang=\"en\">\n<head>\n  <meta charset=\"utf-8\">\n"
                   "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
                   "  <title>Bean &amp; Byte</title>\n</head>\n<body>\n  <main>\n    <h1>Bean &amp; Byte</h1>\n"
                   "    <p>Small-batch coffee. Open Monday to Saturday.</p>\n  </main>\n</body>\n</html>\n"),
    "app.js": "// Shows whether the shop is open now.\nconst open = new Date().getDay() !== 0;\nconsole.log(open);\n",
}
TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
ALLOWED = re.compile(r"Kadıköy|İstanbul|Çankaya|Türkiye|Türkçe")

# (keys, typed, wait, label, markers that must appear)
TOUR = [
    ("\\r", False, 2, "editor", ["TASK PROMPT"]),
    ("who are you?\\r", True, "prompt", "about", ["MODAI answer · no model used"]),
    ("where did that answer come from?\\r", True, "prompt", "source", ["From MODAI's own record"]),
    ("what does this project do?\\r", True, "prompt", "project", ["Read-only answer", "evidence:"]),
    ("summarise that in one sentence\\r", True, "prompt", "summary", ["Applied to the previous answer"]),
    ("what is a tuple in Python?\\r", True, "prompt", "docs", ["Sources (local documentation)",
                                                               "Answered from local documentation"]),
    ("/ask what is a closure? one sentence\\r", True, "prompt", "ask", ["Receipt · network: none"]),
    ("what time is it?\\r", True, "prompt", "clock", ["This computer's clock"]),
    ("/", True, 1.5, "slash", ["Tab complete"]),
    ("ke", True, 1.5, "slash-ke", ["/keep [on|off]"]),
    ("\\x1b", False, 1, "clear", []),
    ("/keep on\\r", True, "prompt", "keep", ["will be kept"]),
    ("/network\\r", True, "prompt", "network", ["connection"]),
    ("/model\\r", True, 8, "picker", ["CHOOSE MODEL"]),
    ("\\x1b", False, "prompt", "picker-cancel", ["Model unchanged"]),
    ("create hello.txt containing the line: Hello from MODAI\\r", True, "prompt", "task",
     ["Goal met", "1 file changed: hello.txt"]),
    ("/undo\\r", True, 4, "undo-confirm", ["UNDO RUN"]),
    ("\\r", False, "prompt", "undo", ["undone"]),
    ("/unload\\r", True, "prompt", "unload", ["unloaded"]),
    ("what is a Python list? one sentence\\r", True, "prompt", "reload", ["Receipt"]),
    ("/selftest\\r", True, "prompt", "selftest", ["steps passed"]),
    ("\\x1b", False, 2, "menu", []),
    ("\\x1b", False, 1, "exit", []),
]
ONLINE = [
    ("weather in Kadikoy Istanbul\\r", True, 3, "consent", ["THIS ANSWER NEEDS THE INTERNET"]),
    ("\\r", False, "prompt", "weather", ["Source: Open-Meteo"]),
    ("what about Ankara?\\r", True, 3, "consent2", ["THIS ANSWER NEEDS THE INTERNET"]),
    ("\\x1b[B\\r", False, "prompt", "ankara", ["Following the previous question: Ankara 3-day weather forecast"]),
    ("100 dollars in euros\\r", True, "prompt", "fx", ["European Central Bank"]),
]
REOPEN = [
    ("\\r", False, 2, "editor", []),
    ("which file shows the opening hours?\\r", True, "prompt", "restored", ["Earlier conversation restored"]),
    ("/forget\\r", True, "prompt", "forget", ["Conversation cleared"]),
    ("/keep off\\r", True, "prompt", "keep-off", ["saved conversation deleted"]),
    ("\\x1b", False, 2, "menu", []),
    ("\\x1b", False, 1, "exit", []),
]


def steps(rows):
    return [{"keys": keys, "type": typed, "wait": wait, "label": label, "max": 420} for keys, typed, wait, label, _ in rows]


def judge(rows, shots):
    """[(label, verdict, note)] for each step's screen."""
    expected = {label: markers for _keys, _typed, _wait, label, markers in rows}
    results = []
    for shot in shots[1:]:
        text = shot["text"]
        missing = [marker for marker in expected.get(shot["label"], []) if marker not in text]
        problems = []
        if missing:
            problems.append("missing: " + "; ".join(missing))
        if "Traceback" in text:
            problems.append("Python traceback on screen")
        leaked = [line.strip() for line in text.splitlines() if TURKISH.search(ALLOWED.sub("", line))]
        if leaked:
            problems.append("Turkish on an English screen: " + leaked[0][:60])
        results.append((shot["label"], "FAIL" if problems else "PASS", " · ".join(problems) or f"{shot['seconds']}s"))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True)
    parser.add_argument("--online", action="store_true", help="add the weather and exchange-rate steps")
    parser.add_argument("--keep", type=Path, help="folder for the recorded screens and the report")
    parser.add_argument("--command", default=str(ROOT / "run.sh"))
    args = parser.parse_args(argv)
    work = Path(tempfile.mkdtemp(prefix="modai-tour-"))
    project = work / "coffee-shop"
    project.mkdir()
    for name, text in PROJECT.items():
        (project / name).write_text(text, encoding="utf-8")
    first = TOUR[:8] + (ONLINE if args.online else []) + TOUR[8:]
    command = [args.command, "--workspace", str(project), "--model", args.model]
    env = {"MOD_AGENT_LANGUAGE": "en"}
    report, started = [], time.time()
    try:
        for name, rows in (("first", first), ("reopen", REOPEN)):
            shots = capture(command, steps(rows), env=env,
                            on_step=lambda step, shot: print(f"  {step['label']:<16} {shot['seconds']:6.1f}s", flush=True))
            report.append({"session": name, "results": judge(rows, shots)})
            if args.keep:
                args.keep.mkdir(parents=True, exist_ok=True)
                (args.keep / f"{name}.shots.json").write_text(json.dumps(shots, ensure_ascii=False), encoding="utf-8")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    failures = 0
    print(f"\nMODAI TERMINAL TOUR · {args.model} · {round(time.time() - started)}s")
    for session in report:
        for label, verdict, note in session["results"]:
            failures += verdict == "FAIL"
            print(f"  {'✓' if verdict == 'PASS' else '×'} {session['session']:<7} {label:<16} {note}")
    total = sum(len(session["results"]) for session in report)
    print(f"\n{total - failures}/{total} steps passed")
    if args.keep:
        (args.keep / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
