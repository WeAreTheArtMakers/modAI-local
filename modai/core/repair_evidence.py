"""Evidence-based ordering of freshly derived edits. Never deserialize a patch as an instruction."""
import ast
import hashlib
import json
from pathlib import Path

from modai.delivery_lab import read


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def verified(search, *, shared=False):
    if not search.history["learn"]:
        return
    for path in sorted(search.run_dir.parent.glob("*/state.json"), reverse=True)[:64]:
        if path.parent == search.run_dir or path.parent.is_symlink():
            continue
        try:
            row = json.loads(read(path))
            delivery = row["delivery"]
            local = row["workspace"] == search.state["workspace"]
            if (local != shared and row["status"] == "completed"
                    and row["compact_experience"]["learn"] is True and row["verification"]["verdict"] == "PASS"
                    and delivery["verdict"] == "PASS" and delivery["base_commit"] == row["base_commit"]
                    and hashlib.sha256(read(path.parent / "changes.patch", 1 << 20)).hexdigest() == delivery["sha256"]):
                yield row
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            continue


def fingerprint(root, name, tracked, evidence):
    """Invalidate on local import changes, manifest changes or any protected test change."""
    path = Path(name)
    deps = {p for p in ("pyproject.toml", "setup.cfg", "requirements.txt", "poetry.lock", "uv.lock")
            if p in tracked}
    tree = ast.parse(read(root / name, 500000))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base = path.parents[node.level - 1] if 0 < node.level <= len(path.parents) else Path()
            module = base.joinpath(*(node.module or "").split("."))
            modules = [module, *(module / item.name for item in node.names)]
        elif isinstance(node, ast.Import):
            modules = [Path(*item.name.split(".")) for item in node.names]
        else:
            continue
        for module in modules:
            for child in (str(module) + ".py", str(module / "__init__.py")):
                if child in tracked and child != name:
                    deps.add(child)
    hashes = {}
    for child in sorted(deps | {name}):
        target = root / child
        if target.resolve() != target or len(deps) > 64:
            raise ValueError("Unsupported local dependency graph")
        hashes[child] = hashlib.sha256(read(target)).hexdigest()
    return dict(module=name, dependencies=sorted(deps), key=digest([hashes, evidence]))


def recall(search, memory):
    good, bad = set(), set()
    for row in verified(search):
        try:
            previous = row["project_intelligence"]
            if previous["context"] != memory["context"]:
                continue
            for item in previous["attempts"][:32]:
                if item["result"] == "passed":
                    good.add(item["id"])
                elif item["result"] == "failed":
                    bad.add(item["id"])
        except (TypeError, KeyError, AttributeError):
            continue
    return good, bad - good


def transfer(search, memory, specs):
    """Vote once per other project, using only a fixed failure shape and a family label."""
    if not memory.get("share") or not search.history["learn"]:
        return {}
    from collections import Counter
    shapes = {spec.shape for spec in specs if spec.shape}
    votes, seen = {}, set()
    for row in verified(search, shared=True):
        try:
            previous = row["project_intelligence"]
            if previous.get("share") is not True or previous.get("schema") != memory["schema"]:
                continue
            for trial in reversed(previous["attempts"][:40]):
                shape, family = trial["shape"], trial["family"]
                if shape not in shapes or family not in ("guard", "fallback"):
                    continue
                key = (row["workspace"], shape, family)
                if key in seen:
                    continue
                seen.add(key)
                votes.setdefault(shape, Counter())[family] += 1 if trial["result"] == "passed" else -1
        except (TypeError, KeyError, AttributeError):
            continue
    return {shape: dict(counter) for shape, counter in votes.items()}


def insights(argv):
    """Read one delivery receipt without trusting its paths or revealing source and prompts."""
    import argparse

    parser = argparse.ArgumentParser(prog="modai lab insights")
    parser.add_argument("--state", type=Path, required=True)
    path = parser.parse_args(argv).state
    try:
        row = json.loads(read(path))
        evidence, repair = row["project_intelligence"], row["repo_repair"]
        patch = path.parent / "changes.patch"
        delivery = row.get("delivery", {})
        verified_patch = (row["status"] == "completed" and row["verification"]["verdict"] == "PASS"
                          and delivery.get("verdict") == "PASS" and delivery["base_commit"] == row["base_commit"]
                          and hashlib.sha256(read(patch, 1 << 20)).hexdigest() == delivery["sha256"])
        attempts = evidence["attempts"]
        result = dict(verified=verified_patch, next_step="review_patch" if verified_patch else "inspect_run",
                      collected=repair["collected"], failures=repair["failures"], modules=evidence["modules"],
                      attempts=len(attempts), rejected=sum(a["result"] == "failed" for a in attempts),
                      recalled=sum(bool(a["reused"]) for a in attempts),
                      model_ranking=repair.get("proposal", []), combined=repair.get("combined"),
                      router=evidence.get("router", {}), strategy_votes=evidence.get("votes", {}),
                      decisions=evidence.get("choices", []),
                      worker_reads={key: row["inference_budget"][key] for key in (
                          "samples", "read_limit_bytes", "estimate_read_bytes", "read_bytes", "sampled_rss")
                                    if key in row.get("inference_budget", {})},
                      ssd={k: v for k, v in row.get("ssd_residency", {}).items() if k != "hot_blocks"})
        print(json.dumps(result, indent=2))
        return 0 if verified_patch else 1
    except (OSError, ValueError, AttributeError, TypeError, KeyError, RecursionError):
        print(json.dumps(dict(verified=False, next_step="inspect_run", error="Invalid repair evidence or patch")))
        return 1
