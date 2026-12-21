"""Bounded evidence for a dead-end prefix. Never persist text or token IDs."""
from __future__ import annotations

import hashlib
import re

WORDS = re.compile(r"[^\W\d_]{2,}", re.UNICODE)
# An unquoted prose heading can precede a quoted copy of the request.
# Do not search arbitrary strings, comments or valid variable assignments.
REQUEST_HEADING = re.compile(
    r"""^\s*(?:the\s*)?user(?:['’]s\s*|\s+)(?:request|task|prompt|question)\s*:\s*"(.+)$""",
    re.IGNORECASE,
)
STOPS = frozenset({"echo", "cycle", "prose", "known_failure"})


def phrase_windows(words, size=7):
    return {tuple(words[i:i+size]) for i in range(len(words)-size+1)}


def fingerprint(ids):
    return hashlib.sha256(",".join(map(str, ids)).encode("ascii")).hexdigest()


class Progress:
    """Only reject a candidate. Never invent tokens, modify output or waive a test."""

    def __init__(self, task, language, known):
        self.language = language
        self.phrases = phrase_windows(WORDS.findall(task.casefold()))
        self.known = known
        self.stop = None
        self.signature = None

    def reset(self, prefix):
        self.ids = list(prefix)

    def observe(self, token, text):
        from .grammar import lex
        self.ids.append(token)
        ids = self.ids
        if len(ids) >= 8 and fingerprint(ids[-8:]) in self.known:
            self.stop = "known_failure"
        # Catch a short loop before the next checkpoint. Avoid very short
        # motifs such as two adjacent braces or repeated indentation.
        elif any(ids[-width:] * times == ids[-width*times:]
                 for width in range(1, min(32, len(ids)//3)+1)
                 for times in [max(3, (10 + width - 1)//width)] if width*times <= len(ids)):
            self.stop = "cycle"
        elif len(ids) >= 7:
            # Ignore comments and quoted user-facing strings during echo detection.
            parsed = lex(text, self.language)
            code = parsed[0] if parsed else ""
            line = code.rsplit("\n", 1)[-1]
            words = WORDS.findall(line.casefold())
            heading = REQUEST_HEADING.match(text.rsplit("\n", 1)[-1]) if self.language == ".swift" else None
            if heading and phrase_windows(WORDS.findall(heading[1].casefold())) & self.phrases:
                self.stop = "echo"
            elif len(words) >= 7 and tuple(words[-7:]) in self.phrases:
                self.stop = "echo"
            elif (self.language == ".applescript" and len(words) >= 10
                  and re.fullmatch(r"[\w\s]+", line)
                  and words[0] in {"if", "tell", "use", "open", "run"}
                  and not {"then", "end", "of", "with", "application"}.intersection(words)):
                self.stop = "prose"
        if self.stop and len(ids) >= 8:
            self.signature = fingerprint(ids[-8:])
        return self.stop
