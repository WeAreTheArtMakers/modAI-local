import pytest
from semver import Version


@pytest.mark.parametrize("major", [0, 1, 9, 501, 123456])
@pytest.mark.parametrize("ending", ["0.1", "17.99-rc.2+meta", "1.0+extra"])
def test_increment(major, ending):
    v = Version.parse(f"{major}.{ending}")
    assert str(v.bump_major()) == f"{major + 1}.0.0"
    assert v.major == major
