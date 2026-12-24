"""Direct MLX inference through one managed, offline mlx_lm process. LM Studio is not needed."""
from __future__ import annotations

import atexit
import json
import os
from pathlib import Path
import platform
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time

import httpx

from modai.models.lmstudio import ChatCompletions
from modai.security import redact

PREFIX = "mlx:"
VERSION = "0.32.2"
RUNTIME = Path.home() / ".local/share/modai/runtimes" / f"mlx-{VERSION}"
ROOTS = ("~/.lmstudio/models", "~/.cache/huggingface/hub", "~/models", "~/Downloads")
SPARE = 3 << 30  # KV cache, buffers and room for other programs


def python():
    path = RUNTIME / "bin/python"
    return path if path.is_file() and (RUNTIME / "ready").is_file() else None


def setup(run=subprocess.run):
    """Install mlx-lm into its own environment. MODAI's packages are not changed."""
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("MLX needs an Apple Silicon Mac")
    if python():
        return RUNTIME
    home = Path(sys.executable).resolve()
    for cmd in ([str(home), "-m", "venv", str(RUNTIME)],
                [str(RUNTIME / "bin/python"), "-m", "pip", "install", "--quiet", "--only-binary", ":all:", f"mlx-lm=={VERSION}"],
                [str(RUNTIME / "bin/python"), "-I", "-c", "import mlx_lm.server"]):
        if run(cmd).returncode:
            raise RuntimeError("The MLX runtime could not be installed. Check your connection and try again: modai mlx setup")
    (RUNTIME / "ready").write_text(VERSION + "\n")
    return RUNTIME


def weights(folder):
    return sorted(p for p in folder.glob("*.safetensors") if p.is_file())


def identifier(value):
    """Accept a complete MLX model folder. Folders that bring their own Python code are refused."""
    folder = Path(value.removeprefix(PREFIX)).expanduser().resolve()
    config = folder / "config.json"
    if not config.is_file() or config.stat().st_size > 1 << 20:
        raise ValueError(f"Expected an MLX model folder with config.json: {folder}")
    if not str(folder).isprintable():
        raise ValueError("Unprintable model path")
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        raise ValueError("Invalid config.json") from None
    if not isinstance(data, dict) or data.get("model_file"):
        raise ValueError("This model brings its own Python code. MODAI does not run it.")
    found = {p.name for p in weights(folder)}
    index = folder / "model.safetensors.index.json"
    if index.is_file():
        needed = set(json.loads(index.read_text(encoding="utf-8")).get("weight_map", {}).values())
        if not needed or needed - found:
            raise ValueError("Incomplete MLX model: weight files are missing")
    elif not found:
        raise ValueError("No .safetensors weights in this folder")
    if not (folder / "tokenizer.json").is_file():
        raise ValueError("tokenizer.json is missing")
    return PREFIX + str(folder)


def size(model):
    return sum(p.stat().st_size for p in weights(Path(model.removeprefix(PREFIX))))


def catalog(selected="", roots=ROOTS):
    """Quantized MLX folders on this Mac. Reads names and config files only."""
    if not python():
        return []
    rows = []
    for root in roots:
        base = Path(root).expanduser()
        for config in [*base.glob("*/config.json"), *base.glob("*/*/config.json"), *base.glob("models--*/snapshots/*/config.json")][:400]:
            try:
                if '"quantization"' in config.read_text(encoding="utf-8")[:200_000]:
                    name = identifier(str(config.parent))
                    rows.append((name, f"MLX · {size(name) / 1e9:.1f} GB"))
            except (ValueError, OSError):
                continue
    if selected.startswith(PREFIX) and selected not in dict(rows):
        rows.append((selected, "MLX"))
    return list(dict(rows).items())


def room(model, snapshot):
    """MLX keeps all weights in memory, so a model that does not fit would only make the Mac swap."""
    need = size(model) + SPARE
    free = (snapshot.total_bytes or 0) * (snapshot.free_percent or 0) // 100
    if need > free:
        raise ValueError(f"This MLX model needs about {need / 1e9:.1f} GB and {free / 1e9:.1f} GB are free. "
                         "Close programs, choose a smaller model, or run a larger one from the SSD: modai ssd")


class MlxClient(ChatCompletions):
    """Start lazily on a private loopback port. Browsers on other sites get no access."""

    service = "MLX"
    model_prefix = PREFIX

    def __init__(self, model, timeout, context):
        self.model, self.timeout, self.context = model, timeout, context
        self.instance = "default_model"
        self.reasoning_optional = set()
        self._lock = threading.RLock()
        self._process = self._directory = self.http = self._active = None
        self.stats = {}

    def list(self):
        return {"models": [self.show(self.model)]}

    def show(self, model):
        if model != self.model:
            raise ValueError("Unexpected MLX model")
        return {"model": model, "context": self.context, "loaded": self._running()}

    def _running(self):
        return self._process is not None and self._process.poll() is None

    def close(self):
        with self._lock:
            atexit.unregister(self.close)
            if self.http is not None:
                self.http.close()
            if self._running():
                self._process.terminate()
                try:
                    self._process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait()
            if self._directory:
                self._directory.cleanup()
            self.http = self._process = self._active = self._directory = None

    def start(self, context=None, think=False):
        with self._lock:
            if self._running() and self._active == think:
                return
            self.close()
            folder = identifier(self.model).removeprefix(PREFIX)
            binary = python()
            if not binary:
                raise ValueError("Install the MLX runtime first: modai mlx setup")
            from modai.orchestration.scheduler import mac_resource_snapshot
            room(self.model, mac_resource_snapshot())
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            origin = f"http://127.0.0.1:{port}"
            cmd = [str(binary), "-I", "-m", "mlx_lm", "server", "--model", folder, "--host", "127.0.0.1", "--port", str(port),
                   "--allowed-origins", origin, "--prompt-cache-size", "2", "--decode-concurrency", "1",
                   "--chat-template-args", json.dumps({"enable_thinking": bool(think)}), "--log-level", "WARNING"]
            env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
            env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
            self._directory = tempfile.TemporaryDirectory(prefix="modai-mlx-")
            begun = time.monotonic()
            atexit.register(self.close)
            try:
                with (Path(self._directory.name) / "startup.log").open("w+b") as log:
                    self._process = subprocess.Popen(cmd, cwd=self._directory.name, env=env, stdin=subprocess.DEVNULL,
                                                     stdout=log, stderr=log)
                    self.http = httpx.Client(base_url=origin, trust_env=False, timeout=self.timeout)
                    while time.monotonic() - begun < min(self.timeout, 180):
                        if not self._running():
                            log.seek(max(0, log.seek(0, 2) - 700))
                            raise RuntimeError("MLX startup failed: " + redact(log.read().decode(errors="replace")))
                        try:
                            if self.http.get("/health", timeout=1).is_success:
                                self._active = think
                                self.stats = dict(startup_s=round(time.monotonic() - begun, 3), context=self.context)
                                return
                        except httpx.TransportError:
                            pass
                        time.sleep(0.1)
                    raise TimeoutError("MLX startup timed out")
            except BaseException:
                self.close()
                raise

    def chat(self, *, model, messages, options, **kwargs):
        self.show(model)
        self.start(think=bool(kwargs.get("think")))
        if not isinstance(kwargs.get("format"), dict) and kwargs.get("format") != "json":
            return super().chat(model=model, messages=messages, options=options, **kwargs)
        # This server cannot force a schema. The caller validates every answer anyway.
        shape = kwargs.pop("format")
        messages = [*messages, dict(role="user", content="Answer with JSON only" + (
            ", matching this schema: " + json.dumps(shape, ensure_ascii=False) if isinstance(shape, dict) else "") + ".")]
        answer = super().chat(model=model, messages=messages, options=options, **kwargs)
        if not kwargs.get("stream"):
            # Only JSON was asked for, so a fence around the whole answer is layout and not an example.
            text = answer["message"]["content"]
            if (match := re.fullmatch(r"\s*```(?:json)?\s*\n(.*?)\n?\s*```\s*", text, re.S)) and "```" not in match[1]:
                answer["message"]["content"] = match[1]
        return answer


def label(model):
    folder = Path(model.removeprefix(PREFIX))
    match = re.search(r"models--[^/]+--([^/]+)/snapshots", str(folder))
    return (match[1] if match else folder.name) + " · MLX"


def main(argv, language="en"):
    """modai mlx: what is ready. modai mlx setup: install the runtime after a question."""
    def tx(turkish, english):
        return turkish if language == "tr" else english
    yes = "--yes" in argv
    action = [a for a in argv if a != "--yes"]
    if action not in ([], ["setup"]):
        print(tx("Kullanım: modai mlx [setup] [--yes]", "Usage: modai mlx [setup] [--yes]"), file=sys.stderr)
        return 2
    try:
        if action:
            if not python() and not yes:
                if not (sys.stdin.isatty() and sys.stdout.isatty()):
                    raise ValueError(tx("İndirmek için --yes ekle", "Add --yes to download it"))
                if input(tx(f"mlx-lm {VERSION} PyPI'dan kendi klasörüne kurulacak (yaklaşık 500 MB). Devam? [e/H] ",
                            f"This installs mlx-lm {VERSION} from PyPI into its own folder (about 500 MB). Continue? [y/N] ")
                         ).strip().lower() not in ("y", "yes", "e", "evet"):
                    raise ValueError(tx("Kurulmadı", "Not installed"))
            setup()
        if not python():
            print("✗ MLX · " + tx("kurulu değil · modai mlx setup", "not installed · modai mlx setup"))
            return 1
        print(f"✓ MLX · mlx-lm {VERSION}")
        rows = catalog()
        for name, detail in rows:
            print(f"  {label(name)} · {detail.split(' · ')[-1]}\n    modai --model '{name}'")
        if not rows:
            print(tx("  Model yok. Örnek: huggingface.co/mlx-community", "  No models yet. Try huggingface.co/mlx-community"))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"MLX · {exc}", file=sys.stderr)
        return 1
