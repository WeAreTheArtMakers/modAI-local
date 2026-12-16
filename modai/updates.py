"""Explicit macOS upgrades and an optional once-a-day interactive release notice."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

import httpx

from modai import __version__
from modai.security import secure_atomic_text

REPO = "WeAreTheArtMakers/modAI-local"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "modai-macos.zip"
MAX_SIZE = 16 * 1024 * 1024


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", value):
        raise ValueError("Invalid MODAI version")
    return tuple(map(int, value.split(".")))


def release(data):
    tag = data.get("tag_name")
    if data.get("draft") or data.get("prerelease") or not isinstance(tag, str) or not tag.startswith("v"):
        raise ValueError("Expected a stable MODAI release")
    version(tag[1:])
    assets = [row for row in data["assets"] if row["name"] == ASSET]
    if len(assets) != 1:
        raise ValueError("Missing macOS installer")
    digest = assets[0].get("digest")
    if not isinstance(digest, str) or not re.fullmatch("sha256:[a-f0-9]{64}", digest):
        raise ValueError("No SHA-256 digest on the release")
    return {"version": tag[1:], "sha256": digest[7:]}


def latest(timeout=8):
    from modai import egress
    with egress.purpose("update check"):
        response = httpx.get(API, headers={"Accept": "application/vnd.github+json"}, timeout=timeout,
                             trust_env=False)
    response.raise_for_status()
    return release(response.json())


def notice(directory, language):
    """No network in noninteractive paths. Never use the notification cache to install."""
    if os.getenv("MODAI_UPDATE_CHECK", "1") == "0":
        return ""
    path = directory / "latest-release.json"
    try:
        if path.is_symlink():
            return ""
        if path.is_file() and 0 <= time.time() - path.stat().st_mtime < 86400:
            if path.stat().st_size > 256:
                return ""
            target = json.loads(path.read_text(encoding="utf-8"))["version"]
        else:
            try:
                target = latest(timeout=1.5)["version"]
            except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                target = __version__
            secure_atomic_text(path, json.dumps({"version": target}))
        if version(target) > version(__version__):
            title = "Güncelleme" if language == "tr" else "Update"
            return f"{title} · MODAI {target} · modai --update"
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    return ""


def download(info, destination):
    version(info["version"])
    url = f"https://github.com/{REPO}/releases/download/v{info['version']}/{ASSET}"
    digest = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, trust_env=False, timeout=45) as response:
        response.raise_for_status()
        if response.url.scheme != "https":
            raise ValueError("Expected HTTPS")
        with destination.open("xb") as f:
            for part in response.iter_bytes():
                if f.tell() + len(part) > MAX_SIZE:
                    raise ValueError("Archive too large")
                f.write(part)
                digest.update(part)
    if digest.hexdigest() != info["sha256"]:
        raise ValueError("MODAI archive checksum mismatch. Current install unchanged.")


def check(*, install=False, managed=False):
    if install and not managed:
        raise ValueError("Use --update in the macOS release installation. For a source checkout use Git.")
    try:
        info = latest()
    except (TypeError, AttributeError, KeyError) as exc:
        raise ValueError("Unexpected release metadata") from exc
    target = info["version"]
    print(f"MODAI {__version__} · GitHub {target}")
    if version(target) <= version(__version__):
        print("Up to date.")
        return 0
    if not install:
        print("Update available. Run modai --update." if managed else "Update available on GitHub.")
        return 0
    with tempfile.TemporaryDirectory(prefix="modai-update-") as tmp:
        archive = Path(tmp) / ASSET
        download(info, archive)
        try:
            subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), tmp], check=True)
            subprocess.run(["/bin/bash", str(Path(tmp) / "MODAI" / "Install MODAI.command")], check=True)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError("MODAI update did not complete. Check modai --version.") from exc
    return 0
