"""Compare how two pieces of JavaScript reach their result, not how they are written.

Names, numbers, texts, comments and layout are ignored. Operators, control flow and the called methods stay.
This is a hint, not a proof: two texts can differ and still use one idea."""
import json
import re
from collections import Counter

TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|(?P<text>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)"""
                   r"""|(?P<number>(?:\d[\d_]*\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)|(?P<name>[A-Za-z_$][\w$]*)"""
                   r"""|(?P<sign>=>|\*\*|&&|\|\||\?\?|[=!]==?|[<>]=?|[-+*/%]=?|\+\+|--|[?:.,;(){}\[\]!&|^~])""", re.S)
WORDS = {"if", "else", "for", "while", "do", "switch", "case", "return", "break", "continue", "throw", "try", "catch", "new", "await", "yield",
         "of", "in", "typeof"}
GLOBALS = {"Math", "Date", "JSON", "Array", "Object", "Map", "Set", "Promise", "Number", "String", "RegExp", "Intl", "Path2D", "setTimeout",
           "setInterval", "requestAnimationFrame", "localStorage", "structuredClone", "parseInt", "parseFloat"}
QUIET = {"let", "const", "var", "function", "async"}
# From 60 recorded answers: repeats of one method scored 0.82 to 1, other methods 0.22 to 0.64.
SAME, OTHER = 0.8, 0.65


def shape(code):
    """The tokens that carry the method."""
    out, before = [], ""
    for m in TOKEN.finditer(code):
        kind, value = m.lastgroup, m[0]
        if kind is None:
            continue
        if kind == "name":
            if value in QUIET:
                continue
            if before == "." or value in WORDS or value in GLOBALS:
                token = value
            else:
                token = "v"
        elif kind == "sign":
            token = value
        else:
            token = kind[0]
        before = value
        if token not in (";", ",", "(", ")", "{", "}"):
            out.append(token)
    return out


def called(code):
    """Names of the methods that the code calls, like arc or sort."""
    bare = re.sub(r"//[^\n]*|/\*.*?\*/", "", code, flags=re.S)
    return Counter(re.findall(r"\.\s*([A-Za-z_$][\w$]*)\s*\(", bare)) + Counter(
        w for w in re.findall(r"\b(for|while|switch|new \w+)\b", bare))


def likeness(one, two):
    """0 to 1. The mean of equal token groups and of equal calls."""
    def share(a, b):
        both = sum((a | b).values())
        return sum((a & b).values()) / both if both else 1.0
    a, b = shape(one), shape(two)
    grams = [Counter(zip(t, t[1:], t[2:])) for t in (a, b)]
    return round((share(*grams) + share(called(one), called(two))) / 2, 3)


def verdict(value):
    return None if value is None else "same" if value >= SAME else "new" if value <= OTHER else "unclear"


def closest(changed, failed):
    """Compare the changed functions with each earlier failed version. None without an earlier version of them."""
    values = []
    for version in failed:
        names = [n for n in changed if n in version]
        if names:
            values.append(likeness("\n".join(changed[n] for n in names), "\n".join(version[n] for n in names)))
    return max(values, default=None)


def summary(root):
    """Count the logged repairs under memory/web. A log line that cannot be read is skipped."""
    rows = []
    for file in sorted(root.glob("*/repairs.jsonl")):
        for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                row = json.loads(line)
                rows.append((row["kind"], row["method"], bool(row["solved"]), row["after"] > row["before"], file.parent.name))
            except (ValueError, KeyError, TypeError):
                continue
    result = {}
    for kind in ("repair", "renewal"):
        mine = [r for r in rows if r[0] == kind]
        result[kind] = dict(count=len(mine), solved=sum(r[2] for r in mine), further=sum(not r[2] and r[3] for r in mine),
                            **{m: sum(r[1] == m for r in mine) for m in ("same", "new", "unclear")},
                            switched=sum(r[2] and r[1] == "new" for r in mine), pages=len({r[4] for r in mine}))
    return result
