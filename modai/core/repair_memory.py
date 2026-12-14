"""Project-local hints from independently delivered Python repairs."""

from __future__ import annotations

import ast
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

from modai.core.review_repair import expression_span, keyword_choices
from modai.orchestration.durable import build_patch, git
from modai.security import sensitive_path


def _shape(node):
    # Retain structure, operators, types and call names. Never store source,
    # identifiers or literal values in the strategy table.
    if isinstance(node, ast.Constant):
        return ("literal", type(node.value).__name__)
    if isinstance(node, ast.Call):
        name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        return ("call", name, [_shape(a) for a in node.args], [k.arg for k in node.keywords])
    return (type(node).__name__, [_shape(child) for child in ast.iter_child_nodes(node)])


def signature(case, span):
    expr = ast.parse(span[1], mode="eval").body
    key = ["python-c-v1", case["exception"], case.get("callee"), case.get("parameters"), _shape(expr)]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def strategy(case, span, replacement):
    old = ast.parse(span[1], mode="eval").body
    new = ast.parse(replacement, mode="eval").body
    if isinstance(old, ast.Call) and isinstance(new, ast.Call) and new.keywords:
        added = new.keywords.pop()
        choices = keyword_choices(span, case)
        if (added.arg in choices and added.arg != "errors" and isinstance(added.value, ast.Constant)
                and ast.dump(old) == ast.dump(new)):
            # Store an argument position within this exact runtime signature.
            return f"keyword:{choices.index(added.arg)}"
    if isinstance(old, ast.BinOp) and isinstance(new, ast.BinOp):
        if not isinstance(old.op, type(new.op)):
            old.op = new.op
            if ast.dump(old) == ast.dump(new):
                return "operator"
        elif _shape(old) != _shape(new):
            return "operand_types"
    return None


def remember(archive, state, patch, profile, *, when=None):
    """Called only after the exact clean-replayed patch has been exported."""
    case = state.get("review_case")
    delivery = state.get("delivery", {})
    if (not case or not state.get("isolated") or state.get("status") != "completed"
            or state.get("verification", {}).get("verdict") != "PASS" or delivery.get("verdict") != "PASS"
            or delivery.get("base_commit") != state.get("base_commit")
            or state.get("inherited_paths") or state.get("changed_paths") != [case["path"]]):
        return False
    required = {"pytest", "pytest_replay", "test_integrity", "python_quality"}
    for report in (state["verification"], delivery):
        if (any(c["verdict"] == "FAIL" for c in report["checks"])
                or not required <= {c["name"] for c in report["checks"] if c["verdict"] == "PASS"}):
            return False
    root = Path(state["checkout"]).resolve()
    source = root / case["path"]
    if (not source.is_relative_to(root) or source.resolve() != source or source.suffix != ".py"
            or sensitive_path(source, root, profile) or source.stat().st_size > 512000
            or patch.is_symlink() or patch.stat().st_size > 1_100_000):
        return False
    data = patch.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != delivery["sha256"] or not data:
        return False
    if case.get("relation"):
        # Historical checkouts are read only. No index changes during recall.
        from modai.core.project_history import _notes_path
        from modai.quality.independent import integrity
        from modai.quality.review import _relation, review_group

        baseline = state.get("test_baseline")
        if (not baseline or not state.get("long_memory") or state.get("cloud_coder")
                or archive.path != _notes_path(Path(state["workspace"])).with_suffix(f".{profile}.sqlite3")
                or not state.get("base_commit") or delivery.get("pytest_timed_out")
                or delivery.get("distribution", {}).get("complete") is False
                or (state.get("handoff") or {}).get("profile", profile) != profile
                or integrity(root, baseline).verdict != "PASS"
                or not all(_relation(c, root, baseline) for c in review_group(case))
                or git(root, "rev-parse", "HEAD").decode().strip() != state["base_commit"]
                or git(root, "diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD") != data):
            return False
    elif build_patch(root, state, profile) != data:
        return False
    before_text = git(root, "show", f"{state['base_commit']}:{case['path']}").decode("utf-8")
    after_text = source.read_bytes().decode("utf-8")
    if case.get("relation"):
        from modai.core.solution_selection import learn

        return learn(archive, state, sha, before_text, after_text, when=when)
    before, after = before_text.splitlines(), after_text.splitlines()
    at = case["line"] - 1
    if not 0 <= at < len(before) or len(before) != len(after):
        return False
    span = expression_span(before[at], case)
    if not span or not after[at].startswith(span[0]) or not after[at].endswith(span[2]):
        return False
    action = strategy(case, span, after[at][len(span[0]):len(after[at]) - len(span[2])])
    if not action:
        return False
    with closing(sqlite3.connect(archive.path, timeout=1)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS delivered_strategies "
                   "(sha TEXT PRIMARY KEY, signature TEXT NOT NULL, action TEXT NOT NULL)")
        saved = db.execute("INSERT OR IGNORE INTO delivered_strategies VALUES (?,?,?)",
                           (sha, signature(case, span), action))
        db.execute("DELETE FROM delivered_strategies WHERE rowid NOT IN "
                   "(SELECT rowid FROM delivered_strategies ORDER BY rowid DESC LIMIT 500)")
        return saved.rowcount == 1


def hint(archive, case, span, choices):
    """An ambiguous history never chooses the strategy for the writer."""
    if not archive or not span:
        return ""
    try:
        with closing(sqlite3.connect(archive.path, timeout=1)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='delivered_strategies'").fetchone():
                return ""
            rows = db.execute("SELECT DISTINCT action FROM delivered_strategies WHERE signature=? LIMIT 2",
                              (signature(case, span),)).fetchall()
    except (sqlite3.Error, ValueError, RecursionError):
        return ""
    if len(rows) != 1:
        return ""
    action = rows[0][0]
    for index, choice in enumerate(keyword_choices(span, case)):
        if action == f"keyword:{index}" and choice in choices and choice != "errors":
            return f"Check the missing keyword {choice}. Infer its value from the current task."
    if action == "operator":
        return "Check whether the binary operator matches the required behavior."
    if action == "operand_types":
        return "Check the operand types and their compatibility."
    return ""


def remember_export(project, state, patch, profile):
    """Memory is optional, even when completing an interrupted delivery."""
    from modai.core.long_memory import LongMemory

    if not patch or not state.get("long_memory") or not state.get("review_case") or state.get("cloud_coder"):
        return
    try:
        learned = remember(LongMemory(project, profile), state, patch, profile)
        state.setdefault("repair_memory", {})["learned"] = learned
        return learned
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, SyntaxError, AttributeError,
            sqlite3.Error, subprocess.SubprocessError) as exc:
        state.setdefault("repair_memory", {})["save_error"] = type(exc).__name__
        return None
