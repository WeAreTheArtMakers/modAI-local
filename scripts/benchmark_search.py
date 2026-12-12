"""Re-evaluate model proposals from a previous two-file run. No new inference."""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.benchmark_repo import LEFT, RIGHT, VOCABULARY, scenarios, run_suite, snapshot
from modai.quality.search import Evidence, search
from modai.security import secure_atomic_text


def investigate(root, sources, data, budget):
    items = data["results"]
    if [tuple(r["pair"]) for r in items] != scenarios()[:len(items)]:
        raise ValueError("Unexpected scenario order")
    pools = {}
    for row in items:
        for j, (site, value) in enumerate(zip(row["pair"], row["answers"], strict=True)):
            key = str(j*10 + site)
            pools.setdefault(key, [data.get("retry_sites", {}).get(key)]).append(value)
    accepted = {}
    results = []
    for row in items:
        i, j = row["pair"]
        sites = {str(i): LEFT[i], str(j+10): RIGHT[j]}
        groups = {}
        for k, f in sites.items():
            guesses = [accepted.get(k), *pools[k]]
            group = [v for v in guesses if isinstance(v, str) and v in VOCABULARY
                     and v != f.broken and v.isdigit() == f.broken.isdigit()]
            groups[k] = group or [f.broken]

        def assess(selection):
            for k, f in sites.items():
                (root / "modai" / f.path).write_text(f.apply(sources[f.path], selection.get(k, f.broken)))
            tests = run_suite(root)
            return Evidence(frozenset(n for n, ok in enumerate(tests) if ok),
                            frozenset(n for n, ok in enumerate(tests) if not ok))

        result = search(groups, assess, budget)
        result["reused"] = [k for k, v in result["selected"].items() if accepted.get(k) == v]
        if result["stable"]:
            accepted.update(result["selected"])
        results.append(dict(pair=row["pair"], **result))
        for f in sites.values():
            (root / "modai" / f.path).write_text(sources[f.path])
        if len(results) % 10 == 0:
            print(len(results), sum(r["passed"] for r in results), flush=True)
    return dict(results=results, passed=sum(r["passed"] for r in results),
                partial=sum(bool(r["selected"]) and not r["passed"] for r in results),
                reused=sum(len(r["reused"]) for r in results), tested_sites=len(accepted))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--budget", type=int, default=12)
    args = parser.parse_args()
    data = json.loads(args.input.read_text())
    if args.input.resolve() == args.report.resolve() or data["identity"]["lab"] != "repo-v1":
        parser.error("Use a repo-v1 input and a separate report")
    revision = data["identity"]["revision"]
    if not re.fullmatch("[0-9a-f]{40}", revision):
        parser.error("Expected a full Git commit ID")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        result = investigate(folder, snapshot(folder, revision), data, args.budget)
    result.update(input=data["identity"], budget=args.budget)
    secure_atomic_text(args.report, json.dumps(result, indent=2))
