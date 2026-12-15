"""Isolated pytest observer used by --discover. Output only coordinates, never test data."""
from pathlib import Path
import json
import os
import sys


def main():
    import pytest

    output = Path(sys.argv[1])
    nodes = sys.argv[2:]
    sys.argv = [sys.argv[0]]
    root = Path.cwd()
    sys.path.insert(0, os.getcwd())
    results = {}
    blocked = set()

    class Probe:
        @pytest.hookimpl(hookwrapper=True)
        def pytest_runtest_call(self, item):
            self.calls = set()
            code = item.obj.__code__

            def trace(frame, event, arg):
                if event != "call" or not frame.f_back or frame.f_back.f_code is not code:
                    return
                fn = frame.f_code
                if len(self.calls) >= 256:
                    blocked.add(item.nodeid)
                    return
                path = Path(fn.co_filename)
                if path.is_absolute() and path.is_relative_to(root):
                    self.calls.add((frame.f_back.f_lineno, str(path.relative_to(root)),
                                    fn.co_name, fn.co_firstlineno))

            previous = sys.getprofile()
            sys.setprofile(trace)
            try:
                yield
            finally:
                sys.setprofile(previous)

        def pytest_runtest_makereport(self, item, call):
            if call.when != "call" or item.nodeid not in nodes:
                return
            failure = call.excinfo
            if not failure:
                return
            frame = failure.value.__traceback__
            while frame and frame.tb_frame.f_code is not item.obj.__code__:
                frame = frame.tb_next
            if frame is None:
                return
            inner = frame.tb_next
            if not inner and failure.errisinstance(AssertionError):
                results[item.nodeid] = [frame.tb_lineno, sorted(self.calls), None]
            elif inner and not inner.tb_next and failure.errisinstance(IndexError):
                code = inner.tb_frame.f_code
                path = Path(code.co_filename)
                if path.is_relative_to(root):
                    results[item.nodeid] = [frame.tb_lineno, sorted(self.calls),
                        [str(path.relative_to(root)), code.co_name, code.co_firstlineno, inner.tb_lineno]]

        def pytest_runtest_logreport(self, report):
            if (report.when == "call" and (not report.failed or hasattr(report, "wasxfail"))) or (
                    report.when != "call" and not report.passed):
                blocked.add(report.nodeid)

    rc = pytest.main(["-q", "-p", "no:cacheprovider", "--disable-warnings",
                      "--rootdir=.", "--confcutdir=.", "--tb=no", "-o", "addopts=", "--", *nodes], plugins=[Probe()])
    if rc not in (0, 1):
        return 2
    with output.open("x", encoding="utf-8") as stream:
        json.dump({k: v for k, v in results.items() if k not in blocked}, stream)
    return 0


if __name__ == "__main__":
    sys.exit(main())
