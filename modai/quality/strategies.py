"""Interleave distinct changes before retrying the same edit pattern."""

import os
import re
from collections import Counter


def family(before, after):
    before = before.strip()
    after = after.strip()
    prefix = len(os.path.commonprefix([before, after]))
    a, b = before[prefix:], after[prefix:]
    suffix = len(os.path.commonprefix([a[::-1], b[::-1]]))
    if suffix:
        a, b = a[:-suffix], b[:-suffix]
    delta = (a + " " + b).strip()
    if "[" in delta and ":" in delta:
        return "slice"
    if "(" in delta:
        return "call"
    if re.fullmatch(r"[-+\d\s.]+", delta) and any(s.isdigit() for s in delta):
        return "boundary"
    if re.search(r"\b(?:not|is)\b|[!=<>]", delta):
        return "condition"
    if re.fullmatch(r"[+*/% -]+", delta):
        return "arithmetic"
    return "structure"


def diversify(items, label, penalty=None):
    counts = Counter()
    ranked = []
    for position, item in enumerate(items):
        kind = label(item)
        ranked.append((counts[kind] + (penalty or {}).get(kind, 0), position, item))
        counts[kind] += 1
    return [item for _, _, item in sorted(ranked)]
