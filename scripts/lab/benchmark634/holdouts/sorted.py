import pytest
from sortedcontainers import SortedList


@pytest.mark.parametrize("size", [0, 1, 3, 100, 2050])
@pytest.mark.parametrize("edges", [(0, 2), (1, 3), (2, 4), (-5, -1), (997, 1005), (6, 4)])
def test_slice(size, edges):
    seq = list(range(size))
    sl = SortedList(reversed(seq))
    i, j = edges
    assert sl[i:j] == seq[i:j]
    assert len(sl) == size
