"""Direct GGUF inference via one managed, offline llama.cpp process."""

from __future__ import annotations

import atexit
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import httpx

from modai.models.lmstudio import ChatCompletions
from modai.security import redact

PREFIX = "llamacpp:"


def fast_copy():
    """Folder with a partial copy of the model on a faster drive (MODAI_FAST_COPY), or None."""
    folder = Path(os.getenv("MODAI_FAST_COPY") or "/nonexistent").expanduser()
    return folder if folder.is_dir() and any(folder.glob("*.gguf.map")) else None


def server_binary(*, ssd=False):
    """An explicit override wins. A side-by-side SSD runtime never changes ordinary jobs."""
    configured = os.getenv("MODAI_LLAMA_SERVER")
    if ssd and not configured:
        # Only the 648 worker reads from two drives; without a fast copy nothing changes.
        for engine in (*(("llama-b13513-modai648",) if fast_copy() else ()), "llama-b13513-modai646", "llama-b13513-modai645", "llama-b13513-modai644", "llama-b13513-modai642", "llama-b13513-modai641", "llama-b13513-modai640", "llama-b13513-modai639", "llama-b13513-modai638", "llama-b13513"):
            pinned = Path.home() / ".local/share/modai/runtimes" / engine / "llama-server"
            if pinned.is_file() and os.access(pinned, os.X_OK):
                return str(pinned)
    return shutil.which(configured or "llama-server")


def bundled_residency():
    """Use the opt-in locally built worker only, respecting an explicit override."""
    binary = server_binary(ssd=True)
    return any(binary == str(path) and path.is_file() and os.access(path, os.X_OK)
               for path in (Path.home()/".local/share/modai/runtimes"/engine/"llama-server"
                            for engine in ("llama-b13513-modai648", "llama-b13513-modai646", "llama-b13513-modai645", "llama-b13513-modai644", "llama-b13513-modai642", "llama-b13513-modai641", "llama-b13513-modai640", "llama-b13513-modai639", "llama-b13513-modai638")))


def metal_stats(startup):
    """Only count actual GPU tensors in this process, not a device listing."""
    match = re.search(r"offloaded (\d+)(?:/\d+)? layers to GPU", startup, re.I)
    device = re.search(r"\b(?:MTL|Metal)\d*\b.*(?:model buffer|Apple M\d)", startup, re.I)
    return dict(metal_detected=bool(device), layers_offloaded=int(match[1]) if match else None)


def identifier(value: str, *, check_library=True) -> str:
    raw = Path(value.removeprefix(PREFIX)).expanduser()
    path = raw.resolve()
    if path.suffix.lower() != ".gguf" or not path.is_file():
        raise ValueError(f"Expected a local .gguf file: {path}")
    part = re.search(r"-(\d+)-of-(\d+)\.gguf$", path.name, re.I)
    if part and (int(part[1]) != 1 or int(part[2]) < 1):
        raise ValueError("Select the first GGUF shard (00001-of-...)")
    if re.search(r"(?:^|[-_.])(mmproj|mtp|projector|patch|engram|ple|dspark)(?:[-_.]|$)", path.name, re.I):
        raise ValueError(
            "Select the main language model, not a projector, patch, engram or draft GGUF"
        )
    from . import library
    if not str(path).isprintable():
        raise ValueError("Unprintable model path")
    if check_library:
        if raw.is_absolute() and raw != path:
            library.check(raw)
        library.check(path)
    for shard in library.parts(path)[1:]:
        if not shard.is_file() or shard.is_symlink():
            raise ValueError("Incomplete GGUF shard set")
        with shard.open("rb") as stream:
            if stream.read(4) != b"GGUF":
                raise ValueError("Invalid GGUF shard header")
    with path.open("rb") as model:
        if model.read(4) != b"GGUF":
            raise ValueError(f"Invalid GGUF header: {path.name}")
    return PREFIX + str(path)


def catalog(selected: str = ""):
    from .library import inventory
    return [(row[0], "llama.cpp · GGUF") for row in inventory(selected)]


def scan_folders(roots):
    from .library import walk
    yield from walk(roots)


class LlamaCppClient(ChatCompletions):
    """Start lazily. A private Unix socket requires neither a port nor an API key."""

    service = "llama.cpp"

    def __init__(self, model: str, timeout: float, context: int):
        # A moved default file must not block the menu, handoff or patch verification.
        self.model = model
        self.timeout = timeout
        self.context = context
        self.instance = "modai-gguf"
        self.reasoning_optional = set()
        self._lock = threading.RLock()
        self._process = self._directory = self.http = None
        self._active = None
        self.stats = {}
        self.low_memory = False
        self.warm_before_inference = False
        self.metal_profile = False
        self.library_ssd = False
        self._library_load = False
        self.ssd_profile = False
        self.ssd_architecture = "qwen4exp"
        self.ssd_eco = False
        self.ssd_lookup = False
        self.ssd_drafts = 0
        self.ssd_copy = 0
        self.ssd_block = 512
        self.predictive = False
        self.persist_kv = False
        self.journal = False
        self.direct_bank = True
        self.prediction = {}
        self.trace_run = None
        self.trace_summary = None
        self.trace_policy = "639"
        self.storage_profile = {}
        self.expert_cache_mib = 0
        self.live_cache = False
        self.between_waves = False
        self.gpu_layers = os.getenv("MODAI_LLAMA_GPU_LAYERS", "auto")
        if self.gpu_layers != "auto" and not re.fullmatch(r"[0-9]{1,4}", self.gpu_layers):
            raise ValueError("MODAI_LLAMA_GPU_LAYERS must be auto or a nonnegative layer count")
        self.cpu_only = self.gpu_layers == "0"
        self.deadline = None
        self._timer = None

    def list(self):
        return {"models": [self.show(self.model)]}

    def show(self, model):
        if model != self.model:
            raise ValueError("Unexpected llama.cpp model")
        return {"model": model, "context": self.context, "loaded": self._running()}

    def _running(self):
        return self._process is not None and self._process.poll() is None

    def read_prediction(self):
        directory = self._directory
        if not self.predictive or not directory:
            return
        self.prediction.setdefault("active", False)
        if self.trace_policy == "641":
            from .io_governor import native_metrics
            self.prediction.update(native_metrics(Path(directory.name)))
        try:
            with (Path(directory.name) / "modai-routes").open("rb") as stream:
                signature, *fields = stream.read(160).split()
            calls, routes, hits, guesses, matches, hints = map(int, fields)
            if (signature == b"MPC1" and 0 <= calls <= routes and 0 <= hits <= routes
                    and 0 <= matches <= min(routes, guesses) and guesses <= 4*calls and 0 <= hints <= calls):
                self.prediction.update(active=True, lookups=calls, routes=routes, cache_hits=hits,
                                       predictions=guesses, matches=matches, advisory_reads=hints)
        except (OSError, ValueError):
            pass

    def close(self):
        with self._lock:
            atexit.unregister(self.close)
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self.http is not None:
                self.http.close()
                self.http = None
            if self._running():
                self._process.terminate()
                try:
                    self._process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait()
            self._process = self._active = None
            if self._library_load:
                self._library_load = self.ssd_profile = self.metal_profile = self.ssd_eco = False
            if self._directory:
                self.read_prediction()
                if self.trace_run is not None and self.trace_summary is None:
                    from .expert_trace import collect
                    self.trace_summary = collect(self._directory.name, self.trace_run, self.trace_policy)
                self._directory.cleanup()
                self._directory = None

    def start(self, context, think=False):
        with self._lock:
            if self.deadline is not None and time.monotonic() >= self.deadline:
                self.close()
                raise RuntimeError("llama.cpp time budget exhausted")
            if self.library_ssd and (self._library_load or not self.ssd_profile):
                from modai.core.budget import context_ceiling, is_streamed
                context = min(context, context_ceiling(self.model) if is_streamed(self.model) else 2048)
            if self._running() and self._active == (context, think):
                return
            if self.metal_profile and self._active is not None:
                raise RuntimeError("Resident Metal server lost. No automatic reload.")
            self.close()
            path = identifier(self.model).removeprefix(PREFIX)
            if self.library_ssd and not self.ssd_profile:
                from .metal import configure_ssd, wait_for_room
                try:
                    self.predictive = bundled_residency()
                    info, _, required = configure_ssd(self, context, "auto")
                    bounded = self.predictive and info.get("architecture") == "deepseek2"
                except ValueError as exc:
                    raise ValueError(f"{exc} · Check modai --ssd-plan FILE or use /model") from exc
                self._library_load = self.ssd_eco = True
                try:
                    wait_for_room(min(self.deadline or float("inf"), time.monotonic()+60),
                                  size=required, continuous=True, eco=True, bounded_prefill=bounded)
                except BaseException:
                    self.close()
                    raise
            binary = server_binary(ssd=self.ssd_profile)
            if not binary:
                raise ValueError(
                    "Install llama.cpp (brew install llama.cpp) or set MODAI_LLAMA_SERVER."
                )
            start = time.monotonic()
            # Short socket path also on macOS, where TMPDIR can exceed sun_path.
            self._directory = tempfile.TemporaryDirectory(prefix="modai-", dir="/tmp")
            directory = Path(self._directory.name)
            sock = str(directory / "model.sock")
            cmd = [
                str(Path(binary).resolve()),
                "--model",
                path,
                "--alias",
                self.instance,
                "--host",
                sock,
                "--ctx-size",
                str(context),
                "--parallel",
                "1",
                "--jinja",
                "--offline",
                "--no-webui",
                "--no-mmproj",
                "--cache-ram",
                "0",
                "--reasoning",
                "on" if think else "off",
            ]
            if self.persist_kv or self.journal:
                cmd.extend(["--slot-save-path", str(directory) + os.sep])
            if self.metal_profile:
                if self.ssd_profile and self.ssd_architecture == "deepseek2":
                    from modai.models.gguf_info import LEARNING_UBATCH, LITE_UBATCH, PASS_UBATCH
                    # Six of 64 experts per row. Limit simultaneous cold routes.
                    width = getattr(self, "predictive_ubatch", LEARNING_UBATCH) if self.predictive else LITE_UBATCH
                    wide = width >= PASS_UBATCH
                    cmd.extend(["--threads", "1", "--threads-batch", "4" if wide else "1",
                                "--batch-size", str(max(32, width)), "--ubatch-size", str(width),
                                "--poll", "0", "--poll-batch", "0", "--prio", "-1"])
                elif self.ssd_profile and self.ssd_eco:
                    # One pass per layer reads each expert once. Token-sized blocks reread evicted ones.
                    cmd.extend(["--threads", "1", "--threads-batch", "1", "--batch-size", str(self.ssd_block),
                                "--ubatch-size", str(self.ssd_block), "--poll", "0", "--poll-batch", "0", "--prio", "-1"])
                else:
                    wide = self.ssd_profile
                    cmd.extend(["--threads", "2", "--threads-batch", "2", "--batch-size", str(self.ssd_block) if wide else "192",
                                "--ubatch-size", str(self.ssd_block) if wide else "128"])
                cmd.extend(["--no-warmup", "--no-repack", "--verbosity", "4"])
                if self.ssd_profile:
                    from modai.models.gguf_info import draft_flags, ssd_flags
                    cmd.extend(ssd_flags(self.expert_cache_mib, self.ssd_architecture))
                    if self.ssd_lookup:
                        cmd.extend(["--spec-type", "ngram-simple", "--spec-draft-n-max", "2",
                                    "--spec-ngram-simple-size-m", "2"])
                    elif self.expert_cache_mib:
                        cmd.extend(draft_flags(self.ssd_drafts, self.ssd_copy))
            elif self.low_memory:
                cmd.extend(["--batch-size", "256", "--ubatch-size", "128"])
                if not self.warm_before_inference:
                    cmd.append("--no-warmup")
            if self.gpu_layers != "auto":
                cmd.extend(["--gpu-layers", self.gpu_layers])
            if self.cpu_only:
                cmd.extend(["--threads", "4"])
            env = {
                k: os.environ[k]
                for k in (
                    "PATH",
                    "HOME",
                    "TMPDIR",
                    "LANG",
                    "CUDA_VISIBLE_DEVICES",
                    "HIP_VISIBLE_DEVICES",
                )
                if k in os.environ
            }
            if self.ssd_profile and self.expert_cache_mib:
                env["LLAMA_MOE_CACHE_DIRECT_IO"] = "1"
                if self.predictive:
                    self.prediction.clear()
                    env["MODAI_MOE_PREDICT"] = "1"
                    from .expert_trace import runtime
                    direct = next((v for v in ("648", "646", "645", "644") if binary == str(runtime(v) / "llama-server")), None)
                    tiered = direct or binary == str(runtime("642") / "llama-server")
                    modern = tiered or binary == str(runtime("641") / "llama-server")
                    if modern or binary == str(runtime("640") / "llama-server"):
                        from .io_governor import native_options, worker_profile
                        profile = self.storage_profile or dict(readers=4, demand_only=True)
                        if tiered:
                            profile = worker_profile(profile, self.ssd_architecture, self.expert_cache_mib)
                        env.update(native_options(profile))
                        self.trace_policy = "641" if modern else "640"
                        if tiered:
                            env["MODAI_HOST_TIER"] = "1"
                        if direct and self.direct_bank:
                            # Reader threads place experts in the shared bank. No transfer buffer per read.
                            env["MODAI_DIRECT_BANK"] = "1"
                        if direct in ("648", "646", "645"):
                            # Prompt blocks below 32 tokens otherwise run on the CPU through page faults.
                            env["GGML_OP_OFFLOAD_MIN_BATCH"] = "2"
                        if direct == "648" and (folder := fast_copy()):
                            # The most used experts are read from the faster drive, the rest from the model file.
                            env["MODAI_FAST_COPY"] = str(folder)
                        if direct in ("648", "646") and self.live_cache and self.trace_run is None:
                            # The host may change the size of the expert cache while this worker runs.
                            env["MODAI_LIVE_CACHE"] = "1"
                        if modern:
                            env.update(MODAI_MOE_GRAPH="1", MODAI_PACKED_EXPERTS="1")
                    if self.trace_run is not None:
                        env["MODAI_MOE_TRACE"] = "1"
                    if self.ssd_architecture == "deepseek2" and self.expert_cache_mib <= 256:
                        env["MODAI_SMALL_IO"] = "1"
            if self.cpu_only and sys.platform == "darwin":
                # --gpu-layers 0 still initializes the Metal library on recent
                # Homebrew builds. Limit this setting to our CPU-only child.
                env["GGML_METAL_DEVICES"] = "0"
                if self.low_memory:
                    # Keep the file-backed layout instead of allocating a
                    # second set of packed CPU weights on supported builds.
                    env["LLAMA_ARG_REPACK"] = "0"
            self.live_cache_active = "MODAI_LIVE_CACHE" in env
            atexit.register(self.close)
            try:
                with (directory / "startup.log").open("w+b") as log:
                    self._process = subprocess.Popen(
                        cmd,
                        cwd=directory,
                        env=env,
                        stdin=subprocess.DEVNULL,
                        stdout=log,
                        stderr=log,
                    )
                    if self.deadline is not None:
                        # Bind to this child only. Never stop another MODAI process on restart.
                        self._timer = threading.Timer(
                            max(0, self.deadline - time.monotonic()), self._process.kill
                        )
                        self._timer.daemon = True
                        self._timer.start()
                    self.http = httpx.Client(
                        base_url="http://localhost",
                        trust_env=False,
                        timeout=self.timeout,
                        transport=httpx.HTTPTransport(uds=sock),
                    )
                    while time.monotonic() - start < self.timeout:
                        if not self._running():
                            log.seek(max(0, log.seek(0, 2) - 700))
                            raise RuntimeError(
                                "llama.cpp startup failed: "
                                + redact(log.read().decode(errors="replace"))
                            )
                        try:
                            if self.http.get("/health", timeout=1).is_success:
                                self._active = (context, think)
                                self.stats = dict(
                                    context=context,
                                    cpu_only=self.cpu_only,
                                    gpu_layers=self.gpu_layers,
                                    warm_before_inference=self.warm_before_inference,
                                    startup_s=round(time.monotonic() - start, 3),
                                )
                                if self.metal_profile:
                                    # Only report offload confirmed by this process.
                                    startup = os.pread(log.fileno(), 262144, 0).decode(errors="replace")
                                    self.stats.update(metal_stats(startup))
                                    if self.ssd_profile:
                                        self.stats["direct_io_confirmed"] = "reading the uploaded experts with direct I/O" in startup
                                        staging = re.search(r"(\d+) pinned slots of (\d+) MiB per device", startup)
                                        workers = re.search(r"direct I/O, (\d+) threads", startup)
                                        if workers:
                                            self.stats["read_threads"] = int(workers[1])
                                        if self.predictive:
                                            self.stats["expert_policy"] = self.trace_policy
                                            if "MODAI_HOST_TIER" in env:
                                                self.stats["native_worker"] = direct or "642"
                                                self.stats["direct_bank_requested"] = "MODAI_DIRECT_BANK" in env
                                        if staging:
                                            self.stats["read_buffer_mib"] = int(staging[1]) * int(staging[2])
                                        self.stats["requested_cache_mib"] = self.expert_cache_mib
                                        self.stats["lookup_requested"] = self.ssd_lookup
                                        self.stats["copy_tokens"] = self.ssd_copy if "implementation 'ngram-simple'" in startup else 0
                                        self.stats["draft_tokens"] = self.ssd_drafts if "implementation 'draft-mtp'" in startup else 0
                                        if self.predictive:
                                            self.read_prediction()
                                            self.stats["predictive_active"] = self.prediction.get("active", False)
                                            self.stats["adaptive_residency"] = "MODAI: adaptive residency v1" in startup
                                            self.stats["demand_paged"] = "MODAI: demand-paged mmap" in startup
                                if self._library_load:
                                    from .metal import settle_ssd_server
                                    if not self.stats.get("metal_detected") or not self.stats.get("layers_offloaded"):
                                        raise RuntimeError("SSD launch did not confirm Metal offload")
                                    settle_ssd_server(self.deadline, lambda: not self._running(),
                                                      **({"between_waves": True} if self.between_waves else {}))
                                # Keep server output off the terminal and remove it after startup.
                                (directory / "startup.log").unlink()
                                return
                        except httpx.TransportError:
                            pass
                        time.sleep(0.1)
                    raise TimeoutError("llama.cpp startup timed out")
            except BaseException:
                self.close()
                raise

    def chat(self, *, model, messages, options, **kwargs):
        self.show(model)
        self.start(int(options.get("num_ctx", self.context)), bool(kwargs.get("think")))
        return super().chat(model=model, messages=messages, options=options, **kwargs)
