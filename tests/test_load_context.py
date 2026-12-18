"""When MODAI frees memory for a model, it loads that model with the session's context size if it fits.

Observed: LM Studio's own default loads models at 8,192 tokens on first use. After MODAI unloaded qwen for
Gemma 4 E2B, a coding task ran out of reply room in the middle of a stylesheet write, while the home screen
said num_ctx 32768.
"""

from types import SimpleNamespace

import pytest

from modai import interactive

GEMMA = "lmstudio:google/gemma-4-e2b"


class UI:
    language = "en"

    def __init__(self):
        self.events = []

    def t(self, tr, en):
        return en

    def event(self, kind, text):
        self.events.append((kind, text))


def _agent(free_percent=70, total=16_000_000_000, context=32768):
    return SimpleNamespace(settings=SimpleNamespace(lmstudio_host="http://127.0.0.1:1234", context_size=context),
                           resource_probe=lambda: SimpleNamespace(total_bytes=total, free_percent=free_percent),
                           client=None)


@pytest.fixture
def lms(monkeypatch):
    calls = []
    monkeypatch.setattr(interactive, "lms_binary", lambda: "/bin/lms")
    monkeypatch.setattr(interactive, "catalog", lambda agent: [
        {"model": GEMMA, "loaded": False, "size_bytes": 5_919_250_702, "max_context": 131072}])
    monkeypatch.setattr(interactive.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or SimpleNamespace(returncode=0))
    return calls


@pytest.mark.parametrize("free_percent, context", [
    (70, "32768"),  # 11.2 GB usable, 5.3 GB to spare: the configured context
    (50, "16384"),  # 8.0 GB usable, 2.1 GB to spare: a smaller one
])
def test_the_model_is_loaded_with_a_context_that_fits(lms, free_percent, context):
    ui = UI()
    assert interactive.load_for_session(_agent(free_percent), ui, GEMMA) is True
    assert lms == [["/bin/lms", "load", "google/gemma-4-e2b", "-c", context, "-y"]]
    assert ui.events == [("ok", f"google/gemma-4-e2b loaded · context {int(context):,} tokens")]


@pytest.mark.parametrize("agent", [
    _agent(free_percent=45),  # 7.2 GB usable: under 2 GB to spare, LM Studio's default stays
    _agent(context=8192),  # nothing to gain
    SimpleNamespace(settings=SimpleNamespace(lmstudio_host="http://127.0.0.1:1234", context_size=32768), client=None),
    SimpleNamespace(settings=SimpleNamespace(lmstudio_host="http://10.0.0.5:1234", context_size=32768),
                    resource_probe=lambda: SimpleNamespace(total_bytes=16e9, free_percent=70), client=None),
])
def test_without_room_or_a_measurement_lm_studio_decides(lms, agent):
    assert interactive.load_for_session(agent, UI(), GEMMA) is False and lms == []


def test_a_failed_load_falls_back_to_first_use(lms, monkeypatch):
    monkeypatch.setattr(interactive.subprocess, "run", lambda argv, **kw: SimpleNamespace(returncode=1))
    ui = UI()
    assert interactive.load_for_session(_agent(), ui, GEMMA) is False and ui.events == []
