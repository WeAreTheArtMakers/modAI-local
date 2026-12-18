"""Which installed local model suits the conversation now, and whether it fits in memory.

A coder model of 1.5B parameters writes code well enough and Turkish prose
poorly; a general model of similar size does the opposite. MODAI knows what
kind of request it just answered, which models are installed, how large they
are and how much memory is free. It suggests a better model in one line, with
the exact command, only when the difference is clear and the model fits after
the current one is unloaded. It never switches or loads a model by itself.
"""
from __future__ import annotations

import re

_CODER = re.compile(r"cod(?:er|e\b|estral|ellama)|devstral|starcoder|granite[\w.-]*code", re.I)
_NOT_CHAT = re.compile(r"embed|rerank|whisper|\bclip\b|tts|ocr", re.I)
# Models whose names say their safety training was removed are never suggested; the user may still pick one.
_MODIFIED = re.compile(r"abliterat|uncen[sc]or|heretic|jailbr", re.I)  # "Uncencored" is a real model name


def modified(model):
    return bool(_MODIFIED.search(model))


def chat_model(model):
    return not _NOT_CHAT.search(model)
_PARAMS = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)b(?![a-z])", re.I)
BYTES_PER_BILLION = 0.6e9  # a 4-bit quantised model, when the name gives no size
CLEAR_GAIN = 1.5  # suggest only a clearly better fit


def coder(model):
    return bool(_CODER.search(model))


def billions(model, size_bytes=None, params=None):
    """Billions of parameters: LM Studio's figure ("9B"; "512x1.4B" counts the active 1.4B), the model id
    ("qwen2.5-coder-1.5b" → 1.5, "gemma-4-e2b" → 2), or else its size on disk."""
    found = [float(value) for value in _PARAMS.findall(str(params or "").rsplit("x", 1)[-1])]
    found = found or [float(value) for value in _PARAMS.findall(model.rsplit("/", 1)[-1].rsplit(":", 1)[-1])]
    if found:
        return max(found)
    return size_bytes / BYTES_PER_BILLION if size_bytes else None


def score(model, size_bytes, purpose, params=None):
    """Bigger is better; a coder is worth half in conversation and half again in code."""
    size = billions(model, size_bytes, params)
    if size is None:
        return None
    if purpose == "code":
        return size * (1.5 if coder(model) else 1.0)
    return size * (0.5 if coder(model) else 1.0)


def advise(rows, active, purpose, free_bytes):
    """{"model", "size", "room", "tight"} for a clearly better installed model that fits, or None.

    rows: the LM Studio catalog ({"model", "loaded", "size_bytes"}). The room counts free memory
    plus what the loaded models hold, since switching offers to unload them first.
    """
    if free_bytes is None:
        return None
    known = {row["model"]: row for row in rows}
    current = score(active, known.get(active, {}).get("size_bytes"), purpose, known.get(active, {}).get("params"))
    if current is None:
        return None
    room = free_bytes + sum(row.get("size_bytes") or 0 for row in rows if row.get("loaded"))
    best = None
    for row in rows:
        name, size = row["model"], row.get("size_bytes") or 0
        if name == active or not size or _NOT_CHAT.search(name) or _MODIFIED.search(name) or size > room:
            continue
        value = score(name, size, purpose, row.get("params"))
        if value is not None and value >= current * CLEAR_GAIN and (best is None or value > best[0]):
            best = (value, name, size)
    if best is None:
        return None
    return {"model": best[1], "size": best[2], "room": room, "tight": best[2] * 1.3 > room}
