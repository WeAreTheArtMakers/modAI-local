"""Private local persistence for one committed Compact Metal generation."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

from modai.orchestration.scheduler import InferencePaused

MAX_IMAGE = 256 << 20
CHUNK = 1 << 20


def identity(engine, scope, prompt, limit):
    """The lab's large model files must remain immutable. Avoid re-reading 30 GiB per save."""
    assets = []
    shaders = engine.binary.parent / "metal"
    for path in (engine.weights, engine.ple, engine.ple.parent / "Qwen4-35B-A3B-Compact.strata",
                 engine.binary, engine.control / "tools/strata_tokenizer.py", engine.control / "serve/frontend.py",
                 *sorted(p for p in shaders.rglob("*") if p.is_file()),
                 *[engine.pack / name for name in ("chat_template.jinja", "vocab.json", "merges.txt",
                                                   "token_type.json", "tokenizer.json")]):
        s = path.stat()
        if not stat.S_ISREG(s.st_mode):
            raise ValueError("Expected regular immutable Compact files")
        if path in (engine.weights, engine.ple) or path.suffix == ".strata":
            assets.append((str(path.resolve()), s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns))
        else:
            with path.open("rb") as f:
                digest = hashlib.sha256()
                for block in chunks(f):
                    digest.update(block)
                label = str(path.relative_to(shaders)) if path.is_relative_to(shaders) else path.name
                assets.append((label, digest.hexdigest()))
    # The same weights can be driven through a different Metal prefill path.
    options = {k: v for k, v in os.environ.items() if k.startswith(("STRATA_METAL_", "Q4M_"))
               or k in {"MODAI_HEAD_TILES", "MODAI_COMPACT_WAYS"}}
    data = ["modai-window-v1", scope, prompt, limit, assets, options]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def chunks(file):
    file.seek(0)
    while block := file.read(CHUNK):
        yield block


class WindowStore:
    """Persist an image and its pending tokens as one atomic, bounded file."""

    def __init__(self, directory, workspace):
        root = Path(directory)
        if not root.is_absolute() or root.is_symlink() or root.resolve().is_relative_to(Path(workspace).resolve()):
            raise ValueError("Choose a private absolute checkpoint directory outside the project")
        root.mkdir(mode=0o700, exist_ok=True)
        s = root.stat()
        if not root.is_dir() or s.st_uid != os.getuid() or s.st_mode & 0o077:
            raise ValueError("Checkpoint directory must be private (0700) and owned by you")
        self.path = root / "window.bin"
        self.lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise BlockingIOError("Another Compact writer already owns this checkpoint directory") from exc
            self.transfer = tempfile.TemporaryFile(dir=root, buffering=0)
        except BaseException:
            os.close(self.lock)
            raise

    def close(self):
        if self.lock is not None:
            self.transfer.close()
            os.close(self.lock)
            self.lock = None

    def save(self, key, outputs):
        size = os.fstat(self.transfer.fileno()).st_size
        if not 0 < size <= MAX_IMAGE:
            raise InferencePaused("Compact snapshot size out of range")
        meta = json.dumps([key, outputs, size], separators=(",", ":")).encode() + b"\n"
        digest = hashlib.sha256(meta)
        root = self.path.parent
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as out:
            temp = Path(out.name)
            try:
                out.write(meta)
                for block in chunks(self.transfer):
                    digest.update(block)
                    out.write(block)
                if out.tell() != size + len(meta):
                    raise InferencePaused("Incomplete native snapshot")
                out.write(digest.digest())
                out.flush()
                os.fsync(out.fileno())
                os.replace(temp, self.path)
                os.fsync(self.lock)
            finally:
                temp.unlink(missing_ok=True)
        return size

    def load(self, key, limit):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return [], None
        with os.fdopen(fd, "rb") as file:
            s = os.fstat(fd)
            if (not stat.S_ISREG(s.st_mode) or s.st_size > MAX_IMAGE + 4096 or s.st_uid != os.getuid()
                    or s.st_mode & 0o077 or s.st_nlink != 1):
                raise InferencePaused("Unsafe or oversized Compact snapshot")
            meta = file.readline(4096)
            try:
                saved, outputs, size = json.loads(meta)
            except (ValueError, TypeError, RecursionError) as exc:
                raise InferencePaused("Unreadable Compact snapshot header") from exc
            if (not meta.endswith(b"\n") or saved != key or not isinstance(outputs, list)
                    or not 0 < len(outputs) < limit
                    or any(type(t) is not int or t in (248044, 248046) or not 0 <= t < 248320 for t in outputs)
                    or type(size) is not int or not 0 < size <= MAX_IMAGE or len(meta) + size + 32 != s.st_size):
                raise InferencePaused("Invalid checkpoint or different project, task, build or model")
            digest = hashlib.sha256(meta)
            image = hashlib.sha256()
            self.transfer.seek(0)
            self.transfer.truncate()
            while size:
                block = file.read(min(CHUNK, size))
                if not block or self.transfer.write(block) != len(block):
                    raise InferencePaused("Truncated Compact snapshot")
                size -= len(block)
                image.update(block)
                digest.update(block)
            if file.read(33) != digest.digest():
                raise InferencePaused("Compact snapshot checksum mismatch")
            return outputs, image.digest()

    def verify_restored(self, expected):
        digest = hashlib.sha256()
        for block in chunks(self.transfer):
            digest.update(block)
        if digest.digest() != expected:
            raise InferencePaused("Restored Metal image differs from saved state")
