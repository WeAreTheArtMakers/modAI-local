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
        regenerate = False
        recovering_length = False
        while True:
            self._model_calls += 1
            self.events.emit("model_started", turn=turns, attempt=retry + 1)
            try:
                gen_kw: dict[str, Any] = {
                    "on_text": lambda text: self.events.emit("text_delta", text=text),
                }
                if self.budget:
                    gen_kw["max_output_tokens"] = self.budget["output"]
                if self._reduced_context_retry and self._runtime_reduced_ctx:
                    gen_kw["_reduced_context"] = True
                prompt = self._prompt(schemas)
                if recovering_length:
                    prompt = [*prompt, {"role": "user", "content":
                              "Output limit reached. Discard the partial answer. Use one short native "
                              "tool call or a one-sentence answer. No analysis or repeated reads."}]
                    gen_kw.update(think_override=False, stream_override=False)
                if regenerate:
                    prompt = [*prompt, {"role": "user", "content":
                              "The last request was invalid and discarded. Generate one small complete "
                              "tool call from scratch. Use only the allowed schemas."}]
                    gen_kw.update(think_override=False, stream_override=False)
                recover = (schemas and getattr(self, "recover_tools", False)
                           and not getattr(self, "_tool_recovery_used", False)
                           and (not self.deadline or time.monotonic() < self.deadline))
                try:
                    response = self.runtime.generate(prompt, schemas, **gen_kw)
                except ToolCompatibilityError as exc:
                    if not recover or not hasattr(exc, "rejected"):
                        raise
                    rejected = exc.rejected
                else:
                    rejected = response if response.tool_calls and (
                        response.truncated or any(c.argument_error for c in response.tool_calls)) else None
                    if (response.truncated and not response.tool_calls
                            and getattr(self, "recover_tools", False)
                            and getattr(self, "recover_length", False)
                            and not recovering_length and not regenerate
                            and not self.session.aborted and not self.session.pending()
                            and (not self.deadline or time.monotonic() < self.deadline)):
                        self._record_usage(response)
                        recovering_length = True
                        self.events.emit("length_recovery", turn=turns, tokens=response.usage.output_tokens)
                        tool_tokens = len(str(schemas)) // 4
                        self.compact(tool_tokens + 96)
                        if self.budget:
                            from .context import estimated_tokens
                            available = self.context.max_tokens - tool_tokens - estimated_tokens(self._prompt(schemas)) - 192
                            if available < 128:
                                return None, report, self._result("paused", "Insufficient recovery context.", report, turns)
                            self.budget["output"] = min(self.budget["output"], available)
                        continue
                    if recovering_length and response.truncated:
                        self._record_usage(response)
                        raise ToolCompatibilityError("Output limit hit twice. No partial response executed.")
                if recover and rejected is not None:
                    self._record_usage(rejected)
                    self._tool_recovery_used = regenerate = True
                    self.events.emit("invalid_tool_regenerated", turn=turns)
                    continue
                if regenerate and (response.truncated or any(c.argument_error for c in response.tool_calls)):
                    self._record_usage(response)
                    raise ToolCompatibilityError("Regenerated tool response incomplete. No calls executed.")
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
                recovery: dict[str, Any] = {
                    "role": "user",
                    "content": (
                        f"LOCAL MODEL REQUEST RECOVERY {retry}/{self.model_retries}. "
                        "The prior request ended before a complete response and no tool call "
                        "from it was executed. Continue from the saved repository. "
                        "Use one small complete tool call; do not repeat completed reads."
                    ),
                }
                if report is not None and report.verdict != "PASS":
                    recovery["content"] += "\n" + self._verification_message(report).get(
                        "content", ""
                    )
                self._messages.append(recovery)
                self._append(recovery)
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
