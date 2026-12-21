"""Run in a trusted disposable checkout. Keep locations and categories, never locals."""
from collections import deque
import json
import re
import sys
from pathlib import Path

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from trace_runner import Trace


class Diagnosis(Trace):
    def __init__(self):
        super().__init__()
        self.errors = {}
        self.empty = set()
        self.tail = deque(maxlen=64)
        self.recent = {}
        self.observations = {}

    def collect(self, frame, event, arg):
        code = frame.f_code
        if event == "line" and self.active is not None and code.co_filename.startswith(self.root):
            self.tail.append((code.co_filename[len(self.root):], frame.f_lineno))
        if (event == "call" and len(self.empty) < 128 and code.co_filename.startswith(self.root)
                and code.co_argcount and not code.co_name.startswith("<")):
            # Record positions, never arguments or their representations. Do not
            # call user-defined truthiness, equality, iteration or length hooks.
            for i, param in enumerate(code.co_varnames[:min(code.co_argcount, 12)]):
                value = frame.f_locals.get(param)
                if any(type(value) is t for t in (list, tuple, str, bytes, dict, set)) and len(value) == 0:
                    self.empty.add((code.co_filename[len(self.root):], code.co_firstlineno, i))
        return super().collect(frame, event, arg)

    def pytest_runtest_call(self, item):
        self.empty.clear()
        self.tail.clear()
        super().pytest_runtest_call(item)

    def pytest_runtest_logreport(self, report):
        super().pytest_runtest_logreport(report)
        if report.skipped:
            self.incomplete = True
        if report.when == "call" and report.failed:
            message = report.longreprtext[-2048:]
            member = re.search(r"AttributeError: '(\w+)' object has no attribute '(\w+)'", message)
            self.recent[report.nodeid] = list(dict.fromkeys(reversed(self.tail)))
            self.observations[report.nodeid] = sorted(self.empty)
            missing = re.search(r"AttributeError: module '([A-Za-z]\w*)' has no attribute '([A-Za-z]\w*)'", message)
            if missing:
                self.errors[report.nodeid] = ["missing function", *missing.groups()]
            elif re.search(r"(?m)^E\s+StopIteration\b", message):
                self.errors[report.nodeid] = ["exhaustion"]
            elif "IndexError:" in message:
                self.errors[report.nodeid] = ["index"]
            elif member:
                self.errors[report.nodeid] = ["attribute", *member.groups()]
            elif "DID NOT RAISE" in message:
                self.errors[report.nodeid] = ["missing exception"]
            else:
                self.errors[report.nodeid] = ["assertion"]


if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()))
    plugin = Diagnosis()
    code = pytest.main(["-q", "--tb=short", "-p", "no:cacheprovider"], plugins=[plugin])
    if plugin.incomplete:
        sys.exit(2)
    Path(sys.argv[1]).write_text(json.dumps([plugin.records, plugin.errors, plugin.observations, plugin.recent]))
    sys.exit(code)
