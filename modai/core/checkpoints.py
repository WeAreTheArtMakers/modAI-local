"""Per-run journal of agent writes since the latest successful project check."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

from modai.security import secure_atomic_text, sensitive_path


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def replace_bytes(path: Path, data: bytes, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            os.fchmod(handle.fileno(), mode & 0o777)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


class Checkpoints:
    def __init__(self, workspace: Path, run_dir: Path, profile: str, folder: str = "checkpoints"):
        self.root = workspace.resolve()
        self.profile = profile
        self.folder = run_dir / folder
        self.folder.mkdir(mode=0o700, exist_ok=True)
        self.manifest = self.folder / "pending.json"
        self.data = (json.loads(self.manifest.read_text(encoding="utf-8")) if self.manifest.exists()
                     else {"verified": [], "pending": {}})

    def _save(self):
        secure_atomic_text(self.manifest, json.dumps(self.data, ensure_ascii=False))

    def _path(self, name):
        path = self.root / name
        if (Path(name).is_absolute() or ".." in Path(name).parts or path.resolve() != path
                or sensitive_path(path, self.root, self.profile) or ".git" in Path(name).parts):
            raise PermissionError(f"Invalid checkpoint target: {name}")
        return path

    def before_write(self, target: Path, data: bytes):
        name = str(target.relative_to(self.root))
        path = self._path(name)
        pending = self.data["pending"]
        if path.exists() and path.stat().st_size > 8_000_000:
            raise ValueError(f"Checkpoint file exceeds 8 MB: {name}")
        before = path.read_bytes() if path.exists() else None
        current = digest(before) if before is not None else None
        if name in pending:
            if pending[name]["after"] != current:
                raise ValueError(f"External change detected: {name}")
        else:
            if before is not None:
                replace_bytes(self.folder / current, before, 0o600)
            pending[name] = {"before": current, "mode": stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600}
        pending[name]["after"] = digest(data)
        self._save()

    def apply_group(self, changes, originals):
        """Stage existing tracked files as one recoverable, unverified batch."""
        if self.data["pending"] or not changes or changes.keys() != originals.keys():
            raise ValueError("Need a clean checkpoint and matching original files")
        self.data["applying"] = True
        try:
            for name, content in changes.items():
                path = self._path(name)
                if path.read_bytes() != originals[name]:
                    raise ValueError(f"External change detected: {name}")
                self.before_write(path, content)
                if self.data["pending"][name]["before"] != digest(originals[name]):
                    raise ValueError(f"External change detected: {name}")
            for name, content in changes.items():
                path = self._path(name)
                if path.read_bytes() != originals[name]:
                    raise ValueError(f"External change detected: {name}")
                replace_bytes(path, content, self.data["pending"][name]["mode"])
            if any(self._path(k).read_bytes() != v for k, v in changes.items()):
                raise ValueError("Group verification failed")
            self.data["group"] = list(changes)
            del self.data["applying"]
            self._save()
        except BaseException:
            self.data["applying"] = True
            self.restore()
            raise

    def recover_group(self):
        if self.data.get("applying"):
            return self.restore()
        return []

    def verified(self, paths):
        names = sorted(paths)
        hashes = {name: digest(self._path(name).read_bytes()) for name in names}
        self.data = {"verified": names, "hashes": hashes, "pending": {}}
        self._save()

    def restore(self):
        # Check every file before replacing any of them. No Git reset or directory removal.
        operations = []
        for name, expected in self.data.get("hashes", {}).items():
            if name in self.data["pending"]:
                valid = self.data["pending"][name]["before"] == expected
            else:
                path = self._path(name)
                valid = path.is_file() and digest(path.read_bytes()) == expected
            if not valid:
                raise ValueError(f"Rollback stopped: verified content changed in {name}")
        for name, record in self.data["pending"].items():
            path = self._path(name)
            current = digest(path.read_bytes()) if path.is_file() else None
            if self.data.get("applying") and current and current == record["before"]:
                continue
            if current != record["after"]:
                raise ValueError(f"Rollback stopped: external edit or missing file {name}")
            prior = record["before"]
            if prior is not None:
                if len(prior) != 64 or not all(c in "0123456789abcdef" for c in prior):
                    raise ValueError("Invalid checkpoint digest")
                backup = self.folder / prior
                if backup.is_symlink() or digest(backup.read_bytes()) != prior:
                    raise ValueError(f"Invalid checkpoint for {name}")
            operations.append((name, path, record))
        restored = []
        for name, path, record in operations:
            if digest(path.read_bytes()) != record["after"]:
                raise ValueError(f"Rollback stopped: external change in {name}")
            if record["before"] is None:
                path.unlink()
            else:
                replace_bytes(path, (self.folder / record["before"]).read_bytes(), record["mode"])
            del self.data["pending"][name]
            self._save()
            restored.append(name)
        for name, expected in self.data.get("hashes", {}).items():
            if digest(self._path(name).read_bytes()) != expected:
                raise ValueError(f"Restored content mismatch in {name}")
        if self.data.pop("applying", False):
            self.data["pending"] = {}
            self._save()
        if self.data.pop("group", None):
            self._save()
        return restored


class UndoConflict(ValueError):
    """Files changed after the run. Nothing was restored."""

    def __init__(self, paths):
        super().__init__("changed after the run: " + ", ".join(paths))
        self.paths = paths


class UndoJournal(Checkpoints):
    """Every file a run writes, restorable to its state before the run, in any folder.

    Unlike the rollback journal it is never reset by a passing check and it never
    blocks a write: a file a command changed mid-run keeps its pre-run original.
    Undo is all or nothing and stops before touching anything when a file changed
    after the run, so a later edit by the user is never overwritten.
    """

    def __init__(self, workspace: Path, run_dir: Path, profile: str):
        super().__init__(workspace, run_dir, profile, folder="undo")

    def before_write(self, target: Path, data: bytes):
        name = str(target.relative_to(self.root))
        pending = self.data["pending"]
        if name in pending:
            pending[name]["after"] = digest(data)
            self._save()
            return
        path = self._path(name)
        if path.exists() and path.stat().st_size > 8_000_000:
            self.data.setdefault("skipped", []).append(name)  # too large to keep a private copy
            self._save()
            return
        super().before_write(target, data)

    def changes(self):
        """[(path, created|modified, state)] with state ours, restored or changed."""
        rows = []
        for name, record in sorted(self.data["pending"].items()):
            path = self.root / name
            current = digest(path.read_bytes()) if path.is_file() else None
            state = ("ours" if current == record["after"] else
                     "restored" if current == record["before"] else "changed")
            rows.append((name, "created" if record["before"] is None else "modified", state))
        return rows

    def undo(self):
        rows = self.changes()
        conflicts = [name for name, _kind, state in rows if state == "changed"]
        if conflicts:
            raise UndoConflict(conflicts)
        for name, kind, state in rows:
            record = self.data["pending"][name]
            if state == "ours" and kind == "modified":
                backup = self.folder / record["before"]
                if backup.is_symlink() or not backup.is_file() or digest(backup.read_bytes()) != record["before"]:
                    raise ValueError(f"Undo copy is missing or damaged: {name}")
        done = []
        for name, kind, state in rows:
            if state != "ours":
                continue
            path, record = self._path(name), self.data["pending"][name]
            if digest(path.read_bytes()) != record["after"]:
                raise UndoConflict([name])
            if kind == "created":
                path.unlink()
            else:
                replace_bytes(path, (self.folder / record["before"]).read_bytes(), record["mode"])
            done.append((name, kind))
        self.data["undone"] = sorted(self.data.pop("pending"))
        self.data["pending"] = {}
        self._save()
        return done
