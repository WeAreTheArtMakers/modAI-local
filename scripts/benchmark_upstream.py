"""Two real pre-fix revisions, constrained model edits and independent behavioral checks."""
import argparse
import ast
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.field_lab import ask, live
from modai.quality.search import Evidence, search
from modai.security import secure_atomic_text

CASES = [
    ("itertools", "0fcdde9cce8bfdc3ba5e84711a990a32b74564a4", {
        "more_itertools/__init__.py": "e7988a22d707340f59eb4cc01a4a534994fdcfb8420c01f768b42fd5e9caeccc",
        "more_itertools/recipes.py": "227cd3fdd5ea569e92f3db25e427d11d5597713daa1ea8f778f60555ea421f0e",
        "more_itertools/more.py": "045a2ae3d8200d9daac484911f7306d0f0721f78cad8050491f0afb3a792a770"},
     "for element in map(key, iterable) if BLANK else iterable:",
     "key", ["key", "key is not None", "key != None", "callable(key)", "bool(key)"],
     "all_unique ignores a supplied falsy callable key. None means no key. Fill the condition.",
     """from more_itertools import all_unique
class Key:
    def __bool__(self): return False
    def __call__(self, n): return n % 2
    def __eq__(self, obj): return obj is None
""", ["all_unique([1,3], Key()) is False", "all_unique([1,2], Key())",
       "not all_unique([1,1])", "all_unique([[1],[2]])", "all_unique([])"]),
    ("boltons", "e00c10a809525027b8167fbb7ac233cfc25a01f5", {
        "boltons/__init__.py": "57d162d009438f94f8bc71c8b527fc963eb951066f890c97730d4adc27f2c160",
        "boltons/setutils.py": "aa806bb553ca1114e95d730fd7195c02e946db4eba03fc44927180dbb7bbc5bb"},
     "other = BLANK", "chain(others)", ["chain(others)", "chain(*others)", "chain.from_iterable(others)", "others"],
     "IndexedSet.update(*others) should iterate elements of multiple iterables in order. "
     "Fill the expression using chain imported from itertools.",
     """from boltons.setutils import IndexedSet
def update(*args):
    x = IndexedSet([0])
    x.update(*args)
    return list(x)
""", ["update([1,2],[2,3]) == [0,1,2,3]", "update((1,), (2,)) == [0,1,2]",
       "update() == [0]", "update([2]) == [0,2]", "update(iter([3]),[],[4]) == [0,3,4]"]),
]


def evaluate(base, case, answer, *, search_all=False):
    repo, rev, files, template, original, allowed, _, setup, checks = case
    with tempfile.TemporaryDirectory() as tmp:
        for name, expected in files.items():
            source = subprocess.check_output(["git", "-C", str(base / repo), "show", f"{rev}:{name}"])
            if hashlib.sha256(source).hexdigest() != expected:
                raise ValueError("Unexpected upstream file")
            path = Path(tmp) / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(source)
        before = path.read_text()
        old = template.replace("BLANK", original)
        if before.count(old) != 1:
            raise ValueError("Upstream edit site changed")
        runner = "import sys, json\nsys.path.insert(0, '.')\n" + setup + "\nresults=[]\n"
        for check in checks:
            runner += f"try: results.append(bool({check}))\nexcept Exception: results.append(False)\n"
        runner += "print(json.dumps(results))"

        def assess(pick):
            value = pick.get("expr", original)
            if value not in allowed:
                return None
            path.write_text(before.replace(old, template.replace("BLANK", value)))
            output = subprocess.check_output([sys.executable, "-I", "-B", "-c", runner], cwd=tmp, timeout=10)
            results = json.loads(output)
            return Evidence(*(frozenset(i for i, ok in enumerate(results) if ok == b) for b in (True, False)))

        try:
            expr = ast.unparse(ast.parse(answer.strip()[:200], mode="eval"))
        except (SyntaxError, ValueError, AttributeError):
            expr = ""
        # Only authored allowlisted strings ever reach the interpreter.
        proposal = next((x for x in allowed if x == expr), "<invalid>")
        pool = [proposal]
        if search_all:
            pool.extend(x for x in sorted(allowed) if x != original)
        result = search({"expr": pool}, assess)
        return dict(repo=repo, commit=rev, answer=answer, checks=len(checks), **result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repos", type=Path, default=Path("memory/validation"))
    parser.add_argument("--model", default="lmstudio:google/gemma-4-e2b")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        data = json.loads(args.report.read_text())
        if (data["model"] != args.model or [r["commit"] for r in data["results"]] != [c[1] for c in CASES]):
            raise ValueError("Incompatible checkpoint")
    else:
        with live(args.model, 2048) as runtime:
            proposals, meta = ask(runtime, "Return only the missing Python expression for each BLANK as JSON strings.",
                                  [case[6]+" Code: "+case[3] for case in CASES], kind="string")
        rows = [evaluate(args.repos, case, value) for case, value in zip(CASES, proposals, strict=True)]
        data = dict(model=args.model, batch=meta, results=rows, passed=sum(r["passed"] for r in rows))
        secure_atomic_text(args.report, json.dumps(data, indent=2))
    with live(args.model, 2048) as runtime:
        for case, row in zip(CASES, data["results"], strict=True):
            if row["passed"] or "retry" in row:
                continue
            choices = sorted(case[5])
            text = case[6] + " Code: " + case[3] + " Choices: " + json.dumps(choices)
            answers, timing = ask(runtime, "The previous expression failed validation or tests. "
                                 "Select one replacement for BLANK.", [text], kind="string", vocabulary=choices)
            row["retry"] = evaluate(args.repos, case, answers[0])
            row["retry"]["batch"] = timing
            row["bounded_search"] = evaluate(args.repos, case, answers[0], search_all=True)
            secure_atomic_text(args.report, json.dumps(data, indent=2))
    data["after_retry"] = sum(r["passed"] or r["retry"]["passed"] for r in data["results"])
    data["after_search"] = sum(r["passed"] or r["bounded_search"]["passed"] for r in data["results"])
    secure_atomic_text(args.report, json.dumps(data, indent=2))
    print(data)


if __name__ == "__main__":
    main()
