"""Bounded Compact candidates. Only independently checked source reaches the normal write tool."""
from __future__ import annotations

from collections import Counter
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from modai.models.compact import LANGUAGES
from modai.models.window_store import identity
from modai.orchestration.durable import isolated_copy
from modai.orchestration.scheduler import InferencePaused
from modai.quality.independent import integrity
from modai.quality.project import ProjectVerifier
from modai.tools.coding import CodingTools
from .compact_create import project, fresh
from .compact_repair import category, repair
from .neural_memory import compact_history, compact_scope


def check_deadline(harness):
    if (harness.session.pending() or harness.session.aborted or
            harness.deadline is not None and time.monotonic() >= harness.deadline):
        raise InferencePaused("Compact candidate cancelled before delivery")


def syntax_hint(source, suffix, stderr):
    """Report a bounded location, never raw diagnostics or compiler paths."""
    # osacompile can report just a line number or a character range.
    # swiftc reports a line and column.
    message = stderr[:2048].decode(errors="replace")
    match = re.search(r":(\d{1,6}):(?:(\d{1,6}):|[ \t])", message)
    if not match:
        return {}
    value = int(match[1])
    if suffix == ".applescript" and match[2] is not None:
        if value > len(source):
            return {}
        value = source.count("\n", 0, value) + 1
    return {"line": value} if 1 <= value <= source.count("\n")+1 else {}


def evaluate(harness, source):
    """Run only user-authorized project checks in a fresh copy. Emit no raw diagnostics."""
    harness.compact_diagnostic = {}
    protected = harness.coding_tools.protected
    if not protected or not harness.allow_project_commands:
        raise InferencePaused("Candidate checks require protected tests and explicit trust")
    check_deadline(harness)
    with tempfile.TemporaryDirectory(prefix="modai-candidate-") as tmp:
        directory = Path(tmp).resolve()
        root = isolated_copy(harness.workspace, directory, {})
        targets = getattr(harness, "compact_targets", None)
        if isinstance(source, dict):
            if (not isinstance(targets, list) or not 2 <= len(targets) <= 5
                    or targets[0] != harness.compact_create or len(targets) != len(source)
                    or set(source) != set(targets) or any(not name.endswith(".py") for name in targets)):
                raise InferencePaused("Incomplete Compact candidate")
            files = source
        else:
            if isinstance(targets, list) and targets != [harness.compact_create]:
                raise InferencePaused("Incomplete Compact candidate")
            files = {harness.compact_create: source}
        path = root / harness.compact_create

        def intact():
            if integrity(root, protected).verdict != "PASS":
                raise InferencePaused("Candidate changed protected inputs")

        intact()
        if any(not fresh(root, name) or ("/" in name and not isinstance(source, dict))
               for name in files):
            raise InferencePaused("Candidate requires a new source file")
        tools = CodingTools(root, harness.coding_tools.policy, directory / "logs",
                            privacy_profile=harness.privacy_profile)
        tools.protected = protected
        tools.only_paths = set(files)
        for name, body in files.items():
            tools.write(name, body)
        if path.suffix == ".py":
            try:
                for name, body in files.items():
                    compile(body, name, "exec", dont_inherit=True)
            except SyntaxError as exc:
                if exc.lineno:
                    harness.compact_diagnostic = {"line": exc.lineno, "kind": category(exc.msg)}
                return "syntax", []
        elif path.suffix in {".applescript", ".swift"}:
            if path.suffix == ".swift":
                swift = shutil.which("swiftc")
                if not swift:
                    raise InferencePaused("Swift candidate checks require swiftc")
                command = [swift, "-frontend", "-parse", path]
            else:
                command = ["/usr/bin/osacompile", "-o", directory / "check.scpt", path]
            try:
                compiled = subprocess.run(command, cwd=root, timeout=15, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            except (subprocess.TimeoutExpired, OSError) as exc:
                raise InferencePaused("Candidate compiler unavailable or timed out") from exc
            if compiled.returncode < 0:
                raise InferencePaused("Candidate compiler was interrupted")
            if compiled.returncode:
                harness.compact_diagnostic = syntax_hint(source, path.suffix, compiled.stderr)
                if harness.compact_diagnostic:
                    harness.compact_diagnostic["kind"] = category(compiled.stderr[:2048].decode(errors="replace"))
                return "syntax", []
        check_deadline(harness)
        verifier = ProjectVerifier(root, harness.task, tools.bash, privacy_profile=harness.privacy_profile,
                                   full_suite=True)
        verifier.pytest_deadline = harness.deadline
        report = verifier.verify(list(files))
        intact()
        for name, body in files.items():
            path = root / name
            if (path.is_symlink() or not path.is_file() or path.stat().st_size != len(body.encode())
                    or path.read_bytes() != body.encode()):
                raise InferencePaused("Candidate source changed during testing")
        suites = [c for c in report.checks if c.name == "pytest"]
        if len(suites) != 1 or suites[0].details.get("exit_code") not in (0, 1):
            raise InferencePaused("Candidate requires a complete pytest run")
        if report.verdict == "PASS" and suites[0].verdict == "PASS":
            return "passed", []
        names = re.findall(r"(?m)^FAILED [^\n]*?::(test_[A-Za-z0-9_]{1,64})\b", suites[0].details.get("output", ""))
        return "tests", names[:3]


class CandidateSearch:
    orchestra = False
    skip_primary = False
    inference = None
    functions = None
    solver = None

    def __init__(self, engine, state, run_dir, count, learn, persist):
        self.engine, self.persist = engine, persist
        self.state, self.handoff = state, None
        plan = {"search": 3, "grammar": getattr(getattr(engine, "guide", None), "version", None)}
        options = state.get("compact_options", {})
        if getattr(engine, "sync_reads", False) is True:
            engine.scope["sync_reads"] = options["sync_reads"] = plan["sync_reads"] = True
        self.repair = options.get("repair", False)
        self.synthesize = options.get("synthesize", False)
        if self.repair or self.synthesize:
            plan.update(repair=self.repair, synthesize=self.synthesize, search=4)
        self.run_dir = run_dir
        self.repo_repair = options.get("repo_repair", False)
        if self.repo_repair:
            from .repo_repair import VERSION
            engine.scope["repo_repair"] = plan["functions"] = VERSION
        elif options.get("functions"):
            from .compact_functions import VERSION
            engine.scope["functions"] = plan["functions"] = VERSION
        if self.synthesize:
            from modai.models.operation_guide import VERSION
            engine.scope["operations"] = plan["operations"] = VERSION
        writer = ("cpu:" + plan["functions"] if getattr(engine, "cpu_only", False) is True
                  else identity(engine, plan, [], 256))
        scope = compact_scope(state, writer)
        project_key = compact_scope(dict(state, task="", compact_create=engine.language), writer)
        self.history = state["compact_experience"] = dict(scope=scope, learn=learn, trials=[], project_key=project_key)
        self.traces, prior, routes = set(), Counter(), set()
        self.lessons = []
        strategies = ["direct", "concise", "feedback"]
        self.rejected, self.declined = set(), {}
        if learn:
            failures, verified, self.rejected = compact_history(
                run_dir.parent, run_dir, scope, self.declined, self.traces, project_key, prior, routes, self.lessons)
            strategies.sort(key=lambda k: (-verified[k], failures[k], -prior[k]))
            self.history.update(known_signatures=len(self.traces), failed_drafts=len(self.lessons), verified_strategy_counts=dict(prior))
        self.plan = strategies[:count]
        if self.synthesize:
            self.plan[-1] = "synthesis"
        self.exhausted = "exhausted" in routes and not any(verified.values()) if learn else False

    def prompt(self, strategy, original, harness):
        if strategy == "direct":
            return original
        language = LANGUAGES[self.engine.language]
        trials = self.history["trials"]
        hint = "No explanation. " if strategy == "concise" else ""
        if trials:
            recent = trials[-1]
            hint = {"syntax": "Previous code did not compile. Check syntax. ",
                    "tests": "Previous code failed tests. Recheck the required behavior. ",
                    "format": "No explanation. ", "limit": "Use fewer lines. ",
                    "repetition": "Avoid repetition. "}.get(recent.get("previous", recent["result"]), "")
        style = "Raw code only." if strategy == "concise" else "One fenced code block only."
        return [dict(role="user", content=f"{language} code. {hint}{style}\n{harness.task}")]

    def choose(self, harness, original, limit):
        engine = self.engine
        if self.repo_repair:
            from .repo_repair import choose
            return choose(self, harness)
        if self.functions:
            from .compact_functions import choose
            return choose(self, harness, limit)
        if self.skip_primary and self.orchestra and self.handoff and self.exhausted:
            from .compact_handoff import run
            return run(self, harness, original, limit)
        done = len(self.history["trials"])
        for index, strategy in enumerate(self.plan[done:], done):
            check_deadline(harness)
            if self.orchestra and index and not self.synthesize:
                from .compact_orchestra import switch_early
                if switch_early(self):
                    break
            if strategy == "synthesis":
                from .compact_program import synthesize
                response = synthesize(self, harness, index, limit)
                if response:
                    return response
                continue
            prompt = self.prompt(strategy, original, harness)
            # A different prompt must never consume another candidate's KV.
            content = prompt[0]["content"].encode()
            prompt_key = hashlib.sha256(f"{strategy}/{limit}/".encode() + content).hexdigest()
            if prompt_key in self.declined:
                self.history["trials"].append(dict(strategy=strategy, result="duplicate",
                                                   previous=self.declined[prompt_key], prompt_sha256=prompt_key, seconds=0))
                self.persist()
                engine.event("score", f"Compact · {strategy} · skipped a previously rejected prompt")
                continue
            key = hashlib.sha256(content).hexdigest()[:16]
            engine.store.path = engine.store.path.with_name(f"{strategy}-{key}.bin")
            engine.candidate, engine.candidate_error = strategy, None
            progress = None
            if self.history["learn"] and getattr(engine, "guide", None):
                from modai.models.execution import Progress
                progress = engine.guide.progress = Progress(harness.task, engine.language, self.traces)
            engine.event("score", f"Compact · candidate {index + 1}/{len(self.plan)} · {strategy}")
            start = time.monotonic()
            try:
                if index:
                    harness._model_calls += 1
                response = harness.runtime.generate(prompt, [], max_output_tokens=limit,
                                                    stream_override=False, think_override=False)
            finally:
                engine.candidate = None
                if progress:
                    engine.guide.progress = None
            check_deadline(harness)
            if (response.error_code not in (None, "EMPTY_VISIBLE_MODEL_RESPONSE")
                    or response.stop_reason != "stop" or response.truncated):
                raise InferencePaused("Candidate transport incomplete")
            trial = dict(strategy=strategy, prompt_sha256=prompt_key, result=engine.candidate_error or "format")
            if progress and progress.stop and engine.candidate_error == "grammar":
                trial.update(result=progress.stop, rejected_at=len(progress.ids))
                if progress.signature:
                    trial["signature"] = progress.signature
                    self.traces.add(progress.signature)
            if not engine.candidate_error and project(response, harness.workspace, harness.compact_create):
                content = response.tool_calls[0].arguments["content"]
                digest = trial["digest"] = hashlib.sha256(content.encode()).hexdigest()
                if digest in self.rejected:
                    trial["result"] = "duplicate"
                else:
                    trial["result"], trial["failed_tests"] = evaluate(harness, content)
                    if trial["result"] != "passed":
                        self.rejected.add(digest)
                        if self.repair and trial["result"] == "syntax":
                            fixed = repair(self, harness, content, trial, limit)
                            if fixed:
                                harness._record_usage(response)
                                response = fixed
            trial["seconds"] = round(time.monotonic() - start, 3)
            self.history["trials"].append(trial)
            self.persist()
            engine.event("score", f"Compact · {strategy} · {trial['result']}")
            check_deadline(harness)
            if trial["result"] == "passed":
                return response
            harness._record_usage(response)
        if self.handoff:
            from .compact_handoff import run
            return run(self, harness, original, limit)
        return None
