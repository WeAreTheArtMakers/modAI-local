"""Smoke-test the self-contained Pages build without external network access."""
import shlex
from pathlib import Path
from xml.etree import ElementTree

import pytest

from playwright.sync_api import sync_playwright

from orchestrator import build_parser

ROOT = Path(__file__).resolve().parents[1]
SPONSORS = "https://github.com/sponsors/WeAreTheArtMakers"


def test_readme_links_local_sponsor_badge_to_funded_account():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"[![Sponsor MODAI on GitHub](site/sponsor.svg)]({SPONSORS})" in readme
    assert ElementTree.parse(ROOT / "site/sponsor.svg").getroot().tag == "{http://www.w3.org/2000/svg}svg"


@pytest.mark.parametrize("lang", ["en", "tr"])
def test_responsive_site_generates_cli_arguments_and_has_timed_chapters(lang):
    site = ROOT / "site"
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
        assert page.locator("#ssd-film source").get_attribute("src") == "ssd-en.mp4"
        assert page.locator("#ssd-film track[default]").get_attribute("srclang") == lang
        assert page.locator("#ssd-film track").count() == 2
        assert page.eval_on_selector("#ssd-film", "v => Array.from(v.textTracks).filter(t => t.mode === 'showing').map(t => t.language)") == [lang]
        assert (site / f"ssd-{lang}.vtt").read_text().count("-->") == 25
        assert (site / "ssd-en.mp4").read_bytes()[4:8] == b"ftyp"
        assert page.locator("#phone-film source").get_attribute("src") == "mobile-en.mp4"
        assert page.locator("#repair-film source").get_attribute("src") == "repair-en.mp4"
        assert (site / "repair-en.mp4").read_bytes()[4:8] == b"ftyp"
        assert (site / f"repair-{lang}.vtt").read_text().count("-->") == 12
        assert page.locator("#repair-film track").get_attribute("src") == f"repair-{lang}.vtt"
        assert page.eval_on_selector("#repair-film", "v => v.textTracks[0].mode === 'showing'") == (lang == "tr")
        assert (site / "mobile-en.mp4").read_bytes()[4:8] == b"ftyp"
        assert (site / f"mobile-{lang}.vtt").read_text().count("-->") == 13
        assert page.locator("#phone-film track").get_attribute("src") == f"mobile-{lang}.vtt"
        assert page.eval_on_selector("#phone-film", "v => v.textTracks[0].mode === 'showing'") == (lang == "tr")
        assert page.locator("#chapters button").count() == 8
        assert page.locator("#chapters span").all_text_contents() == [
            "00:00", "00:16", "00:34", "00:46", "01:02", "01:16", "01:32", "01:50"
        ]
        label = "Sponsor MODAI on GitHub" if lang == "en" else "GitHub üzerinden MODAI’ye sponsor ol"
        sponsor = page.get_by_role("link", name=label, exact=True)
        assert sponsor.get_attribute("href") == SPONSORS
        for width in (320, 366, 375, 390, 420, 471, 520, 820, 821, 1001, 1024, 1440):
            page.set_viewport_size(dict(width=width, height=850))
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            overflow = page.eval_on_selector(".bar", "bar => bar.scrollWidth - bar.clientWidth")
            assert overflow <= 0, f"Header overflows by {overflow}px at {width}px"
            assert sponsor.is_visible()
            sponsor.click(trial=True, timeout=3000)
            if width <= 820:
                page.click("#menu")
                assert page.is_visible("nav")
                page.click('nav a[href="#komut"]')
                assert not page.is_visible("nav")
        page.set_viewport_size(dict(width=1440, height=850))
        for anchor in ("#video", "#repair", "#ssd"):
            page.eval_on_selector(anchor, "s => s.scrollIntoView()")
            page.wait_for_function("anchor => document.querySelector('.language').hash === anchor", arg=anchor)
            page.click(".language")
            assert page.url.endswith(anchor)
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
