"""Run existing pytest cases and report the innermost project exception frame.

This file runs in a disposable checkout in a separate Python interpreter.
The output contains identifiers only, never captured output or exception values.
"""

from pathlib import Path
import json
import sys
import time
import traceback

import pytest


class Failures:
    def __init__(self, root, protected, deadline):
        self.root = root
        self.protected = protected
        self.deadline = deadline
        self.found = None
        self.passed = []

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        report = (yield).get_result()
        if call.when != "call" or hasattr(report, "wasxfail"):
            return
        if report.passed:
            if len(self.passed) < 2:
                self.passed.append(item.nodeid)
            return
        if not report.failed or not call.excinfo or item.nodeid.split("::")[0] not in self.protected:
            return
        trace = call.excinfo.value.__traceback__
        frames = traceback.extract_tb(trace)
        codes = [frame.f_code for frame, _ in traceback.walk_tb(trace)]
        for index in reversed(range(len(frames))):
            frame = frames[index]
            path = Path(frame.filename)
            if not path.is_relative_to(self.root):
                continue
            name = path.relative_to(self.root).as_posix()
            # A failure in a fixture or assertion is not evidence against application code.
            if name not in self.protected and path.suffix == ".py":
                self.found = dict(
                    node=item.nodeid, path=name, line=frame.lineno, exception=call.excinfo.typename
                )
                if (
                    getattr(frame, "end_lineno", None) == frame.lineno
                    and frame.colno is not None
                    and frame.end_colno is not None
                ):
                    self.found["columns"] = [frame.colno, frame.end_colno]
                # Names from the actual callee, never local variables or argument values.
                if index + 1 < len(codes) == len(frames):
                    code = codes[index + 1]
                    params = code.co_varnames[
                        code.co_posonlyargcount : code.co_argcount + code.co_kwonlyargcount
                    ]
                    self.found["callee"] = code.co_name
                    self.found["parameters"] = [p for p in params if p not in {"self", "cls"}][:12]
            break

    def pytest_runtest_protocol(self, item, nextitem):
        if self.found or time.monotonic() > self.deadline:
            item.session.shouldstop = "End of bounded review"
            pytest.exit("End of bounded review", returncode=1)


if __name__ == "__main__":
    root = Path.cwd()
    sys.path.insert(0, str(root))
    output, budget, *nodes = sys.argv[1:]
    plugin = Failures(root, set(json.load(sys.stdin)), time.monotonic() + float(budget))
    rc = pytest.main(["-q", "-p", "no:cacheprovider", "--tb=no", "--color=no", *nodes], plugins=[plugin])
    Path(output).write_text(json.dumps(dict(failure=plugin.found, passed=plugin.passed)), encoding="utf-8")
    sys.exit(rc)
