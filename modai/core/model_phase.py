"""Model transport/recovery phase, independent of tool execution and routing."""
from __future__ import annotations
import ast
from copy import deepcopy
import json
import re
import textwrap
import time
from typing import Any
from modai.models.ollama import ToolCompatibilityError
from modai.security import redact


def inspection_format(schemas):
    """Constrain the one fresh generation. An empty object declines the call."""
    choices = []
    for schema in schemas:
        fn = schema["function"]
        choices.append({
            "type": "object",
            "properties": {
                "tool": {"type": "string", "enum": [fn["name"]]},
                "args": fn["parameters"],
            },
            "required": ["tool", "args"],
            "additionalProperties": False,
        })
    return {"anyOf": choices + [{"type": "object", "properties": {}, "additionalProperties": False}]}


def targeted_edit_format(schemas, task, source):
    """A small GGUF can copy a known old line and generate just its replacement."""
    path, excerpt = source
    choices = deepcopy([s for s in schemas if s["function"]["name"] in ("read", "edit")])
    for option in choices:
        fields = option["function"]["parameters"]["properties"]
        fields["path"]["enum"] = [path]
    edits = [s for s in choices if s["function"]["name"] == "edit"]
    if edits and re.search(r"\breturn (?:expression|statement|line)\b", task, re.I):
        try:
            tree = ast.parse(textwrap.dedent(excerpt))
            returns = [node for node in ast.walk(tree) if isinstance(node, ast.Return)]
            if len(returns) == 1 and returns[0].lineno == returns[0].end_lineno:
                old = ast.get_source_segment(textwrap.dedent(excerpt), returns[0])
                if old and len(old) <= 180 and excerpt.count(old) == 1:
                    props = edits[0]["function"]["parameters"]["properties"]
                    props["edits"].update(minItems=1, maxItems=1)
                    props["edits"]["items"]["properties"]["old"]["enum"] = [old]
                    choices = edits
        except (SyntaxError, ValueError, RecursionError):
            pass
    return inspection_format(choices) if choices else None


def displayed_call(text, schemas):
    """A call that the answer only shows: at its start, or after a sentence if it names an offered tool."""
    if re.match(r'^\s*(?:```(?:json)?\s*)?\{\s*"name"\s*:', text) and re.search(r'"arguments"\s*:', text):
        return True
    # Observed with Qwen2.5-Coder 7B on MLX: "Let's fix the bug", then the correct edit in a ```bash block.
    names = {s["function"]["name"] for s in schemas}
    return any(m[1] in names for m in re.finditer(r'\{\s*"name"\s*:\s*"([^"\n]{1,80})"\s*,\s*"arguments"\s*:\s*\{', text))


SMALLER_STEP = (
    "Your {name} call was cut off at the output limit again and discarded; the files are unchanged. Take a much smaller "
    "step: one edit whose old is at most 10 lines copied from the file and whose new is at most 40 lines. "
    "Repair one function now and the others in later steps. Put no reasoning into the code.")


class ModelPhase:
    def _request_model(self, schemas: list[dict[str, Any]], turns: int,
                       report: Any, completion_candidate: bool) -> tuple[Any, Any, Any]:
        retry = 0
        redirect = None
        recovery = None
        inspect_only = invalid_tool = False
        recover_tools = getattr(self, "recover_tools", False)
        while True:
            self._model_calls += 1
            self.events.emit("model_started", turn=turns, attempt=retry + 1 + int(recovery is not None))
            try:
                if prompt := getattr(self, "compact_prompt", None):
                    from .compact_create import project
                    limit = min(256, self.budget["output"]) if self.budget else 256
                    if search := getattr(self, "compact_search", None):
                        response = search.choose(self, prompt, limit)
                        valid = response is not None
                    else:
                        response = self.runtime.generate(prompt, [], max_output_tokens=limit,
                                                         stream_override=False, think_override=False)
                        valid = project(response, self.workspace, self.compact_create)
                    if self.session.pending() or self.session.aborted or not valid:
                        if response is not None:
                            self._record_usage(response)
                        note = "Incomplete or blocked file creation. No write applied."
                        if getattr(self, "repair_repo", False):
                            note = "No verified repository repair. No edit applied."
                        if search:
                            outcomes = [t["strategy"] + " (" + t["result"] + ")" for t in search.history["trials"]]
                            handoff = search.state.get("compact_handoff", {})
                            outcomes.extend("GGUF (" + t["result"] + ")" for t in handoff.get("drafts", []))
                            if handoff and not handoff.get("drafts"):
                                outcomes.append("GGUF (" + handoff["status"] + ")")
                            if outcomes:
                                note += " Candidate outcomes were " + ", ".join(outcomes) + "."
                            note += " Try a different prompt or writer."
                        return None, report, self._result("needs_attention", note, report, turns)
                    self.ssd_insert_target = self.compact_create
                    return response, report, None
                if plan := getattr(self, "ssd_insert_plan", None):
                    from .ssd_edit import alternative, propose
                    self.events.emit("ssd_insertion", path=plan[0], source_bytes=len(plan[1].encode()))
                    task = getattr(self, "insertion_task", self.task)
                    response, valid = propose(self.runtime, task, plan, self.budget["output"] if self.budget else 160,
                                              redirect=redirect)
                    if not valid or self.session.pending() or self.session.aborted:
                        self._record_usage(response)
                        return None, report, self._result("needs_attention",
                            "Incomplete, invalid or interrupted insertion. No edit applied.", report, turns)
                    memory = getattr(self, "patch_memory", None)
                    if memory and memory.repeated_insertion(response.tool_calls[0]):
                        self.events.emit("repeated_patch", path=plan[0])
                        if (redirect or self.deadline is not None and time.monotonic() >= self.deadline
                                or self.session.pending() or self.session.aborted):
                            self._record_usage(response)
                            return None, report, self._result("needs_attention",
                                "Repeated failed insertion blocked. No edit applied.", report, turns)
                        recovered = memory.reconstruct(response.tool_calls[0], plan)
                        if recovered is None:
                            self._record_usage(response)
                            redirect = memory.redirect(alternative(response.tool_calls[0], plan))
                            continue
                        self.events.emit("verified_reconstruction", path=plan[0])
                        response.tool_calls = [recovered]
                    elif (memory and not redirect and (self.deadline is None or time.monotonic() < self.deadline)
                          and memory.analogous(response.tool_calls[0])):
                        self._record_usage(response)
                        self.events.emit("analogous_guard", path=plan[0])
                        redirect = alternative(response.tool_calls[0], plan)
                        continue
                    self.ssd_insert_target = plan[0]
                    return response, report, None
                gen_kw: dict[str, Any] = {
                    "on_text": lambda text: self.events.emit("text_delta", text=text),
                }
                if self.budget:
                    gen_kw["max_output_tokens"] = self.budget["output"]
                if self._reduced_context_retry and self._runtime_reduced_ctx:
                    gen_kw["_reduced_context"] = True
                prompt = self._prompt(schemas)
                if (not recovery and (turns == 1 or getattr(self, "focused_retry", False))
                        and getattr(self, "narrow_edit", False)
                        and self.focused_source and str(getattr(self.runtime, "model", "")).startswith("llamacpp:")):
                    constrained = targeted_edit_format(schemas, self.task, self.focused_source)
                    if constrained:
                        gen_kw["response_format"] = constrained
                live = getattr(self, "live_routing", None)
                if live and not recovery and schemas and (guidance := live.guidance()):
                    prompt = [*prompt, {"role": "user", "content": guidance}]
                    gen_kw.update(think_override=False, stream_override=False)
                if recovery:
                    prompt = [*prompt, {"role": "user", "content": recovery}]
                    gen_kw.update(think_override=False, stream_override=False)
                    if inspect_only or (invalid_tool and schemas and
                                        not str(getattr(self.runtime, "model", "")).startswith("cloud:")):
                        # Small local models may print a sample tool call as Markdown.
                        # Constrain the fresh reply, never parse the discarded example.
                        gen_kw["response_format"] = inspection_format(schemas)
                try:
                    transfer = getattr(self, "transfer", None)
                    if transfer and not self.coding_tools.mutated_paths and transfer.get("hint_bytes"):
                        transfer["prompt_count"] = transfer.get("prompt_count", 0) + 1
                        self.events.emit("transfer_prompt", teacher_run=transfer["run"], sha256=transfer["sha256"],
                                         bytes=transfer["hint_bytes"])
                    from .context import estimated_tokens
                    estimate = estimated_tokens(prompt) + len(json.dumps(schemas)) // 4
                    response = self.runtime.generate(prompt, schemas, **gen_kw)
                    self.context.learn(estimate, response.usage.input_tokens)
                except ToolCompatibilityError as exc:
                    if not hasattr(exc, "rejected"):
                        raise
                    response = exc.rejected
                    if not recover_tools:
                        self._record_usage(response)
                        raise
                    # A rejected compatibility response can be Markdown, broken
                    # JSON or an unknown tool. Never salvage its arguments.
                    if (not recovery and getattr(self, "open_review", False)
                            and not self.coding_tools.mutated_paths):
                        names = {"read", "find", "grep"}
                        if not self.review_listed:
                            names.add("ls")
                        readers = [s for s in schemas if s["function"]["name"] in names]
                        # No inspection tools left (e.g. edit-only phase) must
                        # not turn a failed read into a forced mutation.
                        schemas = readers
                        inspect_only = True
                    invalid_tool = True
                else:
                    # Without opt-in recovery the harness still drops truncated
                    # native batches. A malformed argument invalidates its peers.
                    invalid_tool = (any(c.argument_error for c in response.tool_calls)
                                    or bool(recover_tools and response.truncated and response.tool_calls))
                    # A displayed function envelope is not a tool call. Never
                    # execute or extract the apparent arguments from this reply.
                    # Observed without live routing too: an Ollama Qwen 1.5B printed {"name": "write", ...} in a
                    # Markdown block three turns in a row and the run ended without writing anything.
                    if (recover_tools and schemas and not response.tool_calls
                            and not self.coding_tools.mutated_paths
                            and displayed_call(response.content, schemas)):
                        invalid_tool = True
                    if inspect_only:
                        allowed = {s["function"]["name"] for s in schemas}
                        invalid_tool |= (len(response.tool_calls) != 1 or
                                         response.tool_calls[0].name not in allowed)
                if invalid_tool and recover_tools and self.context.max_tokens >= 16384:
                    from .cut_write import keep
                    if kept := keep(response, schemas, self.coding_tools):
                        self._cut_call = kept.tool_calls[0].id
                        self.events.emit("cut_write_kept", turn=turns, path=kept.tool_calls[0].arguments["path"],
                                         characters=len(kept.tool_calls[0].arguments["content"]))
                        response, invalid_tool = kept, False
                length_cut = (response.truncated and not response.tool_calls
                              and (recovery is not None or (recover_tools and getattr(self, "recover_length", False))))
                if invalid_tool or length_cut:
                    self._record_usage(response)
                    cut_name = response.tool_calls[0].name if invalid_tool and response.truncated and response.tool_calls else ""
                    if (cut_name and recovery and recover_tools and schemas and self.context.max_tokens >= 16384
                            and getattr(self, "_small_steps", 0) < 2 and self.coding_tools.mutated_paths
                            and not (self.session.aborted or self.session.pending()
                                     or (self.deadline and time.monotonic() >= self.deadline))):
                        # Observed (Qwen4 35B 4-bit, a puzzle game): two rewrites of one function were cut and the run
                        # ended with a page that worked except for that function. Ask for a smaller step instead.
                        self._small_steps = getattr(self, "_small_steps", 0) + 1
                        recovery = SMALLER_STEP.format(name=cut_name)
                        self.events.emit("smaller_step", turn=turns, tool=cut_name, count=self._small_steps)
                        continue
                    # One fresh generation per turn. Neither mixed batches nor
                    # incomplete retries may reach tool dispatch or chat history.
                    if (recovery or not recover_tools or (invalid_tool and not schemas)
                            or self.session.aborted or self.session.pending()
                            or (self.deadline and time.monotonic() >= self.deadline)):
                        if invalid_tool and not response.truncated:
                            message = "Invalid tool response discarded. No calls from this response executed."
                            if (getattr(self, "open_review", False) and self.research_brief
                                    and not self.coding_tools.mutated_paths):
                                message += (" For trusted Python projects, try a new local Auto Mode task "
                                            "with --probe-inputs and --trust-project-commands.")
                            raise ToolCompatibilityError(message)
                        raise ToolCompatibilityError("Incomplete response discarded. No calls executed.")
                    if self.budget and response.truncated:
                        # The same limit would cut the same call again.
                        self.budget["output"] = min(self.output_ceiling, 2 * self.budget["output"])
                    if invalid_tool and response.truncated and not inspect_only:
                        recovery = ("Your last tool call was cut off at the output limit and discarded. Start from scratch with one complete, "
                                    f"shorter tool call: at most {int(self.budget['output'] * 2) if self.budget else 1500} "
                                    "characters of content. Continue a file with append in the next step.")
                        self.events.emit("invalid_tool_regenerated", turn=turns, inspect_only=False)
                    elif invalid_tool:
                        recovery = ("The last request was invalid and discarded. Generate one small complete "
                                    "tool call from scratch. Use only the allowed schemas.")
                        if inspect_only:
                            recovery = ("The previous response was discarded. Inspect the repository with one "
                                        "read-only tool. Return only JSON without Markdown. Return {} to stop.")
                        self.events.emit("invalid_tool_regenerated", turn=turns, inspect_only=inspect_only)
                    else:
                        recovery = ("Output limit reached. Discard the partial answer. Use one short native "
                                    "tool call or a one-sentence answer. No analysis or repeated reads.")
                        self.events.emit("length_recovery", turn=turns, tokens=response.usage.output_tokens)
                    tool_tokens = len(str(schemas)) // 4
                    if length_cut or self.context.needs_compaction(self._messages, tool_tokens + 96):
                        self.compact(tool_tokens + 96)
                    if self.budget:
                        from .context import estimated_tokens
                        available = self.context.max_tokens - tool_tokens - int(estimated_tokens(self._prompt(schemas)) * self.context.scale) - 192
                        if available < 128:
                            return None, report, self._result("paused", "Insufficient recovery context.", report, turns)
                        self.budget["output"] = min(self.budget["output"], available)
                    continue
                self._reduced_context_retry = False
                return response, report, None
            except Exception as exc:
                detail = redact(f"{type(exc).__name__}: {exc}")
                self.events.emit(
                    "model_failed", error=detail, transient=self._transient_model_error(exc)
                )
                if (type(exc).__name__ == "ContextOverflow" and getattr(exc, "prompt_tokens", None)
                        and self.context.max_tokens >= 16384 and not getattr(self, "_overflow_retried", False)):
                    # Nothing was generated. The server named the real size: shorten to it and ask once more.
                    self._overflow_retried = True
                    self.context.learn(estimate, exc.prompt_tokens)
                    self.compact(len(json.dumps(schemas)) // 4)
                    self.events.emit("overflow_retry", turn=turns, counted=exc.prompt_tokens, estimated=estimate)
                    continue
                if self.coding_tools.mutated_paths:
                    report = self._verify()
                if isinstance(exc, ToolCompatibilityError):
                    if recovery:
                        self.events.emit("protocol_exhausted", turn=turns)
                    return None, report, self._result(
                        "needs_attention",
                        f"{exc} Session and completed file changes were preserved for resume.",
                        report,
                        turns,
                    )
                if not self._transient_model_error(exc) or retry >= self.model_retries:
                    return None, report, self._timeout_result(
                        exc, report, turns, completion_candidate=completion_candidate
                    )
                retry += 1
                before_compact = len(self._messages)
                self.compact()
                after_compact = len(self._messages)
                retry_message: dict[str, Any] = {
                    "role": "user",
                    "content": (
                        f"LOCAL MODEL REQUEST RECOVERY {retry}/{self.model_retries}. "
                        "The prior request ended before a complete response and no tool call "
                        "from it was executed. Continue from the saved repository. "
                        "Use one small complete tool call; do not repeat completed reads."
                    ),
                }
                if report is not None and report.verdict != "PASS":
                    retry_message["content"] += "\n" + self._verification_message(report).get(
                        "content", ""
                    )
                self._messages.append(retry_message)
                self._append(retry_message)
                self.events.emit(
                    "model_retry",
                    attempt=retry,
                    maximum=self.model_retries,
                    error=detail,
                    delay=self.retry_backoff_seconds * retry,
                    context_before=before_compact,
                    context_after=after_compact,
                )
                self._reduced_context_retry = True
                if self.retry_backoff_seconds:
                    time.sleep(self.retry_backoff_seconds * retry)
