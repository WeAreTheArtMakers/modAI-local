"""Line numbers in reads, edits and ripgrep output must refer to the same physical rows."""
import pytest

from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy
from modai.quality.line_boundaries import check, edit


@pytest.fixture
def files(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    return CodingTools(root, ToolPolicy(Capabilities(write=True)), tmp_path / "logs")


@pytest.mark.parametrize("sep", ["\f", "\v", "\u2028", "\u2029", "\x85"])
def test_non_newline_characters_do_not_break_numbered_edits(files, sep):
    path = files.workspace / "source.txt"
    path.write_bytes(f"önce{sep}sonra\r\nlast\r\n".encode())
    result = files.read(path.name)
    assert result["total_lines"] == result["end_line"] == 2
    assert result["content"] == f"    1 | önce{sep}sonra\n    2 | last"
    assert result["truncated"] is False
    files.edit(path.name, [{"old": result["content"], "new": result["content"].replace("last", "next")}])
    assert path.read_bytes() == f"önce{sep}sonra\r\nnext\r\n".encode()


@pytest.mark.parametrize("sep", ["\f", "\v", "\u2028", "\u2029", "\x85"])
def test_search_limit_counts_rg_records_not_display_separators(files, sep):
    path = files.workspace / "source.txt"
    path.write_bytes(f"first{sep}end\nsecond\n".encode())
    found = files.grep("first", path=path.name, limit=1)
    assert found["matches"] == f"1:first{sep}end\n"
    assert found["truncated"] is False
    both = files.grep(".", path=path.name, limit=1)
    assert both["matches"] == found["matches"] and both["truncated"] is True


def test_no_observation_and_lossy_repairs_cannot_pass(files):
    assert check("match_rows", {}, files, None) is None
    assert not edit("file_rows", "strip_controls", "lines = data.splitlines()")
    assert not edit("match_rows", "physical_lines", "rows = something_else()")
