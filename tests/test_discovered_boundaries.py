"""Independent regressions for the read-only defects found in the self-review."""
import pytest

from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy


@pytest.fixture
def reader(tmp_path):
    root = tmp_path / "sample"
    root.mkdir()
    return CodingTools(root, ToolPolicy(Capabilities()), tmp_path / "logs")


def test_exact_multiline_width_includes_one_separator(reader):
    (reader.workspace / "notes").write_text("çay\n東京\n", encoding="utf-8")
    rendered = "    1 | çay\n    2 | 東京"
    for delta in (-1, 0, 1):
        reader.max_output_chars = len(rendered) + delta
        answer = reader.read("notes")
        assert answer["content"] == (rendered if delta >= 0 else rendered.splitlines()[0])
        assert answer["truncated"] is (delta < 0)
        assert answer["end_line"] == (1 if delta < 0 else 2)


def test_clipped_final_row_and_empty_range(reader):
    (reader.workspace / "notes").write_text("first\n" + "ğ" * 10000, encoding="utf-8")
    answer = reader.read("notes", start_line=2)
    assert len(answer["content"]) == 8000
    assert answer["end_line"] == 2 and answer["truncated"]
    empty = reader.read("notes", start_line=3)
    assert empty["content"] == "" and not empty["truncated"]
    (reader.workspace / "notes").write_text("", encoding="utf-8")
    assert reader.read("notes")["truncated"] is False


def test_global_search_limits_do_not_hide_omitted_matches(reader):
    root = reader.workspace
    (root / "one.md").write_text("hit\nhit\n", encoding="utf-8")
    for limit in (0, 1, 2, 3):
        found = reader.grep("hit", limit=limit)
        assert len(found["matches"].splitlines()) == min(limit, 2)
        assert found["truncated"] is (limit < 2)
    (root / "two.md").write_text("hit\n", encoding="utf-8")
    limited = reader.grep("hit", limit=2)
    assert len(limited["matches"].splitlines()) == 2 and limited["truncated"]
    assert not reader.grep("hit", limit=3)["truncated"]
    assert not reader.grep("missing", limit=1)["truncated"]
    reader.max_output_chars = 5
    assert reader.grep("hit", limit=10)["truncated"]
