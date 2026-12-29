"""Machine-local references. A model is a group of files, never a copied blob."""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from modai.security import secure_atomic_text

SHARD = re.compile(r"(.+)-(\d+)-of-(\d+)\.gguf$", re.I)
SKIP = {"node_modules", "__pycache__", "venv", "Library", "Trash", "Applications"}
AUTO = ("Downloads", "Models", "MODAI/Models", ".modai/models", ".lmstudio/models", ".cache/lm-studio/models",
        ".local/share/modai/models", "Documents/Models", "Desktop/Models", ".cache/huggingface/hub")


def ssd_candidate(path):
    """Confirm known MoE layouts using metadata. Defer the runtime fit until load."""
    from .gguf_info import inspect_model
    # This runs on the selected file only. A user can rename a single-file
    # model during a move without changing its eligibility for SSD mode.
    if sys.platform != "darwin":
        return False
    try:
        if path.is_file() and path.stat().st_size >= 1 << 30:
            return inspect_model(path)[0]["supports_ssd"]
    except (ValueError, OSError, RuntimeError):
        # A missing or invalid library file must not strand the settings menu.
        return False
    return False


def registry():
    return Path.home() / ".modai/model-library.json"


def read():
    path = registry()
    try:
        if path.is_symlink() or path.stat().st_size > 1 << 20:
            raise ValueError("Unsafe model registry")
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("Unknown model library version")
        rows = data["recent"]
        if not isinstance(rows, list) or not all(isinstance(r, dict) and isinstance(r.get("path"), str)
                                               and Path(r["path"]).is_absolute() for r in rows):
            raise ValueError("Invalid model references")
        aliases = data.get("aliases", {})
        if not isinstance(aliases, dict) or not all(
                re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", key)
                and any(r["path"] == value for r in rows) for key, value in aliases.items()):
            raise ValueError("Invalid model aliases")
        return data
    except FileNotFoundError:
        return {"version": 1, "recent": []}
    except (KeyError, RecursionError, ValueError) as exc:
        raise ValueError(f"Invalid library at {path}") from exc


def change(update):
    target = registry()
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(target.with_suffix(".lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = read()
        update(data)
        secure_atomic_text(target, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def parts(path):
    match = SHARD.fullmatch(path.name)
    if not match:
        return [path]
    if len(match[2]) != 5 or len(match[3]) != 5 or not 1 <= int(match[2]) <= int(match[3]) <= 128:
        raise ValueError("Invalid GGUF shard set")
    return [path.with_name(f"{match[1]}-{i:05d}-of-{match[3]}{path.suffix}")
            for i in range(1, int(match[3])+1)]


def group(path):
    files = parts(path)
    stamps = []
    for part in files:
        try:
            s = part.lstat()
        except FileNotFoundError as exc:
            raise ValueError(f"Incomplete GGUF shard set · reconnect or restore {part.name}") from exc
        if not stat.S_ISREG(s.st_mode) or not part.name.isprintable():
            raise ValueError("Expected a regular GGUF file")
        stamps.append([s.st_ino, s.st_size, s.st_mtime_ns])
    return stamps


def reference(path):
    from . import storage
    return dict(path=str(path), volume=storage._volume(path).get("uuid", ""), files=group(path))


def check(path, *, confirm=False):
    """Recheck removable media at selection and actual open, including saved defaults."""
    from . import storage
    if not str(path).isprintable():
        raise ValueError("Unprintable model path")
    for row in read()["recent"]:
        if row["path"] == str(path) and (path.resolve() != path or not confirm and row != reference(path)):
            raise ValueError("Model changed. Check the files and use modai storage pin FILE to confirm.")
    if sys.platform == "darwin" and path.parts[:2] == ("/", "Volumes"):
        for directory, uid in storage._read().items():
            if path.is_relative_to(directory) and uid != storage._volume(path).get("uuid"):
                raise ValueError("Different disk. Reconnect the registered volume.")


def _validated(path, *, confirm=False):
    from .llamacpp import identifier
    path = parts(Path(path).expanduser().resolve())[0]
    check(path, confirm=confirm)
    identifier(str(path), check_library=False)
    if len(parts(path)) > 1:
        from .gguf_info import inspect_model
        inspect_model(path)
    return reference(path)


def pin(path, *, confirm=False, alias=None):
    item = _validated(path, confirm=confirm)

    def update(data):
        aliases = data.setdefault("aliases", {})
        if alias is not None:
            name = alias.lower()
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", name):
                raise ValueError("Choose a short name with letters, numbers, dashes or underscores")
            if name in aliases and aliases[name] != item["path"]:
                raise ValueError("Alias already in use. Forget the previous reference first.")
            aliases.update({name: item["path"]})
        rows = [item] + [r for r in data["recent"] if r["path"] != item["path"]]
        if len(rows) > 64:
            for pos in range(len(rows)-1, 0, -1):
                if rows[pos]["path"] not in aliases.values():
                    rows.pop(pos)
                    break
            else:
                raise ValueError("All 64 references have aliases. Forget one before adding a model.")
        data["recent"] = rows
    change(update)
    return Path(item["path"])


def alias_of(path):
    return next((k for k, v in read().get("aliases", {}).items() if v == str(path)), "")


def rename(path, alias):
    """Give a saved model another short name. The old one stops working."""
    name, key = alias.strip().lower().lstrip("@"), str(path)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", name):
        raise ValueError("Choose a short name with letters, numbers, dashes or underscores")

    def update(data):
        aliases = data.get("aliases", {})
        if aliases.get(name, key) != key:
            raise ValueError("Alias already in use. Forget the previous reference first.")
        if not any(r["path"] == key for r in data["recent"]):
            raise ValueError("No saved reference for this path")
        data["aliases"] = {**{k: v for k, v in aliases.items() if v != key}, name: key}
    change(update)
    return name


def _same_files(row, candidate):
    return (row.get("files") == candidate["files"] and row.get("volume") == candidate["volume"]
            and row["path"] != candidate["path"])


def _remounted(row, mounts):
    """Only check the saved relative path on a matching mounted volume."""
    old = Path(row["path"])
    volume = row.get("volume")
    if volume and old.parts[:2] == ("/", "Volumes") and len(old.parts) > 3:
        for mount, uuid in mounts:
            if uuid == volume:
                yield mount.joinpath(*old.parts[3:])


def mounted_volumes():
    from .storage import _volume
    if sys.platform != "darwin":
        return
    for mount in Path("/Volumes").iterdir():
        try:
            if not mount.is_symlink() and mount.is_dir():
                yield mount, _volume(mount)["uuid"]
        except (ValueError, OSError):
            continue


def relocations(rows, saved):
    """Offer matches only. A scan must never rebind a saved path."""
    from .llamacpp import PREFIX
    available = {Path(r[0][len(PREFIX):]) for r in rows}
    missing = [r for r in saved if Path(r["path"]) not in available and not Path(r["path"]).exists()]
    if not missing:
        return []
    mounts = list(mounted_volumes()) if any(r.get("volume") for r in missing) else []
    targets = available | {p for r in missing for p in _remounted(r, mounts)}
    matches = []
    for path in sorted(targets):
        try:
            if not path.is_file() or path.resolve() != path:
                continue
            item = reference(path)
            for row in missing:
                if _same_files(row, item):
                    matches.append((row["path"], str(path)))
        except (OSError, ValueError, RuntimeError):
            continue
    return matches


def reconnect(old, new):
    """Explicit, atomic relink. Recheck every part even after a picker suggestion."""
    key = str(Path(old).expanduser().absolute())
    item = _validated(new)

    def update(data):
        rows = data["recent"]
        previous = next((r for r in rows if r["path"] == key), None)
        if (not previous or Path(key).exists() or not _same_files(previous, item)
                or reference(Path(item["path"])) != item):
            raise ValueError("Expected a missing saved model and the same files on the original volume")
        data["recent"] = [item] + [r for r in rows if r["path"] not in (key, item["path"])]
        data["aliases"] = {k: item["path"] if v == key else v for k, v in data.get("aliases", {}).items()}
    change(update)
    return Path(item["path"])


def forget(path):
    key = str(Path(path).expanduser().absolute())
    def update(data):
        if not any(r["path"] == key for r in data["recent"]):
            raise ValueError("No saved reference for this path")
        data["recent"] = [r for r in data["recent"] if r["path"] != key]
        data["aliases"] = {k: v for k,v in data.get("aliases", {}).items() if v != key}
    change(update)


def roots():
    from . import storage
    paths = storage.registered_roots()
    paths.extend(Path(p).expanduser() for p in os.getenv("MODAI_GGUF_DIR", "").split(os.pathsep) if p)
    paths.extend(Path.home() / suffix for suffix in AUTO)
    # Only conventional opt-in locations. Never recurse over a whole disk.
    if sys.platform == "darwin":
        try:
            for mount in Path("/Volumes").iterdir():
                if not mount.is_symlink():
                    for suffix in ("MODAI/Models", "Models"):
                        folder = mount / suffix
                        if not folder.parent.is_symlink():
                            paths.append(folder)
        except OSError:
            pass
    return list(dict.fromkeys(paths))


def walk(directories, *, limit=4096, depth=9, skipped=None):
    """Breadth first. Bound the work per root, skip links, hidden trees and app bundles."""
    from collections import deque
    from .llamacpp import identifier
    seen = set()
    for root in directories:
        todo = deque([(Path(root), 0)])
        budget = 0
        while todo and budget < limit:
            folder, level = todo.popleft()
            try:
                if folder in seen or folder.is_symlink() or not folder.is_dir():
                    continue
                seen.add(folder)
                budget += 1
                with os.scandir(folder) as entries:
                    for e in entries:
                        if e.name.startswith(".") or not e.name.isprintable():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if (level < depth and len(todo) < limit and e.name not in SKIP
                                    and not e.name.endswith((".app", ".bundle", ".photoslibrary"))):
                                todo.append((Path(e.path), level+1))
                        elif (e.name.lower().endswith(".gguf") and e.is_file(follow_symlinks=False)
                              and not (e.name.lower() == "compact.gguf" and folder.name == "compact")):
                            try:
                                yield identifier(e.path, check_library=False)
                            except (OSError, RuntimeError, ValueError) as exc:
                                if (skipped is not None and len(skipped) < 32 and str(e.path).isprintable()
                                        and str(exc).startswith("Select the main language model")
                                        and not (folder / "metal/compact/Compact.gguf").is_file()):
                                    skipped[folder] = skipped.get(folder, 0) + 1
                                continue
            except OSError:
                continue


def indexed():
    """Use the local macOS index for other visible user folders. No full-volume crawl."""
    home = Path.home()
    if (sys.platform != "darwin" or home.parent != Path("/Users")
            or os.getenv("MODAI_SPOTLIGHT", "1") == "0"):
        return
    try:
        data = subprocess.run(["/usr/bin/mdfind", "-0", "-onlyin", str(home),
                               'kMDItemFSName == "*.gguf"cd'], timeout=1.5,
                              capture_output=True, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return
    for entry in data.split(b"\x00", 512)[:512]:
        if not entry:
            continue
        path = Path(os.fsdecode(entry))
        try:
            if (path.suffix.lower() == ".gguf" and path.is_relative_to(home)
                    and not any(p.startswith(".") or p in SKIP or p.endswith(".app")
                                for p in path.relative_to(home).parts)
                    and path.resolve() == path and path.is_file()):
                yield str(path)
        except (OSError, RuntimeError):
            continue


def inventory(selected="", *, extra=(), skipped=None):
    from .llamacpp import PREFIX, identifier
    try:
        saved = [r["path"] for r in read()["recent"]]
    except (ValueError, OSError):
        saved = []
    priority = list(saved)
    if selected.startswith(PREFIX):
        priority.insert(0, selected[len(PREFIX):])
    discovered = sorted(set(walk([*extra, *roots()], skipped=skipped)) | {PREFIX+p for p in indexed()})
    seen, rows = set(), []
    for name in [*priority, *discovered]:
        try:
            model = identifier(name)
            path = Path(model[len(PREFIX):])
            stamps = group(path)
            signature = (path.stat().st_dev, tuple(tuple(s) for s in stamps))
            if signature in seen:
                continue
            seen.add(signature)
            rows.append((model, sum(s[1] for s in stamps), len(stamps), str(path) in saved))
        except (OSError, ValueError, RuntimeError):
            continue
    return rows


def detail(row, lang="en"):
    from .llamacpp import PREFIX
    model, size, count, saved = row
    path = Path(model[len(PREFIX):])
    parts_text = ("parça" if lang == "tr" else "shards") if count > 1 else ""
    where = str(path.parent)
    if path.is_relative_to(Path.home()):
        where = "~/" + str(path.parent.relative_to(Path.home()))
    recent = ("kayıtlı" if lang == "tr" else "saved") if saved else ""
    aliases = ""
    if saved:
        aliases = ", ".join("@" + k for k,v in read().get("aliases", {}).items() if v == str(path))
    return " · ".join(v for v in ("llama.cpp", aliases, recent, f"{size/1e9:.2f} GB",
                                   f"{count} {parts_text}" if parts_text else "", where) if v)


def compact_record(directory):
    """Pin the trusted worker and its immutable assets, independently of project files."""
    from .compact import CompactEngine
    from .window_store import identity
    engine = CompactEngine(directory, {})
    if not engine.control.is_dir() or directory.stat().st_uid != os.getuid():
        raise ValueError("Expected your trusted Compact lab and its Strata control package")
    return dict(lab=str(directory), identity=identity(engine, "library", [], 0))


def register_compact(directory):
    record = compact_record(directory.expanduser().resolve())
    change(lambda data: data.update(compact=record))


def compact_path():
    row = read().get("compact")
    if not isinstance(row, dict) or not isinstance(row.get("lab"), str):
        raise ValueError("Register your trusted worker with modai storage compact LAB")
    directory = Path(row["lab"])
    if compact_record(directory) != row:
        raise ValueError("Compact worker or weights changed. Verify them and register the lab again.")
    return directory
