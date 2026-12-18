from __future__ import annotations

import json
import os
import re
import subprocess
import socket
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


PROVIDER_ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "google": "GOOGLE_API_KEY",
    "groq": "GROQ_API_KEY",
}
PROVIDER_KEYCHAIN_SERVICES = {
    "openai": "MODAI OpenAI API Key",
    "anthropic": "MODAI Anthropic API Key",
    "google": "MODAI Google API Key",
    "groq": "MODAI Groq API Key",
}


# Cloud models reached through a signed-in native CLI instead of an API key. The CLI answers as a plain model:
# its own tools, settings, MCP servers and session history are switched off; MODAI keeps tools, checks and receipts.
SUBSCRIPTION_PROVIDERS = {"claude-code": "claude"}
CLAUDE_MODELS = ("sonnet", "opus", "haiku", "fable")
# Context MODAI budgets for a cloud writer (tokens). A local model's loaded window never limits a cloud run.
CLOUD_CONTEXT = {"claude-code": 160_000, "anthropic": 160_000, "openai": 120_000, "google": 120_000}
# Cloud providers MODAI can show screenshots to for the visual design review.
VISION_PROVIDERS = {"claude-code"}
# The stronger model for design judgement (art direction, the design jury); writing stays on the session's model.
DESIGN_MODEL = {"claude-code": "opus"}


class CloudRequestError(RuntimeError):
    """Safe, classified provider failure; remote response bodies are never exposed."""

    def __init__(self, provider: str, code: str, retry_after: int | None = None) -> None:
        self.code = code
        self.retry_after = retry_after
        suffix = f"; retry after {retry_after}s" if retry_after is not None else ""
        super().__init__(f"{provider} request failed: {code}{suffix}")


class MissingAPIKey(RuntimeError):
    """No provider credential was found before making an HTTP request."""


def api_key_for(provider: str) -> str:
    environment_name = PROVIDER_ENV_KEYS[provider]
    value = os.getenv(environment_name, "").strip()
    if value:
        return value
    if os.uname().sysname == "Darwin":
        result = subprocess.run(
            ["security", "find-generic-password", "-s", PROVIDER_KEYCHAIN_SERVICES[provider], "-w"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    raise MissingAPIKey(
        f"{provider} API anahtarı bulunamadı. {environment_name} ayarlayın veya /cloud setup kullanın."
    )


def save_api_key(provider: str, value: str) -> None:
    if not value.strip():
        raise ValueError("API anahtarı boş olamaz")
    if os.uname().sysname != "Darwin":
        raise RuntimeError(f"Bu platformda {PROVIDER_ENV_KEYS[provider]} ortam değişkenini kullanın")
    subprocess.run(
        [
            "security", "add-generic-password", "-U", "-a", os.getenv("USER", "modai"),
            "-s", PROVIDER_KEYCHAIN_SERVICES[provider], "-w", value.strip(),
        ],
        capture_output=True, text=True, timeout=15, check=True,
    )


def contains_obvious_secret(text: str) -> bool:
    patterns = (
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        r"\b(?:(?:sk|rk|pk)-|gsk_|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{16,}\b",
        r"\bAIza[0-9A-Za-z_-]{20,}\b",
        r"(?i:\b(?:password|passwd|secret|api[_ -]?key|access[_ -]?token)\s*[:=]\s*\S+)",
    )
    return any(re.search(pattern, text) for pattern in patterns)


def classify_claude_failure(text: str) -> str:
    """A classified code for a failed Claude Code answer; the text itself is never shown or stored."""
    folded = str(text).casefold()
    if any(word in folded for word in ("log in", "login", "not authenticated", "invalid api key", "oauth")):
        return "authentication"
    # Observed: a spent subscription allowance during a long design benchmark came back as "transient", and each
    # request was retried twice for nothing. The CLI words it in several ways ("hit your limit · resets 11am").
    if re.search(r"usage limit|limit reached|limit will reset|resets? (?:at|in|on)?\s*\d|quota|credit balance|"
                 r"(?:hit|reached) (?:your|the) (?:\w+ )?limit|out of (?:extra )?usage|(?:weekly|session|5-hour) limit",
                 folded):
        return "usage_limit"  # the subscription's own allowance: retrying will not help
    if re.search(r"prompt is too long|context (?:window|length)|too many tokens", folded):
        return "context_overflow"
    if re.search(r"output token|max_tokens|maximum output", folded):
        return "output_limit"
    if re.search(r"rate.?limit|\b429\b|too many requests", folded):
        return "rate_limit"
    return "transient"  # overloaded, 5xx, network: worth asking again


def claude_cli_failure(proc: Any, stream: bool) -> str | None:
    """The failure code of one CLI run, or None when it answered."""
    try:
        events = [json.loads(line) for line in proc.stdout.splitlines() if line.strip().startswith("{")] if stream \
            else [json.loads(proc.stdout)]
        data = next(event for event in reversed(events) if isinstance(event, dict)
                    and (event.get("type") == "result" or not stream))
    except (json.JSONDecodeError, ValueError, StopIteration):
        # Not JSON: the CLI printed its own error. Its words still say whether asking again can help.
        return classify_claude_failure(f"{proc.stdout}\n{getattr(proc, 'stderr', '')}") if proc.returncode else None
    if proc.returncode or data.get("is_error") or data.get("subtype") not in (None, "success"):
        return classify_claude_failure(f"{data.get('result') or ''} {data.get('error') or ''}")
    return None


class CloudClient:
    retry_scale = 1.0  # seconds multiplier for retry pauses; tests set 0

    def __init__(self, provider: str, model: str, timeout: float = 600.0) -> None:
        if provider not in PROVIDER_ENV_KEYS and provider not in SUBSCRIPTION_PROVIDERS:
            raise ValueError("Bulut sağlayıcısı openai, anthropic, google, groq veya claude-code olmalı")
        if not model.strip():
            raise ValueError("Bulut modeli boş olamaz")
        self.provider = provider
        self.model = model
        self.timeout = timeout

    def chat(self, **kwargs: Any) -> dict[str, Any]:
        messages = kwargs.get("messages", [])
        temperature = float(kwargs.get("options", {}).get("temperature", 0.25))
        num_predict = int(kwargs.get("options", {}).get("num_predict", 2048))
        if self.provider == "groq":
            return self._groq(messages, temperature, num_predict, kwargs.get("tools") or [])
        if self.provider == "openai":
            return self._openai(messages, temperature, num_predict)
        if self.provider == "anthropic":
            return self._anthropic(messages, temperature, num_predict)
        if self.provider == "claude-code":
            return self._claude_code(messages)
        return self._google(messages, temperature, num_predict)

    def _request(self, url: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        request = Request(
            url, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", **headers}, method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
                if not isinstance(data, dict):
                    raise CloudRequestError(self.provider, "invalid_response")
                return data
        except HTTPError as exc:
            retry = exc.headers.get("Retry-After") if exc.headers else None
            retry_after = int(retry) if retry and retry.isdecimal() else None
            code = {401: "authentication", 403: "authorization", 408: "timeout", 429: "rate_limit"}.get(exc.code)
            if code is None:
                code = "transient" if exc.code >= 500 else "invalid_request"
            if code == "invalid_request" and self.provider == "groq":
                # Classify unsupported native tools without exposing provider text.
                body = exc.read(4096).decode("utf-8", "replace").lower()
                if ("tool" in body or "function" in body) and any(
                    marker in body for marker in ("unsupported", "not support", "does not support")
                ):
                    code = "unsupported_tools"
            raise CloudRequestError(self.provider, code, retry_after) from exc
        except (URLError, TimeoutError, socket.timeout) as exc:
            raise CloudRequestError(self.provider, "timeout" if isinstance(exc, (TimeoutError, socket.timeout)) else "network") from exc
        except (json.JSONDecodeError, UnicodeError) as exc:
            raise CloudRequestError(self.provider, "invalid_response") from exc

    def _groq(self, messages: list[dict[str, Any]], temperature: float, limit: int,
              tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload: dict[str, Any] = {"model": self.model, "messages": messages,
                                   "temperature": temperature, "max_completion_tokens": limit}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        data = self._request("https://api.groq.com/openai/v1/chat/completions", payload,
                             {"Authorization": f"Bearer {api_key_for('groq')}"})
        choices = data.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise CloudRequestError(self.provider, "invalid_response")
        choice = choices[0]
        message = choice.get("message") or {}
        if not isinstance(message, dict):
            raise CloudRequestError(self.provider, "invalid_response")
        calls = []
        for item in message.get("tool_calls") or []:
            fn = item.get("function") or {}
            try:
                args = json.loads(fn.get("arguments", "{}"))
            except (TypeError, json.JSONDecodeError) as exc:
                raise CloudRequestError(self.provider, "invalid_tool_arguments") from exc
            if not isinstance(args, dict) or not isinstance(fn.get("name"), str):
                raise CloudRequestError(self.provider, "invalid_tool_arguments")
            calls.append({"id": str(item.get("id") or ""), "type": "function",
                          "function": {"name": fn["name"], "arguments": args}})
        usage = data.get("usage") or {}
        if not isinstance(usage, dict) or not {"prompt_tokens", "completion_tokens"}.issubset(usage):
            raise CloudRequestError(self.provider, "usage_unavailable")
        try:
            input_tokens, output_tokens = int(usage["prompt_tokens"]), int(usage["completion_tokens"])
            if input_tokens < 0 or output_tokens < 0:
                raise ValueError("negative usage")
        except (ValueError, TypeError) as exc:
            raise CloudRequestError(self.provider, "invalid_usage") from exc
        reason = str(choice.get("finish_reason") or "stop")
        if getattr(self, "coding", False) and reason != "stop":
            raise CloudRequestError("groq", "incomplete_response")
        return {"message": {"content": str(message.get("content") or ""), "tool_calls": calls},
                **({"model_verified": data["model"] == self.model}
                   if getattr(self, "coding", False) and data.get("model") else {}),
                "prompt_eval_count": input_tokens,
                "eval_count": output_tokens, "done_reason": reason}

    def _openai(self, messages: list[dict[str, Any]], temperature: float, limit: int) -> dict[str, Any]:
        instructions = "\n\n".join(str(item.get("content", "")) for item in messages if item.get("role") == "system")
        conversation = [item for item in messages if item.get("role") in {"user", "assistant"}]
        data = self._request(
            "https://api.openai.com/v1/responses",
            {"model": self.model, "instructions": instructions, "input": conversation, "max_output_tokens": limit,
             **({} if getattr(self, "coding", False) else {"tools": [{"type": "web_search"}]})},
            {"Authorization": f"Bearer {api_key_for('openai')}"},
        )
        if data.get("status") not in (None, "completed"):
            raise CloudRequestError("openai","incomplete_response")
        content = str(data.get("output_text", ""))
        if not content:
            content = "\n".join(
                str(part.get("text", ""))
                for item in data.get("output", []) if isinstance(item, dict)
                for part in item.get("content", []) if isinstance(part, dict) and part.get("type") == "output_text"
            )
        usage = data.get("usage", {})
        return self._writer_result(data, content, usage)

    def _writer_result(self, data, content, usage):
        result = self._normalized(content, usage.get("input_tokens", 0), usage.get("output_tokens", 0))
        name = data.get("model")
        if isinstance(name, str):
            result["model_verified"] = name == self.model or bool(re.fullmatch(
                re.escape(self.model) + r"-[0-9]{4}-?[0-9]{2}-?[0-9]{2}", name))
        return result

    def _anthropic(self, messages: list[dict[str, Any]], temperature: float, limit: int) -> dict[str, Any]:
        system = "\n\n".join(str(item.get("content", "")) for item in messages if item.get("role") == "system")
        conversation = [item for item in messages if item.get("role") in {"user", "assistant"}]
        payload = {"model": self.model, "system": system, "messages": conversation, "max_tokens": limit}
        # Claude Opus 4.7 and newer reject custom sampling parameters.
        version = re.match(r"^claude-(?:opus|sonnet|haiku)-(\d+)(?:-(\d{1,2})(?:-|$))?", self.model)
        if not version or (int(version[1]), int(version[2] or 0)) < (4, 7):
            payload["temperature"] = temperature
        data = self._request(
            "https://api.anthropic.com/v1/messages",
            payload,
            {"x-api-key": api_key_for("anthropic"), "anthropic-version": "2023-06-01"},
        )
        if data.get("stop_reason") not in (None, "end_turn", "stop_sequence"):
            raise CloudRequestError("anthropic","incomplete_response")
        content = "\n".join(str(item.get("text", "")) for item in data.get("content", []) if item.get("type") == "text")
        usage = data.get("usage", {})
        return self._writer_result(data, content, usage)

    def _claude_code(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        """One Claude answer through the user's Claude Code sign-in (claude.ai subscription), without its tools."""
        import tempfile
        from pathlib import Path

        from modai import egress
        from modai.models.logins import native_session

        status, binary, env = native_session("claude", Path.cwd())
        if status == "signed_out":
            raise CloudRequestError(self.provider, "authentication")
        if not binary:
            raise CloudRequestError(self.provider, "not_installed")
        system = "\n\n".join(str(item.get("content", "")) for item in messages if item.get("role") == "system")
        turns = [item for item in messages if item.get("role") in {"user", "assistant"}]
        if len(turns) == 1:
            prompt = str(turns[0].get("content", ""))
        else:  # the conversation so far, then the request it ends with
            prompt = "\n\n".join(f"<{item['role']}>\n{item.get('content', '')}\n</{item['role']}>" for item in turns)
            prompt += "\n\nContinue as the assistant: answer the last user message."
        images = [Path(path) for item in turns for path in (item.get("images") or [])]
        with tempfile.TemporaryDirectory(prefix="modai-claude-") as folder:
            system_file = Path(folder) / "system.txt"
            system_file.write_text(system or "You are a helpful assistant.", encoding="utf-8")
            argv = [binary, "-p", "--output-format", "json", "--tools", "", "--model", self.model,
                    "--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands",
                    "--setting-sources", "", "--system-prompt-file", str(system_file)]
            if images:
                # Screenshots go inside the message itself (no file tools): the visual review of a page.
                import base64
                content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                        "data": base64.b64encode(path.read_bytes()).decode("ascii")}}
                           for path in images[:4]] + [{"type": "text", "text": prompt}]
                prompt = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
                argv[argv.index("--output-format") + 1] = "stream-json"
                argv[2:2] = ["--input-format", "stream-json", "--verbose"]
            # Observed: one transient failure while Claude wrote a stylesheet ended a whole website task. Busy and
            # rate-limited answers are asked again, twice, after a pause; a spent subscription quota is not.
            for attempt in range(3):
                # The CLI opens its own connection; MODAI records where it goes, never what.
                with egress.purpose("cloud model · Claude"):
                    egress.record("api.anthropic.com", 443)
                try:
                    proc = subprocess.run(argv, input=prompt, cwd=folder, env=env, timeout=self.timeout,
                                          capture_output=True, text=True, encoding="utf-8", errors="replace")
                except subprocess.TimeoutExpired as exc:
                    raise CloudRequestError(self.provider, "timeout") from exc
                except OSError as exc:
                    raise CloudRequestError(self.provider, "not_installed") from exc
                code = claude_cli_failure(proc, images)
                if code in {"transient", "rate_limit"} and attempt < 2:
                    import time
                    time.sleep((5, 20)[attempt] * self.retry_scale)
                    continue
                break
        try:
            if images:  # stream-json: the last "result" event carries the answer
                events = [json.loads(line) for line in proc.stdout.splitlines() if line.strip().startswith("{")]
                data = next(event for event in reversed(events) if event.get("type") == "result")
            else:
                data = json.loads(proc.stdout)
        except (json.JSONDecodeError, ValueError, StopIteration) as exc:
            # A failed run that printed plain text carries its classified code (a spent quota, a login problem).
            raise CloudRequestError(self.provider, code if proc.returncode and code else "invalid_response") from exc
        if not isinstance(data, dict):
            raise CloudRequestError(self.provider, "invalid_response")
        text = str(data.get("result") or "")
        if proc.returncode or data.get("is_error") or data.get("subtype") not in (None, "success"):
            raise CloudRequestError(self.provider, classify_claude_failure(text))
        usage = data.get("usage") or {}
        prompt_tokens = sum(int(usage.get(key) or 0) for key in
                            ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        result = self._normalized(text, prompt_tokens, usage.get("output_tokens", 0))
        served = [str(name) for name in (data.get("modelUsage") or {})]
        result["model_verified"] = any(self.model in name or name == self.model for name in served)
        result["model"] = served[0] if served else self.model
        return result

    def _google(self, messages: list[dict[str, Any]], temperature: float, limit: int) -> dict[str, Any]:
        system = "\n\n".join(str(item.get("content", "")) for item in messages if item.get("role") == "system")
        contents = [
            {"role": "model" if item.get("role") == "assistant" else "user", "parts": [{"text": str(item.get("content", ""))}]}
            for item in messages if item.get("role") in {"user", "assistant"}
        ]
        data = self._request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{quote(self.model, safe='')}:generateContent",
            {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
             "generationConfig": {"temperature": temperature, "maxOutputTokens": limit}},
            {"x-goog-api-key": api_key_for("google")},
        )
        candidates = data.get("candidates", [])
        if candidates and candidates[0].get("finishReason") not in (None,"STOP"):
            raise CloudRequestError("google","incomplete_response")
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        content = "\n".join(str(item.get("text", "")) for item in parts)
        usage = data.get("usageMetadata", {})
        result = self._normalized(content, usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0))
        if getattr(self, "coding", False) and data.get("modelVersion"):
            result["model_verified"] = data["modelVersion"] == self.model
        return result

    @staticmethod
    def _normalized(content: str, input_tokens: Any, output_tokens: Any) -> dict[str, Any]:
        return {
            "message": {"content": content.strip(), "tool_calls": []},
            "prompt_eval_count": int(input_tokens or 0), "eval_count": int(output_tokens or 0),
        }
