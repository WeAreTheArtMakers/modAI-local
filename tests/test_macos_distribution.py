import hashlib
from itertools import product
from contextlib import contextmanager
from pathlib import Path
import subprocess
import zipfile

import httpx
import pytest

import orchestrator
from modai import updates
from scripts.build_macos import build, ROOT


def test_release_payload_is_deterministic_and_excludes_private_state(tmp_path):
    build(tmp_path / "one")
    build(tmp_path / "two")
    data = (tmp_path / "one" / updates.ASSET).read_bytes()
    assert data == (tmp_path / "two" / updates.ASSET).read_bytes()
    script = tmp_path / "one/install.sh"
    assert hashlib.sha256(data).hexdigest() in script.read_text()
    assert "@VERSION@" not in script.read_text()
    for path in [script, ROOT / "packaging/macos/Install.command"]:
        subprocess.run(["bash", "-n", str(path)], check=True)
    with zipfile.ZipFile(tmp_path / "one" / updates.ASSET) as package:
        names = package.namelist()
        assert "MODAI/app/modai/updates.py" in names and "MODAI/app/modai/orchestration/panel.html" in names
        assert "MODAI/app/config.example.json" in names
        assert "Baran Güleşen" in package.read("MODAI/app/COPYRIGHT").decode()
        license_text = package.read("MODAI/app/LICENSE").decode()
        assert license_text.startswith("MIT License") and "Baran Güleşen" in license_text
        assert "MODAI/app/modai/orchestration/pairing.py" in names
        assert "MODAI/app/modai/orchestration/demo.py" in names
        for name in names:
            assert not set(Path(name).parts) & {"memory", "workspace", ".git", "config.json", ".venv", ".env"}
        for line in package.read("MODAI/FILES.sha256").decode().splitlines():
            checksum, path = line.split("  ", 1)
            assert hashlib.sha256(package.read("MODAI/" + path)).hexdigest() == checksum
        for name in ("MODAI/app/run.sh", "MODAI/Install MODAI.command"):
            assert package.getinfo(name).external_attr >> 16 & 0o100


def test_stable_release_only_and_numeric_versions():
    data = {"tag_name": "v5.10.0", "assets": [{"name": updates.ASSET, "digest": "sha256:"+"a"*64}]}
    assert updates.version(updates.release(data)["version"]) > updates.version("5.9.0")
    for change in (dict(tag_name="v5.10.1-rc"), dict(prerelease=True), dict(draft=True),
                   dict(assets=[]), dict(assets=[{"name": updates.ASSET}])):
        with pytest.raises(ValueError):
            updates.release({**data, **change})


def test_version_preserves_all_components_and_rejects_malformed_input():
    # A single comparison can miss reversed fields or a hard-coded release.
    for parts in product((0, 1, 2, 9, 10, 11, 99, 100, 99999), repeat=3):
        text = ".".join(map(str, parts))
        assert updates.version(text) == parts
        assert updates.version(".".join(f"{n:05d}" for n in parts)) == parts
    for invalid in (None, 1, "", "1.2", "1.2.3.4", "-1.2.3", "100000.0.0", "v1.2.3", "1.2.3-rc", "1.2.3\n"):
        with pytest.raises(ValueError):
            updates.version(invalid)


def test_notice_caches_and_respects_opt_out(tmp_path, monkeypatch):
    monkeypatch.delenv("MODAI_UPDATE_CHECK", raising=False)
    calls = []
    def probe(timeout):
        calls.append(timeout)
        return {"version": "999.0.0"}
    monkeypatch.setattr(updates, "latest", probe)
    assert "modai --update" in updates.notice(tmp_path, "en")
    assert "Güncelleme" in updates.notice(tmp_path, "tr")
    assert len(calls) == 1
    monkeypatch.setenv("MODAI_UPDATE_CHECK", "0")
    assert updates.notice(tmp_path, "tr") == "" and len(calls) == 1


def test_missing_network_never_blocks_menu(tmp_path, monkeypatch):
    def blocked(timeout):
        raise httpx.ConnectTimeout("offline")
    monkeypatch.setattr(updates, "latest", blocked)
    assert not updates.notice(tmp_path, "en")


def test_update_rechecks_fresh_digest_before_launch(monkeypatch):
    monkeypatch.setattr(updates, "latest", lambda: {"version": "999.1.0", "sha256": "f"*64})
    @contextmanager
    def stream(*a, **kw):
        yield httpx.Response(200, request=httpx.Request("GET", "https://github.com"), content=b"changed")
    monkeypatch.setattr(httpx, "stream", stream)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unverified installer launched"))
    with pytest.raises(ValueError, match="checksum mismatch"):
        updates.check(install=True, managed=True)
    with pytest.raises(ValueError, match="source checkout"):
        updates.check(install=True, managed=False)


def test_cli_update_requires_standalone_invocation(monkeypatch):
    monkeypatch.setattr(updates, "latest", lambda *a, **kw: pytest.fail("unexpected network request"))
    assert orchestrator.main(["--update", "--no-internet"]) == 1
    assert orchestrator.main(["--check-update", "build my app"]) == 1
    monkeypatch.setattr(updates, "latest", lambda: {"version": "1.0.0"})
    assert orchestrator.main(["--check-update"]) == 0
