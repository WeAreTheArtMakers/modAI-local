"""Small models garble edit text in two recognizable ways; MODAI undoes them only when the result is unambiguous.

Observed (Gemma 4 E2B, fixing a mobile overflow in styles.css): old was
"  47: .bread-item {\\n  48:     flex: 1;..." with line numbers copied and newlines written as backslash-n.
Three attempts failed and the run ended "needs attention" with the page broken on phones.
"""

import pytest

from modai.tools.coding import CodingTools, repair_edit_text
from modai.tools.policy import Capabilities, ToolPolicy

CSS = ("body {\n    margin: 0;\n}\n\n.bread-item {\n    flex: 1;\n    border: 1px solid #ddd;\n"
       "    padding: 15px;\n    border-radius: 6px;\n}\n")
CSS_AT_47 = "".join(f"/* line {n} */\n" for n in range(1, 47)) + CSS[CSS.index(".bread-item"):]
OBSERVED_OLD = ("  47: .bread-item {\\n  48:     flex: 1;\\n  49:     border: 1px solid #ddd;\\n  50:     padding: 15px;"
                "\\n  51:     border-radius: 6px;\\n  52: }")
OBSERVED_NEW = ("  47: .bread-item {\\n  48:     flex: 1;\\n  49:     border: 1px solid #ddd;\\n  50:     padding: 15px;"
                "\\n  51:     border-radius: 6px;\\n  52:     max-width: 100%;\\n  53:     overflow-x: auto;\\n  54: }")


def _tools(tmp_path, text=CSS, name="styles.css"):
    (tmp_path / name).write_text(text, encoding="utf-8")
    return CodingTools(tmp_path, ToolPolicy(Capabilities(read=True, write=True)), tmp_path / "logs")


def test_the_observed_edit_applies(tmp_path):
    _tools(tmp_path, CSS_AT_47).edit("styles.css", [{"old": OBSERVED_OLD, "new": OBSERVED_NEW}])
    assert "    border-radius: 6px;\n    max-width: 100%;\n    overflow-x: auto;\n}" in (tmp_path / "styles.css").read_text()


@pytest.mark.parametrize("old, new, expected_old", [
    (".bread-item {\\n    flex: 1;", ".bread-item {\\n    flex: 2;", ".bread-item {\n    flex: 1;"),  # escapes only
    ("5: .bread-item {\n6:     flex: 1;", "5: .bread-item {\n6:     flex: 2;", ".bread-item {\n    flex: 1;"),  # numbers only
    ("    5 | .bread-item {\n    6 |     flex: 1;", "    5 | .bread-item {\n    6 |     flex: 2;",
     ".bread-item {\n    flex: 1;"),
])
def test_each_garbling_alone_is_undone(old, new, expected_old):
    repaired_old, repaired_new = repair_edit_text(CSS, old, new)
    assert repaired_old == expected_old and "flex: 2;" in repaired_new and "\\n" not in repaired_new


def test_ambiguous_or_real_text_is_left_alone(tmp_path):
    twice = CSS + CSS
    assert repair_edit_text(twice, ".bread-item {\\n    flex: 1;", "x") == (".bread-item {\\n    flex: 1;", "x")
    source = 'print("a\\nb")\n'  # a real backslash-n in code is found as written and never touched
    tools = _tools(tmp_path, source, "app.py")
    tools.edit("app.py", [{"old": 'print("a\\nb")', "new": 'print("a\\nc")'}])
    assert (tmp_path / "app.py").read_text() == 'print("a\\nc")\n'
    with pytest.raises(ValueError, match="found 0"):
        _tools(tmp_path).edit("styles.css", [{"old": "  47: .menu {\\n  48: }", "new": "x"}])
    with pytest.raises(ValueError, match="found 0"):  # the text exists, but not at the cited lines
        _tools(tmp_path).edit("styles.css", [{"old": OBSERVED_OLD, "new": OBSERVED_NEW}])


def test_whitespace_only_differences_are_undone_when_unique(tmp_path):
    """Observed (Gemma 4 E2B, six times in a row): old "<body >" for the file's "<body>"."""
    page = "<html>\n<head>\n</head>\n<body>\n    <header class=\"hero\">\n</header>\n</body>\n</html>\n"
    tools = _tools(tmp_path, page, "index.html")
    tools.edit("index.html", [{"old": "<body >", "new": '<body class="light-mode">'}])
    tools.edit("index.html", [{"old": '<header  class="hero">', "new": '<header class="hero" id="top">'}])
    text = (tmp_path / "index.html").read_text()
    assert '<body class="light-mode">' in text and '<header class="hero" id="top">' in text
    assert repair_edit_text("a b\nab\n", "a  b", "X") == ("a b", "X")  # words never merge
    assert repair_edit_text("<p>x</p><p>x</p>", "<p> x </p>", "X") == ("<p> x </p>", "X")  # ambiguous: untouched


def test_nothing_is_appended_after_the_end_of_a_page(tmp_path):
    """Observed (Gemma 4 E2B): a button and a copy of the menu appended after </html>, twice."""
    page = "<html><body><h1>Bakery</h1></body></html>\n"
    tools = _tools(tmp_path, page, "index.html")
    with pytest.raises(PermissionError, match="already ends with </html>"):
        tools.append("index.html", "<button>🌙</button>")
    assert (tmp_path / "index.html").read_text() == page
    tools = _tools(tmp_path, "body { margin: 0; }\n")
    tools.append("styles.css", "body.dark { color: #eee; }\n")
    assert "body.dark" in (tmp_path / "styles.css").read_text()


def test_an_edit_aimed_at_text_this_run_removed_says_so(tmp_path):
    """Observed (take 12): Gemma's edit dropped the footer; three repairs tried to edit that footer again."""
    page = ("<html><body>\n<main><h1>Sunrise Bakery</h1></main>\n<footer>\n    <p>&copy; 2024 Sunrise Bakery.</p>\n"
            "</footer>\n</body>\n</html>\n")
    tools = _tools(tmp_path, page, "index.html")
    tools.edit("index.html", [{"old": "<footer>\n    <p>&copy; 2024 Sunrise Bakery.</p>\n</footer>\n</body>\n</html>\n",
                               "new": "<script>toggle()</script>\n"}])
    with pytest.raises(ValueError) as caught:
        tools.edit("index.html", [{"old": "<footer>\n    <p>&copy; 2024 Sunrise Bakery.</p>\n</footer>",
                                   "new": "<footer class=\"footer\"></footer>"}])
    message = str(caught.value)
    assert "an earlier change in this run removed it" in message and "3: <script>toggle()</script>" in message
    fresh = _tools(tmp_path, page, "other.html")
    with pytest.raises(ValueError) as unrelated:
        fresh.edit("other.html", [{"old": "<nav>never here</nav>", "new": "x"}])
    assert "removed it" not in str(unrelated.value)


def test_an_insertion_already_in_the_file_is_not_added_again(tmp_path):
    """Observed (qwen2.5-coder 7B): the "</main>" anchor survives an insertion; the section was added 16 times."""
    page = "<html><body>\n<main>\n<h1>Bakery</h1>\n</main>\n</body></html>\n"
    section = '<section id="specials"><h2>This week\'s specials</h2><p>Plum galette</p></section>\n'
    tools = _tools(tmp_path, page, "index.html")
    tools.edit("index.html", [{"old": "</main>", "new": section + "</main>"}])
    with pytest.raises(ValueError, match="already in index.html; an earlier edit added it"):
        tools.edit("index.html", [{"old": "</main>", "new": section + "</main>"}])
    assert (tmp_path / "index.html").read_text().count('id="specials"') == 1
    tools.edit("index.html", [{"old": "</main>", "new": "<p>A different note that is long enough.</p>\n</main>"}])


def test_bad_tab_insertion_rejected_before_writing_any_part(tmp_path):
    src = "def cost(n):\n    if not n:\n        return {}\n    return 10/n\n"
    tools = _tools(tmp_path, src, "cost.py")
    with pytest.raises(ValueError, match="indentation"):
        tools.edit("cost.py", [
            {"old": "    if not n:", "new": "\tif n < 0:\n\t\treturn {}\n    if not n:"},
            {"old": "10/n", "new": "20/n"},
        ])
    assert not tools.mutated_paths
    assert (tmp_path / "cost.py").read_text() == src
    tools.edit("cost.py", [{"old": "    return 10/n", "new": "    if n < 0:\n        return {}\n    return 10/n"}])
    assert "    if n < 0:" in (tmp_path / "cost.py").read_text()


def test_legal_tabs_and_literals_remain_intact(tmp_path):
    src = 'def f():\n\treturn "ok"\n'
    tools = _tools(tmp_path, src, "tabs.py")
    tools.edit("tabs.py", [{"old": '"ok"', "new": '"a\tb"'}])
    assert (tmp_path / "tabs.py").read_text() == src.replace("ok", "a\tb")
