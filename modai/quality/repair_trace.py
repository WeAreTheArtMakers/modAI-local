"""Run in a trusted disposable checkout. Keep locations and categories, never locals."""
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

    def pytest_runtest_logreport(self, report):
        super().pytest_runtest_logreport(report)
        if report.skipped:
            self.incomplete = True
        if report.when == "call" and report.failed:
            message = report.longreprtext[-2048:]
            member = re.search(r"AttributeError: '(\w+)' object has no attribute '(\w+)'", message)
            if member:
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
    Path(sys.argv[1]).write_text(json.dumps([plugin.records, plugin.errors]))
    sys.exit(code)
