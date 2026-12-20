"""Select a split GGUF by its first shard, never a continuation."""
import pytest

from modai.models.llamacpp import PREFIX, identifier


def test_reject_continuation_in_explicit_selection(tmp_path):
    first = tmp_path / "My model-00001-of-00002.gguf"
    second = tmp_path / "My model-00002-of-00002.gguf"
    for shard in (first, second):
        shard.write_bytes(b"GGUF")
    assert identifier(str(first)) == PREFIX + str(first.resolve())
    with pytest.raises(ValueError):
        identifier(str(second))


@pytest.mark.parametrize("name", ["qwen-00000-of-00002.GGUF", "model-2-of-4.gguf", "model-1-of-0.gguf"])
def test_invalid_split_fails_before_loading(name, tmp_path):
    path = tmp_path / name
    path.write_bytes(b"GGUF")
    with pytest.raises(ValueError, match="first GGUF shard"):
        identifier(PREFIX + str(path))
