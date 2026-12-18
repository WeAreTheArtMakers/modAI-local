"""The approved look of a design-system site is kept: a later edit may add, not quietly restyle what was there."""

import json

import pytest

from modai import design

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Bakery</title>
<link rel="stylesheet" href="styles.css"></head><body><header id="top"><h1>Sunrise Bakery</h1></header>
<main id="main"><section id="bakes" class="sec"><h2 class="sec-title">Signature bakes</h2><p>Sourdough.</p></section>
</main></body></html>
"""
CSS = ":root{--ink:#2b1d14;--accent:#c4512a}body{margin:0;color:var(--ink)}h1{font-size:64px}.sec-title{color:var(--accent)}\n"


def _check(tmp_path):
    import runtime_context
    from tools.browser_gate import validate_browser_quality
    token = runtime_context._workspace_context.set(tmp_path)
    try:
        report = json.loads(validate_browser_quality("."))
    except Exception as exc:
        pytest.skip(f"browser unavailable: {exc}")
    finally:
        runtime_context._workspace_context.reset(token)
    if report.get("verdict") == "SKIP":
        pytest.skip("browser unavailable")
    return report


def test_adding_keeps_the_look_and_restyling_is_caught(tmp_path):
    pytest.importorskip("playwright")
    (tmp_path / "DESIGN.md").write_text("Tokens: --ink #2b1d14, --accent #c4512a.\n", encoding="utf-8")
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    (tmp_path / "styles.css").write_text(CSS, encoding="utf-8")
    _check(tmp_path)
    assert design.approve_baseline(tmp_path)
    added = PAGE.replace("</main>", '<section id="specials" class="sec"><h2 class="sec-title">Specials</h2>'
                                    "<p>Plum galette.</p></section></main>")
    (tmp_path / "index.html").write_text(added, encoding="utf-8")
    _check(tmp_path)
    assert design.style_drift(tmp_path, "add a specials section to index.html") == []
    (tmp_path / "styles.css").write_text(CSS.replace("h1{font-size:64px}", "h1{font-size:40px}"), encoding="utf-8")
    _check(tmp_path)
    drift = design.style_drift(tmp_path, "add a specials section to index.html")
    assert drift and drift[0].startswith("#top h1") and "fontSize 64px → 40px" in drift[0]
    assert design.style_drift(tmp_path, "redesign the header") == []


def test_no_baseline_without_a_design_system(tmp_path):
    (tmp_path / ".modai" / "browser").mkdir(parents=True)
    (tmp_path / ".modai" / "browser" / "styles.json").write_text("{}", encoding="utf-8")
    assert design.approve_baseline(tmp_path) is False and design.style_drift(tmp_path, "add x") == []
