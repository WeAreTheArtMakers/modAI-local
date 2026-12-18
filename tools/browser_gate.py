from __future__ import annotations

import json
import re
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from runtime_context import get_workspace


VIEWPORTS = {
    "mobile": (390, 844),
    "landscape": (844, 390),
    "tablet": (768, 1024),
    "desktop": (1440, 900),
}


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *args: Any) -> None:
        return


def overflow_fix(offender: dict[str, Any]) -> str:
    """The repair hint for the widest overflow: the element itself, or the flex row that will not wrap.

    Observed (Gemma 4 E2B, a bakery menu): three items with min-width 250px in a row that a
    `@media (min-width: 768px)` rule set to `flex-wrap: nowrap`. The hint named only the item, so three repairs
    added max-width and overflow-x to it and the tablet layout stayed broken.
    """
    row, box = offender.get("row"), offender.get("box")
    item = "." + offender["selector"].split(".", 1)[1] if "." in offender["selector"] else offender["selector"]
    if box:
        # Observed (Gemma 4 E2B): `.bread-item { min-width: 100%; padding: 20px; border: 1px }` on a phone; three
        # repairs changed max-width, which cannot shrink a box whose padding is added on top of 100%.
        return (f"Cause: padding and border add {box['extra']}px to its width (box-sizing: content-box), so it is "
                f"wider than its container ({box['inner']}px). Fix: add box-sizing: border-box to {item}, "
                "or to *, *::before, *::after.")
    if offender.get("turned") and not row:
        # Observed (Claude, a bakery "stamp" rotated -6deg): three repairs set max-width and box-sizing, yet the
        # rotated box stayed 26px wider than the phone; a transform widens the drawn box, not the layout box.
        return (f"Cause: {item} is transformed ({offender['turned']}), and the turned box is wider than its "
                f"layout width. Fix: make {item} narrower (for example width: min(100%, 16rem)), reduce the "
                "rotation on small screens, or set overflow-x: clip on its section.")
    if not row:
        return "Fix: add max-width:100%; overflow-x:auto or clip with overflow:hidden."
    minimum = str(offender.get("minWidth") or "")
    each = f", min-width {minimum} each" if minimum.endswith("px") and minimum != "0px" else ""
    parent = "." + row["selector"].split(".", 1)[1] if "." in row["selector"] else row["selector"]
    return (f"Cause: its flex row {row['selector']} does not wrap ({row['items']} items{each}). "
            f"Fix: set flex-wrap: wrap on {parent}, also inside @media rules that set nowrap, "
            f"or lower min-width on {item}.")


def _probe_navigation_toggle(page: Any) -> list[str]:
    """Exercise an explicitly named menu toggle only when it hides nav links."""
    links = page.locator('nav a, [role="navigation"] a')
    hidden = [link for link in links.all()[:40] if not link.is_visible()]
    if not hidden:
        return []
    for button in page.locator('nav button, [role="navigation"] button').all()[:8]:
        label = (button.get_attribute('aria-label') or '') + ' ' + button.inner_text() + ' ' + (button.get_attribute('class') or '')
        if not button.is_visible() or not re.search(r'menu|menü|navigation', label, re.I):
            continue
        try:
            button.click(timeout=1500)
            # Wait for real visibility, accommodating CSS/JS transitions.
            from playwright.sync_api import expect
            expect(hidden[0]).to_be_visible(timeout=1500)
            return []
        except Exception:
            return ['navigation menu toggle does not reveal hidden links']
    visible_targets = {link.get_attribute('href') for link in page.locator('a[href]').all()[:100] if link.is_visible()}
    inaccessible = [link.get_attribute('href') for link in hidden if link.get_attribute('href') not in visible_targets]
    return ['hidden navigation has no reachable alternative: ' + ', '.join(str(x) for x in inaccessible[:8])] if inaccessible else []


_THEME_LOOK = """() => {
  const pick = el => { const s = getComputedStyle(el); return [s.backgroundColor, s.color, s.backgroundImage].join('|'); };
  const parts = [document.documentElement, document.body, ...document.querySelectorAll('header, main, section, footer')];
  return parts.slice(0, 12).map(pick).join('#');
}"""


_STYLE_SNAPSHOT = """() => {
  const fields = ['fontFamily', 'fontSize', 'fontWeight', 'color', 'backgroundColor', 'borderRadius', 'letterSpacing',
                  'textTransform'];
  const seen = {}, out = {};
  const elements = [...document.querySelectorAll('h1, h2, h3, p, a, button, header, footer, nav, section, main, li')];
  for (const el of elements.slice(0, 500)) {
    if (el.closest('[aria-hidden="true"]')) continue;
    const scope = el.parentElement && el.parentElement.closest('[id]');
    const base = (scope ? '#' + scope.id + ' ' : '') + el.tagName.toLowerCase() + (el.id ? '#' + el.id : '')
      + [...el.classList].sort().map(c => '.' + c).join('');
    const n = seen[base] = (seen[base] || 0) + 1;
    const cs = getComputedStyle(el);
    out[base + ':' + n] = Object.fromEntries(fields.map(f => [f, cs[f]]));
  }
  return out;
}"""


def _write_style_snapshot(page: Any, output: Path) -> None:
    """How each element of the page looks (computed styles), for the visual baseline MODAI keeps per design system."""
    try:
        (output / "styles.json").write_text(json.dumps(page.evaluate(_STYLE_SNAPSHOT)), encoding="utf-8")
    except Exception:
        pass  # a missing snapshot only skips the drift check


def _probe_theme_toggle(page: Any) -> list[str]:
    """Click a theme or dark-mode button once, as a visitor would; it must change how the page looks.

    Observed (Claude Sonnet, "add a dark mode toggle button to index.html"): a toggle and its script were added, the
    stylesheet got no dark colours, and every check passed while the click changed nothing visible.
    """
    buttons = page.locator('button, [role="button"], input[type="checkbox"]')
    for button in buttons.all()[:40]:
        label = " ".join(filter(None, (button.get_attribute(name) for name in ("id", "class", "aria-label", "title"))))
        try:
            label += " " + button.inner_text(timeout=500)
        except Exception:
            pass
        if not re.search(r"dark|theme|light mode|night|karanl|tema", label, re.I) or not button.is_visible():
            continue
        name = "#" + button.get_attribute("id") if button.get_attribute("id") else "the theme toggle"
        before = page.evaluate(_THEME_LOOK)
        try:
            button.click(timeout=1500)
            page.wait_for_timeout(450)
            after = page.evaluate(_THEME_LOOK)
            button.click(timeout=1500)  # leave the page as it was for the rest of the checks
            page.wait_for_timeout(150)
        except Exception as exc:
            return [f"theme toggle {name} could not be clicked ({type(exc).__name__})"]
        if after == before:
            return [f"clicking {name} changes nothing visible: no background or text colour changes. Add the "
                    "dark colours to the stylesheet for the state the toggle sets (for example "
                    "[data-theme=\"dark\"] or body.dark)."]
        return []
    return []


_COMPARE = """async ([a, b]) => {
  const load = src => new Promise((ok, fail) => { const i = new Image(); i.onload = () => ok(i); i.onerror = fail; i.src = src; });
  const [x, y] = await Promise.all([load(a), load(b)]);
  if (x.naturalWidth !== y.naturalWidth || Math.abs(x.naturalHeight - y.naturalHeight) > 2) return 1;
  const w = 240, h = Math.max(1, Math.round(x.naturalHeight * w / x.naturalWidth));
  const pixels = img => { const c = document.createElement('canvas'); c.width = w; c.height = h;
    const g = c.getContext('2d'); g.drawImage(img, 0, 0, w, h); return g.getImageData(0, 0, w, h).data; };
  const p = pixels(x), q = pixels(y);
  let differ = 0;
  for (let i = 0; i < p.length; i += 4) {
    if (Math.abs(p[i]-q[i]) + Math.abs(p[i+1]-q[i+1]) + Math.abs(p[i+2]-q[i+2]) > 24) differ++;
  }
  return differ / (p.length / 4);
}"""


def image_difference(first: Path, second: Path) -> float | None:
    """The share of pixels (0..1) that differ between two screenshots, compared at 240 px wide; None if unknown.

    Pillow is not a MODAI dependency; the browser that took the screenshots compares them.
    """
    import base64
    try:
        from playwright.sync_api import sync_playwright
        urls = ["data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode("ascii")
                for path in (first, second)]
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                return float(browser.new_page().evaluate(_COMPARE, urls))
            finally:
                browser.close()
    except Exception:
        return None


def validate_browser_quality(path: str = ".") -> str:
    """Render a local static site and enforce visual/runtime quality gates."""
    workspace = get_workspace().resolve()
    root = (workspace / path).resolve()
    if root != workspace and workspace not in root.parents:
        raise ValueError("Path escapes workspace")
    site_root = root if root.is_dir() else root.parent
    index = site_root / "index.html" if root.is_dir() else root
    if not index.is_file():
        return json.dumps({"verdict": "FAIL", "errors": ["index.html not found"], "viewports": []})
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return json.dumps({
            "verdict": "FAIL",
            "errors": ["Playwright is not installed; run ./setup.sh or python -m playwright install chromium"],
            "viewports": [],
        })

    output = site_root / ".modai" / "browser"
    output.mkdir(parents=True, exist_ok=True)
    handler = lambda *args, **kwargs: _QuietHandler(*args, directory=str(site_root), **kwargs)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/{index.relative_to(site_root).as_posix()}"
    reports: list[dict[str, Any]] = []
    top_errors: list[str] = []
    try:
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(headless=True)
            except Error as exc:
                return json.dumps({
                    "verdict": "FAIL", "errors": [f"Chromium unavailable: {exc}"], "viewports": [],
                })
            try:
                for name, (width, height) in VIEWPORTS.items():
                    context = browser.new_context(viewport={"width": width, "height": height})
                    page = context.new_page()
                    console_errors: list[str] = []
                    runtime_errors: list[str] = []
                    page.on("console", lambda msg, bucket=console_errors: bucket.append(msg.text) if msg.type == "error" else None)
                    page.on("pageerror", lambda exc, bucket=runtime_errors: bucket.append(str(exc)))
                    response = page.goto(url, wait_until="networkidle", timeout=15000)
                    metrics = page.evaluate("""() => {
                      const visible = el => { const s=getComputedStyle(el), r=el.getBoundingClientRect();
                        return s.display !== 'none' && s.visibility !== 'hidden' && Number(s.opacity) > 0 && r.width > 0 && r.height > 0; };
                      const anchors = [...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href'));
                      const brokenAnchors = anchors.filter(h => h && h.startsWith('#') && h !== '#'
                        && !document.getElementById(decodeURIComponent(h.slice(1))));
                      // Detect which elements cause horizontal overflow
                      const vw = window.innerWidth;
                      const name = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '')
                        + [...el.classList].slice(0,3).map(c=>'.'+c).join('');
                      const overflowOffenders = [...document.querySelectorAll('*')]
                        .map(el => {
                          const r = el.getBoundingClientRect();
                          const overflow = Math.round(Math.max(r.right - vw, -r.left, 0));
                          if (overflow < 2) return null;
                          // A narrow item pushed out by a flex row that does not wrap: the row is the cause.
                          const parent = el.parentElement, ps = parent && getComputedStyle(parent);
                          const row = ps && /flex/.test(ps.display) && ps.flexWrap === 'nowrap'
                            && !ps.flexDirection.startsWith('column') && parent.children.length > 1 && r.width < vw
                            ? { selector: name(parent), items: parent.children.length } : null;
                          // Padding and border added to a 100%-wide box (box-sizing: content-box): the box is the cause.
                          const cs = getComputedStyle(el), px = v => parseFloat(v) || 0;
                          const extra = px(cs.paddingLeft) + px(cs.paddingRight) + px(cs.borderLeftWidth) + px(cs.borderRightWidth);
                          const inner = parent ? parent.clientWidth - px(ps.paddingLeft) - px(ps.paddingRight) : vw;
                          const box = cs.boxSizing === 'content-box' && extra >= 2 && r.width > inner + 1
                            && r.width - extra <= inner + 1 ? { extra: Math.round(extra), inner: Math.round(inner) } : null;
                          const turned = cs.transform && cs.transform !== 'none' && !/^matrix\\(1, 0, 0, 1,/.test(cs.transform)
                            ? cs.transform.slice(0, 40) : null;
                          return { selector: name(el), width: Math.round(r.width), overflow, row, box,
                                   minWidth: cs.minWidth, turned };
                        })
                        .filter(Boolean)
                        .sort((a,b) => b.overflow - a.overflow)
                        .slice(0, 5);
                      // Text a visitor cannot read: cut off by a box that hides overflow, or lying on other text.
                      // Deliberate effects are left alone: tickers, carousels and flip cards move or transform,
                      // stickers and badges are positioned, decorations are aria-hidden.
                      const ownText = el => [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
                      const leaves = [...document.body.querySelectorAll(
                          'h1,h2,h3,h4,h5,h6,p,li,a,button,label,span,em,strong,dt,dd,td,th,figcaption,blockquote,small')]
                        .filter(el => visible(el) && ownText(el) && !el.closest('[aria-hidden="true"]'));
                      const still = (from, to) => { for (let n = from; n && n !== to; n = n.parentElement) {
                          const s = getComputedStyle(n);
                          if (s.transform !== 'none' || s.animationName !== 'none' || s.position === 'absolute'
                              || s.position === 'fixed' || s.position === 'sticky') return false; }
                        return true; };
                      const clipped = [];
                      for (const el of leaves) {
                        let node = el;
                        for (let depth = 0; node && depth < 5 && node !== document.body; depth++, node = node.parentElement) {
                          const s = getComputedStyle(node);
                          if (!/hidden|clip/.test(s.overflowX + ' ' + s.overflowY)) continue;
                          const r = node.getBoundingClientRect();
                          if (s.textOverflow === 'ellipsis' || (s.webkitLineClamp && s.webkitLineClamp !== 'none')
                              || r.width < 4 || r.height < 4 || !still(el, node.parentElement)) break;
                          const range = document.createRange(); range.selectNodeContents(el);
                          const t = range.getBoundingClientRect();
                          // A text box is the font's full ascent and descent, taller than its letters; a tight
                          // line-height lets it pass the box edge by up to a third of the font size harmlessly.
                          const cutX = Math.max(r.left - t.left, t.right - r.right);
                          const cutY = Math.max(r.top - t.top, t.bottom - r.bottom);
                          const size = parseFloat(getComputedStyle(el).fontSize) || 16;
                          if (t.width > 0 && (cutX > 4 || cutY > Math.max(4, size * 0.34)))
                            clipped.push({ selector: name(el), by: name(node), cut: Math.round(Math.max(cutX, cutY)) });
                          break;
                        }
                        if (clipped.length >= 5) break;
                      }
                      // Text pushed past the left edge makes no scrollbar, so the overflow check cannot see it.
                      for (const el of leaves) {
                        if (clipped.length >= 5) break;
                        const range = document.createRange(); range.selectNodeContents(el);
                        const t = range.getBoundingClientRect();
                        if (t.width > 0 && t.left < -4 && t.right > 0 && still(el, document.body)
                            && !clipped.some(c => c.selector === name(el)))
                          clipped.push({ selector: name(el), by: 'the left edge of the window', cut: Math.round(-t.left) });
                      }
                      const blocks = leaves.filter(el => getComputedStyle(el).display !== 'inline' && still(el, document.body));
                      const overlaps = [];
                      for (let i = 0; i < blocks.length && overlaps.length < 5; i++) {
                        const a = blocks[i].getBoundingClientRect();
                        for (let j = i + 1; j < blocks.length; j++) {
                          if (blocks[i].contains(blocks[j]) || blocks[j].contains(blocks[i])) continue;
                          const b = blocks[j].getBoundingClientRect();
                          const w = Math.min(a.right, b.right) - Math.max(a.left, b.left);
                          const h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
                          const smaller = Math.min(a.width * a.height, b.width * b.height);
                          if (w > 2 && h > 2 && smaller > 100 && w * h > 0.25 * smaller) {
                            overlaps.push({ first: name(blocks[i]), second: name(blocks[j]), height: Math.round(h) });
                            break;
                          }
                        }
                      }
                      return {
                        clipped, overlaps,
                        scrollWidth: document.documentElement.scrollWidth,
                        innerWidth: window.innerWidth,
                        textLength: (document.body?.innerText || '').trim().length,
                        visibleElements: [...document.body.querySelectorAll('h1,h2,p,a,button,img,main,section')].filter(visible).length,
                        brokenAnchors,
                        localLinks: anchors.filter(h => h && !h.startsWith('#') && !/^(?:https?:|mailto:|tel:|javascript:)/i.test(h)),
                        overflowOffenders,
                      };
                    }""")
                    errors: list[str] = []
                    if response is None or response.status >= 400:
                        errors.append(f"navigation status {getattr(response, 'status', 'none')}")
                    if metrics["scrollWidth"] > metrics["innerWidth"] + 1:
                        offenders = metrics.get("overflowOffenders", [])
                        if offenders:
                            top = offenders[0]
                            hint = (
                                f"horizontal overflow {metrics['scrollWidth']}>{metrics['innerWidth']} "
                                f"— likely offender: {top['selector']} "
                                f"(element width {top['width']}px, overflow {top['overflow']}px). "
                                + overflow_fix(top)
                            )
                        else:
                            hint = f"horizontal overflow {metrics['scrollWidth']}>{metrics['innerWidth']}"
                        errors.append(hint)
                    for item in metrics.get("clipped", [])[:3]:
                        errors.append(f"text cut off: {item['selector']} is clipped by {item['by']} ({item['cut']}px "
                                      "hidden). Give the box room: remove its fixed height or width, or its "
                                      "overflow:hidden.")
                    for item in metrics.get("overlaps", [])[:3]:
                        errors.append(f"text overlaps: {item['first']} and {item['second']} cover each other "
                                      f"({item['height']}px). Check negative margins, fixed heights and grid "
                                      "placement.")
                    if metrics["textLength"] == 0 or metrics["visibleElements"] == 0:
                        errors.append("page has no visible content")
                    if metrics["brokenAnchors"]:
                        errors.append("broken anchors: " + ", ".join(metrics["brokenAnchors"][:8]))
                    if name == "desktop":
                        for href in dict.fromkeys(metrics["localLinks"]):
                            link_response = context.request.get(urljoin(url, href), timeout=5000)
                            if not link_response.ok:
                                errors.append(f"broken local navigation: {href} ({link_response.status})")
                    screenshot = output / f"{name}.png"
                    page.screenshot(path=str(screenshot), full_page=True)
                    if name == "desktop":
                        _write_style_snapshot(page, output)
                    errors.extend(_probe_navigation_toggle(page))
                    if name == "desktop":
                        errors.extend(_probe_theme_toggle(page))
                    # Existence of #targets alone does not prove JS navigation works.
                    # Observed (Claude's "Morning Paper" site): the check clicked the visually hidden skip link
                    # first; focused, it grew over the menu and the next clicks on "Menu" and "Moda" timed out. A
                    # visitor never has it focused while tapping the menu, and nobody clicks a hidden skip link:
                    # keyboard users reach it with Tab. So focus is released after every click and such links (and
                    # one parked off the top of the page, as on Claude's "Ink Riot" site) are not clicked.
                    for anchor in page.locator('a[href^="#"]').all()[:30]:
                        if anchor.is_visible():
                            # Skip links hide as a 1-pixel box or above or left of the page (top:-6rem) until focused.
                            if anchor.evaluate("e => { const r = e.getBoundingClientRect(); return r.width <= 2 || "
                                               "r.height <= 2 || r.bottom + scrollY <= 0 || r.right + scrollX <= 0; }"):
                                continue
                            try:
                                anchor.click(timeout=1500)
                            except Exception as exc:
                                errors.append(f"navigation click failed: {anchor.get_attribute('href')} ({type(exc).__name__})")
                            page.evaluate("() => document.activeElement && document.activeElement.blur && "
                                          "document.activeElement.blur()")
                    page.wait_for_timeout(50)
                    errors.extend(f"console: {item}" for item in console_errors)
                    errors.extend(f"javascript: {item}" for item in runtime_errors)
                    reports.append({
                        "name": name, "width": width, "height": height,
                        "status": "PASS" if not errors else "FAIL", "errors": errors,
                        "screenshot": str(screenshot.relative_to(site_root)),
                    })
                    context.close()
            finally:
                browser.close()
    except Exception as exc:
        top_errors.append(f"{type(exc).__name__}: {exc}")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    failed = top_errors or any(item["status"] == "FAIL" for item in reports)
    top_errors.extend(f"{item['name']} ({item['width']}x{item['height']}): {error}"
                      for item in reports for error in item["errors"])
    return json.dumps({
        "verdict": "FAIL" if failed else "PASS", "errors": top_errors,
        "viewports": reports, "artifact_directory": str(output.relative_to(site_root)),
    }, ensure_ascii=False)
