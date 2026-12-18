"""A local model is never told it may write more than its reply limit can hold.

Observed (qwen2.5-coder 7B and qwen3.5-9b, a bakery stylesheet): told "max 16000 chars" per write, each model began
one large styles.css write; the 4,096-token reply was cut off and MODAI discarded it, twice in two models.
"""

import pytest

import orchestrator


@pytest.mark.parametrize("num_predict, chars", [(4096, 10000), (2048, 5000), (8192, 16000), (1024, 4000), (None, 10000)])
def test_the_write_chunk_fits_the_reply_limit(num_predict, chars):
    assert orchestrator.local_write_chars(num_predict) == chars


def test_the_write_schema_advertises_that_chunk(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime

    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="create index.html", max_write_chars=orchestrator.local_write_chars(4096),
                            retry_backoff_seconds=0)
    write = next(s for s in harness.registry.schemas() if s["function"]["name"] == "write")
    assert write["function"]["parameters"]["properties"]["content"]["maxLength"] == 10000
    assert "10000" in harness._initial_messages()[0]["content"]
