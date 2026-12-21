"""One compiler-local edit. Neither a diagnostic nor a rejected draft authorizes a write."""
from __future__ import annotations

import hashlib

from modai.models.compact import LANGUAGES
from modai.orchestration.scheduler import InferencePaused
from .compact_create import project


def category(message):
    # Only this vocabulary can enter the prompt or the run log.
    text = message.casefold()
    for kind, markers in (("indentation", ("indent", "unindent")),
                          ("delimiter", ("unclosed", "never closed", "unmatched", "unterminated")),
                          ("missing colon", ("expected ':'",)),
                          ("expected expression", ("expected expression", "expected end of line"))):
        if any(word in text for word in markers):
            return kind
    return "syntax"


def line_request(source, language, diagnostic, task):
    number = diagnostic.get("line")
    lines = source.split("\n")
    if type(number) is not int or not 1 <= number <= len(lines) or not lines[number-1].strip():
        return None
    start, end = max(0, number-2), min(len(lines), number+1)
    context = "\n".join(f"{i+1}: {lines[i]}" for i in range(start, end))
    if len(context.encode()) > 768 or any(k in context for k in ("<|", "<think", "</think", "<tool_call")):
        return None
    kind = diagnostic.get("kind", "syntax")
    return [dict(role="user", content=f"{LANGUAGES[language]} compiler: {kind} at line {number}. "
                 f"Return only the replacement for line {number}, no line number or markdown.\n"
                 f"Task: {task}\n{context}")]


def splice(source, number, replacement, *, reindent=False):
    lines = source.split("\n")
    if type(number) is not int or not 1 <= number <= len(lines):
        return None
    line = replacement.removesuffix("\n")
    if (not line.strip() or len(line.encode()) > 512 or len(line.splitlines()) != 1
            or any(c != "\t" and not c.isprintable() for c in line)
            or any(k in line for k in ("```", "<think", "</think", "<tool_call", "<|"))):
        return None
    old = lines[number-1]
    indent = old[:len(old)-len(old.lstrip(" \t"))]
    lines[number-1] = line.rstrip() if reindent else indent + line.strip()
    result = "\n".join(lines)
    return result if result != source else None


def repair(search, harness, source, trial, limit):
    from .compact_search import check_deadline, evaluate
    diagnostic = harness.compact_diagnostic
    engine = search.engine
    prompt = line_request(source, engine.language, diagnostic, harness.task)
    if not prompt:
        return None
    check_deadline(harness)
    number = diagnostic["line"]
    budget = min(80, limit)
    key = hashlib.sha256(prompt[0]["content"].encode()).hexdigest()
    note = trial["repair"] = dict(line=number, kind=diagnostic.get("kind", "syntax"), result="format")
    engine.event("score", f"Compact · compiler repair · line {number}")
    # A replacement may be an interior expression, not a whole source file.
    guide, slot = engine.guide, engine.store.path
    engine.repair_ranked = bool(guide)
    engine.guide, engine.candidate, engine.candidate_error = None, "repair", None
    engine.store.path = slot.with_name(f"repair-{budget}-{key[:16]}.bin")
    try:
        harness._model_calls += 1
        reply = harness.runtime.generate(prompt, [], max_output_tokens=budget,
                                         stream_override=False, think_override=False)
    finally:
        engine.repair_ranked = False
        engine.guide, engine.candidate, engine.store.path = guide, None, slot
    check_deadline(harness)
    if reply.error_code not in (None, "EMPTY_VISIBLE_MODEL_RESPONSE") or reply.truncated or reply.stop_reason != "stop":
        raise InferencePaused("Compiler repair transport incomplete")
    if not (engine.candidate_error or reply.tool_calls or reply.thinking or reply.error_code):
        fixed = splice(source, number, reply.content, reindent=note["kind"] == "indentation")
        if fixed:
            reply.content = fixed
            if project(reply, harness.workspace, harness.compact_create) and reply.tool_calls[0].arguments["content"] == fixed:
                digest = note["digest"] = hashlib.sha256(fixed.encode()).hexdigest()
                if digest in search.rejected:
                    note["result"] = "duplicate"
                else:
                    note["result"], note["failed_tests"] = evaluate(harness, fixed)
                    if note["result"] == "passed":
                        trial.update(original_digest=trial["digest"], digest=digest, result="passed")
                        return reply
                    search.rejected.add(digest)
    harness._record_usage(reply)
    return None
