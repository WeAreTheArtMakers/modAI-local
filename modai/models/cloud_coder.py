"""Explicit cloud writer. The default hybrid delegate remains task-only."""

from modai.models.ollama import OllamaRuntime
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
