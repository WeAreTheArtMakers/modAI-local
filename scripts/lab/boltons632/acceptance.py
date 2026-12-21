"""Separate post-delivery contract checks. Keep outside the target repository."""
import pytest
from boltons.mathutils import Bits
from boltons.setutils import complement


@pytest.mark.parametrize("width", range(1, 17))
def test_width(width):
    limit = 1 << width
    assert Bits(limit - 1, width).as_int() == limit - 1
    for value in (limit, limit + 1):
        with pytest.raises(ValueError):
            Bits(value, width)


def test_zero_width():
    with pytest.raises(ValueError):
        Bits(1, 0)


@pytest.mark.parametrize("left", ["r", "rs", "rst", "tu"])
@pytest.mark.parametrize("right", ["r", "rs", "rst", "tu"])
def test_order(left, right):
    a, b = complement(left), complement(right)
    assert (a <= b) == (set(left) >= set(right))
    assert (a >= b) == (set(left) <= set(right))
