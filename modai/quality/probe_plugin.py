"""pytest plugin of input_probe.py. Runs only in its disposable copy and imports nothing of MODAI."""
import copy
import dis
import functools
import inspect
import json
import linecache
import os
import sys
import time
import types

import pytest
from _pytest.runner import runtestprotocol

ROOT = os.environ["MODAI_PROBE_ROOT"] + os.sep
WORD = "not-a-number"
MAX_CASES = 600
HEADERS = {"authorization", "content-type", "cookie", "accept", "host", "user-agent", "x-token", "x-api-key", "x-user"}
_state = {"mode": "off", "index": 0, "calls": [], "target": None, "seen": None}


class Stop(BaseException):
    """Ends a test after the call under observation."""


def in_project(path):
    return bool(path) and path.startswith(ROOT) and os.sep + "." not in path[len(ROOT) - 1:]


def is_test(path):
    name = os.path.basename(path)
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def status(value):
    if isinstance(value, tuple):
        value = next((v for v in value if type(v) is int and 100 <= v <= 599), None)
    elif isinstance(value, dict):
        value = value.get("status", value.get("status_code"))
    else:
        value = next((v for n in ("status_code", "status", "code") if type(v := getattr(value, n, None)) is int), None)
    return value if type(value) is int and 100 <= value <= 599 else None


def leaves(value, path=()):
    """Paths of the fields inside dicts of the arguments; headers are left alone."""
    if isinstance(value, dict):
        if any(str(k).lower() in HEADERS or str(k).lower().startswith("x-") for k in value):
            return
        for key, item in value.items():
            if item is None or isinstance(item, (str, int, float, dict, list)):
                yield (*path, key), item
            if isinstance(item, (dict, list)):
                yield from leaves(item, (*path, key))
    elif isinstance(value, list):
        for number, item in enumerate(value[:2]):
            if isinstance(item, (str, int, float, dict)):
                yield (*path, number), item
            if isinstance(item, (dict, list)):
                yield from leaves(item, (*path, number))
    elif isinstance(value, tuple) and not path:
        for number, item in enumerate(value):
            if isinstance(item, dict):
                yield from leaves(item, (number,))


def changes(value):
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return ["text", "null", "missing", "object"]
    if isinstance(value, str):
        return ["null", "missing", "object", "number"]
    if isinstance(value, list):
        return ["null", "missing", "object", "text"]
    if isinstance(value, dict):
        return ["null", "missing", "list", "text"]
    return []


def change(args, kwargs, path, how):
    args, kwargs = list(args), dict(kwargs)
    node = args if path[0] == "args" else kwargs
    node[path[1]] = copy.deepcopy(node[path[1]])  # only the data: other arguments may hold a database connection
    for key in path[1:-1]:
        node = node[key]
    if how == "missing":
        del node[path[-1]]
    else:
        node[path[-1]] = {"text": WORD, "null": None, "object": {"x": 1}, "number": 7, "list": [7]}[how]
    return args, kwargs


def show(name, args, kwargs, bound):
    parts = [f"{a!r}" for a in (args[1:] if bound else args)
             if not (isinstance(a, dict) and any(str(k).lower() in HEADERS for k in a))]
    text = f"{name}({', '.join(parts + [f'{k}={v!r}' for k, v in kwargs.items()])})"
    return text if len(text) <= 260 else text[:257] + "..."


def place(error):
    found, trace = "", error.__traceback__
    while trace:
        file = trace.tb_frame.f_code.co_filename
        if in_project(file) and not is_test(file):
            found = f"{file[len(ROOT):]}:{trace.tb_lineno}: `{linecache.getline(file, trace.tb_lineno).strip()[:120]}`"
        trace = trace.tb_next
    return found


def refused(error):
    """The program itself raised this with a raise statement: a refusal on purpose, not a crash."""
    trace = error.__traceback__
    while trace and trace.tb_next:
        trace = trace.tb_next
    if not trace or not in_project(trace.tb_frame.f_code.co_filename) or is_test(trace.tb_frame.f_code.co_filename):
        return False
    return dis.opname[trace.tb_frame.f_code.co_code[trace.tb_lasti]] == "RAISE_VARARGS"


def wrap(function, bound):
    @functools.wraps(function)
    def called(*args, **kwargs):
        if _state["mode"] == "off" or not is_test(sys._getframe(1).f_code.co_filename):
            return function(*args, **kwargs)
        number = _state["index"]
        _state["index"] += 1
        if _state["mode"] == "record":
            try:
                fields = [(("args", *p), v) for p, v in leaves(tuple(args))] + [
                    (("kwargs", k, *p), v) for k, d in kwargs.items() if isinstance(d, dict) for p, v in leaves(d)]
            except Exception:
                fields = []
            result = function(*args, **kwargs)
            code = status(result)
            if code and 200 <= code < 300 and fields:
                _state["calls"].append((number, function.__qualname__, fields))
            return result
        wanted, path, how, _state["number"] = _state["target"]
        if number != wanted:
            return function(*args, **kwargs)
        args, kwargs = change(args, kwargs, path, how)
        call = show(function.__name__, args, kwargs, bound)
        try:
            code = status(function(*args, **kwargs))
            _state["seen"] = dict(call=call, status=code, error=f"it answers {code}", place="", kind=(
                "crash" if code == 500 else "accepted" if how == "text" and _state["number"] and code and 200 <= code < 300 else ""))
        except Exception as error:
            _state["seen"] = dict(call=call, status=None, error=type(error).__name__, place=place(error),
                                  names=[c.__name__ for c in type(error).__mro__[:-3]], kind="" if refused(error) else "crash")
        raise Stop
    return called


def install(items):
    tests = {item.module for item in items if getattr(item, "module", None)}
    replaced = {}
    for module in [m for m in list(sys.modules.values()) if isinstance(m, types.ModuleType)]:
        file = getattr(module, "__file__", None) or ""
        if not in_project(file) or is_test(file):
            continue
        for name, value in list(vars(module).items()):
            if name.startswith("_") or getattr(value, "__module__", None) != module.__name__:
                continue
            if inspect.isfunction(value) and not inspect.iscoroutinefunction(value):
                replaced[value] = wrap(value, False)
                setattr(module, name, replaced[value])
            elif inspect.isclass(value):
                for key, method in list(vars(value).items()):
                    if (not key.startswith("_") or key == "__call__") and inspect.isfunction(method):
                        setattr(value, key, wrap(method, True))
    for module in tests:
        for name, value in list(vars(module).items()):
            if inspect.isfunction(value) and value in replaced:
                setattr(module, name, replaced[value])


def run(item, mode, target=None):
    _state.update(mode=mode, index=0, calls=[], target=target, seen=None)
    item._initrequest()
    reports = runtestprotocol(item, log=False, nextitem=None)
    _state["mode"] = "off"
    return all(r.passed for r in reports)


@pytest.hookimpl(tryfirst=True)
def pytest_runtestloop(session):
    if session.testsfailed:
        return True
    install(session.items)
    end = time.monotonic() + float(os.environ["MODAI_PROBE_SECONDS"])
    cases, findings, done = 0, {}, set()
    plans = []
    for item in session.items[:60]:
        if time.monotonic() < end and run(item, "record"):
            plans += [(item, number, name, path, value) for number, name, fields in _state["calls"] for path, value in fields]
    for item, number, name, path, value in plans:
        for how in changes(value):
            if how == "missing" and isinstance(path[-1], int):
                continue
            # The same field of the same function needs to be tried only once per kind of value.
            key = (name, tuple(p for p in path if not isinstance(p, int)), type(value).__name__, how, item.nodeid)
            if key in done or cases >= MAX_CASES or time.monotonic() > end:
                continue
            done.add(key)
            cases += 1
            run(item, "change", (number, path, how, isinstance(value, (int, float))))
            first = _state["seen"]
            if not first or not first["kind"]:
                continue
            run(item, "change", (number, path, how, isinstance(value, (int, float))))
            if not _state["seen"] or _state["seen"]["kind"] != first["kind"]:
                continue
            field = ".".join(str(p) for p in path[2:]) + " " + {"text": "as text", "null": "null", "missing": "missing",
                                                               "object": "as an object", "number": "as a number", "list": "as a list"}[how]
            same = (first["kind"], first["place"] or (name, field))
            if same in findings:
                more = findings[same]["more"]
                if field not in more and field != findings[same]["field"] and len(more) < 6:
                    more.append(field)
            else:
                findings[same] = dict(first, field=field, more=[], test=item.nodeid)
    with open(os.environ["MODAI_PROBE_REPORT"], "w", encoding="utf-8") as out:
        json.dump({"cases": cases, "findings": list(findings.values())[:12]}, out, default=str)
    return True
