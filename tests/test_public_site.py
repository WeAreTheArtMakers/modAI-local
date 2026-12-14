"""Smoke-test the self-contained Pages build without external network access."""
import shlex

import pytest
from pathlib import Path

from playwright.sync_api import sync_playwright

from orchestrator import build_parser


@pytest.mark.parametrize("lang", ["en", "tr"])
def test_responsive_site_generates_cli_arguments_and_has_timed_chapters(lang):
    site = Path(__file__).resolve().parents[1] / "site"
    film = "modai-en.mp4"
    assert (site / film).read_bytes()[4:8] == b"ftyp"
    assert (site / f"{lang}.vtt").read_text(encoding="utf-8").startswith("WEBVTT")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(reduced_motion="reduce")
        page.route("https://**", lambda route: route.abort())
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto((site / "index.html").as_uri())
        assert page.locator("html").get_attribute("lang") == "en"
        if lang == "tr":
            page.click(".language")
        assert page.locator("html").get_attribute("lang") == lang
        assert page.locator("#film source").get_attribute("src") == film
        assert page.locator("#film track").get_attribute("srclang") == lang
        track = page.locator("#film track")
        assert track.get_attribute("src") == f"{lang}.vtt"
        assert (track.get_attribute("default") is not None) == (lang == "tr")
        if lang == "tr":
            assert track.get_attribute("kind") == "subtitles"
            assert page.eval_on_selector("#film", "v => v.textTracks[0].mode") == "showing"
        assert page.locator("#chapters button").count() == 8
        assert page.locator("#chapters span").all_text_contents() == [
            "00:00", "00:16", "00:34", "00:46", "01:02", "01:16", "01:32", "01:50"
        ]
        for width in (320, 390, 820, 1024, 1440):
            page.set_viewport_size(dict(width=width, height=850))
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            if width <= 820:
                page.click("#menu")
                assert page.is_visible("nav")
                page.click('nav a[href="#komut"]')
                assert not page.is_visible("nav")
        page.set_viewport_size(dict(width=1440, height=850))
        page.eval_on_selector("#video", "s => s.scrollIntoView()")
        page.wait_for_function("document.querySelector('.language').hash === '#video'")
        page.click(".language")
        assert page.url.endswith("#video")
        page.click(".language")
        assert page.locator("html").get_attribute("lang") == lang
        task = "Sepet'in toplamını düzelt. $(echo demo)"
        for i in range(3):
            page.locator("#builder .tabs button").nth(i).click()
            page.fill("#task", task)
            command = shlex.split(page.inner_text("#command"))
            assert command[0] == "modai"
            args = build_parser().parse_args(command[1:])
            assert args.language == lang
            assert args.task == [task] and args.auto_mode and args.allow_write
            assert args.allow_cloud == args.internet == (i == 2)
            assert args.low_memory == (i == 0)
        page.fill("#model", "--bad; $invalid")
        assert page.locator('button[data-copy="command"]').is_disabled()
        assert not errors
        browser.close()
