"""Repair small existing Python defects from protected failures in a clean trusted Git project."""
from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass
import difflib
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET

from modai.delivery_lab import command, read, require, suite
from modai.models.base import ModelResponse, ToolCall
from modai.models.operation_guide import OperationGuide, VERSION as GUIDE_VERSION
from modai.orchestration.durable import git, isolated_copy
from modai.orchestration.scheduler import InferencePaused
from modai.quality.independent import integrity
from modai.security import sensitive_path
from .compact_search import check_deadline
from .decisions import test_file
from .repair_evidence import digest, fingerprint, recall, transfer
from . import adaptive_edits, intelligence_router

TRACE = Path(__file__).resolve().parents[1] / "quality" / "repair_trace.py"
VERSION = hashlib.sha256(Path(__file__).read_bytes() + TRACE.read_bytes() + GUIDE_VERSION.encode()
                         + Path(adaptive_edits.__file__).read_bytes()).hexdigest()
BUILTINS = {t.__name__: t for t in (str, list, tuple, dict, set, frozenset, bytes)}
MENU = ("boundary", "member", "arithmetic", "equality")
OPS = {ast.Lt: ("boundary", "<", "<="), ast.Gt: ("boundary", ">", ">="),
       ast.LtE: ("boundary", "<=", "<"), ast.GtE: ("boundary", ">=", ">"),
       ast.Eq: ("equality", "==", "!="), ast.NotEq: ("equality", "!=", "=="),
       ast.Add: ("arithmetic", "+", "-"), ast.Sub: ("arithmetic", "-", "+")}


@dataclass(frozen=True)
class Option:
    path: str
    family: str
    edits: tuple
    linked: tuple = ()
    program: dict | None = None

    @property
    def key(self):
        return digest([self.path, self.family, self.edits, [o.key for o in self.linked]])


@dataclass
class Failure:
    node: str
    signature: str
    options: list
    shape: str = ""
    text = False

    @property
    def path(self):
        return self.options[0].path


def derive(name, source, executed, error):
    """Use byte columns (including on UTF-8 lines). Only uniquely anchored statements qualify."""
    lines = source.splitlines(keepends=True)
    tree = ast.parse(source)
    order = sorted(ast.walk(tree), key=lambda n: -executed.get(getattr(n, "lineno", 0), 0))

    def edit(line, first, last, old, new):
        before = lines[line-1]
        raw = before.encode()
        if len(raw) > 512 or source.count(before) != 1 or raw[first:last].strip() != old.encode():
            return None
        after = raw[:first] + raw[first:last].replace(old.encode(), new.encode()) + raw[last:]
        return line, before, after.decode()

    for node in order:
        if getattr(node, "lineno", 0) not in executed:
            continue
        if isinstance(node, ast.Attribute) and error[0] == "attribute" and node.attr == error[2]:
            receiver = BUILTINS.get(error[1])
            if not receiver or node.attr.startswith("_") or len(node.attr) > 64:
                continue
            methods = [k for k in dir(receiver) if not k.startswith("_") and callable(getattr(receiver, k))]
            scope = min((c for c in ast.walk(tree) if isinstance(c, ast.ClassDef)
                         and c.lineno <= node.lineno <= c.end_lineno),
                        key=lambda c: c.end_lineno - c.lineno, default=node)
            others = [a for a in ast.walk(scope) if isinstance(a, ast.Attribute) and a.attr == node.attr]
            for replacement in difflib.get_close_matches(node.attr, methods, n=2, cutoff=.78):
                def rename(a):
                    return edit(a.end_lineno, a.end_col_offset - len(a.attr.encode()), a.end_col_offset,
                                a.attr, replacement)
                first = rename(node)
                if first:
                    yield Option(name, "member", (first,))
                    if 1 < len(others) <= 4 and all(edits := [rename(a) for a in others]):
                        yield Option(name, "member", tuple(edits))
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, op, right = node.left, node.ops[0], node.comparators[0]
        elif isinstance(node, ast.BinOp):
            left, op, right = node.left, node.op, node.right
        else:
            continue
        if type(op) in OPS and left.end_lineno == node.lineno == right.lineno:
            family, old, new = OPS[type(op)]
            change = edit(node.lineno, left.end_col_offset, right.col_offset, old, new)
            if change:
                yield Option(name, family, (change,))


def discover(root, state, deadline, history=None):
    protected = state["test_baseline"]
    require(protected and integrity(root, protected).verdict == "PASS", "Protected inputs changed")
    tracked = set(git(root, "ls-files", "-z").decode().split("\0"))
    with tempfile.TemporaryDirectory(prefix="modai-diagnose-") as directory:
        tmp = Path(directory).resolve()
        copy = isolated_copy(root, tmp, {})
        output = tmp / "trace.json"
        code, _ = command(copy, [sys.executable, "-I", "-B", str(TRACE), str(output)], deadline, check=False)
        require(output.is_file(), "Missing pytest trace. Check test dependencies and trace limits")
        require(code == 1 and integrity(copy, protected).verdict == "PASS" and not git(copy, "diff", "--name-only"),
                "Expected a complete failing pytest suite without skips, collection errors or source changes")
        records, errors, observations, recent = json.loads(read(output, 16 << 20))
    require(1 <= len(errors) <= 5 and sum(f for _, f, _ in records) == len(errors),
            "Expected one to five reproducible pytest failures")
    passing = defaultdict(int)
    for _, failed, sites in records:
        if not failed:
            for name, line in sites:
                passing[name, line] += 1
    specs, modules = [], {}
    for node, failed, sites in records:
        if not failed:
            continue
        require(re.fullmatch(r"[\w./-]+\.py::[\w.:\[\]-]+", node) and node.split("::")[0] in protected,
                "Unsupported or unprotected test identifier")
        locations = defaultdict(dict)
        # Tie-break coverage with proximity to the failure. Keep a bounded
        # line trace, never frame locals, expressions or return values.
        proximity = {tuple(pair): (64-i) / 256 for i, pair in enumerate(recent[node])}
        for name, line in sites:
            path = root / name
            if (name in tracked and name not in protected and not test_file(name)
                    and re.fullmatch(r"(?:[a-zA-Z][\w-]*/)*(?:[a-zA-Z][\w-]*|__init__)\.py", name)
                    and path.resolve() == path and not sensitive_path(path, root, "strict")):
                locations[name][line] = (1 + proximity.get((name, line), 0)) / (1 + passing[name, line])
        def tick():
            if time.monotonic() >= deadline:
                raise InferencePaused("Repository synthesis deadline reached")

        options = {item.key: item for item in adaptive_edits.helpers(root, node, errors[node], tracked, tick, history)
                   if not any(o.path in protected for o in (item, *item.linked))}
        guarded = False
        for name in sorted(locations, key=lambda n: -max(locations[n].values()))[:12]:
            if (root / name).stat().st_size > 500000:
                continue
            source = read(root / name, 500000).decode()
            for item in adaptive_edits.guards(name, source, locations[name], errors[node][0], observations[node]):
                guarded = True
                options[item.key] = item
                if len(options) >= 24:
                    break
            for item in derive(name, source, locations[name], errors[node]):
                options[item.key] = item
                if len(options) >= 24:
                    break
            if len(options) >= 24:
                break
        require(options, "No supported mutation on the failing execution path")
        if errors[node][0] == "missing function":
            require(any(o.family == "synthesis" for o in options.values()), "Insufficient helper examples")
        items = list(options.values())
        likely = {"missing exception": "boundary", "attribute": "member"}.get(errors[node][0])
        items.sort(key=lambda v: (v.family not in ("guard", "fallback", "synthesis"),
                                  v.family != likely, -locations[v.path].get(v.edits[0][0], 0)))
        shape = "empty-input" if guarded else ""
        specs.append(Failure(node, errors[node][0], items, shape))
        for item in (option for group in items for option in (group, *group.linked)):
            if item.path not in modules:
                modules[item.path] = fingerprint(root, item.path, tracked, protected)
    evidence = [dict(test=s.node, category=s.signature, candidates=len(s.options)) for s in specs]
    state["repo_repair"] = dict(collected=len(records), failures=evidence)
    state["project_intelligence"] = dict(schema=VERSION, choices=[], context=digest([VERSION, modules, evidence]), modules=list(modules.values()),
                                         attempts=[], next_step="rank")
    return specs


def rank(search, harness):
    engine, specs = search.engine, search.functions
    gate = search.state["inference_readiness"].get("ranking_probe")
    if not gate or gate.get("status") != "pending" or gate.get("expected") != len(specs):
        raise InferencePaused("Missing adaptive repair admission")
    gate["status"] = "rejected"
    menu = MENU
    if any(getattr(s, "shape", "") for s in specs):
        menu = ("guard", "fallback") if all(s.shape for s in specs) else (*menu, "guard", "fallback")
    if any(s.signature == "missing function" for s in specs):
        menu = (*menu, "synthesis")
    labels = ", ".join(f"{chr(65+i)} {op}" for i, op in enumerate(menu))
    prompt = (harness.task + "\nPython. Choose one repair per failure. "
              + labels + ". Letters only.\n"
              + "\n".join(" ".join(filter(None, (getattr(s, "shape", ""), s.signature))) for s in specs))
    slot, previous = engine.store.path, engine.guide
    guide = OperationGuide(previous, [menu] * len(specs))
    harness.runtime.guard_deadline = search.inference.end
    engine.guide, engine.candidate, engine.candidate_error = guide, "synthesis", None
    engine.store.path = slot.with_name("repair-" + digest(prompt)[:16] + ".bin")
    try:
        reply = harness.runtime.generate([dict(role="user", content=prompt)], [], max_output_tokens=len(specs),
                                         stream_override=False, think_override=False)
    finally:
        engine.guide, engine.candidate, engine.store.path = previous, None, slot
    check_deadline(harness)
    search.inference.finish(reply.usage.input_tokens + reply.usage.output_tokens)
    if (reply.stop_reason != "stop" or reply.truncated or reply.error_code or engine.candidate_error
            or reply.thinking or reply.tool_calls or not reply.content.strip() or not guide.confirmed
            or len(guide.choices) != len(specs)):
        raise InferencePaused("Incomplete repository repair ranking")
    gate.update(status="verified", echoed=len(guide.ids))
    search.state["repo_repair"].update(proposal=guide.choices, ranks=guide.ranks, prompt_sha256=digest(prompt))
    return reply, guide.choices


def merge(options):
    bucket = defaultdict(dict)
    for option in (item for group in options for item in (group, *group.linked)):
        for line, old, new in option.edits:
            item = dict(old=old, new=new)
            if bucket[option.path].setdefault(line, item) != item:
                raise InferencePaused("Conflicting repair candidates")
    return {name: list(lines.values()) for name, lines in bucket.items()}


def verify(harness, choices, node=None):
    from modai.tools.coding import CodingTools
    check_deadline(harness)
    with tempfile.TemporaryDirectory(prefix="modai-repair-") as directory:
        tmp = Path(directory).resolve()
        root = isolated_copy(harness.workspace, tmp, {})
        tools = CodingTools(root, harness.coding_tools.policy, tmp / "logs", privacy_profile=harness.privacy_profile)
        edits = merge(choices)
        tools.protected, tools.only_paths = harness.coding_tools.protected, set(edits)
        for path, changes in edits.items():
            tools.edit(path, changes)
        before = git(root, "diff", "--binary")
        if node:
            receipt = tmp / "focus.xml"
            args = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                    "--junitxml", str(receipt), "--", node]
            code, _ = command(root, args, harness.deadline, check=False)
            rows = ET.fromstring(read(receipt)).findall(".//testcase")
            require(len(rows) == 1 and code in (0, 1) and rows[0].find("error") is None
                    and rows[0].find("skipped") is None, "Incomplete focused test")
            result = code == 0 and rows[0].find("failure") is None
        else:
            result = suite(root, "combined", harness.deadline, sys.executable)
        require(before and git(root, "diff", "--binary") == before and
                integrity(root, tools.protected).verdict == "PASS", "Candidate or tests changed during verification")
        check_deadline(harness)
        return result


def choose(search, harness):
    check_deadline(harness)
    specs, state = search.functions, search.state
    memory = state["project_intelligence"]
    require(harness.allow_project_commands and harness.coding_tools.protected == state["test_baseline"]
            and not git(harness.workspace, "status", "--porcelain")
            and git(harness.workspace, "rev-parse", "HEAD").decode().strip() == state["base_commit"],
            "Repository changed after diagnosis")
    good, bad = recall(search, memory)
    votes = memory["votes"] = transfer(search, memory, specs)
    warm = all(any(digest([s.node, option.key]) in good for option in s.options) for s in specs)
    budget = search.inference.record if search.inference else {}
    decision = memory["router"] = intelligence_router.plan(
        search.solver, specs, warm, budget, harness.deadline)
    start = time.monotonic()
    trial = dict(strategy="repo_repair", result="tests", reused=0)
    search.history["trials"].append(trial)
    selected = []

    def ordered(spec, family):
        def priority(option):
            key = digest([spec.node, option.key])
            preference = votes.get(spec.shape, {}).get(option.family, 0)
            return key not in good, key in bad, -preference
        return intelligence_router.candidates(spec.options, family, priority, selected)

    def attempt(spec, item, family):
        memory["next_step"] = "focused_test"
        key = digest([spec.node, item.key])
        passed = verify(harness, [item], spec.node)
        memory["attempts"].append(dict(id=key, family=item.family, path=item.path, test=spec.node,
                                       shape=spec.shape, linked=[o.path for o in item.linked],
                                       lines=[e[0] for e in item.edits], reused=key in good,
                                       result="passed" if passed else "failed"))
        if passed:
            if item.program:
                memory.setdefault("programs", []).append(dict(item.program, id=key))
            trial["reused"] += int(key in good)
            memory["choices"].append(dict(family=item.family, model=family,
                                          prior_votes=votes.get(spec.shape, {}).get(item.family, 0)))
            selected.append(item)
        search.persist()
        return passed

    tested = set()
    if decision["route"] == "probe":
        spec = specs[0]
        options = ordered(spec, None)
        for item in options:
            before = time.monotonic()
            passed = attempt(spec, item, None)
            tested.add(item.key)
            intelligence_router.after_probe(decision, passed, len(options)-len(tested),
                                            time.monotonic()-before, budget, harness.deadline)
            if decision["route"] != "probe":
                break
    if search.solver == "auto":
        search.engine.event("score", f"Adaptive Intelligence Router · {decision['route']} · {decision['reason']}")
    search.persist()
    if decision["route"] == "model":
        if search.solver == "auto":
            search.load_writer()
        reply, order = rank(search, harness)
        search.engine.rank_completed = True
        harness.release_for_tests()
    else:
        harness._model_calls -= 1
        reply, order = ModelResponse(), [None] * len(specs)
        if search.inference:
            budget.update(route=decision["route"])
    for spec, family in zip(specs[len(selected):], order[len(selected):]):
        options = [o for o in ordered(spec, family) if o.key not in tested]
        for item in options[:8-len(tested)]:
            if attempt(spec, item, family):
                break
        else:
            memory["next_step"] = "inspect_unresolved_failure"
            return None
    memory["next_step"] = "combined_tests"
    combined = state["repo_repair"]["combined"] = verify(harness, selected)
    if not combined["green"] or combined["passed"] != state["repo_repair"]["collected"]:
        return None
    edits = merge(selected)
    state["compact_create"] = harness.compact_create = next(iter(edits))
    state["compact_targets"] = harness.compact_targets = list(edits)
    harness.coding_tools.only_paths = set(edits)
    trial.update(result="passed", seconds=round(time.monotonic() - start, 3))
    memory["next_step"] = "verify_delivery"
    search.persist()
    search.engine.event("score", f"Repository repair · {len(specs)} failures · {len(edits)} files · "
                                 f"{combined['passed']} passed · {trial['reused']} recalled")
    reply.content = ""
    reply.tool_calls = [ToolCall(uuid.uuid4().hex, "edit", dict(path=name, edits=changes))
                        for name, changes in edits.items()]
    return reply
