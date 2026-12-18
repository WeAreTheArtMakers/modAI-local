"""Offline documentation packs: answer Python and JavaScript API questions from local reference text.

A 1.5B model told us a tuple "can only contain elements of the same type". The interpreter itself knows
better: `pydoc` ships the documentation of every built-in and standard-library object. JavaScript and
DOM APIs are documented in TypeScript's lib.*.d.ts files, which editors such as VS Code bundle locally.
When a question names such an API, the matching text goes to the model as its source and the answer
names it, with no internet and no guessing about what the API does.
"""
from __future__ import annotations

import inspect
import json
import os
import pydoc
import re
import sys
from dataclasses import dataclass
from pathlib import Path

PER_ENTRY = 1500
MAX_ENTRIES = 3

_PY_CONTEXT = re.compile(r"\bpython\w*|\bpy\b|\.py\b", re.I)
_JS_CONTEXT = re.compile(r"\bjava\s*script\w*|\bjs\b|\bdom\b|\bnode(?:\.js)?\b|\btypescript\b|\.js\b|\bbrowser\b|"
                         r"\btarayıcı\w*", re.I)
_DOTTED = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+)\b")
_WORD = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")
# Everyday words for Python's built-in types, in English and Turkish.
_PY_WORDS = {"tuple": "tuple", "tuples": "tuple", "demet": "tuple", "list": "list", "lists": "list", "liste": "list",
             "listeler": "list", "dict": "dict", "dictionary": "dict", "sözlük": "dict", "set": "set", "küme": "set",
             "frozenset": "frozenset", "str": "str", "string": "str", "int": "int", "float": "float",
             "bytes": "bytes", "range": "range", "enumerate": "enumerate", "zip": "zip", "sorted": "sorted",
             "len": "len", "print": "print", "open": "open", "isinstance": "isinstance", "map": "map",
             "filter": "filter", "lambda": None}


@dataclass
class Entry:
    name: str
    text: str
    source: str  # shown to the user: where the text came from

    def excerpt(self):
        return self.text[:PER_ENTRY] + (" …" if len(self.text) > PER_ENTRY else "")


# ------------------------------------------------------------------ Python
def python_entry(name):
    try:
        target = pydoc.locate(name)
    except Exception:
        return None
    if target is None or inspect.ismodule(target) and "." not in name and name not in sys.stdlib_module_names:
        return None
    text = inspect.getdoc(target) or ""
    if len(text) < 20:
        return None
    version = ".".join(map(str, sys.version_info[:2]))
    return Entry(name, text, f"Python {version} documentation (pydoc) · {name}")


def python_entries(question):
    if not _PY_CONTEXT.search(question) and not re.search(r"\b(?:os|sys|json|re|pathlib|math|random|datetime)\.", question):
        return []
    names = [match.group(1) for match in _DOTTED.finditer(question)]
    for word in re.findall(r"[^\W\d]+", question.casefold()):
        if _PY_WORDS.get(word):
            names.append(_PY_WORDS[word])
    found = []
    for name in dict.fromkeys(names):
        entry = python_entry(name)
        if entry and all(item.name != entry.name for item in found):
            found.append(entry)
    return found[:MAX_ENTRIES]


# ------------------------------------------------------------------ JavaScript (TypeScript lib files)
TS_LIB_CANDIDATES = [
    "/Applications/Visual Studio Code.app/Contents/Resources/app/extensions/node_modules/typescript/lib",
    "/Applications/Cursor.app/Contents/Resources/app/extensions/node_modules/typescript/lib",
    "/usr/local/lib/node_modules/typescript/lib",
    "/opt/homebrew/lib/node_modules/typescript/lib",
    str(Path.home() / ".npm-global/lib/node_modules/typescript/lib"),
]
_INTERFACE = re.compile(r"^(?:declare\s+)?interface\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_DECLARE = re.compile(r"^declare\s+(?:var|function|const)\s+([A-Za-z_][A-Za-z0-9_]*)")
_MEMBER = re.compile(r"^\s*(?:readonly\s+)?([A-Za-z_][A-Za-z0-9_]*)\??\s*(?:<[^>]*>)?\s*[(:]")


def ts_lib():
    for candidate in [os.environ.get("MODAI_TS_LIB", ""), *TS_LIB_CANDIDATES]:
        if candidate and (Path(candidate) / "lib.es5.d.ts").is_file():
            return Path(candidate)
    return None


_COMMON = ["Array", "String", "Object", "Promise", "Number", "Math", "JSON", "Document", "Element", "HTMLElement",
           "EventTarget", "Window", "Storage", "Node", "ParentNode", "Map", "Set"]


def _rank(owner):
    return _COMMON.index(owner) if owner in _COMMON else len(_COMMON)


def _clean_doc(block):
    lines = [line.strip().lstrip("*").strip() for line in block.splitlines()]
    lines = [re.sub(r"\*\*`?([^*`]+)`?\*\*", r"\1", line) for line in lines
             if line and not line.startswith("/") and not line.startswith("[MDN Reference]")]
    return "\n".join(lines).strip()


def build_js_index(folder):
    """{name: text} from JSDoc comments in lib.es*.d.ts and lib.dom.d.ts."""
    index = {}
    files = sorted(Path(folder).glob("lib.es*.d.ts")) + [Path(folder) / "lib.dom.d.ts"]
    for path in files:
        if not path.is_file():
            continue
        owner, doc = None, None
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            if stripped.startswith("/**"):
                block = [stripped]
                while "*/" not in lines[i] and i + 1 < len(lines):
                    i += 1
                    block.append(lines[i].strip())
                doc = _clean_doc("\n".join(block).replace("/**", "").replace("*/", ""))
                i += 1
                continue
            interface = _INTERFACE.match(stripped)
            if interface:
                owner = interface.group(1).removesuffix("Constructor")
                if doc:
                    index.setdefault(owner, doc)
            elif stripped.startswith("}") and not line.startswith(" "):
                owner = None
            else:
                declared = _DECLARE.match(stripped)
                member = _MEMBER.match(line) if owner and line.startswith(" ") else None
                if declared and doc:
                    index.setdefault(declared.group(1), doc)
                elif member and doc:
                    name = member.group(1)
                    index.setdefault(f"{owner}.{name}", doc)
                    index.setdefault(f"{owner}.prototype.{name}", doc)
                    # A bare method name points to its most common owner: "map" means Array.map, not BigInt64Array.map.
                    current = index.get(f"*.{name}", "")
                    if not current or _rank(owner) < _rank(current.split(".")[0]):
                        index[f"*.{name}"] = f"{owner}.{name}"
            if stripped and not stripped.startswith(("/**", "*", "//")):
                doc = None
            i += 1
    return index


_JS_CACHE: dict = {}


def js_index(cache_dir=None):
    folder = ts_lib()
    if folder is None:
        return {}, None
    version = "?"
    try:
        version = json.loads((folder.parent / "package.json").read_text(encoding="utf-8")).get("version", "?")
    except (OSError, ValueError):
        pass
    key = str(folder)
    if key in _JS_CACHE:
        return _JS_CACHE[key], version
    cache = Path(cache_dir) / f"typescript-{version}.json" if cache_dir else None
    if cache and cache.is_file():
        try:
            index = json.loads(cache.read_text(encoding="utf-8"))
            _JS_CACHE[key] = index
            return index, version
        except ValueError:
            pass
    index = build_js_index(folder)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(index), encoding="utf-8")
    _JS_CACHE[key] = index
    return index, version


def js_entries(question, cache_dir=None):
    dotted = [match.group(1) for match in _DOTTED.finditer(question)]
    if not _JS_CONTEXT.search(question) and not any(re.match(r"(?:JSON|Array|Promise|Object|Math|String|Number|"
                                                             r"document|window|localStorage)\.", name)
                                                    for name in dotted):
        return []
    index, version = js_index(cache_dir)
    if not index:
        return []
    names = []
    for name in dotted:
        if name.count(".") > 2:
            continue
        head, _, tail = name.partition(".")
        head = {"document": "Document", "window": "Window", "localStorage": "Storage",
                "sessionStorage": "Storage", "console": "Console"}.get(head, head)
        if f"{head}.{tail}" in index:
            names.append(f"{head}.{tail}")
    for word in ([] if names else _WORD.findall(question)):  # a named API wins over loose words
        if f"*.{word}" in index and len(word) >= 4 and not word.islower() or f"*.{word}" in index and word in (
                "map", "filter", "reduce", "forEach", "find", "includes", "slice", "splice", "push", "join", "split"):
            names.append(index[f"*.{word}"])
    found = []
    for name in dict.fromkeys(names):
        text = index.get(name)
        if text and all(item.name != name for item in found):
            found.append(Entry(name, text, f"TypeScript {version} library reference · {name}"))
    return found[:MAX_ENTRIES]


def lookup(question, cache_dir=None):
    """Local documentation entries for the APIs a question names, Python first."""
    return (python_entries(question) or js_entries(question, cache_dir))[:MAX_ENTRIES]
