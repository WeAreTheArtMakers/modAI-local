"""Explicit loopback-only client for an independently managed Magnitude server."""

import httpx
from .lmstudio import ChatCompletions, _check

PREFIX = "magnitude:"
HOST = "http://127.0.0.1:10100/inference"


def valid_id(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value == value.strip()
        and len(value) <= 512
        and value.isprintable()
    )


class MagnitudeClient(ChatCompletions):
    service = "Magnitude"
    model_prefix = ""

    def __init__(self, model, timeout, *, transport=None):
        self.instance = None
        self.model = model
        self.reasoning_optional = set()
        if model is not None:
            if not model.startswith(PREFIX) or not valid_id(model[len(PREFIX) :]):
                raise ValueError("Select magnitude:MODEL_ID from --magnitude-models")
            self.instance = model[len(PREFIX) :]
        self.http = httpx.Client(
            base_url=HOST, trust_env=False, timeout=timeout, follow_redirects=False, transport=transport
        )

    def list(self):
        try:
            response = self.http.get("/v1/models", timeout=4)
        except httpx.RequestError as exc:
            raise RuntimeError(
                "Magnitude is unavailable on 127.0.0.1:10100. Start magnitude serve."
            ) from exc
        _check(response, self.service)
        data = response.json()
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ValueError("Invalid Magnitude model catalog")
        ids = dict.fromkeys(r["id"] for r in rows if isinstance(r, dict) and valid_id(r.get("id")))
        return {"models": [{"model": PREFIX + key} for key in ids]}

    def show(self, model):
        if model != self.model or not self.instance:
            raise ValueError("Unexpected Magnitude model")
        return {"model": model}

    def chat(self, *, model, **kwargs):
        self.show(model)
        return super().chat(model=model, **kwargs)
