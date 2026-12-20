"""Explicit loopback-only clients for separately managed local engines."""

import os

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


class LoopbackClient(ChatCompletions):
    model_prefix = ""

    def __init__(self, model, timeout, *, transport=None):
        self.instance = None
        self.model = model
        self.reasoning_optional = set()
        if model is not None:
            if not model.startswith(self.prefix) or not valid_id(model[len(self.prefix) :]):
                raise ValueError(f"Select {self.prefix}MODEL_ID from --{self.service.lower()}-models")
            self.instance = model[len(self.prefix) :]
        self.http = httpx.Client(
            base_url=self.host, trust_env=False, timeout=timeout, follow_redirects=False, transport=transport
        )

    def list(self):
        try:
            response = self.http.get("/v1/models", timeout=4)
        except httpx.RequestError as exc:
            raise RuntimeError(
                self.offline_hint
            ) from exc
        _check(response, self.service)
        data = response.json()
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ValueError(f"Invalid {self.service} model catalog")
        return self.catalog([r for r in rows if isinstance(r, dict) and valid_id(r.get("id"))])

    def catalog(self, rows):
        ids = dict.fromkeys(r["id"] for r in rows)
        return {"models": [{"model": self.prefix + key} for key in ids]}

    def show(self, model):
        if model != self.model or not self.instance:
            raise ValueError(f"Unexpected {self.service} model")
        return {"model": model}

    def chat(self, *, model, **kwargs):
        self.show(model)
        return super().chat(model=model, **kwargs)


class MagnitudeClient(LoopbackClient):
    service = "Magnitude"
    prefix = PREFIX
    host = HOST
    offline_hint = "Magnitude is unavailable on 127.0.0.1:10100. Start magnitude serve."


class StrataClient(LoopbackClient):
    compact = None
    service = "Strata"
    prefix = "strata:"
    host = "http://127.0.0.1:8080"
    offline_hint = "Start Strata on 127.0.0.1:8080 and load a model before using --strata-models."

    def __init__(self, model, timeout, *, transport=None):
        port = os.environ.get("MODAI_STRATA_PORT", "8080")
        if not (1 <= len(port) <= 5 and port.isascii() and port.isdecimal() and 1 <= int(port) <= 65535):
            raise ValueError("MODAI_STRATA_PORT must be a port number from 1 to 65535")
        self.host = f"http://127.0.0.1:{int(port)}"
        self.offline_hint = f"Start Strata on 127.0.0.1:{int(port)} and load a model before using --strata-models."
        super().__init__(model, timeout, transport=transport)

    def catalog(self, rows):
        result = {}
        for row in rows:
            # Many unrelated tools use 8080. Require Strata's own text-model metadata.
            arch = row.get("architecture")
            if (row.get("owned_by") != "strata" or not isinstance(arch, dict)
                    or arch.get("output_modalities") != ["text"]
                    or row.get("status") != {"value": "loaded"}):
                continue
            limits = row.get("limit") or {}
            if not isinstance(limits, dict):
                continue
            item = {"model": self.prefix + row["id"]}
            for key in ("context", "output"):
                n = limits.get(key)
                if type(n) is int and 0 < n <= 16_777_216:
                    item[key] = n
            result[row["id"]] = item
        return {"models": list(result.values())}

    def show(self, model):
        super().show(model)
        if self.compact is not None:
            return {"model": model, "context": 2048, "output": 256}
        for row in self.list()["models"]:
            if row["model"] == model:
                return row
        raise ValueError("Strata did not advertise this loaded text model. Check --strata-models.")

    def chat(self, *, model, options, **kwargs):
        limits = self.show(model)
        if self.compact is not None:
            if any(kwargs.get(k) for k in ("stream", "format", "tools", "think")):
                raise ValueError("The Compact slot accepts plain text only")
            text, usage = self.compact.generate(kwargs["messages"], options["num_predict"])
            return self._chunk({"content": text}, "stop", usage)
        if kwargs.get("think") is False:
            # Strata supports reasoning_effort=none. Avoid spending a short
            # insertion's output allowance on hidden reasoning.
            self.reasoning_optional.add(self.instance or model)
        if "output" in limits:
            options = {**options, "num_predict": min(options.get("num_predict", 2048), limits["output"])}
        return ChatCompletions.chat(self, model=model, options=options, **kwargs)
