"""Explicit cloud writer. The default hybrid delegate remains task-only."""

import re

from modai.models.ollama import OllamaRuntime, ToolCompatibilityError
from modai.security import redact_data
from providers import CloudClient, CloudRequestError


class CodingTransport(CloudClient):
    coding = True
    identity_confirmed = None

    def chat(self, **kwargs):
        messages = redact_data(kwargs["messages"])
        # Avoid sending inline incomplete key blocks.
        if any("PRIVATE KEY-----" in str(m.get("content", "")) for m in messages):
            raise ValueError("Private key material detected in cloud context")
        data = super().chat(**{**kwargs, "messages": messages})
        # A later matching turn must not erase an earlier ambiguous response.
        self.identity_confirmed = self.identity_confirmed is not False and data.get("model_verified") is True
        if not data.get("prompt_eval_count") or data.get("eval_count", 0) < 0:
            raise CloudRequestError(self.provider, "invalid_usage")
        if not data.get("message", {}).get("content", "").strip():
            raise CloudRequestError(self.provider, "empty_response")
        return data


class CloudCoder(OllamaRuntime):
    provider = "cloud"
    supports_native_tools = False
    paused_reason = None

    def __init__(self, settings):
        super().__init__(
            CodingTransport(
                settings.cloud_provider,
                settings.cloud_model,
                settings.model_timeout_seconds,
            ),
            settings.cloud_model,
            options={
                "num_predict": settings.model_max_output_tokens,
                "temperature": settings.temperature,
            },
            stream=False,
        )

    def _compatibility(self, messages, tools, options, think, on_text, response_format=None):
        """One corrective retry when a tool call came wrapped in prose; a displayed call itself is never run.

        Observed (Claude Sonnet through Claude Code, "add a dark mode toggle button to index.html"): a sentence and
        then the JSON call. MODAI ran nothing and the run ended "needs attention" after its first turn.
        """
        try:
            return super()._compatibility(messages, tools, options, think, on_text, response_format)
        except ToolCompatibilityError as exc:
            rejected = getattr(exc, "rejected", None)
            text = str(getattr(rejected, "content", "") or "")
            xml = bool(re.search(r"<(?:antml:)?(?:invoke|function_calls)\b", text))
            if not xml and not re.search(r'"tool"\s*:', text):
                raise
            retry = [*messages, {"role": "assistant", "content": text}, {"role": "user", "content": (
                ("That reply wrote the tool call as XML text" if xml else "That reply had text around the tool call")
                + ", so MODAI ran nothing. Send that tool call again as one JSON object only, "
                '{"tool": "name", "args": {...}}, with no words before or after it and no code fence.')}]
            return super()._compatibility(retry, tools, options, think, on_text, response_format)
