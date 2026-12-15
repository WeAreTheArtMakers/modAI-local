"""End-to-end Studio pairing and local-only actions, using disposable projects."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import ssl
import subprocess
import threading

import httpx
import pytest
import segno

from modai.orchestration.desktop import Desktop
from modai.orchestration.durable import git
from modai.orchestration.pairing import Pairing
from modai.orchestration.panel import server

ID = "20261215-123456-123456"


@contextmanager
def running(*args, **kwargs):
    http, link = server(*args, port=0, **kwargs)
    worker = threading.Thread(target=http.serve_forever, daemon=True)
    worker.start()
    try:
        yield link
    finally:
        http.shutdown()
        http.server_close()
        worker.join(2)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    root = tmp_path.resolve() / "shop"
    root.mkdir()
    runs = root.parent / "runs"
    folder = runs / ID
    folder.mkdir(parents=True)
    git(root, "init", "-q")
    target = root / "cart.py"
    target.write_text("value = 1\n")
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "initial")
    base = git(root, "rev-parse", "HEAD").decode().strip()
    target.write_text("value = 2\n")
    patch = folder / "changes.patch"
    patch.write_bytes(git(root, "diff"))
    target.write_text("value = 1\n")
    checks = [{"name": n, "verdict": "PASS"} for n in ("pytest", "test_integrity")]
    state = dict(workspace=str(root), engine="coding-harness", model="local", status="completed",
                 isolated=True, phase="complete", base_commit=base, patch=str(patch), changed_paths=["cart.py"],
                 verification=dict(verdict="PASS", checks=checks),
                 delivery=dict(verdict="PASS", checks=checks, base_commit=base,
                               sha256=hashlib.sha256(patch.read_bytes()).hexdigest()))
    (folder / "state.json").write_text(json.dumps(state))
    return Desktop(root, runs, "guarded", catalog=lambda: [("local", "Ollama"), ("bad:cloud", "remote")],
                   memory=True, apply=True)


def test_apply_requires_human_review_exact_patch_clean_base_and_stopped_project(desk):
    target = desk.root / "cart.py"
    patch = desk.runs / ID / "changes.patch"
    sha = hashlib.sha256(patch.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        desk.apply_reviewed(ID, "bad", False)
    with pytest.raises(ValueError):
        desk.apply_reviewed(ID, sha, True)
    target.write_text("my work\n")
    with pytest.raises(ValueError):
        desk.apply_reviewed(ID, sha, False)
    assert target.read_text() == "my work\n"
    target.write_text("value = 1\n")
    git(desk.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "--allow-empty", "-qm", "other")
    with pytest.raises(ValueError):
        desk.apply_reviewed(ID, sha, False)
    assert target.read_text() == "value = 1\n"


def test_desktop_controls_and_patch_in_browser(desk):
    from playwright.sync_api import sync_playwright
    with running(desk.runs, desk.root, desktop=desk, show_diff=True, accept_tasks=True) as link:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1200, "height": 880})
            page.set_default_timeout(9000)
            page.goto(link)
            page.click("#openDesk")
            page.click("#scan")
            page.select_option("#models", label="local / Ollama")
            assert page.locator("#models option").count() == 2
            page.fill("#note", "Use integer totals.")
            page.click("#saveNote")
            page.locator("#notes").filter(has_text="integer totals").wait_for()
            page.fill("#instruction", "Check rounding.")
            page.click("#send")
            page.locator("#entries").filter(has_text="Check rounding.").wait_for()
            assert page.is_enabled("#launch")
            for width in (320, 390, 820, 1440):
                page.set_viewport_size(dict(width=width, height=850))
                assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.click("#compare")
            page.once("dialog", lambda dialog: dialog.dismiss())
            page.click("#approvePatch")
            assert (desk.root / "cart.py").read_text() == "value = 1\n"
            page.once("dialog", lambda dialog: dialog.accept())
            page.click("#approvePatch")
            page.locator("#applyResult").filter(has_text="Applied.").wait_for()
            assert (desk.root / "cart.py").read_text() == "value = 2\n"
            assert not git(desk.root, "diff", "--cached")
            browser.close()


def test_start_requires_matching_queue_id_and_catalog(desk, monkeypatch):
    from types import SimpleNamespace
    calls = []
    job = desk.queue.add("Check totals", {})
    model, = desk.discover()
    for item, writer in [("wrong", model["id"]), (job["id"], "foreign")]:
        with pytest.raises(ValueError):
            desk.start(item, writer)
    original = subprocess.Popen
    def capture(args, **kw):
        if "orchestrator.py" in args[1]:
            calls.append(args)
            return SimpleNamespace(poll=lambda: None)
        return original(args, **kw)
    monkeypatch.setattr(subprocess, "Popen", capture)
    desk.start(job["id"], model["id"])
    assert len(calls) == 1 and "--no-internet" in calls[0] and job["id"] in calls[0]
    assert job["task"] not in calls[0]
    with pytest.raises(ValueError):
        desk.start(job["id"], model["id"])


def test_invite_expiry_and_claim_rotation(monkeypatch):
    captured = []
    monkeypatch.setattr(segno, "make_qr", lambda text, **kwargs: captured.append(text.split("=")[-1]))
    now = [0]
    pair = Pairing(5, clock=lambda: now[0])
    pair.issue()
    now[0] = 121
    with pytest.raises(ValueError):
        pair.begin(captured[0])
    pair.issue()
    request = pair.begin(captured[1])
    assert not pair.authorized(request["claim"])
    assert pair.claim(request["claim"])["pending"]
    pair.manage(request["code"], True)
    token = pair.claim(request["claim"])["token"]
    with pytest.raises(ValueError):
        pair.claim(request["claim"])
    assert pair.authorized(token)
    now[0] += 301
    assert not pair.authorized(token)


def test_pairing_mobile_approval_and_revocation(desk, tmp_path, monkeypatch):
    from playwright.sync_api import sync_playwright
    if not shutil.which("openssl"):
        pytest.skip("requires local test certificate")
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-newkey", "rsa:2048", "-x509", "-nodes",
                    "-days", "1", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True, timeout=20)
    pair = Pairing()
    captured = []
    generate = segno.make_qr
    def record(text, **kwargs):
        captured.append(text)
        return generate(text, **kwargs)
    monkeypatch.setattr(segno, "make_qr", record)
    with pytest.raises(ValueError):
        server(desk.runs, desk.root, host="192.168.1.2", port=0, desktop=desk, cert=cert, key=key)
    with running(desk.runs, desk.root, pairing=pair, phone=True, cert=cert, key=key) as url, \
         running(desk.runs, desk.root, desktop=desk, pairing=pair) as link:
        pair.url = url
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            mac = browser.new_page()
            mac.set_default_timeout(12000)
            mac.goto(link)
            mac.click("#openDevices")
            mac.click("#pairbtn")
            mac.wait_for_selector("#qr")
            assert mac.locator("#qr").evaluate("e=>e.width") >= 200
            phone = browser.new_page(viewport=dict(width=390, height=800), ignore_https_errors=True)
            phone.set_default_timeout(13000)
            phone.goto(captured[-1])
            phone.wait_for_selector("#code:not(:empty)")
            assert "#" not in phone.url
            code = phone.inner_text("#code")
            assert len(code) == 6 and code.isdigit()
            with httpx.Client(base_url=url, trust_env=False, verify=ssl.create_default_context(cafile=str(cert))) as client:
                hdr = {"Authorization":"Bearer "+captured[-1].split("=")[-1], "Origin":url}
                assert client.post("/pair", headers=hdr).status_code == 403
                assert client.get("/overview", headers=hdr).status_code == 403
                mac.locator("#deviceList").filter(has_text=code).wait_for()
                mac.get_by_role("button", name="Approve", exact=True).click()
                phone.wait_for_selector("#handoff")
                assert phone.is_hidden("#openDesk") and phone.is_hidden("#compose")
                hdr["Authorization"] = phone.evaluate("auth.Authorization")
                assert client.get("/overview", headers=hdr).status_code == 200
                assert client.post("/invite", headers=hdr).status_code == 404
                assert client.post("/desktop/note", headers=hdr, json={"note": "test"}).status_code == 404
                mac.get_by_role("button", name="Revoke", exact=True).click()
                phone.locator("#connection").filter(has_text="Disconnected").wait_for()
                assert phone.is_hidden("#handoff")
                assert client.get("/overview", headers=hdr).status_code == 403
            browser.close()
