"""Bounded, evidence-gated target discovery for staged local Python repairs."""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from modai.core.decision_evidence import snapshot
from modai.core.work_plan import FILE, work_plan
from modai.orchestration.durable import git, isolated_copy
from modai.quality.independent import integrity
from modai.security import redact, sensitive_path


LIMIT = 16
_SKIP = set("""
a an all and are as at be both broken bug bugs check checks correct do failing failed failures failure
find fix for from in is it make must never not of on one or please project python regression regressions repair same two
run should test tests that the this to when with wrong
ara bir bozuk bu bul düzelt hata hataları onar projede testleri ve olan başarısız hatalı tüm geçen geçmeyen
""".split())


def _terms(text):
    return {word for word in re.findall(r"[^\W_]{3,}", text.casefold()) if word not in _SKIP}


def focus(task, node, examples, excerpt=""):
    """Prioritize the symptom that shares evidence with the active test."""
    words = _terms(node.split("::")[-1] + " " + examples)
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|[;\n]+", task) if p.strip()]
    # Keep a subordinate requirement that shares units with the implementation
    # even if its sentence does not repeat the words in the pytest name.
    terms = _terms(excerpt)
    related = [p for p in parts if _terms(p) & words or len(_terms(p) & terms) >= 2]
    return redact(" ".join(related) if related else task)[:620]


def _binding(call):
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
        return ast.unparse(call.func)


def _variants(fn):
    """Only expand plain, literal Boolean pytest cases with predictable node IDs."""
    if not fn.decorator_list:
        yield "", None, None
        return
    if len(fn.decorator_list) != 1:
        return
    dec = fn.decorator_list[0]
    if (not isinstance(dec, ast.Call) or ast.unparse(dec.func) != "pytest.mark.parametrize"
            or dec.keywords or len(dec.args) != 2):
        return
    key, values = dec.args
    if (isinstance(key, ast.Constant) and isinstance(key.value, str)
            and [a.arg for a in fn.args.args] == [key.value]
            and isinstance(values, (ast.List, ast.Tuple)) and len(values.elts) == 2
            and all(isinstance(v, ast.Constant) and type(v.value) is bool for v in values.elts)
            and values.elts[0].value != values.elts[1].value):
        for value in values.elts:
            yield f"[{value.value}]", key.value, value.value


def _sites(body):
    """Only one directly imported function may account for a given assertion."""
    imports = {}
    for item in body:
        if isinstance(item, ast.ImportFrom) and not item.level and item.module:
            for alias in item.names:
                imports.setdefault(alias.asname or alias.name, []).append((item.module, alias.name))
        elif isinstance(item, ast.Import):
            for alias in item.names:
                if alias.asname or "." not in alias.name:
                    imports.setdefault(alias.asname or alias.name, []).append((alias.name, None))
    for fn in body:
        if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith("test_"):
            continue
        for stmt in fn.body:
            if not isinstance(stmt, ast.Assert):
                continue
            expr = stmt.test
            if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
                expr = expr.operand
            if isinstance(expr, ast.Compare) and len(expr.ops) == 1:
                if (isinstance(expr.ops[0], ast.Eq) and isinstance(expr.comparators[0], ast.Call)
                        and isinstance(expr.left, ast.Constant)):
                    stmt = copy.deepcopy(stmt)
                    expr = stmt.test
                    expr.left, expr.comparators[0] = expr.comparators[0], expr.left
                expr = expr.left
            if not isinstance(expr, ast.Call) or sum(isinstance(n, ast.Call) for n in ast.walk(stmt.test)) != 1:
                continue
            binding = _binding(expr)
            if not binding:
                continue
            key, _, attr = binding.partition(".")
            choices = imports.get(key, [])
            if len(choices) != 1:
                continue
            module, name = choices[0]
            if attr and name:
                module, name = module + "." + name, attr
            if not name and not attr:
                continue
            for suffix, param, value in _variants(fn):
                site = stmt
                if param:
                    if any(isinstance(n, ast.Name) and n.id == param and isinstance(n.ctx, ast.Store)
                           for n in ast.walk(fn)):
                        continue
                    site = copy.deepcopy(stmt)
                    for child in ast.walk(site.test):
                        if isinstance(child, ast.Call):
                            child.args = [ast.Constant(value) if isinstance(a, ast.Name)
                                          and a.id == param else a for a in child.args]
                yield fn, site, module, name or attr, binding, suffix


def example(stmt, name):
    """Normalize a simple import alias for the saved replay and model examples."""
    from modai.core.staged_repair import _replay

    expr = copy.deepcopy(stmt.test)
    call = next(n for n in ast.walk(expr) if isinstance(n, ast.Call))
    call.func = ast.Name(id=name, ctx=ast.Load())
    text = ast.unparse(expr)
    if len(text) <= 175 and redact(text) == text and _replay([text], name):
        return text


def shortlist(root, profile, baseline, task):
    """Static search is a hint only. A bounded pytest batch supplies the evidence."""
    if FILE.search(task):
        raise ValueError("Describe the symptoms without paths, or choose --staged for named targets")
    query = _terms(task[:4096])
    broad = not query and bool(re.search(r"(?i)\b(?:tests?|failures?|regressions?|testleri|hataları)\b", task))
    if len(task) > 4096 or (not query and not broad):
        raise ValueError("Give a short description of the failing behavior")
    from modai.core.staged_repair import _source

    groups, eligible = {}, {}
    scanned = 0
    for test in sorted(baseline):
        path = root / test
        if (not test.endswith(".py") or not re.fullmatch(r"[\w./-]+", test) or test.startswith(("/", "-"))
                or ".." in path.parts or path.resolve() != path or sensitive_path(path, root, profile)
                or not path.is_file() or path.stat().st_size > 256000 or redact(test) != test):
            continue
        scanned += path.stat().st_size
        if scanned > 12_000_000:
            raise ValueError("Discovery test index limit reached")
        try:
            body = ast.parse(path.read_bytes()).body
        except (ValueError, SyntaxError, RecursionError):
            continue
        for fn, stmt, module, name, binding, suffix in _sites(body):
            node = f"{test}::{fn.name}{suffix}"
            if len(node) > 320 or redact(node) != node:
                continue
            base = module.replace(".", "/")
            matches = [rel for rel in (base + ".py", "src/" + base + ".py",
                                       base + "/__init__.py", "src/" + base + "/__init__.py")
                       if (root / rel).is_file() and (root / rel).resolve() == root / rel
                       and rel not in baseline and not sensitive_path(root / rel, root, profile)]
            if len(matches) != 1:
                continue
            words = _terms(fn.name + " " + (ast.get_docstring(fn) or "") + " " + ast.unparse(stmt.test))
            literals = {word for n in ast.walk(stmt.test) if isinstance(n, ast.Constant)
                        and isinstance(n.value, str) for word in _terms(n.value)}
            overlap = len(words & query) + 2 * len(literals & query)
            if not broad and not overlap:
                # Match abbreviations such as a keyword prefix in a test assertion.
                overlap = int(any(q[:n] in words for q in query for n in range(3, min(len(q), 12))))
            if not overlap and not broad:
                continue
            if not example(stmt, name):
                continue
            target = f"{matches[0]}:{name}"
            if target not in eligible:
                try:
                    eligible[target] = _source(root, target, profile, preview=True)
                except (ValueError, SyntaxError, OSError, RecursionError):
                    eligible[target] = False
            if not eligible[target]:
                continue
            candidate = dict(target=target, test=node, start=stmt.lineno,
                             end=stmt.end_lineno, binding=binding, overlap=overlap)
            if type(eligible[target]) is int:
                candidate["fault"] = eligible[target]
            groups.setdefault(node, []).append(candidate)
    ordered = sorted(groups, key=lambda key: (-max(c["overlap"] for c in groups[key]), key))
    return {key: groups[key] for key in ordered[:LIMIT]}, len(ordered)


def _batch(source, state, profile, nodes, deadline):
    with tempfile.TemporaryDirectory(prefix="modai-discover-") as temp:
        folder = Path(temp).resolve()
        copy = {}
        root = isolated_copy(source, folder, copy)
        if (copy["base_commit"] != state["base_commit"]
                or integrity(root, state["test_baseline"]).verdict != "PASS"):
            raise ValueError("Discovery base or protected inputs changed")
        output = folder / "observations.json"
        runner = Path(__file__).resolve().parents[1] / "quality" / "discovery_runner.py"
        timeout = min(90, deadline - time.monotonic()) if deadline else 90
        if timeout <= 0:
            raise ValueError("Discovery budget exhausted")
        try:
            proc = subprocess.run([sys.executable, "-I", "-B", str(runner), str(output), *nodes],
                                  cwd=root, timeout=timeout, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env=dict(os.environ, PYTEST_ADDOPTS="", PYTHONPATH=""))
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Discovery test batch timed out") from exc
        if (proc.returncode or not output.is_file() or output.is_symlink()
                or output.stat().st_size > 1_000_000 or git(root, "status", "--porcelain").strip()
                or integrity(root, state["test_baseline"]).verdict != "PASS"):
            raise ValueError("Discovery could not establish a clean pytest observation")
        return json.loads(output.read_bytes())


def _key(state, task):
    return hashlib.sha256(json.dumps([task, state["base_commit"], state["test_baseline"]],
                                    sort_keys=True).encode()).hexdigest()


def discover(h, state, save):
    """Save locations, never source excerpts or model-generated tests."""
    from modai.core.staged_repair import _source

    source = Path(state["workspace"])
    profile = h.privacy_profile
    record = state["discovery"]
    key = _key(state, h.task)
    if record.get("key") and record["key"] != key:
        raise ValueError("Discovery inputs changed")
    candidates, matched = shortlist(source, profile, state["test_baseline"], h.task)
    record.update(key=key, matched=matched, selected=len(candidates), limited=matched > LIMIT)
    book = state["staged"]
    if not candidates:
        raise ValueError("No matching protected direct assertions. Describe a symptom used by the tests.")
    if "witnesses" not in record:
        if book["accepted"] or book.get("pending") or book["targets"] or book.get("satisfied"):
            raise ValueError("Missing discovery receipt")
        start = time.monotonic()
        failures = _batch(source, state, profile, list(candidates), h.deadline)
        record.update(seconds=round(time.monotonic() - start, 3), failed=len(failures))
        witnesses = {}
        for node, sites in candidates.items():
            if node not in failures:
                continue
            line, calls, fault = failures[node]
            matches = [s for s in sites if s["start"] <= line <= s["end"]]
            if len(matches) != 1:
                continue
            site = matches[0]
            target = site["target"]
            file, name = target.split(":")
            if target in witnesses:
                continue
            try:
                _source(source, target, profile, line=site.get("fault"))
                definition, _ = snapshot(source, profile, target, node)
            except (SyntaxError, ValueError, OSError):
                continue
            if fault != ([file, name, definition, site["fault"]] if "fault" in site else None):
                continue
            if any(site["start"] <= loc <= site["end"] and (path, fn, pos) == (file, name, definition)
                   for loc, path, fn, pos in calls):
                witnesses[target] = site
        if not witnesses:
            raise ValueError("No matching failing assertion with a confirmed local call. No edit proposed.")
        record["witnesses"] = witnesses
    else:
        record["reused"] = record.get("reused", 0) + 1
    witnesses = record["witnesses"]
    paths = {target.partition(":")[0] for target in witnesses}
    if not 1 <= len(witnesses) <= 12 or len(witnesses) != len(paths):
        raise ValueError("Discovery requires at most one function per file and up to twelve files")
    for target, site in witnesses.items():
        if target != site["target"] or site not in candidates.get(site["test"], []):
            raise ValueError("Discovery evidence changed")
    plan = work_plan("\n".join("Fix " + name for name in sorted(witnesses)), source, True, profile)
    by_path = {name.split(":")[0]: name for name in witnesses}
    targets = [by_path[step["target"]] for step in plan if step.get("target")]
    if (len(targets) != len(witnesses) or any(step.get("together") for step in plan)
            or (book["targets"] and targets != book["targets"])):
        raise ValueError("Ambiguous or changed discovery plan")
    book["targets"] = targets
    h.work_plan = state["work_plan"] = plan
    save()
    return witnesses
