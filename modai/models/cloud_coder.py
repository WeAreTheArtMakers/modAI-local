"""Explicit cloud writer. The default hybrid delegate remains task-only."""

import json
import re
import uuid

from modai.models.base import ToolCall
from modai.models.ollama import OllamaRuntime, ToolCompatibilityError, _matches_schema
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
        """Up to two corrective retries when a tool call is malformed; a displayed call itself is never run.

        Observed (Claude Sonnet through Claude Code, "add a dark mode toggle button to index.html"): a sentence and
        then the JSON call. MODAI ran nothing and the run ended "needs attention" after its first turn. Later (a
        bakery site, mid-repair): a reply that was not valid JSON at all ended an otherwise healthy cloud run; a
        cloud model has the turns to correct it.
        """
        attempt = messages
        for retry in range(3):
            try:
                return super()._compatibility(attempt, tools, options, think, on_text, response_format)
            except ToolCompatibilityError as exc:
                rejected = getattr(exc, "rejected", None)
                text = str(getattr(rejected, "content", "") or "")
                calls = _call_sequence(text, tools)
                if calls and rejected is not None:
                    # Observed (Claude after a design-jury defect): two edits as two JSON objects in one reply, read
                    # as "malformed" three times over and the run ended. Each is a complete call; run them in order.
                    rejected.tool_calls, rejected.content = calls, ""
                    return rejected
                if retry == 2 or not text.strip():
                    raise
                names = [item["function"]["name"] for item in tools or [] if isinstance(item.get("function"), dict)]
                xml = bool(re.search(r"<(?:antml:)?(?:invoke|function_calls)\b", text))
                wrapped = bool(re.search(r'"tool"\s*:', text)) and not text.strip().startswith("{")
                problem = ("wrote the tool call as XML text" if xml else "had text around the tool call" if wrapped
                           else f"called a tool that is not available now (available: {', '.join(names)})"
                           if "not in the granted tool schemas" in str(exc)
                           else "was not one valid JSON tool call")
                attempt = [*messages, {"role": "assistant", "content": text[:6000]}, {"role": "user", "content": (
                    f"That reply {problem}, so MODAI ran nothing. Send that tool call again as one JSON object only, "
                    '{"tool": "name", "args": {...}}, with no words before or after it and no code fence. Escape '
                    "quotes and backslashes inside strings; write a long file in parts with append.")}]
        raise AssertionError("unreachable")


def _call_sequence(text: str, tools) -> list[ToolCall]:
    """Two or more complete {"tool", "args"} objects one after another, each for a granted tool; else []."""
    text, decoder, values, at = str(text).strip(), json.JSONDecoder(), [], 0
    if not text.startswith("{"):
        return []
    try:
        while at < len(text):
            while at < len(text) and text[at] in " \t\r\n,":
                at += 1
            if at >= len(text):
                break
            value, at = decoder.raw_decode(text, at)
            values.append(value)
    except ValueError:
        return []
    granted = {item["function"]["name"]: item["function"] for item in tools or [] if isinstance(item.get("function"), dict)}
    if len(values) < 2 or not all(isinstance(v, dict) and isinstance(v.get("tool"), str) and isinstance(v.get("args"), dict)
                                  and v["tool"] in granted
                                  and _matches_schema(v["args"], granted[v["tool"]].get("parameters", {}))
                                  for v in values):
        return []
    return [ToolCall(uuid.uuid4().hex, v["tool"], v["args"]) for v in values]
