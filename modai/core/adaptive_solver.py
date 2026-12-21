"""Finite counterexamples and project-local, verified expression hints for Compact."""
from __future__ import annotations

import ast
from dataclasses import replace
import hashlib
import json
from pathlib import Path

from . import function_synthesis as synth


VERSION = hashlib.sha256(Path(__file__).read_bytes() + Path(synth.__file__).read_bytes()
                         + Path(__file__).with_name("transform_solver.py").read_bytes()).hexdigest()
MAX_ROUNDS = 6


def key(spec):
    return hashlib.sha256(f"{VERSION}/{spec.module}/{spec.signature}".encode()).hexdigest()


def encode(node):
    """No source, constants from examples, or user-provided strings in the library."""
    if isinstance(node, ast.BinOp):
        op = next(name for name, (_, _, kind) in synth.OPS.items() if type(node.op) is kind)
        return [op, encode(node.left), encode(node.right)]
    return hashlib.sha256(ast.unparse(node).encode()).hexdigest()


def decode(tree, spec, solved):
    # Rebuild from the current allowlist only. Never parse text from history.
    atoms = {hashlib.sha256(text.encode()).hexdigest(): text for text in synth.atoms(spec, solved)}
    budget = 15

    def visit(item):
        nonlocal budget
        budget -= 1
        if budget < 0:
            raise ValueError("excessive expression")
        if isinstance(item, str) and item in atoms:
            return ast.parse(atoms[item], mode="eval").body
        if isinstance(item, list) and len(item) == 3 and isinstance(item[0], str) and item[0] in synth.OPS:
            return ast.BinOp(visit(item[1]), synth.OPS[item[0]][2](), visit(item[2]))
        raise ValueError("unknown expression")
    return synth.checked(visit(tree), spec, solved)


def library(search):
    """Bound reads to delivered runs of this workspace, including earlier revisions."""
    hints = {}
    if not search.history["learn"]:
        return hints
    paths = sorted(search.run_dir.parent.glob("*/state.json"), reverse=True)
    for path in paths[:64]:
        if path.parent == search.run_dir or path.is_symlink() or path.parent.is_symlink():
            continue
        try:
            if path.stat().st_size > 2 << 20:
                continue
            previous = json.loads(path.read_bytes())
            delivery = previous["delivery"]
            if (previous["workspace"] != search.state["workspace"] or previous["status"] != "completed"
                    or not previous["patch"] or delivery["verdict"] != "PASS"
                    or previous["verification"]["verdict"] != "PASS"
                    or previous["compact_experience"]["learn"] is not True):
                continue
            patch = path.parent / "changes.patch"
            if patch.is_symlink() or not patch.is_file() or patch.stat().st_size > 1 << 20:
                continue
            export = patch.read_bytes()
            if hashlib.sha256(export).hexdigest() != delivery["sha256"]:
                continue
            for spec in search.functions:
                name = key(spec)
                if name in previous["function_library"] and len(hints.get(name, [])) < 3:
                    item = previous["function_library"][name]
                    if spec.text:
                        from .transform_solver import delivered
                        if not delivered(spec, item, export):
                            continue
                    hints.setdefault(name, []).append(item)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            continue
    return hints


def mismatch(node, spec, solved):
    for pos, (args, expected) in enumerate(spec.examples):
        try:
            if synth.compute(node, dict(zip(spec.params, args)), solved) != expected:
                return pos
        except ArithmeticError:
            return pos
    return None


def refine(spec, solved, ranking, tick, stats, hints):
    """Refute the simplest hypothesis on unseen rows. Last round uses every example."""
    stats.update(rounds=0, steps=0, counterexamples=0, rejected_hints=0)
    for tree in hints.get(key(spec), ()):
        try:
            candidate = decode(tree, spec, solved)
        except (ArithmeticError, ValueError, TypeError, RecursionError, SyntaxError):
            stats["rejected_hints"] += 1
            continue
        stats["reused"] = True
        return candidate

    selected = list(range(min(3, len(spec.examples))))
    for turn in range(MAX_ROUNDS):
        tick()
        if turn == MAX_ROUNDS - 1:
            selected = list(range(len(spec.examples)))
        sample = replace(spec, examples=tuple(spec.examples[i] for i in selected))
        attempt = {}
        node = synth.infer(sample, solved, ranking, tick, attempt)
        stats["steps"] += attempt.get("steps", 0)
        stats["rounds"] += 1
        if node is None:
            return None
        failure = mismatch(node, spec, solved)
        if failure is None:
            stats.update({k: attempt[k] for k in ("root", "nodes", "ranked") if k in attempt})
            return node
        if failure in selected:
            raise ValueError("Inconsistent synthesis hypothesis")
        selected.append(failure)
        stats["counterexamples"] += 1
    return None


class CpuSession:
    """Expose only the Compact session fields used by a deterministic candidate."""
    guide = None
    cpu_only = True

    def __init__(self, event):
        self.event = event
        self.scope = {}

    def close(self):
        pass
