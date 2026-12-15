"""Read-only review of a small, verified text patch and validation of Studio input."""
import hashlib
import os
import re

from modai.security import redact, sensitive_path
from providers import contains_obvious_secret


def instruction(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 1000
            or not value.strip() or not value.replace("\n", " ").isprintable()
            or contains_obvious_secret(value) or redact(value) != value):
        raise ValueError("Enter a short instruction without secrets")
    return value.strip()


def preview(folder, root, state, row):
    if row["evidence"]["outcome"] != "Verified patch":
        raise ValueError
    limit = 128 * 1024
    with os.fdopen(os.open(folder / "changes.patch", os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != state["delivery"]["sha256"]:
        raise ValueError
    text = raw.decode("utf-8")
    if (not text.startswith("diff --git ") or "\0" in text or "GIT binary patch" in text
            or "Binary files " in text or contains_obvious_secret(text) or redact(text) != text
            or any(not c.isprintable() and c not in "\n\r\t" for c in text)):
        raise ValueError
    # Only plain unified diffs of files from the bounded public session summary.
    files = set(row["files"])
    current = None
    hunks = 0
    for line in text.splitlines():
        if line.startswith("diff --git "):
            match = re.fullmatch(r"diff --git a/([\w./-]+) b/\1", line)
            if not match or match[1] not in files or sensitive_path(root / match[1], root, "strict"):
                raise ValueError
            current = match[1]
        elif line.startswith(("--- ", "+++ ")):
            if line[4:] not in ("/dev/null", ("a/" if line.startswith("---") else "b/") + current):
                raise ValueError
        elif line.startswith(("rename ", "copy ", "similarity ", "dissimilarity ")):
            raise ValueError
        elif line.startswith("@@ "):
            hunks += 1
    if not hunks:
        raise ValueError
    return text
