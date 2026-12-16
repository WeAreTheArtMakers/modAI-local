"""One local LM Studio slot shared by a run's writer, fallback and reviewer."""
from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

from modai.models.lmstudio import LMStudioClient, PREFIX
from modai.orchestration.scheduler import InferencePaused


def lms_binary():
    # GUI and managed installations often start without ~/.lmstudio/bin on PATH.
    bundled = Path.home() / ".lmstudio" / "bin" / "lms"
    return shutil.which("lms") or (str(bundled) if bundled.is_file() and os.access(bundled, os.X_OK) else None)


def start_lmstudio(host):
    """Only start a loopback server on explicit user request."""
    if host.rstrip("/") not in {"http://127.0.0.1:1234", "http://localhost:1234"}:
        raise ValueError("Start LM Studio manually for a custom address.")
    binary = lms_binary()
    if not binary:
        raise ValueError("LM Studio → Developer → Start Server (127.0.0.1:1234)")
    try:
        subprocess.run([binary, "server", "start", "--bind", "127.0.0.1", "--port", "1234"],
                       timeout=25, check=True, stdin=subprocess.DEVNULL, capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("LM Studio → Developer → Start Server (127.0.0.1:1234)") from exc


class ModelSlot:
    def __init__(self, host, timeout, event):
        if host.rstrip("/") not in ("http://127.0.0.1:1234", "http://localhost:1234"):
            raise ValueError("Dynamic loading requires the local LM Studio CLI and default port 1234")
        self.cli = lms_binary()
        if not self.cli:
            raise ValueError("Dynamic loading requires lms on PATH")
        self.event = event
        self.timeout = timeout
        self.owned = None
        self.active = None
        self.lock = None

    def _run(self, *args):
        try:
            result = subprocess.run([self.cli, *args], timeout=self.timeout, check=False,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise InferencePaused(f"lms {args[0]} failed: {exc}") from exc
        if result.returncode:
            detail = (result.stderr or b"").decode(errors="replace").lower()
            if "unknown model architecture" in detail:
                raise InferencePaused("LM Studio runtime does not recognize this model architecture. Try another model or runtime.")
            if "sigsegv" in detail or "segmentation fault" in detail or result.returncode in (-11, 139):
                raise InferencePaused("LM Studio engine crashed while loading. Check runtime compatibility or select another model.")
            raise InferencePaused(f"lms {args[0]} failed. Check lms ps and LM Studio memory settings.")

    def _release(self):
        if self.owned:
            self._run("unload", self.owned)
            self.event("detail", f"UNLOAD · {self.active}")
        self.active = self.owned = None

    def acquire(self):
        if self.lock is None:
            directory = Path.home() / ".modai"
            directory.mkdir(mode=0o700, exist_ok=True)
            self.lock = (directory / "lmstudio.lock").open("a")
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                self.lock.close()
                self.lock = None
                raise InferencePaused("Another MODAI run is using LM Studio. Resume when it finishes.") from exc

    def activate(self, client: LMStudioClient, name: str, context: int):
        self.acquire()
        catalog = client.list()["models"]
        loaded = {row["model"] for row in catalog if row["loaded"]}
        if self.owned and PREFIX + self.owned not in loaded:
            self.active = self.owned = None  # idle TTL expired
        if self.active != name and self.owned:
            previous = PREFIX + self.owned
            self._release()
            loaded.discard(previous)
        if self.owned:
            client.instance = PREFIX + self.owned
            return
        client.instance = None
        if loaded - {name}:
            raise InferencePaused("LM Studio already has another model loaded. Eject it manually, then resume.")
        if name in loaded:
            self.active = name  # borrowed, never unload a user's instance
            return
        if name not in {row["model"] for row in catalog} or name.removeprefix(PREFIX).startswith("-"):
            raise InferencePaused(f"Model is not installed: {name}")
        alias = "modai-" + uuid4().hex
        self.event("score", f"LOAD · {name} · CTX {context} · LOCAL 1")
        self.owned, self.active = alias, name
        self._run("load", name.removeprefix(PREFIX), "--identifier", alias, "-c", str(context),
                  "--parallel", "1", "--ttl", "900", "-y")
        client.instance = PREFIX + alias
        row = client.show(name)
        if not row.get("loaded"):
            raise InferencePaused(f"Could not confirm LM Studio instance for {name}")

    def close(self):
        try:
            self._release()
        except InferencePaused as exc:
            self.event("warn", f"{exc} · {self.owned}")
        finally:
            if self.lock:
                self.lock.close()
                self.lock = None


class OllamaSlot:
    """Keep an idle server warm within an attempt and leave existing sessions alone."""

    def __init__(self, client, name):
        self.client = client
        self.name = name
        self.owned = self.started = False

    def prepare(self):
        if not self.started:
            try:
                self.owned = not self.client.ps().models
            except Exception as exc:
                raise InferencePaused("Cannot confirm local Ollama occupancy. Check ollama ps.") from exc
            self.started = True

    def close(self):
        if self.started and self.owned:
            self.started = False
            aliases = {self.name, self.name + ":latest"}
            if any(m.model in aliases for m in self.client.ps().models):
                self.client.generate(model=self.name, prompt="", keep_alive=0)
