"""Workspace-scoped transfer of observed Python repairs. No model text is executed."""
from __future__ import annotations

import ast
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from modai.core.decision_evidence import observe, snapshot
from modai.core.work_plan import FILE
from modai.orchestration.durable import git, isolated_copy
from modai.tools.coding import _outside_return


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _run(runs, key, root, profile):
    if not isinstance(key, str) or not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9]{6}", key):
        raise ValueError("Expected one Auto Mode run ID")
    folder = runs / key
    if runs.is_symlink() or folder.is_symlink():
        raise ValueError("Invalid run folder")
    def read(name, limit):
        p = folder / name
        if p.is_symlink() or not p.is_file() or p.stat().st_size > limit:
            raise ValueError("Missing or invalid transfer evidence")
        return p.read_bytes()
    state = json.loads(read("state.json", 4_000_000))
    patch = read("changes.patch", 32_768)
    if not isinstance(state, dict):
        raise ValueError("Invalid session")
    delivery = state.get("delivery") or {}
    ticket = state.get("delivery_ticket") or {}
    base = state.get("base_commit")
    sha = digest(patch)
    if (not patch or not re.fullmatch(r"[a-f0-9]{40,64}", str(base))
            or state.get("workspace") != str(root.resolve())
            or state.get("engine") != "coding-harness" or not state.get("auto_mode")
            or not state.get("isolated") or state.get("status") != "completed"
            or state.get("phase") != "complete" or state.get("inherited_paths")
            or state.get("transfer_from") or state.get("rollback")
            or not isinstance(state.get("verification"), dict) or state["verification"].get("verdict") != "PASS"
            or not isinstance(ticket, dict) or not isinstance(delivery, dict)
            or ticket.get("profile") != profile or ticket.get("base") != base
            or ticket.get("sha256") != sha or delivery.get("sha256") != sha
            or delivery.get("base_commit") != base or delivery.get("verdict") != "PASS"
            or delivery.get("pytest_timed_out") or not isinstance(delivery.get("pytest_counts"), dict)
            or not delivery["pytest_counts"].get("passed")):
        raise ValueError("Expected a completed isolated repair with matching project, profile and clean delivery")
    checks = delivery.get("checks")
    if not isinstance(checks, list) or not {"pytest", "test_integrity"} <= {
            c.get("name") for c in checks if isinstance(c, dict) and c.get("verdict") == "PASS"}:
        raise ValueError("Missing clean pytest and protected test evidence")
    return state, patch


def _function(text, name):
    tree = ast.parse(text)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    if len(functions) != 1:
        raise ValueError("Select one top-level Python function")
    fn = functions[0]
    args = fn.args
    if (len(args.args) != 1 or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg
            or args.defaults or fn.decorator_list
            or any(isinstance(n, (ast.Lambda, ast.ClassDef, ast.AsyncFunctionDef, ast.Global, ast.Nonlocal))
                   or isinstance(n, ast.FunctionDef) and n is not fn for n in ast.walk(fn))):
        raise ValueError("Transfer requires one ordinary positional parameter")
    returns = [n for n in ast.walk(fn) if isinstance(n, ast.Return)]
    if len(returns) != 1 or returns[0].value is None:
        raise ValueError("Transfer requires one return value")
    return tree, fn, returns[0].value


def _shape(text, name):
    """Allow only a consistent parameter rename or formatting in the source AST."""
    tree, fn, _ = _function(text, name)
    arg = fn.args.args[0]
    for statement in fn.body:
        for n in ast.walk(statement):
            if isinstance(n, ast.Name) and n.id == arg.arg:
                n.id = "<parameter>"
    arg.arg = "<parameter>"
    return digest(ast.dump(tree).encode())


# A closed vocabulary avoids storing literals, user names or source snippets.
_CALLS = {"tuple", "list", "set", "str", "int", "float", "bool", "sorted", "sum", "min",
          "max", "len", "abs", "round", "any", "all", "map", "filter", "reversed", "frozenset"}


def _input(old):
    if (isinstance(old, ast.Call) and isinstance(old.func, ast.Name) and old.func.id in _CALLS
            and len(old.args) == 1 and not old.keywords):
        return old.args[0]
    return old


def example_for(receipt, excerpt):
    """Resolve the placeholder in the current local excerpt, never in a tool call."""
    name = receipt["symbol"].partition(":")[2]
    _, _, old = _function(excerpt, name)
    shared = _input(old)
    expression = ast.get_source_segment(excerpt, shared)
    if not expression or len(expression.encode()) > 128 or "\n" in expression:
        raise ValueError("Input expression exceeds the transfer budget")
    if not isinstance(shared, (ast.Call, ast.Name, ast.Subscript, ast.Attribute)):
        expression = "(" + expression + ")"
    pattern = receipt["pattern"]
    if "for item in" in pattern and re.search(r"\bitem\b", expression):
        raise ValueError("Ambiguous transfer binding")
    result = re.sub(r"\bitems\b", lambda _: expression, pattern)
    if len(result.encode()) > 480:
        raise ValueError("Transfer example exceeds the context budget")
    return result


def _pattern(before, after, name):
    if _outside_return(before, name) != _outside_return(after, name):
        raise ValueError("Only one return expression may change")
    _, fn, old = _function(before, name)
    _, _, new = _function(after, name)
    shared = _input(old)
    if not any(isinstance(n, ast.Name) and n.id == fn.args.args[0].arg for n in ast.walk(shared)):
        raise ValueError("The repair must transform the function input")
    key = ast.dump(shared)

    def render(node, variable=None):
        if ast.dump(node) == key:
            return "items"
        if isinstance(node, ast.Name):
            if node.id == variable:
                return "item"
            if node.id in _CALLS:
                return node.id
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in _CALLS and not node.keywords):
            return node.func.id + "(" + ", ".join(render(a, variable) for a in node.args) + ")"
        if isinstance(node, ast.GeneratorExp) and len(node.generators) == 1 and variable is None:
            g = node.generators[0]
            if isinstance(g.target, ast.Name) and not g.ifs and not g.is_async and g.target.id != fn.args.args[0].arg:
                return render(node.elt, g.target.id) + " for item in " + render(g.iter)
        raise ValueError("Unsupported expression. No repair pattern saved")
    left, right = render(old), render(new)
    if "items" not in right or left == right or len(left + right) > 164:
        raise ValueError("No reusable input transformation")
    return left + " -> " + right


def _index(db):
    db.execute("""CREATE TABLE IF NOT EXISTS repair_transfer(
        run TEXT PRIMARY KEY, data TEXT NOT NULL, symbol TEXT NOT NULL)""")
    if "symbol" not in {c[1] for c in db.execute("PRAGMA table_info(repair_transfer)")}:
        db.execute("ALTER TABLE repair_transfer ADD COLUMN symbol TEXT")
    db.execute("CREATE INDEX IF NOT EXISTS transfer_symbol ON repair_transfer(symbol)")
    # An interrupted migration may have committed the column but not its values.
    for key, data in db.execute("SELECT run, data FROM repair_transfer WHERE symbol IS NULL").fetchall():
        db.execute("UPDATE repair_transfer SET symbol=? WHERE run=?", (json.loads(data)["symbol"], key))


def _probe(root, symbol, test, profile, folder, *, red):
    source = symbol.split(":")[0]
    line, stamps = snapshot(root, profile, symbol, test)
    before = git(root, "write-tree")
    head = git(root, "rev-parse", "HEAD")
    reason = observe(root, source, line, test, folder / "result", expect_failure=red)
    if reason:
        raise ValueError("Transfer test refused: " + reason)
    if (git(root, "write-tree") != before or git(root, "rev-parse", "HEAD") != head
            or git(root, "diff", "--name-only") or git(root, "ls-files", "--others", "--exclude-standard")
            or snapshot(root, profile, symbol, test)[1] != stamps):
        raise ValueError("Transfer test changed the checkout")
    return stamps


def learn(archive, runs, root, profile, key, symbol, test, *, trusted=False):
    if not trusted:
        raise ValueError("Learning requires --trust-project-commands")
    state, patch = _run(runs, key, root, profile)
    path, _, name = symbol.partition(":")
    if not name or state.get("changed_paths") != [path] or path == test.split("::")[0]:
        raise ValueError("Expected one changed Python source file and a separate test")
    with tempfile.TemporaryDirectory(prefix="modai-learn-") as tmp:
        for red in (True, False):
            folder = Path(tmp) / ("before" if red else "after")
            folder.mkdir()
            copy_state = {}
            copy = isolated_copy(root, folder, copy_state)
            if copy_state["base_commit"] != state["base_commit"]:
                raise ValueError("Learn on the clean source commit before applying the patch")
            if red:
                stamps = _probe(copy, symbol, test, profile, folder, red=True)
                original = (copy / path).read_text(encoding="utf-8")
            else:
                file = folder / "candidate.patch"
                file.write_bytes(patch)
                git(copy, "apply", "--index", "--", str(file))
                if (git(copy, "diff", "--cached", "--name-only", "-z").decode() != path + "\0"
                        or git(copy, "diff", "--cached", "--summary")):
                    raise ValueError("Unexpected transfer scope or mode change")
                snapshot(copy, profile, symbol, test)
                pattern = _pattern(original, (copy / path).read_text(encoding="utf-8"), name)
                _probe(copy, symbol, test, profile, folder, red=False)
    if snapshot(root, profile, symbol, test)[1] != stamps:
        raise ValueError("Project changed during learning")
    model = str(state.get("model", ""))
    teacher = model if re.fullmatch(r"cloud:[\w.-]+:[\w.-]{1,96}", model) else "local"
    receipt = dict(run=key, symbol=symbol, test=test, teacher=teacher, sha256=digest(patch),
                   confirmed=state.get("cloud_model_confirmed") is True, base=state["base_commit"],
                   pattern=pattern, shape=_shape(original, name), files=stamps,
                   learned_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    with closing(sqlite3.connect(archive.path)) as db, db:
        _index(db)
        db.execute("INSERT OR REPLACE INTO repair_transfer(run,data,symbol) VALUES(?,?,?)",
                   (key, json.dumps(receipt), symbol))
    return inspect(archive, runs, root, root, profile, key)


def inspect(archive, runs, root, workspace, profile, key):
    with closing(sqlite3.connect(archive.path)) as db, db:
        _index(db)
        entry = db.execute("SELECT data FROM repair_transfer WHERE run=?", (key,)).fetchone()
    if not entry:
        raise ValueError("Unknown repair for this project and privacy profile")
    info = json.loads(entry[0])
    files = info.pop("files")
    shape = info.pop("shape")
    info.update(status="stale", input_count=len(files))
    try:
        state, patch = _run(runs, key, root, profile)
        if (digest(patch) != info["sha256"] or state["base_commit"] != info["base"]
                or info["run"] != key or not re.fullmatch(r"[a-z(), ]+ -> [a-z(), ]+", info["pattern"])):
            return info
        path, _, name = info["symbol"].partition(":")
        _, current = snapshot(workspace, profile, info["symbol"], info["test"])
        changed = sorted(k for k in current.keys() | files.keys() if current.get(k) != files.get(k))
        incompatible = list(changed)
        if path in current and path in changed and _shape((workspace / path).read_text(encoding="utf-8"), name) == shape:
            incompatible.remove(path)
        if incompatible:
            info["changed"] = incompatible[:10]
            return info
        info.update(status="ready", match="equivalent" if changed else "exact")
    except (ValueError, SyntaxError, OSError, RecursionError):
        pass
    return info


def _proposed_source(text, info):
    """Reconstruct a candidate inside a throwaway tree only. Validate the AST round trip."""
    name = info["symbol"].partition(":")[2]
    _, _, value = _function(text, name)
    # Bind only the right-hand side. The current input might itself contain " -> ".
    right = info["pattern"].partition(" -> ")[2]
    expression = example_for({**info, "pattern": right}, text)
    lines = text.encode().split(b"\n")
    lines[value.lineno-1:value.end_lineno] = [
        lines[value.lineno-1][:value.col_offset] + expression.encode() +
        lines[value.end_lineno-1][value.end_col_offset:]]
    candidate = b"\n".join(lines).decode()
    if _pattern(text, candidate, name) != info["pattern"]:
        raise ValueError("Ambiguous candidate binding")
    return candidate


def _neighbors(copy, info):
    """Find up to two extra pytest examples that call this function directly."""
    test_path, _, node = info["test"].partition("::")
    name = info["symbol"].partition(":")[2]
    tree = ast.parse((copy / test_path).read_text(encoding="utf-8"))
    found = []
    for fn in tree.body:
        if (not isinstance(fn, ast.FunctionDef) or fn.name == node or
                not fn.name.startswith("test_") or fn.decorator_list):
            continue
        if any(isinstance(child, ast.Call) and
               (getattr(child.func, "id", None) == name or getattr(child.func, "attr", None) == name)
               for assertion in ast.walk(fn) if isinstance(assertion, (ast.Assert, ast.With))
               for child in ast.walk(assertion)):
            found.append(test_path + "::" + fn.name)
            if len(found) == 2:
                break
    return found


def _rehearse(workspace, folder, info, stamps, profile):
    """Require the adapted candidate to pass before spending a learner request."""
    folder.mkdir()
    copy = isolated_copy(workspace, folder, {})
    symbol, test = info["symbol"], info["test"]
    source = symbol.partition(":")[0]
    if snapshot(copy, profile, symbol, test)[1] != stamps:
        raise ValueError("Target changed before rehearsal")
    path = copy / source
    path.write_text(_proposed_source(path.read_text(encoding="utf-8"), info), encoding="utf-8")
    git(copy, "--literal-pathspecs", "add", "--", source)
    cases = [test, *_neighbors(copy, info)]
    for index, node in enumerate(cases):
        evidence = folder / str(index)
        evidence.mkdir()
        _probe(copy, symbol, node, profile, evidence, red=False)
    return {"verdict": "PASS", "tests": cases, "candidate_sha256": digest(path.read_bytes())}


def prepare(archive, runs, root, workspace, profile, key, task, *, trusted=False):
    info = inspect(archive, runs, root, workspace, profile, key)
    path, _, name = info["symbol"].partition(":")
    if (not trusted or info["status"] != "ready" or set(FILE.findall(task)) != {path}
            or not re.search(r"\b" + re.escape(name) + r"\s*\(", task)):
        raise ValueError("Transfer requires current evidence, permission and the named file and function")
    with tempfile.TemporaryDirectory(prefix="modai-transfer-") as tmp:
        folder = Path(tmp)
        state = {}
        copy = isolated_copy(workspace, folder, state)
        stamps = _probe(copy, info["symbol"], info["test"], profile, folder, red=True)
        info["rehearsal"] = _rehearse(workspace, folder / "trial", info, stamps, profile)
        if snapshot(workspace, profile, info["symbol"], info["test"])[1] != stamps:
            raise ValueError("Target changed while confirming the failure")
    return info


def validate_candidate(harness):
    """Repeat the selected observation on the learner's code before clean delivery."""
    from modai.quality.project import CheckResult
    root = harness.workspace
    info = harness.transfer
    path, name = info["symbol"].partition(":")[::2]
    try:
        if not harness.allow_project_commands or harness.coding_tools.mutated_paths != {path}:
            raise ValueError("Expected one trusted transfer target")
        line, stamps = snapshot(root, harness.privacy_profile, info["symbol"], info["test"])
        original = git(root, "show", "HEAD:" + path).decode()
        edited = (root / path).read_text(encoding="utf-8")
        if original == edited or _outside_return(original, name) != _outside_return(edited, name):
            raise ValueError("Transfer changed more than the selected return expression")
        with tempfile.TemporaryDirectory(prefix="modai-target-") as tmp:
            tests = [info["test"], *_neighbors(root, info)] if info.get("rehearsal") else [info["test"]]
            for index, node in enumerate(tests):
                failure = observe(root, path, line, node, Path(tmp) / str(index))
                if failure:
                    break
        if failure or snapshot(root, harness.privacy_profile, info["symbol"], info["test"])[1] != stamps:
            raise ValueError(failure or "Target changed during transfer verification")
        return CheckResult("transfer_test", "PASS", [], {"node": info["test"]})
    except (ValueError, OSError, SyntaxError, RuntimeError) as exc:
        return CheckResult("transfer_test", "FAIL", [str(exc)[:260]], {})


def confirm(harness):
    """No final model call is needed for a single return edit after all gates pass."""
    if harness.session.pending() or harness.session.aborted:
        return None
    report = harness._verify()
    passed = {c.name for c in report.checks if c.verdict == "PASS"}
    if (report.verdict == "PASS" and {"pytest", "test_integrity", "transfer_test"} <= passed
            and not harness.session.pending() and not harness.session.aborted):
        harness.transfer["verified_stop"] = True
        return report
    return None


def choose(archive, runs, root, workspace, profile, task, model):
    """Bound lookup work independently of project lifetime. Pin one teacher per run."""
    from statistics import median
    from modai.core.project_history import _entries

    paths = set(FILE.findall(task))
    names = set(re.findall(r"\b([A-Za-z_]\w*)\s*\(", task))
    if len(paths) != 1 or len(names) != 1:
        raise ValueError("Automatic transfer needs one explicit file and function")
    symbol = next(iter(paths)) + ":" + next(iter(names))
    with closing(sqlite3.connect(archive.path)) as db, db:
        _index(db)
        keys = [r[0] for r in db.execute(
            "SELECT run FROM repair_transfer WHERE symbol=? ORDER BY rowid DESC LIMIT 8", (symbol,))]
    choices = {}
    for key in keys:
        info = inspect(archive, runs, root, workspace, profile, key)
        if info["status"] == "ready":
            choices[key] = dict(info=info, seconds=[], failures=0)
    if not choices:
        raise ValueError("No current verified pattern for this function")
    for directory, state in _entries(root, runs):
        row = choices.get(state.get("transfer_from")) if isinstance(state.get("transfer_from"), str) else None
        if not row or state.get("model") != model or not state.get("isolated"):
            continue
        try:
            info = row["info"]
            previous = state["transfer"]
            if (previous.get("sha256") != info["sha256"] or previous.get("test") != info["test"]
                    or previous.get("symbol") != symbol or previous.get("learned_at") != info["learned_at"]):
                continue
            if state["status"] == "needs_attention" and state.get("rollback", {}).get("restored"):
                row["failures"] += 1
                continue
            ticket, delivery = state["delivery_ticket"], state["delivery"]
            passed = {c["name"] for c in state["verification"]["checks"] if c.get("verdict") == "PASS"}
            patch = directory / "changes.patch"
            seconds = float(state["elapsed_seconds"])
            if (state["status"] == "completed" and state["verification"]["verdict"] == "PASS"
                    and delivery["verdict"] == "PASS" and ticket["profile"] == profile
                    and {"pytest", "test_integrity", "transfer_test"} <= passed
                    and 0 < seconds <= 86400 and not patch.is_symlink() and patch.stat().st_size <= 32768
                    and ticket["sha256"] == delivery["sha256"] == digest(patch.read_bytes())):
                row["seconds"].append(seconds)
        except (KeyError, ValueError, OSError, TypeError, AttributeError):
            continue

    def score(row):
        samples = row["seconds"]
        # Reliability first. One fast observation is not a speed estimate.
        return ((len(samples) + 1) / (len(samples) + row["failures"] + 2),
                len(samples), -median(samples) if len(samples) >= 2 else 0)
    selected = max(choices.values(), key=score)
    samples = selected["seconds"]
    return dict(run=selected["info"]["run"], ready=len(choices), verified=len(samples),
                rollbacks=selected["failures"], median_seconds=median(samples) if len(samples) >= 2 else None)
