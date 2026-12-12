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

    def collect(self, frame, event, arg):
        name = frame.f_code.co_filename
        if not name.startswith(self.root):
            return None
        if event == "line" and self.active is not None:
            if len(self.sites) >= 10000:
                raise RuntimeError("Trace too large, narrow the project")
            site = (name[len(self.root):], frame.f_lineno)
            self.sites.add(site)
            self.active.add(site)
        return self.collect

    def pytest_runtest_call(self, item):
        self.active = set()
        sys.settrace(self.collect)

    def pytest_runtest_logreport(self, report):
        sys.settrace(None)
        if report.when=="call" and self.active is not None and not report.skipped:
            self.records.append((report.nodeid, report.failed, sorted(self.active)))
        self.active = None


if __name__ == "__main__":
    sys.path.insert(0,str(Path.cwd()))
    plugin = Trace()
    result = pytest.main(["-q","-p","no:cacheprovider"],plugins=[plugin])
    Path(sys.argv[1]).write_text(json.dumps(plugin.records))
    sys.exit(result)
