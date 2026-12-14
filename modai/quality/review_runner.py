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

if __package__:
    from .review_progress import Scan
    from .review_relations import ERRORS, observe
else:
    from review_progress import Scan
    from review_relations import ERRORS, observe


class Failures:
    def __init__(self, root, protected, deadline, scan=None, relation=None):
        self.relation = relation
        self.observed = []
        self.scan = scan
        self.root = root
        self.protected = protected
        self.deadline = deadline
        self.found = None
        self.blocked = False
        self.passed = []

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_call(self, item):
        if self.relation and item.nodeid == self.relation["node"]:
            with observe(self.root, self.relation, self.observed):
                yield
        else:
            yield

    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, config, items):
        yield
        if self.scan:
            start = self.scan.select(items)
            if start:
                config.hook.pytest_deselected(items=items[:start])
                del items[:start]

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        report = (yield).get_result()
        if self.scan and call.when == "teardown" and not self.found:
            # Never advance past an unfinished case, even if pytest would
            # normally proceed to another test after a teardown error.
            if report.failed:
                self.blocked = True
            elif not self.blocked:
                self.scan.done += 1
                self.scan.save()
        if call.when != "call" or hasattr(report, "wasxfail"):
            return
        if report.passed:
            if len(self.passed) < 3:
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
        capped = self.scan and self.scan.cap and self.scan.done - self.scan.start >= self.scan.cap
        if self.found or self.blocked or capped or time.monotonic() > self.deadline:
            item.session.shouldstop = "End of bounded review"
            pytest.exit("End of bounded review", returncode=1)


if __name__ == "__main__":
    root = Path.cwd()
    sys.path.insert(0, str(root))
    output, budget, *nodes = sys.argv[1:]
    payload = json.load(sys.stdin)
    scan = Scan(**payload["scan"]) if payload.get("scan") and not nodes else None
    plugin = Failures(root, set(payload["protected"]), time.monotonic() + float(budget), scan, payload.get("relation"))
    options = []
    if nodes and payload.get("warning_site"):
        module, lines = payload["warning_site"]
        for line in lines:
            options.extend(["-W", f"error::EncodingWarning:{module}:{line}"])
    # An isolated writer may live below MODAI's own pytest.ini. Keep
    # node IDs relative to the reviewed repository in every checkout.
    rc = pytest.main(["-q", "--rootdir=.", "--confcutdir=.", "-p", "no:cacheprovider",
                      "--tb=no", "--color=no", *options, *nodes], plugins=[plugin])
    if plugin.relation:
        spec = plugin.relation
        if rc != 0 or plugin.passed != [spec["node"]] or not plugin.observed:
            plugin.found, plugin.passed = None, []
        elif plugin.observed == [False]:
            plugin.found = dict(path=spec["path"], node=spec["node"], line=spec["line"],
                                exception=ERRORS[spec["relation"][0]])
            rc = 1
    Path(output).write_text(json.dumps(dict(failure=plugin.found, passed=plugin.passed)), encoding="utf-8")
    sys.exit(rc)
