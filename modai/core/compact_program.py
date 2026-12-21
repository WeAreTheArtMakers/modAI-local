"""Bounded synthesis for text pipelines. No source, arguments or identifiers from the model."""
from __future__ import annotations

from collections import Counter
import hashlib
import itertools
from pathlib import Path
import re
import time

from modai.models.operation_guide import OperationGuide
from modai.orchestration.scheduler import InferencePaused
from . import compact_cli
from .compact_create import project
from .compact_search import check_deadline, evaluate


MENUS = (("argument", "dialog"), ("character", "word", "paragraph"),
         ("first", "last", "count"), ("return", "dialog", "log"))
STAGES = ("input", "unit", "reduce", "output")
MAX_CHECKS = 6


def render(choices, language=".applescript"):
    """Lower only a closed, typed sequence of local text operations."""
    if language != ".applescript":
        return compact_cli.render(choices, language)
    if len(choices) != len(MENUS) or any(op not in menu for op, menu in zip(choices, MENUS)):
        raise ValueError("Unknown text operation")
    origin, unit, reduction, sink = choices
    read = {"argument": "item 1 of argv", "dialog": 'text returned of (display dialog "Text" default answer "")'}
    reduce = {"first": "first item of unitList", "last": "last item of unitList", "count": "count of unitList"}
    output = {"log": "log resultValue", "return": "return resultValue",
              "dialog": "display dialog (resultValue as text)"}
    lines = ["set inputValue to " + read[origin], f"set unitList to {unit}s of inputValue"]
    if reduction != "count":
        lines.append('if unitList is {} then set unitList to {""}')
    lines.extend(["set resultValue to " + reduce[reduction], output[sink]])
    if origin == "argument":
        lines = ["on run argv", *["    " + line for line in lines], "end run"]
    return "\n".join(lines) + "\n"


def proposal(task, stages=STAGES, menus=MENUS):
    rows = [stage + ": " + " ".join(f"{chr(65+i)}={name}" for i, name in enumerate(menu))
            for stage, menu in zip(stages, menus)]
    return [dict(role="user", content=task + "\nChoose one letter per row. Reply with four letters.\n" + "\n".join(rows))]


def requirements(task):
    # Reject semantic mismatches even when a structural test suite misses them.
    tokens = set(re.findall(r"[a-z]+", task.lower()))
    aliases = {"character": {"char", "chars"}, "count": {"number", "length"},
               "dialog": {"prompt"}, "argument": {"argv"}}
    wanted = []
    for i, menu in enumerate(MENUS):
        hits = {op for op in menu if tokens.intersection({op, op + "s"} | aliases.get(op, set()))}
        if (i == 0 and "argument" in hits) or (i == 3 and hits - {"dialog"}):
            hits.discard("dialog")
        wanted.append(hits)
    return wanted


def plans(guide, wanted, prior, *, cli=False):
    """Measure the actual proposal first. Then change only ranked operations."""
    first = tuple(guide.choices)
    yield first

    def key(ops):
        misses = sum(bool(row) and op not in row for op, row in zip(ops, wanted))
        edits = sum(a != b for a, b in zip(first, ops))
        support = sum(prior[i, op] for i, op in enumerate(ops))
        cost = sum(row[op] or 0 for row, op in zip(guide.ranks, ops))
        # Sorting or building a set before an extremum cannot improve the
        # numeric result. Prefer a ranked identity transform when the task
        # leaves the transform open. Always test the model proposal first.
        extra = (cli and not wanted[2] and ops[3] in {"minimum", "maximum"}
                 and "keep" in guide.ranks[2] and ops[2] != "keep")
        return misses, extra, edits, -support, cost

    for ops in sorted(itertools.product(*guide.ranks), key=key):
        if ops != first and not key(ops)[0]:
            yield ops


def check_program(search, harness, guide, trial, reply):
    from .compact_skills import verified_skills, environment
    language = Path(harness.compact_create).suffix
    wanted = requirements(harness.task) if language == ".applescript" else compact_cli.requirements(harness.task)
    scope = trial["environment"] = environment(search.history["project_key"], language)
    prior = verified_skills(search.run_dir, scope, language) if search.history["learn"] else Counter()
    trial["verified_examples"] = sum(prior.values()) // len(MENUS)
    rows = trial["checks"] = []
    candidates = plans(guide, wanted, prior, cli=language in {".py", ".swift"})
    for choices in itertools.islice(candidates, MAX_CHECKS):
        check_deadline(harness)
        source = render(choices, language)
        digest = hashlib.sha256(source.encode()).hexdigest()
        row = dict(operations=list(choices), digest=digest)
        rows.append(row)
        if digest in search.rejected:
            row["result"] = "duplicate"
            continue
        row["result"], row["failed_tests"] = evaluate(harness, source)
        if row["result"] == "passed" and any(w and op not in w for w, op in zip(wanted, choices)):
            row["result"] = "requirements"
        search.engine.event("score", f"Compact · operation plan {len(rows)} · {row['result']}")
        if row["result"] == "passed":
            reply.content = source
            if not project(reply, harness.workspace, harness.compact_create):
                raise InferencePaused("Synthesis target changed before delivery")
            trial.update(result="passed", digest=digest, operations=list(choices))
            return True
        search.rejected.add(digest)
        trial["result"] = row["result"]
    return False


def synthesize(search, harness, index, limit):
    engine = search.engine
    stages, menus = STAGES, MENUS
    if Path(harness.compact_create).suffix in (".py", ".swift"):
        stages, menus = compact_cli.STAGES, compact_cli.MENUS
    if limit < len(menus):
        raise InferencePaused("Insufficient operation budget")
    previous, slot = engine.guide, engine.store.path
    guide = OperationGuide(previous, menus)
    prompt = proposal(harness.task, stages, menus)
    key = hashlib.sha256(prompt[0]["content"].encode()).hexdigest()
    engine.event("score", "Compact · ranking text operations")
    start = time.monotonic()
    engine.guide, engine.candidate, engine.candidate_error = guide, "synthesis", None
    engine.store.path = slot.with_name(f"synthesis-{key[:16]}.bin")
    try:
        if index:
            harness._model_calls += 1
        reply = harness.runtime.generate(prompt, [], max_output_tokens=len(menus),
                                         stream_override=False, think_override=False)
    finally:
        engine.guide, engine.candidate, engine.store.path = previous, None, slot
    check_deadline(harness)
    if reply.truncated or reply.stop_reason != "stop" or reply.thinking or reply.tool_calls or (
            reply.error_code and not (engine.candidate_error and reply.error_code == "EMPTY_VISIBLE_MODEL_RESPONSE")):
        raise InferencePaused("Operation transport incomplete")
    trial = dict(strategy="synthesis", result=engine.candidate_error or "format", prompt_sha256=key,
                 proposal=guide.choices, ranks=guide.ranks)
    passed = False
    if not engine.candidate_error and reply.content and guide.confirmed:
        passed = check_program(search, harness, guide, trial, reply)
    trial["seconds"] = round(time.monotonic() - start, 3)
    search.history["trials"].append(trial)
    search.persist()
    check_deadline(harness)
    if passed:
        return reply
    harness._record_usage(reply)
    return None
