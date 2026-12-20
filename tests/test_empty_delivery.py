"""A fresh project has no observed deliveries."""
from modai.models.experience import per_delivery


def test_empty_cost_history():
    assert per_delivery([], 0) == {}
    assert per_delivery([], 1) == {}


def test_nonempty_history_keeps_original_units():
    assert per_delivery([{"seconds": 4}, {"seconds": 2}], 2) == {"seconds": 3}
    assert per_delivery([{"seconds": 4}], 0) == {}
    assert per_delivery([{"seconds": 4, "usd": 2}, {"seconds": 2}], 1) == {"seconds": 6}
