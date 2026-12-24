"""Select a local transport from the model identifier used in config and the UI."""
from __future__ import annotations

from config import Settings
from .llamacpp import LlamaCppClient, PREFIX as CPP_PREFIX
from .lmstudio import LMStudioClient, PREFIX
from .magnitude import LoopbackClient, MagnitudeClient, StrataClient, PREFIX as MAG_PREFIX


def ollama_client(settings: Settings, timeout: float):
    try:
        from ollama import Client
    except ImportError as exc:
        raise RuntimeError("Ollama Python paketi yok. Önce ./setup.sh çalıştırın.") from exc
    import httpx
    return Client(host=settings.host, trust_env=False, timeout=timeout,
                  limits=httpx.Limits(max_keepalive_connections=0))


def local_client(settings: Settings, model: str, *, timeout: float | None = None):
    timeout = settings.model_timeout_seconds if timeout is None else timeout
    if model.startswith(CPP_PREFIX):
        from pathlib import Path
        from .library import ssd_candidate
        client = LlamaCppClient(model, timeout, settings.context_size)
        client.library_ssd = ssd_candidate(Path(model[len(CPP_PREFIX):]))
        return client
    if model.startswith("mlx:"):
        from .mlx import MlxClient
        return MlxClient(model, timeout, settings.context_size)
    if model.startswith(MAG_PREFIX):
        return MagnitudeClient(model, timeout)
    if model.startswith(StrataClient.prefix):
        return StrataClient(model, timeout)
    if model.startswith(PREFIX):
        if not model[len(PREFIX):].strip():
            raise ValueError("lmstudio: önekinden sonra model kimliği gerekli.")
        return LMStudioClient(settings.lmstudio_host, timeout)
    return ollama_client(settings, timeout)


def local_http(client):
    if isinstance(client, LlamaCppClient) or getattr(client, "service", "") == "MLX":
        return client
    return client.http if isinstance(client, (LMStudioClient, LoopbackClient)) else client._client
