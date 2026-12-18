"""A theme toggle must change how the page looks when a visitor clicks it.

Observed (Claude Sonnet, "add a dark mode toggle button to index.html"): the button and its script were added, the
stylesheet got no dark colours, and every check passed while the click changed nothing visible.
"""

import json

import pytest

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Bakery</title>
<link rel="stylesheet" href="styles.css"></head><body><header><h1>Sunrise Bakery</h1>
<button id="theme-toggle" type="button" aria-label="Dark mode">Dark mode</button></header>
<main><p>Fresh bread every morning.</p></main>
<script>document.getElementById('theme-toggle').addEventListener('click', () => {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
});</script></body></html>
"""


@pytest.mark.parametrize("css, verdict", [
    ("body { margin: 0; background: #fdf6ec; color: #3b2a20; }\n", "FAIL"),
    ("body { margin: 0; background: #fdf6ec; color: #3b2a20; }\n"
     "[data-theme='dark'] body { background: #1a1410; color: #f3e9dc; }\n", "PASS"),
])
def test_the_toggle_is_clicked_and_must_change_the_look(tmp_path, css, verdict):
    pytest.importorskip("playwright")
    import runtime_context
    from tools.browser_gate import validate_browser_quality

    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    (tmp_path / "styles.css").write_text(css, encoding="utf-8")
    token = runtime_context._workspace_context.set(tmp_path)
    try:
        report = json.loads(validate_browser_quality("."))
    except Exception as exc:  # no browser installed here
        pytest.skip(f"browser unavailable: {exc}")
    finally:
        runtime_context._workspace_context.reset(token)
    if report.get("verdict") == "SKIP":
        pytest.skip("browser unavailable")
    assert report["verdict"] == verdict
    toggle_errors = [error for error in report.get("errors", []) if "changes nothing visible" in error]
    assert bool(toggle_errors) == (verdict == "FAIL")
