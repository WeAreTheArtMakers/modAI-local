"""The prompt size the server counted corrects the estimate, and an overflow is shortened instead of ending the run."""
import pytest

from modai.core.context import ContextManager, estimated_tokens
from modai.models.base import ModelResponse, Usage
from modai.models.lmstudio import ContextOverflow
from test_harness import call, harness


def test_learned_size_leads_to_earlier_shortening():
    manager = ContextManager(16384, 2432)
    messages = [{"role": "user", "content": "x" * 12153 * 4}]
    assert not manager.needs_compaction(messages)
    manager.learn(12153, 14864)  # the observed turn before the overflow
    assert manager.needs_compaction(messages)
    manager.learn(1000, 90000)
    assert manager.scale == 1.6
    manager.learn(2000, 1000)
    assert manager.scale == 1.0


def test_small_windows_and_missing_counts_are_unchanged():
    small, large = ContextManager(8192), ContextManager(16384)
    small.learn(5000, 7000)
    large.learn(5000, 0)
    assert small.scale == large.scale == 1.0


@pytest.mark.parametrize("window,again", [(16384, True), (8192, False)])
def test_overflow_is_shortened_once(tmp_path, window, again):
    agent = harness(tmp_path, [ModelResponse(tool_calls=[call(1, "write", path="notes.txt", content="done\n")], usage=Usage(10, 3)),
                               *[ModelResponse(content="Done.")] * 3])
    agent.context.max_tokens = window
    generate, seen = agent.runtime.generate, []

    def refuse_second(messages, tools, **options):
        seen.append(estimated_tokens(messages))
        if len(seen) == 2:
            raise ContextOverflow("llama.cpp", 16522, 16384)
        return generate(messages, tools, **options)

    agent.runtime.generate = refuse_second
    result = agent.run()
    assert (result.status == "completed") == again, result.final
