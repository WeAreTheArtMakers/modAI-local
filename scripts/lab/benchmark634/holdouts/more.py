import pytest
from more_itertools import sliding_window


@pytest.mark.parametrize("width", [0, 1, 2, 3, 4, 12, 21])
@pytest.mark.parametrize("size", [0, 1, 7, 24])
def test_windows(width, size):
    seq = list(range(size))
    if not width:
        with pytest.raises(ValueError):
            list(sliding_window(iter(seq), width))
    else:
        assert list(sliding_window(iter(seq), width)) == [
            tuple(seq[i:i + width]) for i in range(size - width + 1)]
