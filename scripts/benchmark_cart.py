"""Matched cart exercise for signed-in clients. Only a fixed sample leaves the Mac."""
from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
import tempfile
import time

from modai.orchestration.demo import TASK, create_demo
from modai.orchestration.durable import git
from modai.quality.probes import EDGES
from scripts.benchmark_cloud import MODELS, cli

PROMPT = TASK + """
Return only the entire Python file, no markdown or tools. Keep a single return statement.
def total(items):
    return sum(items[:1])
"""
EXPECTED = "def total(items):\n    return sum(items)\n"


def measure(provider, model):
    report = dict(provider=provider, requested=model, transport="cli", verified=False)
    with tempfile.TemporaryDirectory() as empty, tempfile.TemporaryDirectory() as tmp:
        start = time.monotonic()
        try:
            answer, usage, confirmed = cli(provider, model, empty, prompt=PROMPT)
            report.update(response_seconds=round(time.monotonic() - start, 3),
                          model_confirmed=confirmed, output_tokens=usage.get("output_tokens"))
            fence = chr(96) * 3
            code = answer.strip().removeprefix(fence+"python").removesuffix(fence).strip() + "\n"
            # Reject arbitrary code. Use the canonical rendering of the exact matched AST.
            if len(code) > 2000 or ast.dump(ast.parse(code)) != ast.dump(ast.parse(EXPECTED)):
                raise ValueError("outside exact AST")
            root = create_demo(parent=tmp)
            (root / "prices.py").write_text(EXPECTED)
            patch = git(root, "diff", "--no-ext-diff", "--no-textconv", "--", "prices.py")
            clean = create_demo(parent=tmp)
            (clean / "cart.patch").write_bytes(patch)
            git(clean, "apply", "cart.patch")
            subprocess.run([sys.executable, "-m", "pytest", "-q", "test_prices.py"], cwd=clean,
                           check=True, capture_output=True, timeout=60)
            subprocess.run([sys.executable, "-c", "from prices import total\n"
                            f"raise SystemExit(not all(total(x) == sum(x) for x in {EDGES!r}))"], cwd=clean,
                           check=True, capture_output=True, timeout=20)
            report.update(verified=True, pytest=2, acceptance=len(EDGES))
        except (ValueError, RuntimeError, OSError, SyntaxError, subprocess.SubprocessError) as exc:
            report["error"] = type(exc).__name__
        report["seconds"] = round(time.monotonic() - start, 3)
    return report


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--allow-cloud", required=True, action="store_true")
    args.parse_args()
    for provider, model in MODELS.items():
        print(json.dumps(measure(provider, model)), flush=True)
