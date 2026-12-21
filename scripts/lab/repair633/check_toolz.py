"""External behavioral checks for the pinned sequence utility."""
from itertools import islice, count

import pytest
from toolz import interpose


@pytest.mark.parametrize("factory", [list, tuple, iter])
@pytest.mark.parametrize("items", [(), (1,), ("",), (1, 2), (0, False, None), tuple(range(11))])
def test_finite(factory, items):
    marker = object()
    result = interpose(marker, factory(items))
    assert iter(result) is result
    expected = []
    for index, value in enumerate(items):
        if index:
            expected.append(marker)
        expected.append(value)
    assert list(result) == expected
    assert list(result) == []


def test_lazy():
    assert list(islice(interpose("-", count(2)), 5)) == [2, "-", 3, "-", 4]


def test_propagates_input_errors():
    def broken():
        raise ValueError("bad item")
        yield
    with pytest.raises(ValueError):
        list(interpose("x", broken()))
