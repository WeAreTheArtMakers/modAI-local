"""Design benchmark: the whole website flow for five kinds of business, then a local model continues each site.

    python3 -m venv .tour && .tour/bin/pip install pyte
    .tour/bin/python scripts/design_bench.py --out DIR [--local lmstudio:qwen2.5-coder-7b-instruct-mlx] [--only bakery]

For each business, in an empty folder, the real `modai` terminal is driven like a user:

1. `/model claude`, the request, the three brand-interview answers, the first art direction; Claude builds the site.
2. A new process on the local model asks for a section with unnamed items ("three treatments"), answers MODAI's
   question about them, and the local model adds the section.

Every number in the report comes from MODAI's own run records (memory/runs/*/state.json): status, verdict, gate
results, jury scores, time, turns and tokens. The sites, the screens and a summary are written to DIR. This uses
your Claude Code subscription (about 150,000-250,000 tokens per site) and loads the local model in LM Studio.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE / "tour"))
from capture import capture  # noqa: E402

BUSINESSES = [
    {"key": "bakery", "request": "make me a website for my bakery, Sunrise Bakery",
     "answers": ["Country sourdough 7.50, cardamom buns 4.20, plum galette 5.80, seeded rye 8.00, filter coffee 3.00",
                 "warm, a little cheeky, early-morning light, proudly local",
                 "Moda, Kadikoy, Istanbul. Tue-Sun 7:00-14:00, closed Mondays. hello@sunrisebakery.example"],
     "local": "add a This week's specials section to index.html with three seasonal bakes, following DESIGN.md",
     "facts": "fig tart 6.20, pumpkin loaf 5.40, quince cake 5.80"},
    {"key": "dental", "request": "make me a website for my dental clinic, Harbour Smile Studio",
     "answers": ["Check-up and cleaning 1,200 TL, teeth whitening 4,500 TL, implant consultation free, braces",
                 "calm, reassuring, modern, never clinical",
                 "Bahariye Street 45, Kadikoy, Istanbul. Mon-Sat 9:00-19:00. hello@harboursmile.example"],
     "local": "add a Treatments section to index.html with three treatments, following DESIGN.md",
     "facts": "night guard 2,800 TL, fluoride varnish 600 TL, gum care 1,500 TL"},
    {"key": "illustrator", "request": "make me a portfolio website for my illustration studio, Inkwell Studio",
     "answers": ["Editorial illustration, picture books, posters and menus; commissions from 6,000 TL",
                 "playful, bold, hand-made, a little mischievous",
                 "Studio in Karakoy, Istanbul, visits by appointment. studio@inkwell.example"],
     "local": "add a Recent projects section to index.html with three projects, following DESIGN.md",
     "facts": "The Night Ferry, a picture book; Harbour Jazz Nights poster series; menu drawings for a tea house"},
    {"key": "saas", "request": "make me a website for my bookkeeping app, Tidy Ledger",
     "answers": ["Starter 9 EUR a month, Team 29 EUR a month; invoices, receipts by photo, bank sync",
                 "clear, trustworthy, a little witty",
                 "Online only. Support Mon-Fri 9:00-18:00 CET. hello@tidyledger.example"],
     "local": "add a Customer quotes section to index.html with two quotes, following DESIGN.md",
     "facts": "Sevgi, cafe owner: Month-end now takes ten minutes. Tom, designer: Receipts by photo saved my Sundays."},
    {"key": "restaurant", "request": "make me a website for my seafood restaurant, Meze by the Sea",
     "answers": ["Meze platter 420 TL, grilled octopus 560 TL, sea bass 640 TL, raki set 900 TL",
                 "sunny, relaxed, generous, Aegean",
                 "Caddebostan, Istanbul. Daily 12:00-23:30. table@mezebythesea.example"],
     "local": "add a Weekend specials section to index.html with two dishes, following DESIGN.md",
     "facts": "stuffed calamari 480 TL, lamb tandir 720 TL"},
]


def drive(workspace: Path, model: str, steps: list[dict], out: Path, log) -> list[dict]:
    env = {"MOD_AGENT_LANGUAGE": "en", "MODAI_UPDATE_CHECK": "0", "MOD_AGENT_MODEL": model, "MODAI_NO_PREVIEW": "1"}
    return capture([str(ROOT / "run.sh"), "--workspace", str(workspace)], steps, env=env, cols=110, rows=48,
                   cwd=str(workspace), out_path=str(out),
                   on_step=lambda step, shot: log(f"    {step['label']:<14} {shot['seconds']:7.1f}s"))


def runs_for(workspace: Path, since: float) -> list[dict]:
    found = []
    for state in sorted((ROOT / "memory" / "runs").glob("*/state.json")):
        try:
            data = json.loads(state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if Path(str(data.get("workspace", ""))).resolve() == workspace.resolve() and state.stat().st_mtime >= since:
            data["_run"] = state.parent.name
            found.append(data)
    return found


def summary(state: dict) -> dict:
    verification = state.get("verification") or {}
    gates = {c.get("name"): c.get("verdict") for c in verification.get("checks", []) if isinstance(c, dict)}
    session = ROOT / "memory" / "runs" / state["_run"] / "session.jsonl"
    jury = []
    try:
        for line in session.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("type") == "event" and row.get("kind") == "visual_review_finished":
                jury.append(row["data"].get("score"))
    except (OSError, ValueError):
        pass
    usage = state.get("usage") or {}
    brief = state.get("design_brief") or ""
    direction = re.search(r"ART DIRECTION · (.+?) \(", brief)
    return {"run": state["_run"], "status": state.get("status"), "verdict": verification.get("verdict"),
            "gates": gates, "jury_scores": jury, "elapsed_seconds": state.get("elapsed_seconds"),
            "turns": state.get("turns"), "cloud_tokens": usage.get("cloud_tokens"),
            "local_tokens": usage.get("local_tokens"), "changed_files": state.get("changed_paths"),
            "art_direction": direction.group(1) if direction else None}


def bench(business: dict, out: Path, local: str, log, continue_only: bool = False) -> dict:
    workspace = out / "work" / business["key"]
    result = {"business": business["key"], "request": business["request"], "local_task": business["local"]}
    if continue_only:  # the site Claude built stays; only the local continuation runs again, from its first state
        snapshot_back(out / business["key"] / "1-claude", workspace)
        return continuation(business, out, local, log, workspace, result)
    shutil.rmtree(workspace, ignore_errors=True)
    workspace.mkdir(parents=True)
    started = time.time()
    log(f"{business['key']}: Claude builds")
    answers = business["answers"]
    drive(workspace, local, [
        {"keys": "\r", "wait": 2, "label": "editor"},
        {"keys": "/model claude\r", "type": True, "until": "USE CLAUDE", "max": 30, "label": "consent"},
        {"keys": "\r", "wait": "prompt", "max": 30, "label": "claude-on"},
        {"keys": business["request"] + "\r", "type": True, "until": "What do you sell", "max": 60, "label": "q1"},
        {"keys": answers[0] + "\r", "type": True, "until": "How should it feel", "max": 30, "label": "q2"},
        {"keys": answers[1] + "\r", "type": True, "until": "Where and when", "max": 30, "label": "q3"},
        {"keys": answers[2] + "\r", "type": True, "until": "ART DIRECTION", "max": 900, "label": "directions"},
        {"keys": "\r", "wait": "prompt", "max": 3000, "label": "build"},
    ], out / f"{business['key']}-claude.screens.json", log)
    built = runs_for(workspace, started)
    result["build"] = summary(built[-1]) if built else {"status": "no run recorded"}
    result["build"]["minutes_total"] = round((time.time() - started) / 60, 1)
    snapshot(workspace, out / business["key"] / "1-claude")
    if not (workspace / "index.html").is_file() or not (workspace / "DESIGN.md").is_file():
        result["local"] = {"status": "skipped: the build left no index.html or DESIGN.md"}
        return result
    return continuation(business, out, local, log, workspace, result)


def snapshot_back(source: Path, workspace: Path) -> None:
    """Put the site files Claude built back in place (the folder keeps MODAI's own .modai records)."""
    for item in source.iterdir():
        if item.suffix.lower() in (".html", ".css", ".js", ".md", ".svg"):
            shutil.copy2(item, workspace / item.name)


def continuation(business: dict, out: Path, local: str, log, workspace: Path, result: dict) -> dict:
    log(f"{business['key']}: local model continues")
    started = time.time()
    drive(workspace, local, [
        {"keys": "\r", "wait": 2, "label": "editor"},
        {"keys": business["local"] + "\r", "type": True, "until": "Which ones?", "max": 120, "label": "question"},
        {"keys": business["facts"] + "\r", "type": True, "wait": "prompt", "max": 1800, "label": "local-edit"},
    ], out / f"{business['key']}-local.screens.json", log)
    continued = runs_for(workspace, started)
    result["local"] = summary(continued[-1]) if continued else {"status": "no run recorded"}
    result["local"]["minutes_total"] = round((time.time() - started) / 60, 1)
    snapshot(workspace, out / business["key"] / "2-local")
    return result


def snapshot(workspace: Path, target: Path) -> None:
    """The site as it stands, with the browser gate's desktop and mobile screenshots."""
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    for item in workspace.iterdir():
        if item.is_file() and item.suffix.lower() in (".html", ".css", ".js", ".md", ".svg"):
            shutil.copy2(item, target / item.name)
    for name in ("desktop.png", "mobile.png"):
        shot = workspace / ".modai" / "browser" / name
        if shot.is_file():
            shutil.copy2(shot, target / name)


def report(results: list[dict]) -> str:
    rows = ["| Business | Direction | Build | Jury | Build time | Cloud tokens | Local edit | Local time | Local tokens |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for item in results:
        build, local = item.get("build", {}), item.get("local", {})
        rows.append(f"| {item['business']} | {build.get('art_direction') or '-'} | {build.get('status')} | "
                    f"{', '.join(str(s) for s in build.get('jury_scores') or []) or '-'} | "
                    f"{build.get('elapsed_seconds') or '-'} s | {build.get('cloud_tokens') or '-'} | "
                    f"{local.get('status', '-')} | {local.get('elapsed_seconds') or '-'} s | "
                    f"{local.get('local_tokens') or '-'} |")
    return "\n".join(rows) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--local", default="lmstudio:qwen2.5-coder-7b-instruct-mlx")
    parser.add_argument("--only", nargs="*", help="business keys to run")
    parser.add_argument("--continue-only", action="store_true",
                        help="run only the local continuation again on the site Claude built in DIR")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    log_file = (args.out / "bench.log").open("a", encoding="utf-8")

    def log(text: str) -> None:
        print(text, flush=True)
        log_file.write(text + "\n")
        log_file.flush()

    results = []
    for business in BUSINESSES:
        if args.only and business["key"] not in args.only:
            continue
        result = bench(business, args.out, args.local, log, args.continue_only)
        if args.continue_only:  # keep the build, replace the continuation
            previous = {item["business"]: item for item in json.loads((args.out / "results.json").read_text())}
            result = {**previous.get(business["key"], {}), "local": result["local"],
                      "local_attempts": previous.get(business["key"], {}).get("local_attempts", 1) + 1}
            results = [result if item["business"] == business["key"] else item for item in previous.values()]
        else:
            results.append(result)
        (args.out / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
        (args.out / "results.md").write_text(report(results), encoding="utf-8")
    log(report(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
