"""A page's own script can be checked with node, and a node helper is not forced into the page."""
import shutil

import pytest

from modai.quality.project import page_wiring, runs_in_node
from modai.tools.coding import scripts_only
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy

PAGE = "<!doctype html>\n<html><body>\n<script>\nlet a = 1;\n{line}\n</script>\n<script type=\"application/json\">{{x}}</script>\n</body></html>\n"


def test_lines_stay_the_same():
    script = scripts_only(PAGE.format(line="a += 2;"))
    assert script.splitlines()[3:5] == ["let a = 1;", "a += 2;"] and "{x}" not in script and "<" not in script


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
@pytest.mark.parametrize("line,code", [("a += 2;", 0), ("a = = 2;", 1)])
def test_node_check_on_a_page(tmp_path, line, code):
    (tmp_path / "index.html").write_text(PAGE.format(line=line))
    result = CodingTools(tmp_path, ToolPolicy(Capabilities(test=True)), tmp_path / "logs").bash(["node", "--check", "index.html"])
    assert result["exit_code"] == code and result["argv"][2] == "index.html"
    if code:
        assert "index.html:5" in result["output"] and "SyntaxError" in result["output"]


def test_helper_is_not_wired_but_page_code_is(tmp_path):
    (tmp_path / "index.html").write_text("<h1>Game</h1>")
    (tmp_path / "check.js").write_text('const fs=require("fs");\nfs.readFileSync("index.html");\n')
    (tmp_path / "app.js").write_text("document.title = 'x';\n")
    check = page_wiring(tmp_path, ["index.html", "check.js", "app.js"], "create index.html: a game")
    assert [e.split()[0] for e in check.errors] == ["app.js"]


def test_page_code_is_not_taken_for_a_helper():
    assert runs_in_node("const L=[1];\nL.forEach(l => console.log(l));") and runs_in_node("// not used\n")
    assert not runs_in_node("console.log('x'); document.title = 'y';") and not runs_in_node("const MENU = ['a'];")
    assert not runs_in_node("function process(){}; process(); const path = 'a'; fetch('/fs');")
