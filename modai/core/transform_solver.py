"""Bounded, example-driven Python text APIs. History contains identifiers, never code."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
import json
import re

from . import function_synthesis as synth

MENU = ("json", "clean", "lower", "upper", "lines", "reuse", "map")
MAX_DEPTH, MAX_STATES, MAX_STEPS = 4, 512, 4096


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


@dataclass(frozen=True)
class Step:
    family: str
    template: str
    apply: object
    header: str = ""
    dependency: str = ""

    @property
    def key(self):
        return digest(f"{self.family}/{self.template}/{self.header}/{self.dependency}")


def transform(plan, value):
    for step in plan:
        value = step.apply(value)
        if type(value) is not str or len(value) > 4096:
            raise ValueError("Unbounded intermediate")
    return value


def render(spec, plan):
    headers = sorted({op.header for op in plan if op.header})
    out = "\n".join(headers) + "\n\n\n" if headers else ""
    expr = spec.params[0]
    for op in plan:
        expr = op.template.replace("$", expr)
    return f"{out}def {spec.signature}:\n    return {expr}\n"


def operations(spec, solved):
    yield Step("clean", "$.strip()", str.strip)
    yield Step("clean", "' '.join($.split())", lambda v: " ".join(v.split()))
    yield Step("lower", "$.lower()", str.lower)
    yield Step("lower", "$.casefold()", str.casefold)
    yield Step("upper", "$.upper()", str.upper)
    yield Step("lines", r"'\n'.join(sorted($.splitlines()))", lambda v: "\n".join(sorted(v.splitlines())))
    yield Step("lines", r"'\n'.join(dict.fromkeys($.splitlines()))",
               lambda v: "\n".join(dict.fromkeys(v.splitlines())))
    multiline = any("\n" in args[0] for args, _ in spec.examples)
    for prev, (plan, identity) in solved.items():
        if prev.name not in spec.params and prev.name not in {spec.name, "json", "dict", "sorted"}:
            yield Step("reuse", f"{prev.name}($)", lambda v, p=plan: transform(p, v),
                       f"from {prev.module} import {prev.name}", identity)
            if multiline and plan and not any(op.family in {"map", "lines"} for op in plan):
                # LF/CRLF, preserving Unicode separators inside a JSON string.
                yield Step("map", rf"'\n'.join({prev.name}(_row) for _row in $.split('\n') if _row.strip())",
                           lambda v, p=plan: "\n".join(transform(p, x) for x in v.split("\n") if x.strip()),
                           f"from {prev.module} import {prev.name}", identity)
    try:
        data = [json.loads(args[0]) for args, _ in spec.examples]
    except (ValueError, RecursionError):
        return
    yield Step("json", "json.dumps(json.loads($), sort_keys=True, separators=(',', ':'))",
               lambda v: json.dumps(json.loads(v), sort_keys=True, separators=(",", ":")), "import json")
    if all(type(row) is dict for row in data):
        common = set.intersection(*[{k for k, v in row.items() if synth.public(k) and type(v) is str}
                                    for row in data])
        for field in sorted(common)[:16]:
            yield Step("json", f"json.loads($)[{field!r}]", lambda v, k=field: json.loads(v)[k], "import json")


def delivered(spec, item, patch):
    """The source fingerprint must match this exact new-file hunk in a verified export."""
    if not isinstance(item, dict) or item.get("schema") != "text-v1":
        return False
    marker = f"diff --git a/{spec.path} b/{spec.path}\n".encode()
    if patch.count(marker) != 1:
        return False
    lines = patch.split(marker)[1].split(b"diff --git ", 1)[0].splitlines(keepends=True)
    if (len(lines) < 6 or lines[0] != b"new file mode 100644\n" or lines[2] != b"--- /dev/null\n"
            or lines[3] != f"+++ b/{spec.path}\n".encode()
            or not re.fullmatch(rb"@@ -0,0 \+1,\d+ @@\n", lines[4])
            or not all(row.startswith(b"+") for row in lines[5:])):
        return False
    return hashlib.sha256(b"".join(row[1:] for row in lines[5:])).hexdigest() == item.get("source")


def failure(spec, plan):
    for i, (args, expected) in enumerate(spec.examples):
        try:
            if transform(plan, args[0]) != expected:
                return i
        except (ValueError, KeyError, TypeError, RecursionError):
            return i
    return None


def infer(rows, ops, tick, stats):
    inputs = tuple(args[0] for args, _ in rows)
    goal = tuple(output for _, output in rows)
    queue = deque([(inputs, ())])
    seen = {inputs}
    if inputs == goal:
        return ()
    while queue:
        values, plan = queue.popleft()
        for op in ops:
            # Decode structured data before applying any text operation.
            if plan and op.family == "json":
                continue
            stats["steps"] += 1
            if stats["steps"] % 32 == 0:
                tick()
            if stats["steps"] > MAX_STEPS:
                return None
            try:
                result = tuple(transform((op,), x) for x in values)
            except (ValueError, KeyError, TypeError, RecursionError):
                continue
            if result == goal:
                return (*plan, op)
            if result in seen or len(plan) + 1 >= MAX_DEPTH:
                continue
            if len(seen) >= MAX_STATES:
                return None
            seen.add(result)
            queue.append((result, (*plan, op)))
    return None


def solve(spec, solved, ranking, hints, tick, stats):
    from .adaptive_solver import MAX_ROUNDS
    order = list(dict.fromkeys([*ranking, "reuse", *MENU]))
    ops = sorted(operations(spec, solved), key=lambda op: order.index(op.family))
    table = {op.key: op for op in ops}
    # An earlier failure prioritizes its input even if the expected result changes.
    # Only today's protected assertions can supply the expected result.
    rows = [digest(repr(args)) for args, _ in spec.examples]
    selected = list(range(3))
    witnesses = []
    for hint in hints:
        tick()
        stats["rejected_hints"] += 1
        if not isinstance(hint, dict) or hint.get("schema") != "text-v1":
            continue
        keys = hint.get("steps")
        if not isinstance(keys, list) or len(keys) > MAX_DEPTH or not all(type(k) is str and k in table for k in keys):
            continue
        plan = tuple(table[k] for k in keys)
        if any(op.family == "json" for op in plan[1:]) or digest(render(spec, plan)) != hint.get("source"):
            continue
        if hint.get("requires") != dependencies(plan, solved):
            continue
        previous = hint.get("witnesses")
        if isinstance(previous, list):
            witnesses.extend(h for h in previous[:MAX_ROUNDS] if h in rows and h not in witnesses)
        bad = failure(spec, plan)
        if bad is None:
            stats.update(reused=True, rejected_hints=stats["rejected_hints"] - 1)
            return plan, witnesses
        witnesses.append(rows[bad])
        stats["counterexamples"] += 1
    selected.extend(i for i, h in enumerate(rows) if h in witnesses and i not in selected)
    stats["prior_constraints"] = len(selected) - 3
    for turn in range(MAX_ROUNDS):
        tick()
        stats["rounds"] += 1
        sample = spec.examples if turn == MAX_ROUNDS - 1 else [spec.examples[i] for i in selected]
        plan = infer(sample, ops, tick, stats)
        if plan is None:
            break
        bad = failure(spec, plan)
        if bad is None:
            return plan, witnesses
        selected.append(bad)
        witnesses.append(rows[bad])
        stats["counterexamples"] += 1
    raise Unsolved("No bounded text transformation")


class Unsolved(ValueError):
    pass


def dependencies(plan, solved):
    from .adaptive_solver import key
    used = {op.dependency for op in plan if op.dependency}
    return {key(spec): identity for spec, (_, identity) in solved.items() if identity in used}


def next_node(pending, specs, solved, hints, records):
    """Prefer prior prerequisites, then simple inputs. Never depend on a hint to terminate."""
    from .adaptive_solver import key
    available = {key(s) for s in solved}
    def priority(index):
        spec = specs[index]
        matches = hints.get(key(spec))
        first = matches[0] if matches else None
        required = first.get("requires") if isinstance(first, dict) else None
        waiting = isinstance(required, dict) and not required.keys() <= available
        lines = max(output.count("\n") for _, output in spec.examples)
        # Prefer one-to-one transforms before operations that drop records.
        reduces = any(sum(bool(line.strip()) for line in args[0].split("\n")) >
                      len(output.splitlines()) for args, output in spec.examples)
        return (waiting, records[index]["deferrals"], bool(lines), bool(lines and reduces), lines, index)
    return min(pending, key=priority)


def share_prefix(spec, plan, solved):
    """Replace an identical operator prefix with a checked call, never a sample-only match."""
    if len(plan) < 2:
        return plan
    keys = [op.key for op in plan]
    calls = {op.dependency: op for op in operations(spec, solved) if op.family == "reuse"}
    for prior, identity in sorted(solved.values(), key=lambda item: -len(item[0])):
        size = len(prior)
        if (0 < size < len(plan) and identity in calls and keys[:size] == [op.key for op in prior]):
            shorter = (calls[identity], *plan[size:])
            if len(render(spec, shorter)) < len(render(spec, plan)) and failure(spec, shorter) is None:
                return shorter
    return plan


def build_transforms(specs, tick, records, ranks, hints, recipes):
    from .adaptive_solver import key
    sources, solved = {}, {}
    rows = [dict(domain="text", examples=len(s.examples), steps=0, rounds=0, counterexamples=0,
                 rejected_hints=0, reused=False, deferrals=0) for s in specs]
    records.extend(rows)
    pending = set(range(len(specs)))
    blocked = set()
    while pending:
        tick()
        if not pending - blocked:
            raise Unsolved("No bounded text transformation or unresolved dependencies")
        index = next_node(pending - blocked, specs, solved, hints, rows)
        spec, stats = specs[index], rows[index]
        if {spec.name, *spec.params} & {"json", "sorted", "dict"}:
            raise ValueError("Shadowed transform helper")
        try:
            plan, witnesses = solve(spec, solved, ranks[index], hints.get(key(spec), ()), tick, stats)
        except Unsolved:
            blocked.add(index)
            stats["deferrals"] += 1
            continue
        pending.remove(index)
        blocked.clear()
        if not stats["reused"]:
            plan = share_prefix(spec, plan, solved)
        source = render(spec, plan)
        compile(source, spec.path, "exec")
        sources[spec.path] = source
        steps = [op.key for op in plan]
        fingerprint = digest(source)
        solved[spec] = (plan, digest(fingerprint + "".join(steps)))
        required = dependencies(plan, solved)
        parents = [i for i, other in enumerate(specs) if key(other) in required]
        stats.update(checked=True, operations=[op.family for op in plan], order=len(solved),
                     dependencies=len(parents), parents=parents,
                     depth=1 + max((rows[i]["depth"] for i in parents), default=0))
        if recipes is not None:
            recipes[key(spec)] = dict(schema="text-v1", source=fingerprint, steps=steps, requires=required,
                                      witnesses=list(dict.fromkeys(witnesses))[:6])
    return sources
