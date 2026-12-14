"""Disposable, bounded tool rehearsal. No model text is evaluated as Python."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from modai.core.expression_repair import validated
from modai.models.base import ModelResponse
from modai.models.ollama import ToolCompatibilityError
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy

STAGES = ("read", "edit", "verify", "recover")
FILE = "count.py"
START = "def next_count(n):\n    return n\n"
STRING = {"type": "string"}


def fields(**properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def checked_args(response, name, structured):
    if response.truncated or response.error_code:
        return None
    if structured:
        if response.tool_calls or len(response.content) > 1024:
            return None
        try:
            args = json.loads(response.content, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            return None
        return args if isinstance(args, dict) else None
    if len(response.tool_calls) != 1 or response.content.strip():
        return None
    call = response.tool_calls[0]
    if (
        call.name == name
        and not call.argument_error
        and isinstance(call.arguments, dict)
    ):
        return call.arguments
    return None


def edit_schema():
    return fields(
        path=STRING,
        edits={
            "type": "array",
            "minItems": 1,
            "maxItems": 1,
            "items": fields(old=STRING, new=STRING),
        },
    )


def expression(text, cases):
    if not isinstance(text, str) or not text.startswith("return "):
        return None
    response = ModelResponse(content=json.dumps({"expression": text[7:]}))
    return validated(
        response, ["n"], [{"args": [n], "expected": want} for n, want in cases]
    )


def rehearsal(runtime, *, structured_only=False, stages=None):
    """Run actual reads/edits, with a deterministic failing check between edits."""
    if stages is None:
        stages = {}
    with tempfile.TemporaryDirectory(prefix="modai-calibration-") as directory:
        root = Path(directory).resolve()
        source = root / FILE
        source.write_text(START, encoding="utf-8")
        tools = CodingTools(
            root, ToolPolicy(Capabilities(write=True, test=False)), root / "logs"
        )

        def ask(stage, name, schema, prompt, accept):
            start = time.monotonic()
            result = stages[stage] = {"pass": False, "attempts": 0}
            for structured in [True] if structured_only else [False, True]:
                result["attempts"] += 1
                payload = {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": f"Project {name}",
                        "parameters": schema,
                    },
                }
                instruction = (
                    f"Return ONLY a JSON object with the arguments of {name}. "
                    f"Schema: {json.dumps(schema)}"
                    if structured
                    else f"Call {name} exactly once. No prose or Markdown."
                )
                try:
                    response = runtime.generate(
                        [{"role": "user", "content": prompt + "\n" + instruction}],
                        [] if structured else [payload],
                        response_format=schema if structured else None,
                        stream_override=False,
                        think_override=False,
                        max_output_tokens=128,
                    )
                except ToolCompatibilityError:
                    continue
                args = checked_args(response, name, structured)
                if args is not None and accept(args):
                    result.update(
                        {"pass": True, "mode": "structured" if structured else "tool"}
                    )
                    break
            result["seconds"] = round(time.monotonic() - start, 3)
            return result["pass"]

        if not ask(
            "read",
            "read",
            fields(path=STRING),
            f"Read the implementation in {FILE}.",
            lambda a: a == {"path": FILE},
        ):
            return stages
        snippet = tools.read(FILE)["content"]
        first = [(n, n + 1) for n in (-3, 0, 1, 4, 17)]
        final = [(n, max(0, n + 1)) for n in (-19, -3, -1, 0, 1, 4, 17)]

        def edit(args, old, cases):
            edits = args.get("edits")
            if (
                set(args) != {"path", "edits"}
                or args["path"] != FILE
                or not isinstance(edits, list)
                or len(edits) != 1
                or not isinstance(edits[0], dict)
                or set(edits[0]) != {"old", "new"}
                or edits[0]["old"] != old
            ):
                return False
            code = expression(edits[0]["new"], cases)
            if not code:
                return False
            tools.edit(FILE, [{"old": old, "new": "return " + code}])
            return source.read_text(encoding="utf-8") == START.replace(
                "return n", "return " + code
            )

        prompt = (
            f"Edit {FILE} to return n plus one for every signed integer. Use one exact edit "
            f"old='return n', new='return <expression>'. No indentation.\n{snippet}"
        )
        if not ask(
            "edit", "edit", edit_schema(), prompt, lambda a: edit(a, "return n", first)
        ):
            return stages
        if not ask(
            "verify",
            "verify",
            fields(),
            "Run the test checks with verify and no arguments.",
            lambda a: a == {},
        ):
            return stages
        old = source.read_text(encoding="utf-8").splitlines()[1].strip()
        if not expression(old, first) or expression(old, final):
            stages["verify"]["pass"] = False
            return stages
        prompt = (
            f"Test failed in {FILE}. next_count(-3) returned -2, expected 0. "
            "New requirement: add one and clamp the result at zero from below. "
            "Keep next_count(4) == 5. Use max and +. One edit without indentation. "
            f"Use old={old!r}, new='return <expression>'.\n"
            + tools.read(FILE)["content"]
        )
        ask("recover", "edit", edit_schema(), prompt, lambda a: edit(a, old, final))
    return stages


def writer_ready(stages):
    return isinstance(stages, dict) and set(stages) == set(STAGES) and all(
        isinstance(stages.get(key), dict)
        and stages[key].get("pass") is True
        and stages[key].get("mode") in ("tool", "structured")
        for key in STAGES
    )
