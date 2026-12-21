"""Private llama.cpp prompt snapshots, valid only for the same paused CLI task."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import time

import httpx

from modai.security import secure_atomic_text

LIMIT = 128 << 20
TTL = 86400


def digest(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or not 0 < info.st_size <= LIMIT or info.st_nlink != 1):
        raise ValueError("Invalid KV file")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class PromptSlot:
    """Reuse only evaluated prompt state. No text from a partial reply is replayed."""

    def __init__(self, session, state, run, root=None):
        self.session = session
        self.root = root or Path.home() / ".modai" / "kv-v1"
        self.source = state.get("resumed_from")
        self.run = run
        self.row = session.receipt["prompt_slot"] = {"status": "pending"}
        self.identity = [session.key, state["workspace"], state["base_commit"], state["cli_contract"]]

    def path(self, run):
        return self.root / hashlib.sha256(json.dumps([self.key, run]).encode()).hexdigest()

    def transfer(self, action, name):
        left = self.session.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("KV deadline")
        response = self.session.client.http.post("/slots/0?action=" + action,
                                               json={"filename": name}, timeout=min(10, left))
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict) or result.get("id_slot") != 0 or result.get("filename") != name:
            raise ValueError("Invalid slot response")
        return result

    def prepare(self, messages):
        self.key = hashlib.sha256(json.dumps([self.identity, messages], sort_keys=True).encode()).hexdigest()
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        info = self.root.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError("KV directory must be private")
        now = time.time()
        for p in self.root.glob("*.kv"):
            if len(p.stem) == 64 and p.stem.isalnum() and now - p.lstat().st_mtime > TTL:
                p.unlink(missing_ok=True)
                p.with_suffix(".json").unlink(missing_ok=True)
        self.file = self.path(self.run).with_suffix(".kv")
        self.meta = self.file.with_suffix(".json")
        self.scratch = Path(self.session.client._directory.name) / "prompt.bin"
        if self.source:
            prior = self.path(self.source).with_suffix(".kv")
            record = prior.with_suffix(".json")
            if record.is_file() and not record.is_symlink() and record.stat().st_size < 2048:
                data = json.loads(record.read_bytes())
                if (not isinstance(data, dict) or data.get("key") != self.key
                        or not 0 <= now - data["time"] <= TTL or data["digest"] != digest(prior)):
                    raise ValueError("Invalid KV digest or identity")
                shutil.copyfile(prior, self.scratch)
                if digest(self.scratch) != data["digest"]:
                    raise ValueError("KV copy changed")
                result = self.transfer("restore", self.scratch.name)
                if result.get("n_restored") != data["tokens"] or result.get("n_read") != prior.stat().st_size:
                    raise ValueError("Incomplete KV restore")
                self.row.update(status="restored", tokens=data["tokens"], bytes=prior.stat().st_size)
                self.file, self.meta = prior, record
                return
        if shutil.disk_usage(self.root).free < LIMIT * 2 or sum(
                p.lstat().st_size for p in self.root.glob("*.kv")) > LIMIT:
            raise ValueError("KV disk budget")
        # One-token request completes normally before saving. Its answer is ignored.
        reply = self.session.client.chat(model=self.session.model, messages=messages,
                                         options=dict(num_ctx=self.session.context, num_predict=1, temperature=0),
                                         think=False, stream=False)
        self.row.update(input=reply["prompt_eval_count"], output=reply["eval_count"])
        data = self.transfer("save", self.scratch.name)
        size = self.scratch.lstat().st_size
        if (data.get("n_written") != size or not isinstance(data.get("n_saved"), int) or isinstance(data.get("n_saved"), bool)
                or not 0 < data["n_saved"] < self.session.context):
            raise ValueError("Incomplete KV save")
        checksum = digest(self.scratch)
        with tempfile.TemporaryDirectory(dir=self.root) as folder:
            tmp = Path(folder) / "snapshot"
            shutil.copyfile(self.scratch, tmp)
            tmp.chmod(0o600)
            if digest(tmp) != checksum:
                raise ValueError("Incomplete KV copy")
            tmp.replace(self.file)
        secure_atomic_text(self.meta, json.dumps(dict(time=time.time(), key=self.key, tokens=data["n_saved"],
                                                    digest=checksum)))
        self.row.update(status="saved", tokens=data["n_saved"], bytes=size)

    def start(self, messages):
        started = time.monotonic()
        try:
            self.prepare(messages)
        except (OSError, KeyError, TypeError, ValueError, httpx.HTTPError, RuntimeError) as exc:
            self.row.update(status="unavailable", reason=type(exc).__name__)
        finally:
            self.row["seconds"] = round(time.monotonic() - started, 3)
        print("KV ·", self.row["status"], "·", self.row.get("tokens", 0), "tokens", flush=True)

    def finish(self, paused):
        if self.row["status"] not in {"saved", "restored"}:
            return
        try:
            if paused and self.row["status"] == "restored":
                target = self.path(self.run).with_suffix(".kv")
                self.file.replace(target)
                self.meta.replace(target.with_suffix(".json"))
            if not paused:
                self.file.unlink(missing_ok=True)
                self.meta.unlink(missing_ok=True)
            self.row["retained"] = paused
        except OSError:
            self.row["cleanup_pending"] = True
