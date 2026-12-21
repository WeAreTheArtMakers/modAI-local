"""Opt-in, offline multi-module Compact generation with an independent check before delivery."""
import hashlib
import json
from pathlib import Path
import time
import uuid

from modai.models.base import ModelResponse, ToolCall
from modai.models.execution import Progress
from modai.models.operation_guide import OperationGuide, VERSION as GUIDE_VERSION
from modai.orchestration.scheduler import InferencePaused
from . import adaptive_solver, function_synthesis as synth
from .compact_create import fresh
from .compact_search import check_deadline, evaluate


VERSION = hashlib.sha256(Path(__file__).read_bytes() + Path(synth.__file__).read_bytes()
                         + GUIDE_VERSION.encode() + adaptive_solver.VERSION.encode()).hexdigest()


class FunctionProgress(Progress):
    """Reject impossible raw function headers before the first expensive checkpoint."""
    def __init__(self, task, traces, specs):
        super().__init__(task, ".py", traces)
        self.headers = tuple("def" + s.name + "(" for s in specs)

    def observe(self, token, text):
        if not super().observe(token, text):
            compact = "".join(text.split())
            if not any(h.startswith(compact) or compact.startswith(h) for h in self.headers):
                self.stop = "format"
        return self.stop


def propose(search, harness, trial, *, ranks=None, draft=None, hints=None):
    recipes = {}
    try:
        files = synth.build(search.functions, lambda: check_deadline(harness), trial.setdefault("functions", []),
                            ranks=ranks, draft=draft, hints=hints, recipes=recipes)
    except (ValueError, SyntaxError, RecursionError, ArithmeticError):
        trial["result"] = "format" if draft is not None else "unsolved"
        return None
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    trial["digest"] = digest
    if digest in search.rejected:
        trial["result"] = "duplicate"
        return None
    trial["result"], trial["failed_tests"] = evaluate(harness, files)
    if trial["result"] != "passed":
        search.rejected.add(digest)
        return None
    if search.functions[0].text:
        rows = trial["functions"]
        search.state["skill_graph"] = dict(
            paths=[s.path for s in search.functions], parents=[r["parents"] for r in rows],
            order=sorted(range(len(rows)), key=lambda i: rows[i]["order"]),
            reused=[i for i, row in enumerate(rows) if row["reused"]],
            depth=max(r["depth"] for r in rows))
    if getattr(search, "solver", None) and search.history["learn"]:
        # Retrieval requires both completed delivery and a matching exported patch.
        search.state["function_library"] = recipes
    return files


def result(harness, files, reply):
    check_deadline(harness)
    if not all(fresh(harness.workspace, path) for path in files):
        raise InferencePaused("A function target changed before delivery")
    reply.content = ""
    reply.tool_calls = [ToolCall(uuid.uuid4().hex, "write", dict(path=path, content=body))
                        for path, body in files.items()]
    return reply


def choose(search, harness, limit):
    specs = search.functions
    engine = search.engine
    inference = getattr(search, "inference", None)
    targets = [s.path for s in specs]
    if (limit < len(specs) or harness.compact_targets != targets
            or synth.discover(harness.workspace, harness.coding_tools.protected,
                              getattr(search, "state", {}).get("compact_contracts")) != specs):
        raise InferencePaused("Changed Compact function contract or insufficient budget")
    solver = getattr(search, "solver", None)
    if solver in ("auto", "cpu") and search.skip_primary:
        start = time.monotonic()
        engine.event("score", "Adaptive Solver · checking verified functions and CPU search before inference")
        trial = dict(strategy="cpu", tokens=0)
        files = propose(search, harness, trial, ranks=[()] * len(specs), hints=adaptive_solver.library(search))
        trial["reused"] = sum(bool(row.get("reused")) for row in trial["functions"])
        trial["seconds"] = round(time.monotonic() - start, 3)
        if inference and files:
            inference.record.update(route="skills" if trial["reused"] == len(specs) else "cpu")
        search.history["trials"].append(trial)
        search.persist()
        check_deadline(harness)
        if files or solver == "cpu":
            harness._model_calls -= 1
            engine.event("score", f"Adaptive Solver · {trial['result']} · reused {trial['reused']} · no inference")
            return result(harness, files, ModelResponse()) if files else None
        engine.event("score", "Adaptive Solver · CPU declined · starting the selected writer")
        search.load_writer()
    signatures = "\n".join(s.signature for s in specs)
    menus = [tuple(synth.OPS)] * len(specs)
    prompts = {"direct": f"{harness.task}\nPython. Only raw def statements. Each body is one return "
                         f"expression using + - * // % or earlier functions. No imports.\n{signatures}",
               "functions": f"{harness.task}\n{signatures}\nSelect the outer operation for each function in order. "
                            "A add, B subtract, C multiply, D floor divide, E remainder. One letter each."}
    if specs[0].text:
        from .transform_solver import MENU
        menus = [MENU] * len(specs)
        options = ", ".join(f"{chr(65+i)} {name}" for i, name in enumerate(MENU))
        prompts["functions"] = f"{harness.task}\n{signatures}\nOne letter per function: {options}."
    calls = 0
    for strategy in (["direct", "functions"] if len(search.plan) == 2 else ["functions"]):
        check_deadline(harness)
        direct = strategy == "direct"
        budget = limit if direct else len(specs)
        prompt = prompts[strategy]
        key = hashlib.sha256(f"{strategy}/{budget}/{prompt}".encode()).hexdigest()
        trial = dict(strategy=strategy, prompt_sha256=key, result="format", seconds=0)
        if direct and key in search.declined:
            trial.update(result="duplicate", previous=search.declined[key])
            search.history["trials"].append(trial)
            search.persist()
            engine.event("score", "Compact · skipped an identical rejected function prompt")
            continue
        probe = getattr(search, "state", {}).get("inference_readiness", {}).get("ranking_probe")
        if getattr(engine, "quality", None) == "adaptive":
            if direct or not probe or probe.get("status") != "pending" or probe.get("expected") != budget:
                raise InferencePaused("Missing adaptive ranking admission")
            probe["status"] = "rejected"
        if inference:
            harness.runtime.guard_deadline = inference.end
        slot, previous = engine.store.path, engine.guide
        guide = previous if direct else OperationGuide(previous, menus)
        progress = FunctionProgress(harness.task, search.traces, specs) if direct else None
        engine.event("score", f"Compact · {strategy} · {len(specs)} functions")
        start = time.monotonic()
        engine.guide, engine.candidate, engine.candidate_error = guide, "direct" if direct else "synthesis", None
        engine.store.path = slot.with_name(f"{strategy}-{key[:16]}.bin")
        if direct:
            previous.progress = progress
        try:
            if calls:
                harness._model_calls += 1
            calls += 1
            reply = harness.runtime.generate([dict(role="user", content=prompt)], [], max_output_tokens=budget,
                                             stream_override=False, think_override=False)
        finally:
            previous.progress = None
            engine.guide, engine.candidate, engine.store.path = previous, None, slot
        check_deadline(harness)
        if inference:
            inference.finish(reply.usage.input_tokens + reply.usage.output_tokens)
        if (reply.stop_reason != "stop" or reply.truncated or reply.thinking or reply.tool_calls or
                reply.error_code and not (engine.candidate_error and reply.error_code == "EMPTY_VISIBLE_MODEL_RESPONSE")):
            raise InferencePaused("Incomplete Compact function response")
        trial.update(result=engine.candidate_error or "format", tokens=reply.usage.output_tokens)
        if progress and progress.stop:
            trial.update(result=progress.stop, rejected_at=len(progress.ids))
            if progress.signature:
                trial["signature"] = progress.signature
        elif not engine.candidate_error and reply.content.strip() and (direct or guide.confirmed):
            if not direct:
                trial.update(proposal=guide.choices, ranks=guide.ranks)
                if probe:
                    probe.update(status="verified", echoed=len(guide.ids))
            files = propose(search, harness, trial, ranks=None if direct else guide.ranks,
                            draft=reply.content if direct else None, hints={} if solver else None)
        trial["seconds"] = round(time.monotonic() - start, 3)
        search.history["trials"].append(trial)
        search.persist()
        engine.event("score", f"Compact · {strategy} · {trial['result']}")
        check_deadline(harness)
        if trial["result"] == "passed":
            return result(harness, files, reply)
        harness._record_usage(reply)
    return None
