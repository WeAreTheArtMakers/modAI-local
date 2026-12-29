"""Keep the complete lines of a file write that was cut off at the output limit.

A local model needs four to five minutes for 2,048 tokens. Two answers of that size were thrown away and the run ended
with an empty folder. Only a file that does not exist yet, or one this run created, is written this way.
"""
from __future__ import annotations

import json
import re

from modai.models.base import ModelResponse, ToolCall

MIN_CHARS = 400


def partial(raw):
    """(path, complete lines) of cut write arguments, or None. The path must be complete."""
    path = re.search(r'"path"\s*:\s*("(?:[^"\\]|\\.)*")', raw)
    start = re.search(r'"content"\s*:\s*"', raw)
    if not path or not start or path.end() > start.start():
        return None  # with the content first, a later "path" may be part of the text
    text = raw[start.end():]
    if re.search(r'(?<!\\)(?:\\\\)*"', text):
        return None  # the text is complete: something else is wrong with this call
    for cut in range(8):  # an escape such as \u00e7 may be cut in the middle
        try:
            content = json.loads('"' + (text[:-cut] if cut else text) + '"', strict=False)
            break
        except ValueError:
            continue
    else:
        return None
    content = content[:content.rfind("\n") + 1]
    return (json.loads(path[1]), content) if len(content) >= MIN_CHARS else None


def keep(response, schemas, tools):
    """A normal write or append of the complete lines, or None. Nothing is executed here."""
    if not response.truncated or len(response.tool_calls) != 1:
        return None
    call = response.tool_calls[0]
    if call.name not in {"write", "append"} or not call.raw:
        return None
    if call.name not in {s["function"]["name"] for s in schemas} or not (found := partial(call.raw)):
        return None
    name, content = found
    try:
        target = tools._path(name)
    except (OSError, ValueError, PermissionError):
        return None
    if target.exists() and tools.originals.get(tools._relative(target), b"") is not None:
        return None  # the user's own file
    if call.name == "append" and not target.is_file():
        return None
    return ModelResponse(content=response.content, usage=response.usage, tool_calls=[
        ToolCall(call.id, call.name, {"path": name, "content": content})])


def note(path, content):
    last = content.rstrip("\n").rpartition("\n")[2].strip()[:160]
    return (f"The answer reached the output limit. The complete lines were saved in {path}; the file is not finished. "
            f"The last saved line is: {last}\nContinue with append, starting with the next line. Do not write the file again.")
