"""Bind a decision to a specific test observation. Recall never runs project code."""
from __future__ import annotations

import ast
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
import posixpath
import re
import sqlite3
import subprocess
import sys
import tempfile

from modai.core.graph import _parse
from modai.orchestration.durable import git, isolated_copy
from modai.security import sensitive_path


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS decision_checks(
        key TEXT NOT NULL, revision INTEGER NOT NULL, receipt TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS decision_key ON decision_checks(key)")


def _file(root, name, profile):
    path = root / name
    if (not name or name != Path(name).as_posix() or Path(name).is_absolute()
            or any(p in {"..", ".git", ".modai"} for p in Path(name).parts)
            or path.resolve() != path or not path.is_file() or sensitive_path(path, root, profile)
            or path.stat().st_size > 1_000_000):
        raise ValueError("Expected a readable project file of at most 1 MB")
    return path


def _inputs(root, profile, symbol, test):
    source, _, qual = symbol.partition(":")
    node = re.sub(r"\[(True|False)\]$", "", test).split("::")
    if (not source.endswith(".py") or not re.fullmatch(r"\w+(?:\.\w+)*", qual)
            or not 2 <= len(node) <= 3 or not node[0].endswith(".py")
            or node[0].startswith(("-", "@")) or not node[-1].startswith("test")
            or not all(re.fullmatch(r"\w+", n) for n in node[1:])):
        raise ValueError("Expected file.py:qualname and one exact pytest node ID")
    _file(root, node[0], profile)
    body = ast.parse(_file(root, source, profile).read_bytes()).body
    for part in qual.split("."):
        matches = [n for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                   and n.name == part]
        if len(matches) != 1:
            raise ValueError("Expected one matching symbol")
        fn = matches[0]
        body = fn.body
    if isinstance(fn, ast.ClassDef):
        raise ValueError("Select a function or method")
    return source, min([fn.lineno] + [n.lineno for n in fn.decorator_list]), node[0]


class _Source:
    """Cache import edges by digest only, without retaining the source text."""
    def __init__(self, name, digest, raw):
        self.key = (name, digest)
        self.raw = raw

    def __hash__(self):
        return hash(self.key)

    def __eq__(self, other):
        return isinstance(other, _Source) and self.key == other.key


@lru_cache(maxsize=512)
def _imports(source):
    try:
        return tuple(_parse(source.key[0], source.raw.decode("utf-8"))[1])
    finally:
        source.raw = None


def snapshot(root, profile, symbol, test):
    """Track local static import edges, package initializers and test/config inputs."""
    root = root.resolve()
    source, line, test_path = _inputs(root, profile, symbol, test)
    todo = {source, test_path}
    for directory in Path(test_path).parents:
        p = directory / "conftest.py"
        if (root / p).is_file():
            todo.add(p.as_posix())
    for name in ("pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini", "requirements.txt",
                 "requirements-dev.txt", "uv.lock", "poetry.lock", "Pipfile.lock"):
        if (root / name).is_file():
            todo.add(name)
    stamps, size = {}, 0
    while todo:
        name = todo.pop()
        if name in stamps:
            continue
        raw = _file(root, name, profile).read_bytes()
        size += len(raw)
        if len(stamps) >= 250 or size > 8_000_000:
            raise ValueError("Decision dependency limit reached")
        stamps[name] = hashlib.sha256(raw).hexdigest()
        if not name.endswith(".py"):
            continue
        for base in Path(name).parents:
            init = base / "__init__.py"
            if (root / init).is_file():
                todo.add(init.as_posix())
        for imp in _imports(_Source(name, stamps[name], raw)):
            target = posixpath.normpath(imp)
            if target in {"", ".", ".."} or target.startswith(("../", "/")):
                continue
            for prefix in ("", "src/"):
                for suffix in (".py", "/__init__.py"):
                    candidate = prefix + target + suffix
                    if (root / candidate).is_file():
                        todo.add(candidate)
    return line, stamps


# Run only in the temporary checkout. A skipped test or an unrelated passing test
# cannot establish a receipt. Require a call to the selected definition in the test body.
_RUN = """
import ast, json, os, sys, pytest
node, source, line, output, expected, payload, fault = sys.argv[1:]
replay = json.loads(payload)
definitions = {}
sys.argv = [sys.argv[0]]
source, line = os.path.realpath(source), int(line)
sys.path.insert(0, os.getcwd())
seen = set()
calls = []
bad_phases = []
assertions = []
def observe(frame, event, arg):
    if event == 'call' and frame.f_code.co_firstlineno == line:
        if os.path.realpath(frame.f_code.co_filename) == source:
            seen.add(True)
            if replay:
                fn = frame.f_globals.get(frame.f_code.co_name)
                if getattr(fn, "__code__", None) is frame.f_code:
                    definitions[id(fn)] = fn
class Probe:
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_call(self, item):
        old = sys.getprofile()
        sys.setprofile(observe)
        try:
            yield
        finally:
            sys.setprofile(old)
    def pytest_runtest_logreport(self, report):
        if report.when == 'call':
            calls.append((report.nodeid, report.outcome, hasattr(report, 'wasxfail')))
        elif not report.passed:
            bad_phases.append(report.when)
    def pytest_runtest_makereport(self, item, call):
        if call.when != 'call' or not call.excinfo:
            return
        if fault and call.excinfo.errisinstance(IndexError):
            tb = call.excinfo.value.__traceback__
            while tb.tb_next:
                tb = tb.tb_next
            code = tb.tb_frame.f_code
            if (tb.tb_lineno == int(fault) and code.co_firstlineno == line
                    and os.path.realpath(code.co_filename) == source):
                assertions.append(item.nodeid)
        elif not fault and call.excinfo.errisinstance(AssertionError):
            assertions.append(item.nodeid)
rc = pytest.main(['-q', '-p', 'no:cacheprovider', '--disable-warnings', '--rootdir=.', '--confcutdir=.',
                  '-o', 'addopts=', '--', node], plugins=[Probe()])
red = expected == 'failed'
if rc != int(red) or calls != [(node, expected, False)] or bad_phases or (red and assertions != [node]):
    sys.exit(71)
if not seen:
    sys.exit(72)
if replay:
    # Run generated data cases in reverse order after pytest teardown, without
    # executing any model-supplied tests, snippets or additional imports.
    if len(definitions) != 1:
        sys.exit(73)
    fn = next(iter(definitions.values()))
    for args, kind, expected_value, *extra in reversed(replay):
        kwargs = {k: ast.literal_eval(v) for k, v in extra[0].items()} if extra else {}
        result = fn(*[ast.literal_eval(a) for a in args], **kwargs)
        if kind == "truth":
            result = bool(result)
        if not (result == ast.literal_eval(expected_value)):
            sys.exit(73)
with open(output, "x", encoding="utf-8") as stream:
    stream.write(expected)
"""


def observe(copy, source, line, test, marker, *, expect_failure=False, replay=(), timeout=90, fault=None):
    """Require a single exact call-phase result. A collection error is never a red test."""
    expected = "failed" if expect_failure else "passed"
    try:
        run = subprocess.run([sys.executable, "-I", "-B", "-c", _RUN, test, str(copy / source),
                              str(line), str(marker), expected, json.dumps(replay), str(fault or "")],
                             cwd=copy, timeout=timeout, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env=dict(os.environ, PYTEST_ADDOPTS="", PYTHONPATH=""))
    except subprocess.TimeoutExpired:
        return "timeout"
    if (not run.returncode and marker.is_file() and not marker.is_symlink()
            and marker.stat().st_size == len(expected) and marker.read_bytes() == expected.encode()):
        return ""
    if run.returncode == 72:
        return "symbol_not_called"
    return "expected_assertion_failure" if expect_failure else "test_not_passed"


def verify(book, key, symbol, test, *, trusted=False):
    from .decisions import Decisions, closure

    if not trusted:
        raise ValueError("Verification executes project code. Use --trust-project-commands")
    ledger = Decisions(book)
    with closing(sqlite3.connect(book.path)) as db:
        rows = ledger.current(db)
    row = rows.get(key)
    if not row or not symbol or not test:
        raise ValueError("Specify an existing decision, --symbol and --decision-test")
    source = symbol.partition(":")[0]
    if row["paths"] and not any(Path(source).is_relative_to(p) for p in row["paths"]):
        raise ValueError("Symbol is outside the decision scope")
    parents = closure(row["parents"], {k: v["parents"] for k, v in rows.items()})
    root = book.project.resolve()
    state = {}
    with tempfile.TemporaryDirectory(prefix="modai-decision-") as tmp:
        copy = isolated_copy(root, Path(tmp), state)
        line, stamps = snapshot(copy, book.profile, symbol, test)
        reason = observe(copy, source, line, test, Path(tmp) / "result")
        if (git(copy, "status", "--porcelain").strip() or git(root, "status", "--porcelain").strip()
                or git(copy, "rev-parse", "HEAD").decode().strip() != state["base_commit"]
                or git(root, "rev-parse", "HEAD").decode().strip() != state["base_commit"]
                or snapshot(root, book.profile, symbol, test)[1] != stamps):
            reason = "project_changed"
    receipt = dict(commit=state["base_commit"], symbol=symbol, test=test, files=stamps,
                   parents={p: rows[p]["revision"] for p in parents}, reason=reason,
                   checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    with closing(sqlite3.connect(book.path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = ledger.current(db)
        if any(rows[k] != current.get(k) for k in {key, *parents}):
            raise ValueError("Decision changed during verification")
        db.execute("INSERT INTO decision_checks VALUES(?,?,?)", (key, row["revision"], json.dumps(receipt)))
    return ledger.status(key)


def evaluate(db, rows, workspace, profile):
    """Revalidate only explicitly bound decisions. Never silently downgrade to a plain note."""
    from .decisions import closure, reverse
    result = {key: dict(key=key, revision=row["revision"], status="unverified") for key, row in rows.items()}
    for key, rev, raw in db.execute("""SELECT key, revision, receipt FROM decision_checks
             WHERE rowid IN (SELECT max(rowid) FROM decision_checks GROUP BY key)"""):
        if key not in rows:
            continue
        item = result[key]
        item.update(status="stale", checked_revision=rev, reason="invalid_receipt")
        try:
            proof = json.loads(raw)
            item.update({k: proof[k] for k in ("test", "symbol", "commit", "checked_at", "parents")})
            item["input_count"] = len(proof["files"])
            item["input_sha256"] = hashlib.sha256(json.dumps(proof["files"], sort_keys=True).encode()).hexdigest()
            if rev != rows[key]["revision"]:
                item.update(reason="revision_changed")
            elif proof["reason"]:
                item.update(status="failed", reason=proof["reason"])
            elif any(rows[k]["revision"] != n for k, n in proof["parents"].items()):
                item.update(reason="parent_changed")
            else:
                item.update(reason="input_unavailable")
                if not all(isinstance(n, str) for n in proof["files"]):
                    continue
                files = snapshot(workspace, profile, proof["symbol"], proof["test"])[1]
                changed = sorted(k for k in files.keys() | proof["files"].keys() if files.get(k) != proof["files"].get(k))
                if changed:
                    item.update(reason="inputs_changed", changed=changed)
                else:
                    item.update(status="verified", reason="")
        except (KeyError, ValueError, SyntaxError, OSError, TypeError, AttributeError, RuntimeError):
            continue
    stale = {k for k, v in result.items() if v["status"] in {"stale", "failed"}}
    children = reverse({k: v["parents"] for k, v in rows.items()})
    for k in closure(stale, children) - stale:
        result[k].update(status="blocked", reason="parent_needs_verification")
    return result
