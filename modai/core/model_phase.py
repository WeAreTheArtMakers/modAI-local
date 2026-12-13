"""Model transport/recovery phase, independent of tool execution and routing."""
from __future__ import annotations
import time
from typing import Any
from modai.models.ollama import ToolCompatibilityError
from modai.security import redact


class ModelPhase:
    def _request_model(self, schemas: list[dict[str, Any]], turns: int,
                       report: Any, completion_candidate: bool) -> tuple[Any, Any, Any]:
        retry = 0
        recovery = None
        recover_tools = getattr(self, "recover_tools", False)
        while True:
            self._model_calls += 1
            self.events.emit("model_started", turn=turns, attempt=retry + 1 + int(recovery is not None))
            try:
                gen_kw: dict[str, Any] = {
                    "on_text": lambda text: self.events.emit("text_delta", text=text),
                }
                if self.budget:
                    gen_kw["max_output_tokens"] = self.budget["output"]
                if self._reduced_context_retry and self._runtime_reduced_ctx:
                    gen_kw["_reduced_context"] = True
                prompt = self._prompt(schemas)
                if recovery:
                    prompt = [*prompt, {"role": "user", "content": recovery}]
                    gen_kw.update(think_override=False, stream_override=False)
                try:
                    response = self.runtime.generate(prompt, schemas, **gen_kw)
                except ToolCompatibilityError as exc:
                    if not hasattr(exc, "rejected"):
                        raise
                    response = exc.rejected
                    if not recover_tools:
                        self._record_usage(response)
                        raise
                    invalid_tool = True
                else:
                    # Without opt-in recovery the harness still drops truncated
                    # native batches. A malformed argument invalidates its peers.
                    invalid_tool = (any(c.argument_error for c in response.tool_calls)
                                    or bool(recover_tools and response.truncated and response.tool_calls))
                length_cut = (response.truncated and not response.tool_calls
                              and (recovery is not None or (recover_tools and getattr(self, "recover_length", False))))
                if invalid_tool or length_cut:
                    self._record_usage(response)
                    # One fresh generation per turn. Neither mixed batches nor
                    # incomplete retries may reach tool dispatch or chat history.
                    if (recovery or not recover_tools or (invalid_tool and not schemas)
                            or self.session.aborted or self.session.pending()
                            or (self.deadline and time.monotonic() >= self.deadline)):
                        raise ToolCompatibilityError("Incomplete response discarded. No calls executed.")
                    if invalid_tool:
                        recovery = ("The last request was invalid and discarded. Generate one small complete "
                                    "tool call from scratch. Use only the allowed schemas.")
                        self.events.emit("invalid_tool_regenerated", turn=turns)
                    else:
                        recovery = ("Output limit reached. Discard the partial answer. Use one short native "
                                    "tool call or a one-sentence answer. No analysis or repeated reads.")
                        self.events.emit("length_recovery", turn=turns, tokens=response.usage.output_tokens)
                    tool_tokens = len(str(schemas)) // 4
                    if length_cut or self.context.needs_compaction(self._messages, tool_tokens + 96):
                        self.compact(tool_tokens + 96)
                    if self.budget:
                        from .context import estimated_tokens
                        available = self.context.max_tokens - tool_tokens - estimated_tokens(self._prompt(schemas)) - 192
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
                if self.coding_tools.mutated_paths:
                    report = self._verify()
                if isinstance(exc, ToolCompatibilityError):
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
