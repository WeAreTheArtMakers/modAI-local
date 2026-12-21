"""Closed, composable text operations shared by the Python and Swift CLI backends."""
from __future__ import annotations

import re


STAGES = ("input", "unit", "transform", "reduce")
MENUS = (("argument", "stdin"), ("word", "line", "integer"), ("keep", "sort", "unique"),
         ("first", "last", "count", "minimum", "maximum"))


def requirements(task):
    """Use explicit English operation words only to constrain *retries*."""
    words = set(re.findall(r"[a-z]+", task.lower()))
    aliases = {"argument": {"argv"}, "stdin": {"stdin"}, "integer": {"int", "ints"},
               "sort": {"sorted"}, "unique": {"distinct"}, "minimum": {"min", "smallest"},
               "maximum": {"max", "largest"}}
    return [{op for op in menu if words.intersection({op, op + "s"} | aliases.get(op, set()))}
            for menu in MENUS]


def python_lines(origin, unit, transform, reduce):
    read = {"argument": "sys.argv[1:]", "stdin": "sys.stdin"}
    lines = ["import sys", "", f"rows = {read[origin]}"]
    if unit == "line":
        lines.append(r'values = [row.rstrip("\r\n") for row in rows]')
    else:
        lines.append("values = [token for row in rows for token in row.split()]")
        if unit == "integer":
            lines += ["numbers = []", "for token in values:", "    try:",
                      "        numbers.append(int(token))", "    except ValueError:", "        continue",
                      "values = numbers"]
    if transform == "sort":
        lines.append("values.sort()")
    elif transform == "unique":
        lines.append("values = list(dict.fromkeys(values))")
    expression = {"first": 'values[0] if values else ""', "last": 'values[-1] if values else ""',
                  "count": "len(values)", "minimum": 'min(values, default="")',
                  "maximum": 'max(values, default="")'}
    return lines + [f"print({expression[reduce]})"]


def swift_lines(origin, unit, transform, reduce):
    read = {"argument": "CommandLine.arguments.dropFirst()",
            "stdin": "AnySequence<String> { AnyIterator { readLine() } }"}
    lines = [f"let rows = {read[origin]}"]
    parts = {"line": "Array(rows)", "word": "rows.flatMap { $0.split(whereSeparator: { $0.isWhitespace }).map(String.init) }",
             "integer": "rows.flatMap { $0.split(whereSeparator: { $0.isWhitespace }).compactMap { Int($0) } }"}
    lines.append("let items = " + parts[unit])
    if transform == "unique":
        lines.append("var seen = Set<" + ("Int" if unit == "integer" else "String") + ">()")
    suffix = {"keep": "", "sort": ".sorted()", "unique": ".filter { seen.insert($0).inserted }"}
    lines.append("let values = items" + suffix[transform])
    if reduce == "count":
        return lines + ["print(values.count)"]
    operation = {"first": "first", "last": "last", "minimum": "min()", "maximum": "max()"}
    return lines + [f'print(values.{operation[reduce]}.map {{ String($0) }} ?? "")']


def render(choices, language):
    if len(choices) != len(MENUS) or any(op not in menu for op, menu in zip(choices, MENUS)):
        raise ValueError("Unknown CLI operation")
    renderer = {".py": python_lines, ".swift": swift_lines}.get(language)
    if not renderer:
        raise ValueError("Unknown CLI backend")
    return "\n".join(renderer(*choices)) + "\n"
