"""External behavioral checks for the pinned text utility."""
import pytest
from funcy import cut_suffix


@pytest.mark.parametrize("text", ["", "kelime", "xxx", "örnek.β", "a b ", "👋.β"])
@pytest.mark.parametrize("suffix", ["", "x", " ", ".β", "ile"])
def test_text(text, suffix):
    assert cut_suffix(text, suffix) == text.removesuffix(suffix)


@pytest.mark.parametrize("value", [b"", b"abc", b"abcabc"])
def test_bytes(value):
    for end in (b"", b"abc"):
        assert cut_suffix(value, end) == value.removesuffix(end)
