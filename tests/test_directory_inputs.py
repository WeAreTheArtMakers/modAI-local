from pathlib import Path

import pytest

from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy


@pytest.mark.parametrize("method,key", [("ls", "entries"), ("find", "matches")])
def test_regular_file_is_not_an_empty_directory(tmp_path: Path, method, key):
    tools = CodingTools(tmp_path.resolve(), ToolPolicy(Capabilities()), tmp_path / ".logs")
    call = getattr(tools, method)
    (tmp_path / "empty").mkdir()
    (tmp_path / "file.txt").touch()
    assert call(path="empty")[key] == []
    with pytest.raises(FileNotFoundError):
        call(path="missing")
    with pytest.raises(NotADirectoryError):
        call(path="file.txt")
