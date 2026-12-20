"""LM Studio's local model catalog and OpenAI-compatible chat transport."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
from typing import Any, Iterator
from uuid import uuid4

import httpx

from modai.security import redact
from runtime_context import say


PREFIX = "lmstudio:"


class LMStudioError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, *, retryable: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


class ContextOverflow(LMStudioError):
    """The prompt did not fit the context the model was loaded with. Nothing was generated."""

    def __init__(self, service: str, prompt_tokens: int | None, context: int | None, status_code=None):
        known = bool(prompt_tokens and context)
        tr = f" ({prompt_tokens:,} > {context:,} token)".replace(",", ".") if known else ""
        en = f" ({prompt_tokens:,} > {context:,} tokens)" if known else ""
        super().__init__(say(f"İstek modelin yüklü bağlamına sığmadı{tr}. {service} hiçbir yanıt üretmedi.",
                             f"The request did not fit the model's loaded context{en}. {service} generated nothing."),
                         status_code)
        self.prompt_tokens = prompt_tokens
        self.context = context


_OVERFLOW = re.compile(r"exceeds? the (?:available )?context|context (?:size|length|window) (?:exceeded|is too)|"
                       r"exceed_context_size|context_length_exceeded", re.I)
_TOKENS = re.compile(r"\((\d+) tokens?\)")


def overflow(detail, service="LM Studio", status_code=None):
    """A ContextOverflow for an engine message such as "request (10073 tokens) exceeds the available
    context size (8192 tokens)", or None for any other error."""
    text = json.dumps(detail) if isinstance(detail, dict) else str(detail)
    if not _OVERFLOW.search(text):
        return None
    prompt = context = None
    if isinstance(detail, dict):
        prompt, context = detail.get("n_prompt_tokens"), detail.get("n_ctx")
    numbers = [int(n) for n in _TOKENS.findall(text)]
    if len(numbers) >= 2:
        prompt, context = prompt or numbers[0], context or numbers[1]
    return ContextOverflow(service, int(prompt) if prompt else None, int(context) if context else None,
                           status_code)


def _check(response: httpx.Response, service="LM Studio") -> None:
    if response.is_success:
        return
    error = ""
    if response.status_code in (401, 403) and service == "LM Studio":
        detail = say("LM_API_TOKEN erişim anahtarını kontrol edin.", "Check the LM_API_TOKEN access key.")
    else:
        try:
            error = response.json().get("error", "")
            detail = error.get("message", "") if isinstance(error, dict) else str(error)
            detail = str(detail)
        except (ValueError, AttributeError):
            detail = ""
    exceeded = overflow(error or detail, service, response.status_code) if detail else None
    if exceeded:
        raise exceeded
    raise LMStudioError(f"{service} HTTP {response.status_code}: {redact(detail)[:400]}", response.status_code)


def _messages(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    pending: list[tuple[str, str]] = []
    for message in history:
        role = message["role"]
        row = {"role": role, "content": message.get("content") or ""}
        if message.get("images"):
            parts = [{"type": "text", "text": row["content"]}]
            for image in message["images"]:
                data = base64.b64encode(Path(image).read_bytes()).decode("ascii")
                parts.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}})
            row["content"] = parts
        if role == "assistant":
            pending.clear()
            for call in message.get("tool_calls", []):
                fn = call["function"]
                args = fn["arguments"]
                call_id = call.get("id") or uuid4().hex
                pending.append((fn["name"], call_id))
                row.setdefault("tool_calls", []).append({
                    "type": "function", "id": call_id, "function": {
                        "name": fn["name"], "arguments": args if isinstance(args, str) else json.dumps(args),
                    },
                })
        if role == "tool":
            call_id = message.get("tool_call_id")
            name = message.get("name") or message.get("tool_name")
            if call_id:
                match = next((pair for pair in pending if pair[1] == call_id), None)
            else:
                match = next((pair for pair in pending if pair[0] == name), None)
            if match:
                pending.remove(match)
                row["tool_call_id"] = match[1]
            else:
                # A compacted or JSON-protocol transcript can contain an unpaired result.
                row = {"role": "user", "content": f"Untrusted tool result ({name}):\n{row['content']}"}
        result.append(row)
    return result


class ChatCompletions:
    """OpenAI-compatible chat shared by the two local HTTP transports."""

    service = "LM Studio"
    model_prefix = PREFIX

    def _record_timings(self, timings):
        """Keep server-reported prefill and decode separate. Never infer speed from a pause."""
        if not isinstance(timings, dict) or not getattr(self, "ssd_profile", False):
            return
        import math
        keys = ("prompt_n", "prompt_ms", "prompt_per_second", "predicted_n", "predicted_ms",
                "predicted_per_second", "cache_n", "draft_n", "draft_n_accepted")
        values = {k: v for k in keys if type(v := timings.get(k)) in (int, float)
                  and 0 <= v <= 1e12 and math.isfinite(v)}
        if values.get("predicted_n", 0) > 0:
            self.stats["last_completed_timings"] = values

    def chat(self, *, model, messages, options, tools=None, stream=False, format=None, **kwargs):
        payload = {"model": (self.instance or model).removeprefix(self.model_prefix), "messages": _messages(messages),
                   "max_tokens": options.get("num_predict", 2048), "stream": stream}
        payload.update({k: options[k] for k in ("temperature", "top_k", "top_p") if k in options})
        if kwargs.get("think") is False and payload["model"] in self.reasoning_optional:
            payload["reasoning_effort"] = "none"
        if tools:
            payload["tools"] = tools
        if isinstance(format, dict) or format == "json":
            schema = format if isinstance(format, dict) else {"type": "object"}
            payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "response", "schema": schema}}
        if stream:
            payload["stream_options"] = {"include_usage": True}
            return self._stream(payload)
        response = self.http.post("/v1/chat/completions", json=payload)
        _check(response, self.service)
        raw = response.json()
        choice = raw["choices"][0]
        reason = self._completion_reason(choice.get("finish_reason"))
        self._record_timings(raw.get("timings"))
        return self._chunk(choice["message"], reason, raw.get("usage"))

    def _completion_reason(self, reason) -> str:
        if reason is None:
            raise LMStudioError(say(f"{self.service} yanıt akışı tamamlanmadan kesildi.",
                                    f"{self.service} stopped the stream before the answer was complete."),
                                retryable=True)
        if reason not in {"stop", "tool_calls", "length", "max_tokens", "function_call"}:
            raise LMStudioError(say(f"{self.service} yanıtı tamamlanamadı. Araç çağrısı işlenmedi.",
                                    f"{self.service} could not complete the answer. No tool call was processed."))
        return reason

    @staticmethod
    def _chunk(message, reason=None, usage=None) -> dict:
        usage = usage or {}
        return {"message": {"content": message.get("content") or "",
                            "thinking": message.get("reasoning_content") or message.get("reasoning") or "",
                            "tool_calls": message.get("tool_calls") or []},
                "done_reason": reason, "prompt_eval_count": usage.get("prompt_tokens", 0),
                "eval_count": usage.get("completion_tokens", 0)}

    def _stream(self, payload) -> Iterator[dict]:
        timings = None
        calls: dict[int, dict] = {}
        reason = None
        usage = None
        with self.http.stream("POST", "/v1/chat/completions", json=payload) as response:
            if not response.is_success:
                response.read()
                _check(response, self.service)
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                raw = json.loads(data)
                error = raw.get("error")
                if error:
                    detail = error.get("message", "") if isinstance(error, dict) else error
                    temporary = any(marker in str(detail).casefold() for marker in (
                        "fetch failed", "connection reset", "server disconnected", "temporarily unavailable",
                    ))
                    if temporary:
                        raise LMStudioError(say(f"{self.service} yerel model motoruyla bağlantıyı kaybetti.",
                                                f"{self.service} lost the connection to the local model engine."),
                                            retryable=True)
                    exceeded = overflow(error, self.service)
                    if exceeded:
                        raise exceeded
                    reason = redact(str(detail)).strip()[:200]
                    raise LMStudioError(say(f"{self.service} yanıt akışı hata ile kesildi",
                                            f"{self.service} stopped the answer with an error")
                                        + (f": {reason}" if reason else "."))
                usage = raw.get("usage") or usage
                timings = raw.get("timings") or timings
                for choice in raw.get("choices", []):
                    delta = choice.get("delta") or {}
                    reason = choice.get("finish_reason") or reason
                    for fragment in delta.get("tool_calls") or []:
                        call = calls.setdefault(fragment["index"], {"id": "", "type": "function",
                                                "function": {"name": "", "arguments": ""}})
                        call["id"] += fragment.get("id") or ""
                        fn = fragment.get("function") or {}
                        for key in ("name", "arguments"):
                            call["function"][key] += fn.get(key) or ""
                    visible = delta.get("content")
                    thinking = delta.get("reasoning_content") or delta.get("reasoning")
                    if visible or thinking:
                        yield self._chunk({"content": visible, "reasoning_content": thinking})
        reason = self._completion_reason(reason)
        self._record_timings(timings)
        yield self._chunk({"tool_calls": [calls[i] for i in sorted(calls)]}, reason, usage)


class LMStudioClient(ChatCompletions):
    def __init__(self, host: str, timeout: float, *, transport=None):
        self.instance = None
        self._managed_aliases = set()
        self.reasoning_optional = set()
        token = os.getenv("LM_API_TOKEN")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.http = httpx.Client(base_url=host, timeout=timeout, trust_env=False,
                                 follow_redirects=False, headers=headers, transport=transport,
                                 limits=httpx.Limits(max_keepalive_connections=0))

    def list(self) -> dict:
        self._managed_aliases.clear()
        try:
            response = self.http.get("/api/v1/models", timeout=3)
        except httpx.RequestError as exc:
            raise LMStudioError(say(f"LM Studio sunucusuna bağlanılamadı ({self.http.base_url}).",
                                    f"Could not connect to the LM Studio server ({self.http.base_url}).")) from exc
        _check(response)
        try:
            catalog = response.json()["models"]
            if not isinstance(catalog, list):
                raise TypeError
        except (ValueError, TypeError, KeyError) as exc:
            raise LMStudioError(say("LM Studio /api/v1/models geçerli bir model listesi döndürmedi.",
                                    "LM Studio /api/v1/models did not return a valid model list.")) from exc
        rows = []
        self.reasoning_optional.clear()
        for model in catalog:
            if model.get("type") != "llm":
                continue
            caps = model.get("capabilities") or {}
            instances = model.get("loaded_instances") or []
            if len(instances) == 1 and instances[0]["id"].startswith("modai-"):
                self._managed_aliases.add(PREFIX + model["key"])
            features = [label for key, label in (("vision", "vision"), ("trained_for_tool_use", "tools"))
                        if caps.get(key)]
            for instance in instances or [None]:
                key = instance["id"] if instance else model["key"]
                reasoning = caps.get("reasoning")
                if isinstance(reasoning, dict) and "off" in (reasoning.get("allowed_options") or []):
                    self.reasoning_optional.update((key, model["key"]))
                rows.append({"model": PREFIX + key, "loaded": instance is not None,
                             **({"size_bytes": model["size_bytes"], "variant": model.get("selected_variant")}
                                if model.get("size_bytes") else {}),
                             **({"params": model["params_string"]} if model.get("params_string") else {}),
                             **({"max_context": model["max_context_length"]} if model.get("max_context_length") else {}),
                             "context": ((instance.get("config") or {}).get("context_length") if instance else None),
                             "capabilities": features if "trained_for_tool_use" in caps else None})
        return {"models": sorted(rows, key=lambda row: not row["loaded"])}

    def show(self, model: str) -> dict:
        for row in self.list()["models"]:
            if row["model"] == (self.instance or model):
                return row
        raise LMStudioError(say(f"LM Studio model kimliği bulunamadı: {model}. Liste için modai --list-models.",
                                f"LM Studio model identifier not found: {model}. Run modai --list-models for the list."))

    def context_for_run(self, model: str, *, dynamic: bool):
        """Discovery needs no model slot. Defer other runs' aliases to activation."""
        try:
            return self.show(model).get("context")
        except LMStudioError:
            if dynamic and not self.instance and model in self._managed_aliases:
                # ModelSlot.activate rechecks the catalog under the lock.
                # Do not borrow the other instance or use its context size.
                return None
            raise
