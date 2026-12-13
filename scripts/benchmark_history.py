"""Measure retrieval against committed MODAI history, using a local Gemma tokenizer."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from tokenizers import Tokenizer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modai.core.long_memory import LongMemory
from modai.security import redact

ROOT = Path(__file__).resolve().parents[1]

QUERIES = {
    "70722a2": "release orchestration engine",
    "be2dbf6": "cited research claims",
    "14bc78c": "stale edit targets",
    "3592c29": "single slot histories",
    "db743cb": "decision impact budgets",
    "659d515": "local counterexamples",
    "1798ca7": "revision conflicts recall",
    "25dea8f": "partial repairs truncated tool calls",
    "4b756db": "Turkish terminal guides",
    "54b564c": "private live controls",
    "720a115": "lost parent process",
    "8f50d4b": "eight hour soak independent replays",
}


QUESTIONS = {
    "70722a2": "Which change introduced the MODAI 4.0 multi-agent engine?",
    "be2dbf6": "Where did we start requiring citations for claims?",
    "14bc78c": "What happens if a target changed after reading the file?",
    "3592c29": "How do we avoid keeping several LM Studio models loaded?",
    "db743cb": "Which files are affected by a revised decision?",
    "659d515": "How are edge cases generated to challenge a passing example?",
    "1798ca7": "What if two incompatible notes have the same revision?",
    "25dea8f": "Can we combine isolated patches from different runs?",
    "4b756db": "Where is the narrated Turkish video?",
    "54b564c": "When did web panel controls become available?",
    "720a115": "Can the endurance run survive losing its supervisor?",
    "8f50d4b": "How many shopping cart repairs passed hidden inputs overnight?",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode(errors="replace")


def measure(root, tokenizer, revision):
    revision = git(
        "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"
    ).strip()
    commits = git("rev-list", "--reverse", revision).splitlines()
    archive = LongMemory(root, "guarded")
    tokens = 0
    for sha in commits:
        folder = root / sha
        folder.mkdir()
        diff = git(
            "show",
            "--format=%B",
            "--no-color",
            "--no-ext-diff",
            "--no-textconv",
            "-U8",
            sha,
        )
        body = diff.partition("diff --git")
        with (folder / "session.jsonl").open("w") as out:
            for text in (body[0], body[1] + body[2]):
                if not text:
                    continue
                text = redact(text)
                for i in range(0, len(text), 16000):
                    page = text[i : i + 16000]
                    tokens += len(
                        tokenizer.encode(
                            redact(page.partition("\n\nCURRENT PROJECT TREE\n")[0]),
                            add_special_tokens=False,
                        ).ids
                    )
                    print(
                        json.dumps(
                            dict(
                                type="message", message=dict(role="tool", content=page)
                            )
                        ),
                        file=out,
                    )
        archive.sync(folder, verified=True)
    reopened = LongMemory(root, "guarded")
    return dict(
        head=commits[-1],
        commits=len(commits),
        tokens=tokens,
        keywords=score(reopened, commits, QUERIES),
        questions=score(reopened, commits, QUESTIONS),
    )


def score(reopened, commits, queries):
    scores = []
    for expected, query in queries.items():
        if not any(c.startswith(expected) for c in commits):
            raise ValueError("Expected MODAI history missing")
        hits = reopened.search(query, limit=5)
        rank = next(
            (i for i, h in enumerate(hits, 1) if h["run"].startswith(expected)), None
        )
        scores.append(dict(expected=expected, query=query, rank=rank))
    return dict(
        top1=sum(s["rank"] == 1 for s in scores),
        top5=sum(bool(s["rank"]) for s in scores),
        queries=scores,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--tokenizer", type=Path, required=True)
    p.add_argument("--revision", default="8f50d4b")
    args = p.parse_args()
    tokenizer = Tokenizer.from_file(str(args.tokenizer))
    with tempfile.TemporaryDirectory() as tmp, patch.object(
        Path, "home", return_value=Path(tmp)
    ):
        print(json.dumps(measure(Path(tmp), tokenizer, args.revision), indent=2))
