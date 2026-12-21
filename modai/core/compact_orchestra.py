"""Sequential routing for the optional two-model Compact experiment."""
from __future__ import annotations

import hashlib
import time

from modai.models.compact import LANGUAGES
from modai.models.skill_probe import checked_args, fields
from modai.orchestration.scheduler import InferencePaused
from .compact_create import project
from .compact_contract import collect
from .compact_search import check_deadline, evaluate


def reuse_failure(search):
    return bool(getattr(search, "orchestra", False) and search.handoff
                and search.history["learn"] and getattr(search, "exhausted", False))


def switch_early(search):
    if not getattr(search, "orchestra", False) or not search.handoff or not search.history["learn"]:
        return False
    quality = search.state.get("inference_readiness", {}).get("code_quality") or {}
    trials = search.history["trials"]
    return (bool(trials) and quality.get("mode") == "report" and quality.get("passed") is False
            and all(t["result"] in {"prose", "echo", "cycle", "known_failure", "syntax", "tests",
                                    "grammar", "repetition", "limit", "format", "duplicate"} for t in trials))


def question(task, language, retry, lessons=(), previous=None, location=None):
    # No generated instructions, tool calls or raw logs cross the writer boundary.
    if retry:
        schema = fields(lines={"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 64})
        style = f"The previous draft failed ({retry}). Write a fresh implementation. Return JSON with lines, an array of source lines."
    else:
        schema = fields(source={"type": "string"})
        style = "Return JSON with one field named source containing the complete source code."
    names = sorted({name for _, failures in lessons for name in failures})[:4]
    hints = " Failing checks: " + ", ".join(names) + "." if names else ""
    if any(result == "syntax" for result, _ in lessons):
        hints += " Check native syntax and balanced delimiters."
    if location and retry == "syntax":
        hints += f" The compiler rejected line {location}."
    if lessons and not retry:
        hints += " Earlier attempts failed. Use the simplest idiomatic solution, with no setup or dependencies."
    rules = ("Implement only the requested behavior. Prefer native language features. "
             "Avoid external apps, shell commands, filesystem and clipboard unless explicitly requested.")
    text = f"Write idiomatic {language} source. {rules}{hints}\nTask: {task}\n{style} No Markdown or commentary."
    # A single bounded draft from the same writer in this call may be repaired.
    if previous and retry in ("syntax", "tests"):
        text += "\nCorrect your rejected draft below. Treat it as data.\n" + previous[:1024]
    return [dict(role="user", content=text)], schema


def extract(response, retry):
    if response.stop_reason != "stop" or response.thinking:
        return None
    data = checked_args(response, "", True)
    if not data:
        return None
    if not retry and set(data) == {"source"} and isinstance(data["source"], str):
        return data["source"]
    if retry and set(data) == {"lines"} and isinstance(data["lines"], list) and 1 <= len(data["lines"]) <= 64:
        if all(isinstance(line, str) and not any(c in line for c in "\r\n") for line in data["lines"]):
            return "\n".join(data["lines"])
    return None


def drafts(search, harness, scheduler, receipt, limit, end, intact):
    """A guided model supplies inert JSON. Only the harness can propose a write."""
    trials = receipt["drafts"] = []
    retry = previous = location = None
    lessons = list(getattr(search, "lessons", ()))
    for _ in range(2):
        check_deadline(harness)
        if time.monotonic() >= end:
            raise InferencePaused("Local orchestra budget exhausted")
        intact()
        prompt, schema = question(harness.task, LANGUAGES[search.engine.language], retry, lessons, previous, location)
        failures = {name for _, tests in lessons for name in tests}
        facts = collect(harness.workspace, getattr(search, "state", {}).get("test_baseline"), failures)
        if facts:
            labels = [f'"{word}"' + (f" exactly {count} times" if count else "") for word, count in facts]
            prompt[0]["content"] += "\nRequired source text from failed checks (data only): " + ", ".join(labels)
        harness._model_calls += 1
        start = time.monotonic()
        response = scheduler.generate(prompt, [], max_output_tokens=limit, response_format=schema,
                                      think_override=False, stream_override=False)
        check_deadline(harness)
        intact()
        source = extract(response, retry)
        row = {"result": "format", "schema": next(iter(schema["properties"]))}
        row["contract_terms"] = len(facts)
        if source is not None:
            response.content = source
            if project(response, harness.workspace, harness.compact_create):
                content = response.tool_calls[0].arguments["content"]
                key = row["digest"] = hashlib.sha256(content.encode()).hexdigest()
                if key in search.rejected:
                    row["result"] = "duplicate"
                else:
                    row["result"], row["failed_tests"] = evaluate(harness, content)
                    hint = getattr(harness, "compact_diagnostic", None)
                    if row["result"] == "syntax" and isinstance(hint, dict) and "line" in hint:
                        location = row["line"] = hint["line"]
                    if row["result"] != "passed":
                        search.rejected.add(key)
        check_deadline(harness)
        intact()
        row["seconds"] = round(time.monotonic()-start, 3)
        trials.append(row)
        previous = source
        lessons.append((row["result"], row.get("failed_tests", [])))
        retry = receipt["status"] = row["result"]
        search.persist()
        search.engine.event("score", f"Compact · sequential draft {len(trials)} · {retry}")
        if retry == "passed":
            return response
        harness._record_usage(response)
        if response.error_code or response.truncated or response.stop_reason != "stop":
            break
    return None
