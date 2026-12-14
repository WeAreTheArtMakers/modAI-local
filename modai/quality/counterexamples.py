"""Vary resource bounds on existing read-only calls inside disposable pytest processes."""
from __future__ import annotations

import ast
from copy import copy
from pathlib import Path
import re
import tempfile

METHODS = {"exact_width": "read", "partial_row": "read", "search_rows": "grep"}
ERRORS = {"exact_width": "ExactWidthError", "partial_row": "PartialRowError", "search_rows": "SearchLimitError"}


def sites(fn, args):
    """Only a dynamic replay can confirm a suspected boundary."""
    if fn.name == "read" and {"start_line", "end_line"} <= args:
        attributes = {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
        if not {"max_output_chars", "read_text", "splitlines"} <= attributes:
            return
        for node in ast.walk(fn):
            if isinstance(node, ast.If) and isinstance(node.test, ast.BoolOp):
                if any(isinstance(term, ast.Compare) and isinstance(term.left, ast.BinOp)
                       and isinstance(term.left.right, ast.Constant) and term.left.right.value == 1
                       and isinstance(term.ops[0], ast.Gt) for term in node.test.values):
                    yield "exact_width", fn.name, node.lineno
            if isinstance(node, ast.Dict):
                for key, expression in zip(node.keys, node.values):
                    if (isinstance(key, ast.Constant) and key.value == "truncated"
                            and isinstance(expression, ast.BoolOp)
                            and all(isinstance(term, ast.Compare) for term in expression.values)):
                        yield "partial_row", fn.name, expression.lineno
    elif fn.name == "grep" and {"pattern", "limit"} <= args:
        for node in fn.body:
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.List):
                continue
            values = node.value.elts
            if (values and isinstance(values[0], ast.Constant) and values[0].value == "rg"
                    and any(isinstance(k, ast.Constant) and k.value == "--max-count" for k in values)
                    and any(isinstance(k, ast.Call) and isinstance(k.func, ast.Name)
                            and k.func.id == "str" and len(k.args) == 1 and isinstance(k.args[0], ast.Name)
                            and k.args[0].id == "limit" for k in values)):
                yield "search_rows", fn.name, node.lineno


def check(kind, result, receiver, call):
    """Check exact fit, one below and one above. Inconsistent controls are inconclusive."""
    if not isinstance(result, dict) or result.get("truncated") is not False:
        return None
    if kind == "search_rows":
        # Keep the original search root and glob. Only use a broad expression in
        # the test's own small sandbox, never against the source repository.
        root = receiver.workspace.resolve()
        temp = Path(tempfile.gettempdir()).resolve()
        if (root == temp or root.is_relative_to(Path.cwd()) or not root.is_dir()
                or not root.is_relative_to(temp)
                or not result.get("matches")):
            return None
        size = 0
        for i, path in enumerate(root.rglob("*")):
            if i >= 64 or path.is_symlink():
                return None
            size += path.stat().st_size
            if size > 128000:
                return None
        full = call(receiver, pattern=".", limit=16)
        rows = full["matches"].splitlines(keepends=True)
        if full.get("truncated") is not False or not 2 <= len(rows) < 16:
            return None
        same = call(receiver, pattern=".", limit=len(rows))
        small = call(receiver, pattern=".", limit=len(rows) - 1)
        if same != full or not isinstance(small.get("truncated"), bool):
            return None
        return small["matches"] == "".join(rows[:-1]) and small["truncated"]

    end = result.get("total_lines")
    if not isinstance(end, int) or isinstance(end, bool) or not 1 <= end <= 400 or result.get("end_line") != end:
        return None

    def read(width, start):
        isolated = copy(receiver)
        if isolated is receiver:
            raise ValueError("Cannot isolate read settings")
        isolated.max_output_chars = width
        return call(isolated, start_line=start, end_line=end)

    start = end if kind == "partial_row" else end - 1
    if start < 1:
        return None
    control = read(8000, start)
    content = control["content"]
    if (control.get("truncated") is not False or not 2 < len(content) < 7999
            or len(content.splitlines()) != end - start + 1 or read(len(content) + 1, start) != control):
        return None
    exact, small = read(len(content), start), read(len(content) - 1, start)
    if not isinstance(small.get("truncated"), bool) or not isinstance(exact.get("truncated"), bool):
        return None
    if kind == "partial_row":
        if exact != control or small["content"] != content[:-1]:
            return None
        return small["truncated"]
    if not small["truncated"] or small["content"] != content.splitlines()[0]:
        return None
    return exact == control


def edits(kind, choice, old, text):
    """Constrain the selected repair to one existing rendering or search block."""
    if kind == "exact_width" and choice == "count_once":
        if not re.fullmatch(r"\s*if rendered and rendered_chars \+ len\(line\) \+ 1 > output_limit:", old):
            return None
        if "rendered_chars += len(rendered[-1]) + 1" not in text:
            return None
        return {"old": old, "new": old.replace(" + 1 >", " >")}
    if kind == "partial_row" and choice == "report_clipping":
        if old.strip() != '"truncated": returned_end < len(lines) or returned_end < end}':
            return None
        if "rendered.append(line[:output_limit])" not in text:
            return None
        return {"old": old, "new": old[:-1] + "\n" + " " * (len(old) - len(old.lstrip()) + 13)
                + "or (bool(rendered) and len(line) > output_limit)}"}
    if kind == "search_rows" and choice == "lookahead":
        end = '"truncated": len(output) > self.max_output_chars}'
        if not old.endswith('"--max-count", str(limit)]') or end not in text.partition(old)[2]:
            return None
        block = old + text.partition(old)[2].partition(end)[0] + end
        if len(block) > 2500 or block.count("output = process.stdout") != 1:
            return None
        indent = old[:len(old) - len(old.lstrip())]
        updated = indent + "limit = max(0, limit)\n" + block.replace("str(limit)]", "str(limit + 1)]")
        updated = updated.replace("output = process.stdout", "rows = process.stdout.splitlines(keepends=True)\n"
                                  + indent + 'output = "".join(rows[:limit])')
        return {"old": block, "new": updated.replace(end, '"truncated": len(rows) > limit or len(output) > self.max_output_chars}')}
    return None
