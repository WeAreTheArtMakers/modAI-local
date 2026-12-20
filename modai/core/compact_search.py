"""Bounded Compact candidates. Only independently checked source reaches the normal write tool."""
from __future__ import annotations

import ast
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
from .compact_create import project
from .neural_memory import compact_history, compact_scope


def check_deadline(harness):
    if (harness.session.pending() or harness.session.aborted or
            harness.deadline is not None and time.monotonic() >= harness.deadline):
        raise InferencePaused("Compact candidate cancelled before delivery")


def evaluate(harness, source):
    """Run only user-authorized project checks in a fresh copy. Emit no raw diagnostics."""
    protected = harness.coding_tools.protected
    if not protected or not harness.allow_project_commands:
        raise InferencePaused("Candidate checks require protected tests and explicit trust")
    check_deadline(harness)
    with tempfile.TemporaryDirectory(prefix="modai-candidate-") as tmp:
        directory = Path(tmp).resolve()
        root = isolated_copy(harness.workspace, directory, {})
        path = root / harness.compact_create

        def intact():
            if integrity(root, protected).verdict != "PASS":
                raise InferencePaused("Candidate changed protected inputs")

        intact()
        if path.exists() or path.is_symlink() or path.parent != root:
            raise InferencePaused("Candidate requires a new source file")
        tools = CodingTools(root, harness.coding_tools.policy, directory / "logs",
                            privacy_profile=harness.privacy_profile)
        tools.protected = protected
        tools.only_paths = {path.name}
        tools.write(path.name, source)
        if path.suffix == ".py":
            try:
                ast.parse(source)
            except SyntaxError:
                return "syntax", []
        elif path.suffix in {".applescript", ".swift"}:
            if path.suffix == ".swift":
                swift = shutil.which("swiftc")
                if not swift:
                    raise InferencePaused("Swift candidate checks require swiftc")
                command = [swift, "-frontend", "-parse", path]
            else:
                command = ["/usr/bin/osacompile", "-o", directory / "check.scpt", path]
            compiled = subprocess.run(command, cwd=root, timeout=15, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if compiled.returncode < 0:
                raise InferencePaused("Candidate compiler was interrupted")
            if compiled.returncode:
                return "syntax", []
        check_deadline(harness)
        verifier = ProjectVerifier(root, harness.task, tools.bash, privacy_profile=harness.privacy_profile,
                                   full_suite=True)
        verifier.pytest_deadline = harness.deadline
        report = verifier.verify([path.name])
        intact()
        if (path.is_symlink() or not path.is_file() or path.stat().st_size != len(source.encode())
                or path.read_bytes() != source.encode()):
            raise InferencePaused("Candidate source changed during testing")
        suites = [c for c in report.checks if c.name == "pytest"]
        if len(suites) != 1 or suites[0].details.get("exit_code") not in (0, 1):
            raise InferencePaused("Candidate requires a complete pytest run")
        if report.verdict == "PASS" and suites[0].verdict == "PASS":
            return "passed", []
        names = re.findall(r"(?m)^FAILED [^\n]*?::(test_[A-Za-z0-9_]{1,64})\b", suites[0].details.get("output", ""))
        return "tests", names[:3]


class CandidateSearch:
    def __init__(self, engine, state, run_dir, count, learn, persist):
        self.engine, self.persist = engine, persist
        self.state, self.handoff = state, None
        plan = {"search": 2, "grammar": getattr(getattr(engine, "guide", None), "version", None)}
        scope = compact_scope(state, identity(engine, plan, [], 256))
        self.history = state["compact_experience"] = dict(scope=scope, learn=learn, trials=[])
        strategies = ["direct", "concise", "feedback"]
        self.rejected, self.declined = set(), {}
        if learn:
            failures, verified, self.rejected = compact_history(run_dir.parent, run_dir, scope, self.declined)
            strategies.sort(key=lambda k: (-verified[k], failures[k]))
        self.plan = strategies[:count]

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
        done = len(self.history["trials"])
        for index, strategy in enumerate(self.plan[done:], done):
            check_deadline(harness)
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
            engine.event("score", f"Compact · candidate {index + 1}/{len(self.plan)} · {strategy}")
            start = time.monotonic()
            try:
                if index:
                    harness._model_calls += 1
                response = harness.runtime.generate(prompt, [], max_output_tokens=limit,
                                                    stream_override=False, think_override=False)
            finally:
                engine.candidate = None
            check_deadline(harness)
            if (response.error_code not in (None, "EMPTY_VISIBLE_MODEL_RESPONSE")
                    or response.stop_reason != "stop" or response.truncated):
                raise InferencePaused("Candidate transport incomplete")
            trial = dict(strategy=strategy, prompt_sha256=prompt_key, result=engine.candidate_error or "format")
            if not engine.candidate_error and project(response, harness.workspace, harness.compact_create):
                content = response.tool_calls[0].arguments["content"]
                digest = trial["digest"] = hashlib.sha256(content.encode()).hexdigest()
                if digest in self.rejected:
                    trial["result"] = "duplicate"
                else:
                    trial["result"], trial["failed_tests"] = evaluate(harness, content)
                    if trial["result"] != "passed":
                        self.rejected.add(digest)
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
