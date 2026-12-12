"""Executed in a separate interpreter in a trusted disposable pytest checkout."""

import json
import sys
from pathlib import Path

import pytest


class Trace:
    def __init__(self, data_flow=False):
        self.records = []
        self.active = None
        self.root = str(Path.cwd()) + "/"
        self.sites = set()
        self.edges = 0
        self.incomplete = False
        self.data_flow = data_flow
        self.flow = []
        self.current = []
        self.returns = []

    def site(self, frame):
        return [
            frame.f_code.co_filename[len(self.root) :],
            frame.f_lineno,
            frame.f_code.co_name,
        ]

    def observe(self, frame, event, value):
        # Match recent small scalar results by identity in the same caller.
        # Interned values can coincide. These links are hints, never proof.
        caller = frame.f_back
        if not caller or not caller.f_code.co_filename.startswith(self.root):
            return
        if event == "return":
            self.returns = [row for row in self.returns if row[0] != id(frame)]
            if value is None:
                return
            source = self.site(frame)
            self.current.append([source, self.site(caller), "return"])
            if type(value) in (int, float, str, bytes) and sys.getsizeof(value) <= 512:
                self.returns.append((id(caller), value, source))
                self.returns = self.returns[-24:]
        elif event == "call" and self.returns:
            code = frame.f_code
            for key in code.co_varnames[
                : min(code.co_argcount + code.co_kwonlyargcount, 12)
            ]:
                item = frame.f_locals.get(key)
                for parent, prior, source in reversed(self.returns):
                    if parent == id(caller) and item is prior:
                        self.current.append([source, self.site(frame), key])
                        break

    def collect(self, frame, event, arg):
        name = frame.f_code.co_filename
        if not name.startswith(self.root):
            return None
        if self.data_flow and event in ("call", "return") and len(self.current) < 256:
            self.observe(frame, event, arg)
        if event == "line" and self.active is not None:
            if len(self.sites) >= 10000 or self.edges >= 250000:
                self.incomplete = True
                raise RuntimeError("Trace too large, narrow the project")
            site = (name[len(self.root) :], frame.f_lineno)
            self.sites.add(site)
            if site not in self.active:
                self.edges += 1
                self.active.add(site)
        return self.collect

    def pytest_runtest_call(self, item):
        self.current.clear()
        self.returns.clear()
        self.active = set()
        sys.settrace(self.collect)

    def pytest_runtest_logreport(self, report):
        sys.settrace(None)
        if report.when != "call" and report.failed:
            self.incomplete = True
        if report.when == "call" and self.active is not None and not report.skipped:
            if report.failed:
                self.flow.extend(self.current[: max(0, 512 - len(self.flow))])
            self.returns.clear()
            self.records.append((report.nodeid, report.failed, sorted(self.active)))
        self.active = None


if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()))
    plugin = Trace("--flow" in sys.argv)
    result = pytest.main(["-q", "-p", "no:cacheprovider"], plugins=[plugin])
    if plugin.incomplete:
        sys.exit(2)
    Path(sys.argv[1]).write_text(json.dumps([plugin.records, plugin.flow]))
    sys.exit(result)
