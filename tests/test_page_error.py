"""A script error of a page names its file, line and code (tools/page_error.py)."""
import pytest

from tools.page_error import locate, watch


def details(frames, description):
    return {"stackTrace": {"callFrames": [{"url": u, "lineNumber": n - 1} for u, n in frames]},
            "exception": {"description": description}}


def test_place_and_code(tmp_path):
    (tmp_path / "app.js").write_text("let a;\na.b();\n")
    text = locate(details([("http://127.0.0.1:1/app.js", 2)], "TypeError: x"), tmp_path)
    assert text == " at app.js:2: `a.b();`"


def test_files_outside_the_project_are_not_read(tmp_path):
    (tmp_path / "secret.js").write_text("key\n")
    root = tmp_path / "site"
    root.mkdir()
    for url in ("http://127.0.0.1:1/../secret.js", (tmp_path / "secret.js").as_uri(), "https://x.test/none.js"):
        assert locate(details([(url, 1)], "Error"), root) == ""


def test_lines_that_call_each_other(tmp_path):
    (tmp_path / "a.js").write_text("function a(){b();}\nfunction b(){a();}\n")
    url = "http://127.0.0.1:1/a.js"
    text = locate(details([(url, 1), (url, 2), (url, 1)], "RangeError: Maximum call stack size exceeded"), tmp_path)
    assert "lines 1, 2 call each other" in text


@pytest.mark.parametrize("script,parts", [
    ("function load(t){return t;}\nwindow.load=function(t){load(t);};\nload('x');",
     ("Maximum call stack size exceeded at index.html:2", "window.load replaces function load")),
    ("\nnull.x;", ("at index.html:2: `null.x;`",)),
    ("\nlet a=1;\nlet a=2;", ("already been declared at index.html:3",)),
])
def test_real_browser(tmp_path, script, parts):
    play = pytest.importorskip("playwright.sync_api")
    (tmp_path / "index.html").write_text(f"<script>{script}\n</script>")
    with play.sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
        except play.Error:
            pytest.skip("Chromium is not installed")
        page = browser.new_page()
        errors = watch(page, tmp_path)
        page.goto((tmp_path / "index.html").as_uri())
        page.wait_for_timeout(100)
        browser.close()
    assert len(errors) == 1, errors
    for part in parts:
        assert part in errors[0]
