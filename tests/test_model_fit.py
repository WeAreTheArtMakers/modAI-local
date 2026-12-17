"""One line when another installed model clearly suits the conversation and fits in memory now."""

from types import SimpleNamespace

import pytest

from config import Settings
from modai import interactive
from modai.model_fit import advise, billions
from modai.orchestration.scheduler import ResourceSnapshot

GB = 1_000_000_000
ROWS = [
    {"model": "lmstudio:qwen2.5-coder-1.5b-instruct", "loaded": True, "size_bytes": 1.12 * GB, "params": "1.5B"},
    {"model": "lmstudio:google/gemma-4-e2b", "loaded": False, "size_bytes": 5.92 * GB, "params": "2B"},
    {"model": "lmstudio:qwen/qwen3.5-9b", "loaded": False, "size_bytes": 5.98 * GB, "params": "9B"},
    {"model": "lmstudio:gemma-4-e4b-it-ultra-uncensored-heretic", "loaded": False, "size_bytes": 4 * GB,
     "params": "7.5B"},
    {"model": "lmstudio:text-embedding-nomic-embed-text-v1.5", "loaded": False, "size_bytes": 0.08 * GB},
]


@pytest.mark.parametrize("model, params, size, expected", [
    ("lmstudio:qwen2.5-coder-1.5b-instruct", None, None, 1.5),
    ("lmstudio:google/gemma-4-e2b", None, None, 2.0),
    ("lmstudio:qwen3.8-flash-next", "512x1.4B", None, 1.4),  # experts: the active share
    ("lmstudio:phi", None, 3 * GB, 5.0),  # no figure: from the 4-bit size
])
def test_parameters_come_from_lm_studio_then_the_name_then_the_size(model, params, size, expected):
    assert billions(model, size, params) == pytest.approx(expected)


def test_a_small_coder_in_conversation_gets_the_largest_general_model_that_fits():
    advice = advise(ROWS, "lmstudio:qwen2.5-coder-1.5b-instruct", "chat", 5.15 * GB)
    assert advice["model"] == "lmstudio:qwen/qwen3.5-9b" and advice["tight"]
    assert advice["room"] == pytest.approx(6.27 * GB)  # free memory plus the model it would replace


def test_nothing_is_suggested_when_no_better_model_fits():
    assert advise(ROWS, "lmstudio:qwen2.5-coder-1.5b-instruct", "chat", 2 * GB) is None


def test_a_comparable_model_is_not_worth_a_switch():
    rows = ROWS[:2]
    assert advise(rows, "lmstudio:google/gemma-4-e2b", "code", 8 * GB) is None  # 2B general vs 1.5B coder


def test_models_marked_as_safety_removed_are_never_suggested():
    rows = [ROWS[0], ROWS[3]]
    assert advise(rows, "lmstudio:qwen2.5-coder-1.5b-instruct", "chat", 8 * GB) is None


class _UI:
    language = "tr"

    def __init__(self):
        self.events = []

    @staticmethod
    def t(tr, en):
        return tr

    def event(self, kind, message):
        self.events.append((kind, message))


def test_the_hint_names_the_command_and_appears_once(monkeypatch):
    monkeypatch.setattr(interactive, "catalog", lambda agent: ROWS)
    agent = SimpleNamespace(settings=Settings(model="lmstudio:qwen2.5-coder-1.5b-instruct"),
                            resource_probe=lambda: ResourceSnapshot(total_bytes=17_179_869_184, free_percent=30))
    ui = _UI()
    interactive.advice_hint(agent, ui, "chat")
    interactive.advice_hint(agent, ui, "chat")
    assert ui.events == [("hint", "Öneri · sohbet ve genel sorular için qwen/qwen3.5-9b daha uygun (genel model · "
                                  "≈6,0 GB · kullanılabilir bellek ≈6,3 GB · sınırda) · geçmek için "
                                  "/model lmstudio:qwen/qwen3.5-9b")]


def test_no_measurement_no_suggestion(monkeypatch):
    monkeypatch.setattr(interactive, "catalog", lambda agent: ROWS)
    agent = SimpleNamespace(settings=Settings(model="lmstudio:qwen2.5-coder-1.5b-instruct"),
                            resource_probe=lambda: ResourceSnapshot())
    ui = _UI()
    interactive.advice_hint(agent, ui, "chat")
    assert ui.events == []
