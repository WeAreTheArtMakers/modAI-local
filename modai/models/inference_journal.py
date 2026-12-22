"""Durable progress for one interrupted local generation.

Prompt blocks and short decode windows are saved together with their attention
state. A restarted worker continues at the last saved token. Records are bound
to the engine, repository revision, contract and exact prompt tokens. A finished
program still has to pass every acceptance and project check.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import time

import httpx

from modai.models.slot_checkpoint import LIMIT, TTL, digest
from modai.orchestration.scheduler import InferencePaused
from modai.security import secure_atomic_text

WINDOW = 4  # generated tokens at risk when a worker is stopped
HOLD = 45  # seconds to wait for a quiet host before releasing the model


def token_list(value, limit):
    if (not isinstance(value, list) or len(value) > limit
            or any(type(t) is not int or not 0 <= t < 2**31 for t in value)):
        raise ValueError("Invalid token list")
    return value


class Progress:
    """One line in an interactive terminal. Logs and pipes stay unchanged."""

    def __init__(self, prompt, row, stream=None):
        self.prompt, self.row, self.stream = prompt, row, stream or sys.stdout
        self.active = self.stream.isatty()

    def show(self, count):
        if not self.active:
            return
        if count:
            phase = self.row.get("decode") or {}
            text = f"Writing · {count} tokens"
            if phase.get("seconds"):
                text += f" · {phase['tokens'] / phase['seconds']:.1f} tokens/s"
            if phase.get("read_bytes"):
                text += f" · {phase['read_bytes'] / 1e9:.0f} GB read"
        else:
            text = f"Reading the request · {self.prompt} tokens"
        self.stream.write("\r\033[K" + text)
        self.stream.flush()

    def clear(self):
        if self.active:
            self.stream.write("\r\033[K")
            self.stream.flush()


class InferenceJournal:
    progress = None

    def __init__(self, session, state, *, root=None, fresh=False, forecast=None):
        self.session = session
        self.root = root or Path.home() / ".modai" / "journal-v1"
        self.resume = bool(state.get("resumed_from"))
        self.fresh = fresh
        self.forecast = forecast
        self.identity = [1, session.engine_key, state["workspace"], state["base_commit"], state["cli_contract"]]
        self.meta = None
        self.row = session.receipt["journal"] = dict(status="ready", saves=0, resumed_tokens=0, held_s=0)

    # Transport -----------------------------------------------------------
    def post(self, path, body):
        left = self.session.deadline - time.monotonic()
        if left <= 0:
            raise InferencePaused("Metal time limit reached during candidate")
        response = self.session.client.http.post(path, json=body, timeout=min(left, self.session.client.timeout))
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid worker response")
        return data

    def tokens(self, messages):
        text = self.post("/apply-template", {"messages": messages})["prompt"]
        ids = self.post("/tokenize", dict(content=text, add_special=True, parse_special=True))["tokens"]
        if not token_list(ids, self.session.context) or len(ids) >= self.session.context:
            raise ValueError("Prompt does not fit the context")
        return ids

    def reads(self):
        from modai.orchestration.telemetry import observe_child
        seen = {}
        observe_child(self.session.client, seen)
        return seen.get("child_read_bytes")

    # Records -------------------------------------------------------------
    def open(self, ids):
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        info = self.root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Journal directory must be private")
        now = time.time()
        for path in self.root.iterdir():
            if path.suffix in (".kv", ".json", ".part") and now - path.lstat().st_mtime > TTL:
                path.unlink(missing_ok=True)
        key = hashlib.sha256(json.dumps([self.identity, ids], sort_keys=True).encode()).hexdigest()
        if self.meta is not None and self.meta.stem != key:
            self.discard()  # feedback changed the prompt of the next trial
        self.key, self.meta = key, self.root / (key + ".json")
        self.scratch = Path(self.session.client._directory.name) / "journal.bin"

    def discard(self):
        if self.meta is None:
            return
        for path in [self.meta, *self.root.glob(self.meta.stem + "-*.kv")]:
            path.unlink(missing_ok=True)

    def restore(self, ids, cap):
        """Return the number of prompt tokens and the generated tokens already saved."""
        if self.fresh or not self.meta.exists():
            return 0, []
        info = self.meta.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_size > 65536:
            raise ValueError("Invalid journal")
        data = json.loads(self.meta.read_bytes())
        name = data["file"]
        if (data["key"] != self.key or not 0 <= time.time() - data["time"] <= TTL
                or name != f"{self.key}-{data['kv_tokens']}.kv"):
            raise ValueError("Journal belongs to other work")
        output = token_list(data["output"], cap)
        source = self.root / name
        if digest(source) != data["digest"]:
            raise ValueError("Journal state changed")
        shutil.copyfile(source, self.scratch)
        if digest(self.scratch) != data["digest"]:
            raise ValueError("Journal copy changed")
        result = self.post("/slots/0?action=restore", {"filename": self.scratch.name})
        if result.get("n_restored") != data["kv_tokens"] or result.get("n_read") != source.stat().st_size:
            raise ValueError("Incomplete journal restore")
        prompt = min(data["kv_tokens"], len(ids))
        # Only an explicit --resume continues generated text. An ordinary new
        # run may reuse the evaluated prompt and samples its own answer.
        if not self.resume or prompt < len(ids):
            output = []
        self.row.update(status="restored", restored_prompt=prompt, resumed_tokens=len(output),
                        restored_bytes=source.stat().st_size)
        return prompt, output

    def save(self, output):
        """The record always names a complete state file. A failed save keeps the last one."""
        try:
            if shutil.disk_usage(self.root).free < 2 * LIMIT:
                raise ValueError("Journal disk reserve")
            result = self.post("/slots/0?action=save", {"filename": self.scratch.name})
            count, size = result.get("n_saved"), self.scratch.lstat().st_size
            if type(count) is not int or not 0 < count <= self.session.context or result.get("n_written") != size:
                raise ValueError("Incomplete journal save")
            checksum = digest(self.scratch)
            # One record per task plus a small number of paused tasks.
            others = sum(p.lstat().st_size for p in self.root.glob("*.kv") if not p.name.startswith(self.key))
            if others + 2 * size > LIMIT:
                raise ValueError("Journal disk budget")
            target = self.root / f"{self.key}-{count}.kv"
            part = target.with_suffix(".part")
            shutil.copyfile(self.scratch, part)
            part.chmod(0o600)
            if digest(part) != checksum:
                raise ValueError("Incomplete journal copy")
            part.replace(target)
            secure_atomic_text(self.meta, json.dumps(dict(
                key=self.key, time=time.time(), file=target.name, kv_tokens=count, output=output, digest=checksum)))
            for path in self.root.glob(self.key + "-*.kv"):
                if path != target:
                    path.unlink(missing_ok=True)
            self.row.update(status="saved", kv_tokens=count, output_tokens=len(output), bytes=size,
                            saves=self.row["saves"] + 1, written_bytes=self.row.get("written_bytes", 0) + 2 * size)
        except (OSError, KeyError, TypeError, ValueError, httpx.HTTPStatusError) as exc:
            self.row["save_error"] = type(exc).__name__

    # Generation ----------------------------------------------------------
    def hold(self):
        """Issue no weight reads between windows while the host is swapping."""
        session = self.session
        samples = session.receipt["pressure"]
        if not samples or (samples[-1]["swap_pages_s"] or 0) < 512:
            return
        started = time.monotonic()
        stage, session.stage = session.stage, "hold"
        try:
            while not session.reason:
                rate = samples[-1]["swap_pages_s"]
                if rate is not None and rate < 128:
                    return
                if time.monotonic() - started >= HOLD:
                    raise InferencePaused("Metal paused under resource pressure during candidate")
                if session.stop.wait(0.5):
                    break
            raise InferencePaused(session.reason or "Generation interrupted")
        finally:
            session.stage = stage
            self.row["held_s"] = round(self.row["held_s"] + time.monotonic() - started, 3)

    def step(self, ids, count, temperature):
        self.hold()
        # The seed depends on the position. A resumed run draws the same
        # sequence that the uninterrupted run would have drawn.
        seed = int.from_bytes(hashlib.sha256(f"{self.key}:{len(ids)}".encode()).digest()[:4], "big") >> 1
        before, started = self.reads(), time.monotonic()
        data = self.post("/completion", dict(prompt=ids, n_predict=count, temperature=temperature, seed=seed,
                                             cache_prompt=True, return_tokens=True, stream=False))
        after = self.reads()
        new = token_list(data["tokens"], max(count, 1)) if count else []
        if count and not new or data.get("truncated"):
            raise ValueError("Worker returned an incomplete window")
        phase = self.row.setdefault("prefill" if self.prefill else "decode", dict(tokens=0, seconds=0, read_bytes=0))
        phase["tokens"] += data["timings"]["prompt_n"] if self.prefill else len(new)
        phase["seconds"] = round(phase["seconds"] + time.monotonic() - started, 3)
        if before is None or after is None or phase["read_bytes"] is None:
            phase["read_bytes"] = None
        else:
            phase["read_bytes"] += after - before
        return new, data.get("stop_type") == "eos", data["timings"]["cache_n"]

    def ask(self, messages, cap, temperature):
        try:
            return self.generate(messages, cap, temperature)
        finally:
            # A pause must not leave a partial line before its explanation.
            if self.progress is not None:
                self.progress.clear()

    def generate(self, messages, cap, temperature):
        ids = self.tokens(messages)
        cap = min(cap, self.session.context - len(ids) - 1)
        if cap < 1:
            raise ValueError("No room for an answer")
        self.open(ids)
        for phase in ("prefill", "decode"):
            self.row.pop(phase, None)
        try:
            done, output = self.restore(ids, cap)
        except (OSError, KeyError, TypeError, ValueError, httpx.HTTPStatusError) as exc:
            self.row.update(status="cold", restore_error=type(exc).__name__)
            self.discard()
            done, output = 0, []
        if done:
            print(f"Journal · restored · {done}/{len(ids)} prompt · {len(output)} generated tokens", flush=True)
        ended = False
        progress = self.progress = Progress(len(ids), self.row)
        block = self.session.client.predictive_ubatch
        if self.forecast is not None and not output:
            self.forecast(len(ids) - done)
        if not output:
            self.prefill = True
            progress.show(0)
            for end in range((done // block + 1) * block, len(ids), block):
                self.step(ids[:end], 0, temperature)
                self.save([])
            output, ended, cached = self.step(ids, 1, temperature)
            if done:
                self.row["cached_tokens"] = cached
            if not ended:
                self.save(output)
        elif self.row["resumed_tokens"]:
            self.row["cached_tokens"] = done + len(output) - 1
        self.prefill = False
        first = bool(self.row["resumed_tokens"])
        while not ended and len(output) < cap:
            new, ended, cached = self.step(ids + output, min(WINDOW, cap - len(output)), temperature)
            if first:
                self.row["cached_tokens"], first = cached, False
            output = output + new
            progress.show(len(output))
            if not ended:
                self.save(output)
        # Decode all tokens together. A character may span two windows.
        text = self.post("/detokenize", {"tokens": output[:-1] if ended else output})["content"]
        return dict(message={"content": text}, prompt_eval_count=len(ids), eval_count=len(output),
                    done_reason="stop" if ended else "length")

    def finish(self, paused):
        try:
            if not paused:
                self.discard()
            self.row["retained"] = bool(paused and self.meta is not None and self.meta.exists())
        except OSError:
            self.row["cleanup_pending"] = True
