"""Constrain the private greedy writer to a small source-language prefix grammar.

Never synthesize source or termination. Accept only ranked tokens from Metal.
Compilation and the protected project checks remain the authority.
"""
from __future__ import annotations

import ast
import codecs
import hashlib
from pathlib import Path
import json
import re

from modai.models.compact import EOS


def lex(text, language):
    """Hide quoted text and comments and check delimiter order incrementally."""
    quote, escape, comment = "", False, False
    stack, code = [], []
    pairs = {")": "(", "]": "[", "}": "{"}
    marker = {".py": "#", ".swift": "//", ".applescript": "--"}[language]
    for i, char in enumerate(text):
        if char == "\n":
            if quote:
                return None
            comment = False
            code.append(char)
        elif comment:
            continue
        elif quote:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                quote = ""
        elif text.startswith(marker, i):
            if language == ".applescript":
                # A line comment commits the statement even before newline.
                # Reject dead ends now instead of spending the rest of the
                # decode budget generating an explanation inside a comment.
                line = "".join(code).rsplit("\n", 1)[-1]
                if stack or not statement(line, language, False):
                    return None
            comment = True
        elif char == '"' or char == "'" and language == ".py":
            quote = char
            code.append("0")
        else:
            if char in "([{":
                stack.append(char)
            elif char in pairs and (not stack or stack.pop() != pairs[char]):
                return None
            code.append(char)
    return "".join(code), bool(quote or stack or escape)


APPLE = frozenset(("set copy get return if else end repeat exit next try on error tell display "
                   "choose beep delay log say activate open close count run local global property "
                   "use considering ignoring with timeout make read write do launch quit").split())
EXTERNAL = re.compile(r"^[ \t]*(?:open|close|read|write|launch|run|activate|quit|tell|do|use)\b", re.I | re.M)
SWIFT = frozenset(("import let var func struct class actor enum typealias protocol extension "
                   "guard if else for while switch case default return break continue throw "
                   "private public internal static final override init deinit do catch try "
                   "defer await async @main @available").split())


def script_operand(line, partial):
    # Strings are replaced by 0 by the lexer. A bare sequence of prose words
    # after an imperative verb is not an AppleScript file or application value.
    if not line:
        return partial
    first = line.split()[0].casefold()
    if first == "the":
        # The restricted operand grammar cannot extend this article.
        return False
    if first in {"alias", "file", "application", "script", "posix"}:
        return partial or "0" in line
    return (first.startswith(("0", "(", "{")) or
            bool(re.fullmatch(r"[a-zA-Z_][A-Za-z0-9_]*", line)))


def statement(line, language, partial):
    words = line.strip().split()
    if not words:
        return True
    first = words[0]
    pending = partial and not line[-1].isspace()
    if language == ".applescript":
        first = first.lower()
        if "@" in line or re.search(r"[({]\s*[:,]", line):
            return False
        if len(words) == 1 and pending:
            return any(w.startswith(first) for w in APPLE)
        if first not in APPLE:
            return False
        if not partial and line.rstrip().endswith((".", "?", "!", ":", ",")):
            return False
        if first == "use":
            forms = ("applescript version", "framework", "script", "scripting additions")
            tail = " ".join(words[1:]).lower()
            if partial and any(form.startswith(tail) for form in forms):
                return True
            return tail == "scripting additions" or any(tail.startswith(form + " 0") for form in forms[:3])
        if first in {"open", "launch", "close", "run", "read", "write", "quit", "activate"}:
            return (first in {"run", "quit", "activate"} and len(words) == 1
                    or script_operand(" ".join(words[1:]), partial))
        if first == "if":
            # Strings and comments were masked by lex. Reject prose punctuation
            # before 'then' while allowing lists and function arguments.
            condition, *rest = re.split(r"\bthen\b", line, maxsplit=1, flags=re.I)
            depth = 0
            for char in condition:
                if char in "([{":
                    depth += 1
                elif char in ")]}":
                    depth -= 1
                elif char in ",!?" and not depth:
                    return False
            return len(condition.split()) <= 24 and (partial or bool(rest) and len(condition.split()) > 1)
        if first == "set":
            if len(words) > 1 and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", words[1]):
                return False
            if len(words) == 3 and pending:
                return "to".startswith(words[2].lower())
            return (partial and len(words) < 3 or len(words) >= 3 and words[2].lower() == "to"
                    and (partial or len(words) > 3))
        if first == "display":
            if len(words) < 2:
                return partial
            kinds = ("dialog", "alert", "notification")
            if len(words) == 2 and pending:
                return any(w.startswith(words[1].lower()) for w in kinds)
            return words[1].lower() in kinds and (partial or len(words) > 2)
        return True
    if language == ".swift" and first not in SWIFT:
        return bool(len(words) == 1 and pending or re.search(r"[.(){}:=\[\]#]", line))
    return True


def viable(text, language, *, final=False, fenced=False):
    if len(text) > 4096 or any(x in text for x in ("\0", "<|", "<think", "<tool_call")):
        return False
    if re.search(r"\n[ \t]*\n[ \t]*\n", text) or re.search(r"[ \t]{17}", text):
        return False
    if fenced:
        # The opening marker is part of the model input. Require a real close.
        close = re.search(r"(?m)^[ \t]*`{1,3}[ \t]*\n?\Z", text)
        if final and (not close or close[0].strip() != "```"):
            return False
        if close:
            text = text[:close.start()]
            # Even the first closing backtick commits the previous lines.
            final = True
    if "`" in text:
        return False
    scanned = lex(text, language)
    if scanned is None:
        return False
    code, open_delimiter = scanned
    if language == ".applescript":
        for line in text.split("\n")[:-1]:
            prior = lex(line, language)
            if prior is None or prior[1]:
                return False
    if final and (not code.strip() or open_delimiter):
        return False
    lines = code.split("\n")
    if language == ".py":
        # A partial Python expression can be valid after another token.
        complete = text if final else text.rpartition("\n")[0]
        if not final and (open_delimiter or complete.rstrip().endswith(":")):
            return True
        try:
            ast.parse(complete)
        except (SyntaxError, ValueError, RecursionError):
            return False
        return True
    return all(statement(line, language, not final and i == len(lines)-1) for i, line in enumerate(lines))


def byte_map():
    visible = set(range(33, 127)) | set(range(161, 173)) | set(range(174, 256))
    table = {chr(n): n for n in visible}
    for index, n in enumerate(sorted(set(range(256)) - visible)):
        table[chr(256 + index)] = n
    return table


class Guide:
    progress = None

    def __init__(self, pack, language):
        vocab = json.loads((pack / "vocab.json").read_bytes())
        if len(vocab) != 248320 or set(vocab.values()) != set(range(248320)):
            raise ValueError("Ranked decoding requires the Qwen4 vocabulary")
        self.tokens = [""] * len(vocab)
        for token, index in vocab.items():
            self.tokens[index] = token
        self.version = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        self.table = byte_map()
        self.language = language

    def token(self, index):
        if not 0 <= index < 248044:
            raise ValueError("Unexpected control token")
        return bytes(self.table[c] for c in self.tokens[index])

    def reset(self, prefix, fenced, *, concise=False):
        if self.progress:
            self.progress.reset(prefix)
        self.fenced = fenced
        self.concise = concise
        self.raw = b"".join(self.token(i) for i in prefix)
        self.steps = self.changed = self.depth = 0

    def choose(self, ranked):
        self.steps += 1
        partial = None
        at_start = not self.raw.rsplit(b"\n", 1)[-1].strip()
        for rank, index in enumerate(ranked):
            final = index in EOS
            try:
                value = self.raw if final else self.raw + self.token(index)
                text, _ = codecs.utf_8_decode(value, "strict", final)
            except (KeyError, ValueError):
                continue
            if not viable(text, self.language, final=final, fenced=self.fenced):
                continue
            # Diversify the short candidate with a self-contained subset.
            # Do not spend all attempts on app, shell or file commands.
            if self.concise and self.language == ".applescript":
                if EXTERNAL.search(text):
                    continue
            if at_start and not final:
                line = text.rsplit("\n", 1)[-1].strip().lower()
                # Prefer a complete keyword to a likely dead-end prefix such as
                # the English pronoun I. Preserve subwords when no whole word exists.
                if not line or (self.language == ".applescript" and line.isalpha() and line not in APPLE):
                    if partial is None and line:
                        partial = rank, value
                    continue
            break
        else:
            if partial is None:
                return -1
            rank, value = partial
        if self.progress and ranked[rank] not in EOS:
            visible = value.decode("utf-8", errors="ignore")
            if self.progress.observe(ranked[rank], visible):
                return -1
        self.raw = value
        self.changed += int(rank > 0)
        self.depth = max(self.depth, rank)
        return rank

    def stats(self):
        return dict(steps=self.steps, changed=self.changed, deepest_rank=self.depth)
