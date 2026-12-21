import pytest
from colorama.ansitowin32 import AnsiToWin32


@pytest.mark.parametrize("command", ["m", "A", "B", "C", "D"])
@pytest.mark.parametrize("data", ["", "1", "05", "1;30", ";2;0;"])
def test_numbers(command, data):
    values = tuple(int(v) for v in data.split(";") if v)
    default = 1 if command in "ABCD" else 0
    assert AnsiToWin32.extract_params(None, command, data) == (values or (default,))
