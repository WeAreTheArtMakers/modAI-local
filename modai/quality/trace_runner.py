"""Executed in a separate interpreter in a trusted disposable pytest checkout."""

import json
import sys
from pathlib import Path

import pytest


class Trace:
    def __init__(self):
        self.records = []
        self.active = None
        self.root = str(Path.cwd()) + "/"
        self.sites = set()
        self.edges = 0
        self.incomplete = False

    def collect(self, frame, event, arg):
        name = frame.f_code.co_filename
        if not name.startswith(self.root):
            return None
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
        self.active = set()
        sys.settrace(self.collect)

    def pytest_runtest_logreport(self, report):
        sys.settrace(None)
        if report.when != "call" and report.failed:
            self.incomplete = True
        if report.when == "call" and self.active is not None and not report.skipped:
            self.records.append((report.nodeid, report.failed, sorted(self.active)))
        self.active = None


if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()))
    plugin = Trace()
    result = pytest.main(["-q", "-p", "no:cacheprovider"], plugins=[plugin])
    if plugin.incomplete:
        sys.exit(2)
    Path(sys.argv[1]).write_text(json.dumps(plugin.records))
    sys.exit(result)
