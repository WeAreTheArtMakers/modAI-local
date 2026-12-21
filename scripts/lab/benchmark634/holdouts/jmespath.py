import jmespath
import pytest


@pytest.mark.parametrize("value,expect", [(0, False), (1, False), (-2, False), ("", True),
                                          ([], True), (None, True), (False, True), (True, False)])
def test_truth(value, expect):
    assert jmespath.search("!@", value) is expect


@pytest.mark.parametrize("s", ["", "x", "öx", "xö", "xx", "xY", "🚦"])
@pytest.mark.parametrize("suffix", ["x", "", "ö"])
def test_compare(s, suffix):
    assert jmespath.search(f"ends_with(@, '{suffix}')", s) is s.endswith(suffix)
