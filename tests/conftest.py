"""Shared test isolation."""

import os

import pytest

import runtime_context


@pytest.fixture(autouse=True)
def _test_host_load(monkeypatch):
    """Give simulated runs a stable load sample in this pytest process.

    The scheduler and all pressure decisions still execute. Pressure tests
    supply their own samples. CLI subprocesses and real labs see the host.
    """
    monkeypatch.setattr(os, "getloadavg", lambda: (1.0, 1.0, 1.0), raising=False)


@pytest.fixture(autouse=True)
def _interface_language():
    """Constructing an Orchestrator sets the interface language for its context; start every test from the default."""
    token = runtime_context._language_context.set("tr")
    yield
    runtime_context._language_context.reset(token)


@pytest.fixture(autouse=True)
def _session_context():
    """Every test starts with the default workspace, internet and privacy context and leaves them as it found them.

    Observed: a CLI test left the internet off and its checkout as the workspace; a later conversation test in the same
    worker then answered "the internet is off" instead of the weather follow-up it expects.
    """
    tokens = [(context, context.set(context.get())) for context in (
        runtime_context._workspace_context, runtime_context._internet_context, runtime_context._privacy_context,
        runtime_context._model_action_context)]
    yield
    for context, token in reversed(tokens):
        try:
            context.reset(token)
        except ValueError:  # set in another context; restore the value instead
            context.set(token.old_value if token.old_value is not token.MISSING else context.get())


@pytest.fixture(autouse=True)
def _no_browser_windows(monkeypatch):
    """The art-direction preview opens a browser window in a real terminal; never during tests."""
    monkeypatch.setenv("MODAI_NO_PREVIEW", "1")


@pytest.fixture(autouse=True)
def _no_mounted_drives(monkeypatch):
    """A drive with models that is plugged in on this Mac must not show up in the simulated libraries."""
    from pathlib import Path
    real = Path.iterdir
    monkeypatch.setattr(Path, "iterdir", lambda path: iter(()) if str(path) == "/Volumes" else real(path))


@pytest.fixture(autouse=True)
def _no_real_memory_room(monkeypatch):
    """The free memory of this Mac must not choose the cache in simulated starts. Tests set their own number."""
    from modai.models import expert_cache, live_cache
    monkeypatch.setattr(expert_cache, "room_mib", lambda: None)
    monkeypatch.setattr(live_cache, "room_mib", lambda: None)
