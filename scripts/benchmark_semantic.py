"""Paraphrase retrieval from synthetic unversioned notes. No project data leaves this machine."""
import argparse
import json
import random
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modai.core.long_memory import LongMemory
from modai.models.semantic import embedding_client, embed, cosine, DEFAULT_EMBEDDING
from modai.security import secure_atomic_text
from scripts.benchmark_million import corpus
from scripts.field_lab import ask, live, options, resume, save

TOPICS = [
    ("Expired shopping carts are deleted after", "When do we clear abandoned baskets?"),
    ("Database snapshots are retained for", "How long do we keep backups of SQL data?"),
    ("An inactive login session is terminated after", "When will an idle user be signed out?"),
    ("A failed invoice payment is retried after", "When do we attempt another card charge?"),
    ("Packages may be returned within", "What is the deadline for sending back a parcel?"),
    ("The waiting period for resetting a forgotten password is", "When can I recover my account credentials?"),
    ("The audit trail of administrator actions is archived for", "How long are privileged activity logs stored?"),
    ("New customers get a free trial lasting", "When does a first-time subscriber start being billed?"),
    ("An unanswered customer service ticket is escalated after", "When is an unresolved support request sent to a supervisor?"),
    ("Uploaded pictures are removed from temporary storage after", "When are cached photos purged?"),
]


def records(root, count, minimum=1_000_000):
    _, stats = corpus(root, count, minimum)
    db = LongMemory(root, "guarded")
    rng = random.Random(1907)
    questions = []
    for tenant in range(10):
        name = f"store{tenant:02d}"
        folder = root / name
        folder.mkdir()
        notes = []
        for (policy, query), value in zip(TOPICS, rng.sample(range(10, 990), 10)):
            text = f"{name} {policy} {value} hours."
            notes.append(text)
            stats["tokens"] += count(text)
            questions.append(dict(store=name, question=query, expected=value, target=text))
        rng.shuffle(notes)
        with (folder / "session.jsonl").open("w") as f:
            for note in notes:
                print(json.dumps(dict(type="message", message=dict(role="user", content=note))), file=f)
        db.sync(folder, verified=True)
    db = LongMemory(root, "guarded")
    candidates = {q["store"]: None for q in questions}
    for name in candidates:
        candidates[name] = [h["excerpt"] for h in db.search(name, limit=32)]
        if len(candidates[name]) != 10:
            raise ValueError("Candidate set incomplete")
    for q in questions:
        hits = db.search(q["store"]+" "+q["question"], limit=3)
        q["lexical"] = bool(hits and hits[0]["excerpt"] == q["target"])
    return questions, candidates, dict(tokens=stats["tokens"], runs=db.stats()["runs"],
                                       database_bytes=db.path.stat().st_size)


def retrieve(questions, candidates):
    settings = SimpleNamespace(lmstudio_host="http://127.0.0.1:1234")
    docs = [text for subset in candidates.values() for text in subset]
    with embedding_client(settings, print) as (client, model):
        queries = list(dict.fromkeys(q["question"] for q in questions))
        qvec = dict(zip(queries, embed(client, model, ["search_query: "+s for s in queries]), strict=True))
        dvec = dict(zip(docs, embed(client, model, ["search_document: "+s for s in docs]), strict=True))
    for q in questions:
        ranked = sorted(candidates[q["store"]], key=lambda s: -cosine(qvec[q["question"]], dvec[s]))
        q.update(rank=ranked.index(q["target"])+1, excerpts=ranked[:3])


def main():
    from tokenizers import Tokenizer
    parser = argparse.ArgumentParser()
    options(parser)
    parser.add_argument("--tokenizer", required=True, type=Path)
    parser.add_argument("--millions", type=int, choices=(1, 10), default=1)
    args = parser.parse_args()
    data = resume(args.report, lab="paraphrases-v1" if args.millions == 1 else "paraphrases-10m-v1", embedding=DEFAULT_EMBEDDING, model=args.model, context=2048)
    if "retrieval" not in data:
        tokenizer = Tokenizer.from_file(str(args.tokenizer))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with patch.object(Path, "home", return_value=root):
                qs, candidates, stats = records(root, lambda s: len(tokenizer.encode(s, add_special_tokens=False)), args.millions * 1_000_000)
        retrieve(qs, candidates)
        data.update(archive=stats, retrieval=qs, top1=sum(q["rank"]==1 for q in qs),
                    top3=sum(q["rank"]<=3 for q in qs), lexical=sum(q["lexical"] for q in qs))
        print(stats, data["top1"], data["top3"], data["lexical"], flush=True)
        secure_atomic_text(args.report, json.dumps(data, indent=2))
    with live(args.model, 2048) as runtime:
        while len(data["results"]) < args.tasks:
            n = len(data["results"])
            batch = data["retrieval"][n:min(n+5,args.tasks)]
            prompts = [q["question"]+" "+" ".join(q["excerpts"]) for q in batch]
            answers, meta = ask(runtime, "Answer each question with hours as an integer. Use only its three notes. "
                                  "Use 0 if not stated. Return JSON.", prompts)
            data["batches"].append(meta)
            for q, value in zip(batch, answers):
                data["results"].append(dict(question=q["question"], store=q["store"], expected=q["expected"],
                                            answer=value, passed=q["rank"]<=3 and type(value) is int and value==q["expected"]))
            save(args.report, data)


if __name__ == "__main__":
    main()
