"""Private, text-only Compact v3 transport. No server, socket, or fallback."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import select
import subprocess
import threading
import time

from modai.orchestration.governor import MemoryGovernor
from modai.orchestration.scheduler import InferencePaused

MODEL = "strata:qwen4-35b-a3b-compact"
EOS = {248044, 248046}
LANGUAGES = {".applescript": "applescript", ".swift": "swift", ".py": "python"}


def repeated_suffix(ids):
    """Catch sustained greedy loops at a save boundary, never edit the output."""
    return any(ids[-width:] * 3 == ids[-3 * width:] for width in range(8, min(32, len(ids) // 3) + 1))


def codec(control, pack, data):
    helper = Path(__file__).with_name("compact_codec.py")
    result = subprocess.run([control / "python/bin/python3", "-IB", helper, control, pack],
                            input=json.dumps(data), text=True, capture_output=True, timeout=30)
    if result.returncode:
        raise InferencePaused("Compact tokenizer failed. Check the Strata control package and Qwen4 pack.")
    return json.loads(result.stdout)


def ready(pipe, deadline, *, ranked=False, features=None):
    marker = b"READY 2048 ranked1" if ranked else b"READY 2048 stop"
    # The pinned probe writes its PLE, session and vocabulary banners to stdout.
    # A partial banner must not block the startup timer.
    data = b""
    while len(data) < 4096 and (remaining := deadline - time.monotonic()) > 0:
        if not select.select([pipe], [], [], remaining)[0] or not (part := os.read(pipe.fileno(), 4096)):
            break
        data += part
        if data.endswith((b"READY 2048 stop\n", b"READY 2048 ranked1\n")):
            rows = data.splitlines()
            if features is not None and b"window_probe: prefix-v1" in rows[:-1]:
                features.add("prefix-v1")
            return rows[-1] == marker and all(
                row.startswith(b"window_probe: ") for row in rows[:-1])
    return False


def receive(pipe, count, limit, paused, *, allow_save=False, quality_probe=False, guide=None, send=None):
    ids = []
    selected = None
    while True:
        line = pipe.readline(8192 if guide else 256)
        if not line.endswith(b"\n"):
            break
        row = line.split()
        if row == [b"PAUSED"]:
            paused.set()
            continue
        if guide and row[:1] == [b"R"]:
            if (selected is not None or len(row) != 1025 or len(ids) >= limit or ids and ids[-1] in EOS
                    or not all(i.isdigit() and len(i) <= 6 for i in row[1:])):
                break
            ranked = list(map(int, row[1:]))
            if max(ranked) >= 248320 or len(set(ranked)) != 1024:
                break
            rank = guide.choose(ranked)
            selected = ranked[rank] if rank >= 0 else -1
            send(f"PICK {rank}")
            continue
        if len(row) == 2 and row[0] == b"T" and len(row[1]) <= 6 and row[1].isdigit() and len(ids) < limit:
            token = int(row[1])
            if token >= 248320 or ids and ids[-1] in EOS:
                break
            if guide and token != selected:
                break
            selected = None
            ids.append(token)
            continue
        blocked = guide and selected == -1 and row[-1:] == [b"blocked"]
        if (len(row) == 6 and row[0] == b"DONE" and (ids or blocked)
                and (selected is None or blocked)
                and row[1:3] == [str(len(ids)).encode(), str(count).encode()]):
            try:
                prefill, decode = map(float, row[3:5])
            except ValueError:
                break
            if all(math.isfinite(t) and t >= 0 for t in (prefill, decode)):
                metrics = dict(input_tokens=count, output_tokens=len(ids), prefill_ms=prefill, decode_ms=decode)
                if blocked:
                    return [], dict(metrics, rejected="grammar")
                if ids[-1] in EOS and row[-1] == b"stop":
                    if allow_save:
                        metrics["stop_id"] = ids[-1]
                    return ids[:-1], metrics
                if quality_probe and row[-1] == b"length" and len(ids) == limit and ids[-1] not in EOS:
                    return [], dict(metrics, incomplete=True)
                if allow_save and row[-1] == b"saved" and len(ids) == limit and ids[-1] not in EOS:
                    return ids, dict(metrics, saved=True)
        break
    raise InferencePaused("Missing or invalid Compact stop receipt. Partial output discarded.")


class CompactEngine:
    candidate = None
    repair_ranked = False
    quality_probe = False
    guide = None
    adaptive_ssd = False

    def __init__(self, lab, record):
        self.lab = Path(lab)
        self.record = record
        self.governor = MemoryGovernor(record)
        from .compact_session import current
        self.batch = current.get()
        self.process = None
        self.paused = threading.Event()
        self.active = threading.Event()
        self.stopped = threading.Event()
        self.store = None
        self.writer = False
        self.control = Path(os.environ.get("MODAI_STRATA_CONTROL",
                            Path.home() / ".local/share/modai/runtimes/strata-0.2.35/control"))
        if not self.lab.is_absolute() or not self.control.is_absolute():
            raise ValueError("Compact lab and Strata control must be trusted absolute paths")
        if self.lab.is_symlink() or not self.lab.is_dir() or self.lab.stat().st_mode & 0o022:
            raise ValueError("Choose a private Compact lab directory")
        try:
            config = json.loads((self.lab / "compact.json").read_text())
            self._configure(config)
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            raise ValueError("Expected a valid Compact lab configuration from prepare.py") from exc

    def _configure(self, config):
        self.stage = self.lab / "staged"
        self.binary = self.stage / "strata"
        self.weights = Path(config["args"][0])
        self.ple = self.weights.parents[2] / "Qwen4-35B-A3B-PLE-Q4.gguf"
        self.pack = self.weights.parent / "pack/tokenizer"
        if not (self.weights.is_absolute() and self.weights.name == "Compact.gguf"
                and config["args"] == [str(self.weights), "--modai-solo", "--ple", str(self.ple)]
                and config["exe"] == str(self.binary) and config["model_name"] == MODEL.split(":")[1]
                and not self.stage.is_symlink() and not self.binary.is_symlink()
                and self.binary.is_file() and self.ple.is_file() and self.weights.is_file()):
            raise ValueError("Use an unmodified Compact lab prepared with prepare.py")
        self.ceiling = int(config["env"]["MODAI_DENSE_CACHE_MIB"])
        if not 0 <= self.ceiling <= 2048 or self.ceiling % 4:
            raise ValueError("Invalid Compact cache budget")

    def persist(self, directory, state, restart, event):
        from .window_store import WindowStore
        self.scope = {k: state[k] for k in ("workspace", "base_commit", "task", "compact_create", "test_baseline")}
        self.store = WindowStore(directory, state["workspace"])
        self.restart_after = restart
        self.event = event
        self.receipt = self.record["checkpoint"] = dict(saves=0, restores=0, restarts=0)

    def start(self, deadline):
        if self.stopped.is_set():
            raise InferencePaused("Compact startup cancelled")
        cap, chunk = self.governor.budget(deadline, self.ceiling, self.stopped)
        env = dict(os.environ, MODAI_DENSE_STREAM="1", MODAI_DENSE_CACHE_MIB=str(cap),
                   STRATA_METAL_STREAM="0", STRATA_METAL_PROMPT_CHUNK=str(chunk),
                   STRATA_HC_Q8="0", STRATA_PREFILL_CPU_SHARE="0", STRATA_SSD_KEEPALIVE="0",
                   STRATA_WINDOW_WARM="0", STRATA_METAL_KEEPALIVE_MS="0", STRATA_FILL_AHEAD="16",
                   STRATA_METAL_PROMPT_HOSTPIPE="0", Q4M_PF_MM="0", STRATA_METAL_PROMPT_GEMM="0",
                   STRATA_METAL_PROMPT_MIN="1")
        log_path = self.lab / "native.log"
        if log_path.is_symlink() or log_path.exists() and not log_path.is_file():
            raise ValueError("Compact log must be a regular file")
        env.pop("MODAI_IMAGE_FD", None)
        for name in ("MODAI_RANKED", "MODAI_SSD_PLAN", "MODAI_RESIDENCY", "MODAI_DENSE_HINTS",
                     "MODAI_WEIGHT_STREAM"):
            env.pop(name, None)
        if self.guide or self.adaptive_ssd or self.repair_ranked:
            env["MODAI_RANKED"] = "1"
        if self.adaptive_ssd:
            env["MODAI_SSD_PLAN"] = "1"
            if getattr(self, "residency", None) is not None:
                self.log_start = log_path.stat().st_size if log_path.exists() else 0
                env.update(MODAI_RESIDENCY="1", MODAI_DENSE_HINTS=self.hot_blocks)
                if not getattr(self, "sync_reads", False):
                    env["MODAI_WEIGHT_STREAM"] = "1"
                self.residency.update(cap_mib=cap)
        inherited = ()
        if self.store:
            inherited = (self.store.transfer.fileno(),)
            env["MODAI_IMAGE_FD"] = str(inherited[0])
        if self.batch and self.store and self.adaptive_ssd:
            from .window_store import identity
            self.pool_key = (self.lab, identity(self, "batch", [], 0), cap, chunk, self.hot_blocks,
                             env.get("MODAI_WEIGHT_STREAM"))
            if self.batch.take(self):
                return
        with log_path.open("ab") as log:
            if self.stopped.is_set():
                raise InferencePaused("Compact startup cancelled")
            p = self.process = subprocess.Popen(
                [self.binary, "--serve", self.weights, "--modai-solo", "--ple", self.ple],
                cwd=self.stage, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                start_new_session=True, pass_fds=inherited)
        self.features = set()
        if not ready(p.stdout, min(deadline, time.monotonic() + 45), features=self.features,
                     ranked=bool(self.guide or self.adaptive_ssd or self.repair_ranked)):
            raise InferencePaused("Compact engine failed to become ready")

    def abort(self):
        self.stopped.set()
        process = self.process
        if process and process.poll() is None:
            process.kill()

    def close(self):
        if getattr(self, "batch", None) and hasattr(self, "pool_key"):
            self.batch.park(self)
        self.stopped.set()
        try:
            self._reap()
        finally:
            if self.store:
                self.store.close()

    def _reap(self):
        p = self.process
        if p is not None:
            if p.poll() is None:
                p.kill()
            p.wait(timeout=5)
            p.stdin.close()
            p.stdout.close()
            self.process = None

    def send(self, line):
        self.process.stdin.write((line + "\n").encode())
        self.process.stdin.flush()

    def pause(self):
        if not self.active.is_set():
            # The codec runs outside Metal. Admission is checked before GEN.
            return None
        self.send("PAUSE")
        # A cold Metal library compile is indivisible. Keep the wall timer armed.
        for _ in range(250):
            if self.paused.wait(.1):
                return True
            if self.stopped.is_set() or not self.active.is_set():
                return None
        return False

    def resume(self):
        self.paused.clear()
        self.send("RESUME")

    def generate(self, messages, limit):
        if getattr(self, "quality", None) == "adaptive" and self.writer:
            from .operation_guide import OperationGuide
            if (self.candidate != "synthesis" or not self.store or not isinstance(self.guide, OperationGuide)
                    or limit != len(self.guide.menus)):
                raise InferencePaused("Adaptive readiness only admits verified operation rankings")
        if (len(messages) != 1 or messages[0].get("role") != "user"
                or any(mark in messages[0]["content"] for mark in ("<|", "<think", "</think", "<tool_call"))):
            raise ValueError("Compact creation expects one plain user message")
        prefix = ""
        if self.candidate == "feedback":
            prefix = "```" + LANGUAGES[self.language] + "\n"
        request = {"messages": messages}
        if prefix:
            request["prefix"] = prefix
        ids = codec(self.control, self.pack, request)
        if not 2 <= len(ids) <= 2048 - limit or not 1 <= limit <= 256:
            raise InferencePaused("Compact request exceeds the private slot budget")
        if not self.governor.settle(time.monotonic() + 90, self.stopped) or self.stopped.is_set():
            raise InferencePaused("Compact generation cancelled before submission")
        if self.store and self.writer:
            result, metrics = self._durable(ids, limit)
        elif (self.store and "prefix-v1" in getattr(self, "features", ())
              and getattr(self, "quality", None) == "adaptive"
              and getattr(self, "residency", {}).get("learn") and not self.candidate
              and messages[0]["content"] == "Reply only OK" and limit == 6):
            result, metrics = self._probe_session(ids, limit)
        else:
            result, metrics = self._segment("GEN", ids, limit)
        text = prefix + codec(self.control, self.pack, {"ids": result}) if result else ""
        if self.quality_probe:
            metrics["visible"] = bool(text.strip())
        self.candidate_error = metrics.get("rejected")
        if self.candidate and self.guide:
            metrics["grammar"] = self.guide.stats()
        metrics["reply_sha256"] = hashlib.sha256(text.encode()).hexdigest()
        self.record.setdefault("generations", []).append(metrics)
        return text, {"prompt_tokens": len(ids), "completion_tokens": metrics.get("output_tokens", len(result) + 1)}

    def _probe_session(self, ids, limit):
        """Only the fixed public prefill survives process exit. Never save a response."""
        from .window_store import identity
        key = identity(self, "public-readiness-v1", ids, limit)
        store, original = self.store, self.store.path
        store.path = self.lab / "readiness-v1.bin"
        record = self.record["session"] = {"prefix_cells": len(ids)-1, "mode": "cold"}
        try:
            try:
                marker, digest = store.load(key, 2)
            except (InferencePaused, OSError):
                marker = None
                record["mode"] = "rebuild"
            if marker == [ids[-1]]:
                self._restore(len(ids)-1, digest)
                record["mode"] = "warm"
                return self._segment("PROBE", ids, limit)
            pair = self._segment("SEED", ids, limit)
            if pair[0] and codec(self.control, self.pack, {"ids": pair[0]}).strip().upper() in {"OK", "OK."}:
                try:
                    record["stored_bytes"] = store.save(key, [ids[-1]])
                except (InferencePaused, OSError):
                    record["mode"] = "uncached"
            return pair
        finally:
            store.path = original

    def _segment(self, verb, ids, limit):
        if self.stopped.is_set():
            raise InferencePaused("Compact generation cancelled")
        self.paused.clear()
        guide = self.guide if self.candidate and verb != "GEN" else None
        mode = "guide=1 " if guide else ""
        self.send(f"{verb} {limit} " + mode + ",".join(map(str, ids)))
        self.active.set()
        try:
            return receive(self.process.stdout, len(ids), limit, self.paused, allow_save=verb in ("NEXT", "SAVE"),
                           quality_probe=self.quality_probe, guide=guide, send=self.send)
        finally:
            self.active.clear()

    def _restore(self, cells, digest):
        self.send(f"RESTORE {cells}")
        if self.process.stdout.readline(64) != f"RESTORED {cells}\n".encode():
            raise InferencePaused("Compact restore did not confirm the expected position")
        self.store.verify_restored(digest)
        self.receipt["restores"] += 1
        self.receipt.update(verified_cells=cells, image_sha256=digest.hex())
        self.event("score", f"Compact · restored and compared {cells} cells · no writer prefill replay")

    def _prose(self, outputs):
        # Only inspect an early prefix. A preview can end inside a UTF-8 sequence.
        start = codec(self.control, self.pack, {"ids": outputs[:8], "preview": True}).lstrip().lower()
        return start.replace("’", "'").startswith((
            "the user ", "the user'", "the request ", "here is ", "the task ", "this request ",
            "the following ", "here's ", "i cannot ", "i can't ", "i'm sorry", "i don't ",
        ))

    def _durable(self, ids, limit):
        from .window_store import identity
        key = identity(self, self.scope, ids, limit)
        try:
            outputs, digest = self.store.load(key, limit)
        except (InferencePaused, OSError):
            self.receipt["rejected"] = True
            raise
        if outputs:
            if repeated_suffix(outputs):
                self.receipt["repetition_at"] = len(outputs)
                raise InferencePaused("Repeated Compact prefix. Rephrase the task and use a new checkpoint directory.")
            self._restore(len(ids) + len(outputs) - 1, digest)
            self.receipt["saved_tokens"] = len(outputs)
        metrics = dict(input_tokens=len(ids), resumed_tokens=len(outputs), prefill_ms=0, decode_ms=0)
        if self.candidate and self.guide:
            self.guide.reset(outputs, self.candidate == "feedback", concise=self.candidate == "concise")
        checked = not self.candidate or len(outputs) >= 8
        if self.candidate and checked and self._prose(outputs):
            return [], dict(metrics, rejected="format", output_tokens=0)
        restart = self.restart_after if not outputs else None
        while len(outputs) < limit:
            # Preserve expensive prefill even if the first decode interval times out.
            count = min(restart or (8 if outputs else 1), limit - len(outputs))
            # A stale image from an earlier receipt must never cover more tokens.
            self.store.transfer.truncate(0)
            part, row = self._segment("NEXT" if outputs else "SAVE", ids + outputs, count)
            metrics["prefill_ms"] += row["prefill_ms"]
            metrics["decode_ms"] += row["decode_ms"]
            if row.get("rejected"):
                return [], dict(metrics, rejected=row["rejected"], output_tokens=len(outputs)+row["output_tokens"])
            outputs.extend(part)
            if not row.get("saved"):
                return outputs, dict(metrics, output_tokens=len(outputs) + 1)
            # A complete, echoed fixed-width classification is data. Ordinary
            # code always requires an explicit stop receipt, even at this size.
            if (self.candidate == "synthesis" and len(outputs) == limit
                    and not self.stopped.is_set() and self.guide.complete(outputs)):
                return outputs, dict(metrics, classification_only=True, output_tokens=limit)
            if len(outputs) >= limit or self.stopped.is_set():
                break
            if repeated_suffix(outputs):
                self.receipt["repetition_at"] = len(outputs)
                if self.candidate:
                    return [], dict(metrics, rejected="repetition", output_tokens=len(outputs))
                raise InferencePaused("Compact generation is repeating. Rephrase the task and use a new checkpoint directory.")
            if not checked and len(outputs) >= 8:
                checked = True
                if self._prose(outputs):
                    return [], dict(metrics, rejected="format", output_tokens=len(outputs))
            size = self.store.save(key, outputs)
            self.receipt["saves"] += 1
            self.receipt.update(saved_tokens=len(outputs), bytes=size)
            self.event("score", f"Compact · saved {len(outputs)} generated tokens and Metal state")
            if restart:
                previous = self.process.pid
                self._reap()
                self.store.transfer.truncate(0)
                self.start(time.monotonic() + 135)
                if self.process.pid == previous:
                    raise InferencePaused("Expected a fresh Metal worker")
                self.receipt["restarts"] += 1
                saved, digest = self.store.load(identity(self, self.scope, ids, limit), limit)
                if saved != outputs:
                    raise InferencePaused("Checkpoint prefix mismatch")
                self._restore(len(ids) + len(saved) - 1, digest)
                restart = None
                if self.candidate:
                    self.restart_after = None
            if not self.governor.settle(time.monotonic() + 90, self.stopped):
                break
        if self.candidate and len(outputs) == limit and not self.stopped.is_set():
            return [], dict(metrics, rejected="limit", output_tokens=len(outputs))
        raise InferencePaused("No complete reply within Compact budget. Checkpoint retained.")
