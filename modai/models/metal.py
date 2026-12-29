"""One measured, task-scoped llama.cpp process for short Apple Silicon CLI jobs."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import re
import signal
from statistics import median
import subprocess
import threading
import time

from modai.models.llamacpp import LlamaCppClient, identifier, PREFIX, server_binary
from modai.orchestration.scheduler import InferencePaused, mac_resource_snapshot
from modai.orchestration.telemetry import host_overload, memory_advice, sample, observe_child
from modai.security import secure_atomic_text


def fingerprint(model, context, layers, *, ssd=False):
    binary = server_binary(ssd=ssd)
    if not binary:
        raise ValueError("Install llama.cpp and put llama-server on PATH")
    stamps = []
    for name in (model.removeprefix(PREFIX), binary):
        path = Path(name).resolve(strict=True)
        stat = path.stat()
        stamps.append([str(path), stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_ctime_ns])
    spec = [1, platform.machine(), platform.release(), os.cpu_count(), context, layers, stamps]
    return hashlib.sha256(json.dumps(spec).encode()).hexdigest()


def idle_cpu():
    """Measure actual CPU availability when the rolling load includes an earlier job."""
    try:
        text = subprocess.check_output(
            ["/usr/bin/top", "-l", "2", "-n", "0", "-s", "1"],
            text=True,
            timeout=5,
            stderr=subprocess.DEVNULL,
        )
        return float(re.findall(r"([0-9.]+)% idle", text)[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


WAVES = 45  # seconds of waiting before a short quiet moment is enough


def wait_for_room(
    deadline, *, clock=time.monotonic, sleep=time.sleep, probe=mac_resource_snapshot, report=None, size=0,
    continuous=False, wait_until_deadline=False, eco=False, bounded_prefill=False, between_waves=False,
):
    """Wait for free memory without paging. The share of free memory is never negotiable.

    Other programs can page for hours on a full Mac. With between_waves, two quiet samples are
    enough after WAVES seconds of waiting, and a slightly warm Mac may start. The live limits still apply."""
    start = clock()
    end = deadline if wait_until_deadline else min(start + 360, deadline)
    quiet = calm = 0
    snap, advised = None, False
    progress = start + 15
    while clock() < end:
        sampled_at = clock()
        busy = host_overload()
        status = busy or "checking local memory"
        # Project Auto Mode checks host_overload again at inference time.
        # Keep waiting here instead of starting a child it will immediately stop.
        if not busy or (not continuous and not eco and os.getloadavg()[0] < 2.4 * (os.cpu_count() or 1)):
            snap = probe(sample_swap=True)
            status = f"{snap.free_percent}% free, {snap.swapout_pages_per_second} swap pages/s"
            minimum = 35 if busy or eco else 25
            if bounded_prefill and continuous and eco and not busy and size and snap.total_bytes:
                # A bounded direct-I/O microbatch gets a separate 2 GiB
                # system reserve. Keep the idle, swap, heat and load gates.
                minimum = max(30, (100 * (size + (2 << 30)) + snap.total_bytes - 1) // snap.total_bytes)
            if size and snap.total_bytes:
                # A rolling percentage is only a preflight signal. Check measured
                # paging as well and keep observing the process after launch.
                minimum = max(minimum, 2 + (100 * size + snap.total_bytes - 1) // snap.total_bytes)
                if minimum > 100:
                    raise InferencePaused("GGUF exceeds physical memory for this Metal profile")
            available = (snap.free_percent or 0) >= minimum and snap.swapout_pages_per_second == 0
            status += f", need {minimum}% free and no swap-outs"
            heat = None
            if available:
                heat = sample(snap)["thermal"]
                status += f", thermal {heat}"
                available = heat == "nominal"
                if not available and not eco:
                    status = f"the Mac is warm (thermal {heat}), letting it cool down. No program is swapping now"
            # Leave margin for the first inference even at nominal temperature.
            if eco and heat in {"nominal", "fair"}:
                load, ceiling = os.getloadavg()[0], 1.6 * (os.cpu_count() or 1)
                available = load <= ceiling
                status += f", load {load:.1f} (max {ceiling:.1f})"
                if available:
                    idle = idle_cpu()
                    status += f", eco idle {idle:.0f}% (need 45%)"
                    available = idle >= 45
            elif available and busy:
                idle = idle_cpu()
                status += f", CPU idle {idle:.0f}% (need 40%)"
                available = idle >= 40
            quiet = quiet + 1 if available else 0
            trough = (between_waves and not busy and (snap.free_percent or 0) >= minimum
                      and snap.swapout_pages_per_second is not None and snap.swapout_pages_per_second < 512
                      and (heat or sample(snap)["thermal"]) in ("nominal", "fair"))
            calm = calm + 1 if trough else 0
            if calm >= 2 and clock() - start >= WAVES and clock() < end:
                if report:
                    report(f"Metal · started between two paging waves of other programs after {int(clock() - start)}s")
                return round(clock() - start, 3)
            if quiet >= (3 if eco else 2) and clock() < end:
                return round(clock() - start, 3)
        else:
            quiet = 0
        if report and clock() >= progress:
            report(f"Metal · waiting for capacity · {int(clock()-start)}s · {status}")
            if not advised and "No program is swapping" not in status:
                # Tell the user what fills the memory. MODAI never closes other programs.
                advised = True
                if advice := memory_advice(getattr(snap, "total_bytes", None) if snap else None):
                    report("Metal · " + advice)
            progress = clock() + 30
        # vm_stat already samples a full second. When the first reading is
        # quiet, take the second immediately so a paging burst cannot hide
        # between them. Keep a one-second minimum sampling interval.
        delay = max(0, 1 - (clock() - sampled_at)) if quiet or continuous else 5
        sleep(min(delay, max(0, end - clock())))
    raise InferencePaused("No quiet window for Metal. No new model was started.")


def settle_ssd_server(deadline, cancelled, *, between_waves=False):
    """Do not start prompt evaluation while the loader is still paging.

    A new load costs more paging than going on. So with between_waves, paging of other programs does not
    close a loaded worker while enough memory is free."""
    start = time.monotonic()
    end = min(deadline or start + 45, start + 45)
    quiet = 0
    while time.monotonic() < end:
        if cancelled():
            raise InferencePaused("SSD server stopped before generation")
        snap = mac_resource_snapshot(sample_swap=True)
        if ((snap.free_percent or 0) < 15 or host_overload()
                or sample(snap)["thermal"] not in ("nominal", "fair")):
            raise InferencePaused("SSD capacity unavailable after loading")
        quiet = quiet + 1 if snap.free_percent >= 22 and snap.swapout_pages_per_second == 0 else 0
        if quiet >= 3 and time.monotonic() < end and not cancelled():
            return round(time.monotonic() - start, 3)
        if between_waves and time.monotonic() - start >= 12 and snap.free_percent >= 20:
            return round(time.monotonic() - start, 3)
        time.sleep(0.5)
    raise InferencePaused("memory pressure: no stable window after loading SSD model")


def configure_ssd(client, context, cache_mib, key=None, *, cache_cap=None):
    from modai.models.gguf_info import ssd_settings

    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("Metal SSD mode needs native Apple Silicon macOS")
    if client.gpu_layers != "auto":
        raise ValueError("Unset MODAI_LLAMA_GPU_LAYERS for the measured SSD profile")
    if key is None:
        key = fingerprint(client.model, context, client.gpu_layers, ssd=True)
    options = {"cache_cap": cache_cap} if cache_cap is not None else {}
    info, key = ssd_settings(client.model.removeprefix(PREFIX), key, context, cache_mib, **options)
    if client._running() and (
        not client.ssd_profile or client.expert_cache_mib != info["expert_cache_mib"]
    ):
        client.close()
    client.expert_cache_mib = info["expert_cache_mib"]
    client.ssd_drafts = info.get("draft_tokens", 0)
    client.ssd_copy = info.get("copy_tokens", 0)
    client.ssd_block = info.get("read_block", 512)
    client.storage_profile = info.get("storage_profile", {})
    client.ssd_architecture = info.get("architecture", "qwen4exp")
    client.metal_profile = client.ssd_profile = True
    # The Metal projection includes the expert cache. Reserve headroom for
    # host buffers and active N-gram pages, then monitor real memory pressure.
    required = (info["estimate"]["metal_mib"] + 1024) << 20
    if getattr(client, "predictive", False) is True and "predictive_prefill" in info:
        info["prefill_policy"] = info["predictive_prefill"]
        client.predictive_ubatch = info["prefill_policy"]["ubatch"]
    if "prefill_policy" in info:
        required = max(required, info["prefill_policy"]["admission_mib"] << 20)
    if not client.expert_cache_mib:
        required = max(required, info["non_ngram_file_bytes"])
    return info, key, required


def cool_owned_server(proc, *, stop, deadline, receipt, stage, early=False, limit=None, window=None, before=None):
    """Yield our child during paging. Keep the original request and wall deadline.

    With the paging rate from before the pause, the pause is also a test: if paging goes on without our
    child, other programs cause it and waiting does not help them."""
    pauses = receipt.setdefault("pacing" if early else "cooldowns", [])
    if len(pauses) >= (limit or (4 if early else 2)) or not callable(getattr(proc, "send_signal", None)):
        return False
    started = time.monotonic()
    row = {"stage": stage, "resumed": False}
    pauses.append(row)
    proc.send_signal(signal.SIGSTOP)
    try:
        quiet = 0
        alone = []
        end = min(started + (window or (12 if early else 24)), deadline)
        while time.monotonic() < end:
            if stop.wait(1) or proc.poll() is not None:
                return False
            snap = mac_resource_snapshot(sample_swap=True)
            if (
                (snap.free_percent or 0) < 15
                or sample(snap)["thermal"] in ("serious", "critical")
                or os.getloadavg()[0] >= 4 * (os.cpu_count() or 1)
            ):
                return False
            rate = snap.swapout_pages_per_second
            if before is not None and rate is not None:
                alone.append(rate)
                # The first sample still shows our own last pages.
                if len(alone) >= 5 and snap.free_percent >= 20 and median(alone[1:]) >= max(512, before / 2):
                    row.update(resumed=True, others=True, before=before, alone=median(alone[1:]))
                    return True
            if (
                rate is not None
                and rate < 128
                and snap.free_percent >= 22
                and os.getloadavg()[0] < 2.4 * (os.cpu_count() or 1)
            ):
                quiet += 1
                if quiet >= (2 if early else 1) and time.monotonic() < end and not stop.is_set():
                    row["resumed"] = True
                    return True
            else:
                quiet = 0
        return False
    finally:
        row["seconds"] = round(time.monotonic() - started, 3)
        if proc.poll() is None:
            proc.send_signal(signal.SIGCONT)


class ResidentGGUF:
    """Retain only our private socket and one child across calibration, trials and feedback."""

    def __init__(self, path, context, deadline, *, timeout=120, ssd=False, cache_mib=None,
                 cache_cap=None):
        if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
            raise ValueError("Metal needs native Apple Silicon macOS")
        if context not in (1024, 2048, 4096, 8192) and not (ssd and context in (16384, 32768)):
            raise ValueError("Choose 1024, 2048, 4096 or 8192 for Metal. 16384 and 32768 need a model streamed from the SSD")
        self.model = identifier(str(path))
        self.context = context
        self.deadline = deadline
        self.client = LlamaCppClient(self.model, timeout, context)
        if self.client.cpu_only or self.client.gpu_layers.strip("0") == "":
            raise ValueError("Metal needs GPU layers. Unset MODAI_LLAMA_GPU_LAYERS=0.")
        self.client.deadline = deadline
        self.client.metal_profile = True
        self.key = fingerprint(self.model, context, self.client.gpu_layers, ssd=ssd)
        self.preflight_bytes = Path(self.model.removeprefix(PREFIX)).stat().st_size
        self.engine_key = self.key
        if ssd:
            info, self.key, self.preflight_bytes = configure_ssd(
                self.client, context, cache_mib, self.key,
                **({"cache_cap": cache_cap} if cache_cap is not None else {})
            )
        self.receipt = dict(key=self.key, context=context, starts=0, calls=[], pressure=[], offline=True)
        if ssd:
            self.receipt["ssd"] = info
            # A size the user pinned stays pinned.
            self.client.live_cache = cache_mib == "auto"
        self.cache = Path.home() / ".modai" / "metal-v1" / (self.key + ".json")
        self.stop = threading.Event()
        self.reason = None
        self.stage = "load"
        self.watcher = None

    def enable_learning(self):
        from modai.models.gguf_info import predictive_admission, LEARNING_UBATCH
        info = self.receipt["ssd"]
        if not self.client.expert_cache_mib:
            raise ValueError("Expert learning needs a nonzero SSD expert cache")
        self.client.predictive = True
        batch = LEARNING_UBATCH
        if info["architecture"] == "deepseek2":
            policy = info["prefill_policy"] = predictive_admission(info)
            batch = self.client.predictive_ubatch = policy["ubatch"]
            self.preflight_bytes = policy["admission_mib"] << 20
        self.key = hashlib.sha256((self.key + ":learn-v2:" + str(batch)).encode()).hexdigest()
        self.cache = self.cache.with_name(self.key + ".json")
        self.receipt["key"] = self.key

    def _cool(self, proc, *, early=False):
        if notice := getattr(self, "notice", None):
            notice()
        extra = {}
        if getattr(self, "text_saved", None) is not None and not early:
            recent = [r["swap_pages_s"] for r in self.receipt.get("pressure", [])[-3:] if r["swap_pages_s"] is not None]
            if recent:
                extra["before"] = median(recent)
        done = cool_owned_server(proc, stop=self.stop, deadline=self.deadline,
                                 receipt=self.receipt, stage=self.stage, early=early,
                                 limit=self._pause_limit() if self._pause_limit() > 4 else None,
                                 window=60 if getattr(self, "text_saved", None) is not None else None, **extra)
        rows = self.receipt.get("cooldowns") or [{}]
        if done and extra and rows[-1].get("others"):
            # Pausing did not lower the paging. Test again later, each time after a longer run.
            self.not_ours = min(getattr(self, "not_ours", 7.5) * 2, 120)
            self.grace = time.monotonic() + self.not_ours
        elif done:
            self.not_ours = 7.5
        return done

    def saved(self):
        """The caller stored the text so far. Count recovered pauses again from here."""
        self.text_saved = len(self.receipt.get("cooldowns", ()))

    def _pause_limit(self):
        """Saved windows make a further recovered pause safe. An unrecovered one still stops."""
        if (saved := getattr(self, "text_saved", None)) is not None:
            # Other programs can page in waves for hours. Freezing the worker keeps it loaded,
            # and a restart would read it all again. Stop only if 24 pauses bring no new text.
            return saved + 24
        return 24 if getattr(self, "journal", None) is not None else 4

    def _fit_cache(self, snap):
        """Give cache memory back before a pause is needed. Only the 6.46 worker can do this."""
        client = self.client
        if not getattr(client, "live_cache_active", False) or client._directory is None:
            return
        if getattr(self, "live", None) is None:
            from .live_cache import LiveCache
            self.live = LiveCache(client.expert_cache_mib, client._directory.name)
            self.receipt["live_cache"] = self.live.log
        if (size := self.live.step(snap, time.monotonic())) and (tell := getattr(self, "resized", None)):
            tell(size)

    def _watch(self):
        hot = 0
        previous = None
        while not self.stop.wait(1.5):
            snap = mac_resource_snapshot(sample_swap=True)
            if self.stop.is_set():
                return
            self._measure()
            from .io_governor import stop_reason
            if reason := stop_reason(self.receipt):
                self.reason = reason
                proc = self.client._process
                if proc is not None and proc.poll() is None:
                    proc.kill()
                return
            stage = self.stage
            if previous != stage:
                hot = 0
            previous = stage
            heat = sample(snap)["thermal"]
            rate = snap.swapout_pages_per_second
            samples = self.receipt["pressure"]
            samples.append(dict(stage=stage, free=snap.free_percent, swap_pages_s=rate, thermal=heat))
            del samples[:-80]
            hot = hot + 1 if rate is None or rate >= 512 else 0
            self._fit_cache(snap)
            if time.monotonic() < getattr(self, "grace", 0):
                hot = 0  # the last pause showed that other programs cause the paging
            # A cold load can cause transient paging. Never keep a process
            # across sustained paging, low headroom, critical heat or overload.
            critical = (
                heat in ("serious", "critical")
                or (snap.free_percent or 0) < 15
                or os.getloadavg()[0] >= 4 * (os.cpu_count() or 1)
            )
            if stage == "hold" and not critical:
                # The journal is waiting between windows. No request is running.
                hot = 0
                continue
            # During a predictive Lite decode, yield before the third paging
            # sample. No extra recovery for critical heat or missing telemetry.
            early = (
                hot == 2 and rate is not None and stage == "candidate"
                and getattr(self.client, "predictive", False) is True
                and self.receipt.get("ssd", {}).get("architecture") == "deepseek2"
                and len(self.receipt.get("pacing", ())) < self._pause_limit()
            )
            governor = self.receipt.get("io_governor")
            if governor and not critical and stage == "candidate" and not hot:
                from .io_governor import pace
                if len(self.receipt.get("pacing", ())) < self._pause_limit() and pace(
                    governor, self.receipt["io"].get("child_read_bytes"),
                    time.monotonic(), snap.free_percent, rate
                ):
                    early = True
                    governor["read_yields"] = governor.get("read_yields", 0) + 1
            elif governor:
                governor.pop("sample", None)
                governor["streak"] = 0
            if early or hot >= 3 or critical:
                proc = self.client._process
                if not critical and proc is not None and proc.poll() is None and self._cool(proc, early=early):
                    hot = 0
                    continue
                if self.stop.is_set():
                    return
                self.reason = "Metal paused under resource pressure during " + stage
                if proc is not None and proc.poll() is None:
                    proc.kill()
                return

    def __enter__(self):
        started = time.monotonic()
        try:
            wait_for_room(
                self.deadline,
                report=lambda message: print(message, flush=True),
                size=self.preflight_bytes,
                continuous=self.client.ssd_profile,
                wait_until_deadline=getattr(self, "wait_until_deadline", False),
                **({"between_waves": True} if getattr(self, "between_waves", False) else {}),
                eco=getattr(self.client, "ssd_architecture", "") == "deepseek2",
                bounded_prefill=getattr(self.client, "predictive", False) is True
                and self.receipt.get("ssd", {}).get("prefill_policy", {}).get("policy")
                in ("layer_pass", "single_token_banks", "bounded_pair"),
            )
        finally:
            self.receipt["wait_s"] = round(time.monotonic() - started, 3)
        self.receipt["starts"] = 1
        self.client.between_waves = getattr(self, "between_waves", False)
        self.watcher = threading.Thread(target=self._watch, daemon=True)
        self.watcher.start()
        try:
            self.client.start(self.context, False)
            self.process = self.client._process
            self.receipt["server"] = dict(self.client.stats)
            info = self.client.stats
            if not info.get("metal_detected") or not info.get("layers_offloaded"):
                raise InferencePaused("The local server did not confirm Metal GPU offload")
            if self.client.predictive and not all(info.get(k) for k in (
                "direct_io_confirmed", "predictive_active", "demand_paged"
            )):
                raise ValueError("Use the MODAI predictive llama.cpp build with direct expert I/O")
            return self
        except BaseException:
            self.close()
            if self.reason:
                raise InferencePaused(self.reason) from None
            raise

    def _measure(self):
        if self.receipt.get("ssd"):
            io = self.receipt.setdefault("io", {})
            if self.receipt.get("io_governor", {}).get("limit_bytes"):
                sample = {}
                observe_child(self.client, sample)
                io["counter_missing"] = "child_read_bytes" not in sample
                for key, value in sample.items():
                    io[key] = max(io.get(key, 0), value)
            else:
                observe_child(self.client, io)

    def close(self):
        self.stop.set()
        if self.watcher:
            self.watcher.join(timeout=4)
        self._measure()
        self.client.close()
        if governor := self.receipt.get("io_governor"):
            governor.pop("sample", None)
            governor.pop("streak", None)
        if getattr(self.client, "trace_summary", None):
            self.receipt["expert_trace"] = self.client.trace_summary
        if getattr(self.client, "predictive", False):
            self.receipt["expert_learning"] = dict(self.client.prediction)

    def __exit__(self, *_):
        self.close()

    def ask(self, stage, prompt, cap):
        if self.receipt.get("io_governor", {}).get("limit_bytes"):
            from .io_governor import stop_reason
            self._measure()
            if reason := stop_reason(self.receipt, before_trial=stage == "candidate", require_sample=True):
                raise InferencePaused(reason)
        if stage == "candidate":
            # Leave enough time for at least one warm decode and verification.
            probe = self.receipt.get("calibration", {})
            predicted = 5 + max(
                [probe.get("warm_s", 0) * 2]
                + [c["seconds"] for c in self.receipt["calls"] if c["stage"] == stage]
            )
            if self.deadline - time.monotonic() <= predicted:
                raise InferencePaused("Insufficient time for another measured trial")
        if self.reason or time.monotonic() >= self.deadline:
            raise InferencePaused(self.reason or "Time limit before model call")
        if not self.client._running() or self.client._process is not self.process:
            raise InferencePaused("Resident model stopped. No automatic reload.")
        self.stage = stage
        system = (
            "You are a Python developer. Write one complete, concise Python 3 program only, with no explanation."
            if stage == "candidate"
            else "Return exactly one Python assignment. No preamble, no other statements. The variables are already defined."
        )
        compact = stage == "candidate" and getattr(self, "compact_instruction", False)
        if compact:
            system = "Complete Python 3 CLI code only. Standard library, no markdown. Use import sys."
        if compact and getattr(self, "expression_request", False):
            from .io_governor import EXPRESSION_INSTRUCTION
            system = EXPRESSION_INSTRUCTION
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        slot = getattr(self, "prompt_slot", None)
        if stage == "candidate" and slot is not None and slot.row["status"] == "pending":
            slot.start(messages)
            if self.reason or not self.client._running() or time.monotonic() >= self.deadline:
                raise InferencePaused(self.reason or "Interrupted while preparing the prompt slot")
        started = time.monotonic()
        retries = sum(c["stage"] == "candidate" for c in self.receipt["calls"])
        temperature = min(3, retries + 1) / 10 if stage == "candidate" else 0
        row = dict(stage=stage, reused=bool(self.receipt["calls"]), complete=False)
        if stage == "candidate" and self.receipt.get("io_governor"):
            row["compact_instruction"] = compact
        self.receipt["calls"].append(row)
        before = {}
        if self.receipt.get("ssd"):
            observe_child(self.client, before)
        try:
            if stage == "candidate" and getattr(self, "journal", None) is not None:
                reply = self.journal.ask(messages, cap, temperature)
            else:
                reply = self.client.chat(
                    model=self.model,
                    messages=messages,
                    stream=self.client.ssd_profile,
                    think=False,
                    options=dict(num_ctx=self.context, temperature=temperature, num_predict=cap),
                )
                if self.client.ssd_profile:
                    reply = measure_stream(reply, row, started)
        except InferencePaused:
            raise
        except Exception:
            if self.reason:
                raise InferencePaused(self.reason) from None
            # The hard deadline terminates our worker even mid-stream. Preserve
            # the actual stop reason instead of exposing a transport error.
            if time.monotonic() >= self.deadline:
                row["stop"] = "deadline"
                raise InferencePaused("Metal time limit reached during " + stage) from None
            raise
        finally:
            row["seconds"] = round(time.monotonic() - started, 3)
            if "child_read_bytes" in before:
                after = {}
                observe_child(self.client, after)
                if "child_read_bytes" in after:
                    row["child_read_bytes"] = max(0, after["child_read_bytes"] - before["child_read_bytes"])
            self.stage = "idle"
        if self.receipt.get("io_governor", {}).get("limit_bytes"):
            self._measure()
            if reason := stop_reason(self.receipt, require_sample=True):
                row["stop"] = "io_budget"
                raise InferencePaused(reason)
        if self.reason or self.client._process is not self.process or time.monotonic() >= self.deadline:
            raise InferencePaused(self.reason or "Generation interrupted")
        row.update(
            input=reply["prompt_eval_count"],
            output=reply["eval_count"],
            complete=reply["done_reason"] == "stop",
        )
        if slot is not None and stage == "candidate":
            row["cached_tokens"] = self.client.stats.get("last_completed_timings", {}).get("cache_n")
        return reply["message"]["content"] if row["complete"] else None

    def calibrate(self, *, force=False):
        if not force:
            try:
                data = json.loads(self.cache.read_bytes())
                age = time.time() - data["time"]
                if (
                    data["key"] == self.key
                    and 0 <= age < 7 * 86400
                    and data["passed"] is True
                    and 0 < data["warm_s"] < 3600
                ):
                    self.receipt["calibration"] = dict(source="cache", warm_s=data["warm_s"])
                    return
            except (OSError, ValueError, TypeError, KeyError):
                pass
        import ast

        for i, (arg, operator, operand) in enumerate((("n", ast.Add, 7), ("x", ast.Mult, 3))):
            sign = "+" if operator == ast.Add else "*"
            prompt = (
                f"Write only this one Python assignment, no backticks: result = {arg} {sign} {operand}"
            )
            answer = self.ask("probe" + str(i + 1), prompt, 48)
            expected = ast.dump(ast.parse(f"result = {arg} {sign} {operand}"))
            try:
                actual = ast.dump(
                    ast.parse((answer or "").strip().removeprefix("```python").strip("` \n"))
                )
            except SyntaxError:
                actual = None
            if actual != expected:
                raise ValueError(
                    f"Calibration probe {i+1} expected one assignment, got {ascii(answer)[:130]}"
                )
        first, warm = self.receipt["calls"][-2:]
        row = dict(
            key=self.key, time=time.time(), passed=True, cold_s=first["seconds"], warm_s=warm["seconds"]
        )
        self.receipt["calibration"] = dict(source="live", **row)
        self.cache.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        secure_atomic_text(self.cache, json.dumps(row))


def measure_stream(chunks, row, started):
    """Keep time to first visible content distinct from total response time."""
    visible = []
    last = None
    for chunk in chunks:
        text = chunk["message"]["content"]
        if text:
            if not visible:
                row["first_content_s"] = round(time.monotonic() - started, 3)
            visible.append(text)
        if chunk.get("done_reason"):
            last = chunk
    if last is None:
        raise InferencePaused("Stream ended without a completion reason")
    return dict(last, message={"content": "".join(visible)})
