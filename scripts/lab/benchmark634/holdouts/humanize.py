import pytest
from humanize import natural_list


@pytest.mark.parametrize("seq,expected", [
    ([], ""), (["Ω"], "Ω"), ([0], "0"), (["a", "b"], "a and b"),
    ([1, 2, 3, 4], "1, 2, 3 and 4"), (["", "x"], " and x"), (["🍏", "ñ", 2], "🍏, ñ and 2"),
])
def test_render(seq, expected):
    original = list(seq)
    assert natural_list(seq) == expected
    assert seq == original
