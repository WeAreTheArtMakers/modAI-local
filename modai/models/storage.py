"""User-selected GGUF libraries. Only model files are placed on removable media."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile

from modai.security import secure_atomic_text

RESERVE = 512 << 20
CHUNK = 4 << 20


def _registry():
    return Path.home() / ".modai" / "model-folders.json"


def _volume(path):
    """Resolve a macOS mount without probing the rest of a disk."""
    if sys.platform != "darwin" or path.parts[:2] != ("/", "Volumes"):
        return {}
    if len(path.parts) < 3:
        raise ValueError("Choose a single mounted volume under /Volumes")
    mount = Path(*path.parts[:3])
    try:
        info = plistlib.loads(subprocess.check_output(
            ["/usr/sbin/diskutil", "info", "-plist", str(mount)],
            timeout=5, stderr=subprocess.DEVNULL,
        ))
    except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException, ValueError) as exc:
        raise ValueError(f"Cannot identify mounted disk {mount}. Reconnect it and retry.") from exc
    if not info.get("VolumeUUID") or info.get("MountPoint") != str(mount):
        raise ValueError(f"Missing disk identity or mount at {mount}")
    return {"mount": str(mount), "uuid": info["VolumeUUID"], "bus": info.get("BusProtocol", ""),
            "medium": {True: "SSD", False: "HDD"}.get(info.get("SolidState"), "disk")}


def _read():
    try:
        data = json.loads(_registry().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or not all(
        isinstance(p, str) and Path(p).is_absolute() and isinstance(v, str) for p, v in data.items()
    ):
        raise ValueError("Invalid MODAI model folder registry")
    return data


def _change(path, remove=False, expected=None):
    import fcntl

    key = str(path)
    target = _registry()
    target.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with target.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = _read()
        if remove:
            if key not in rows:
                raise ValueError(f"Folder is not registered: {path}")
            del rows[key]
        else:
            if not path.is_dir() or path == Path(path.anchor) or path == Path.home():
                raise ValueError("Choose an existing model folder")
            volume = _volume(path)
            if volume.get("mount") == key:
                raise ValueError("Choose a model subfolder or use storage copy FILE VOLUME")
            identity = volume.get("uuid", "")
            if rows.get(key, identity) != identity or (expected is not None and expected != identity):
                raise ValueError("A different disk is mounted here. Check the registered folder.")
            rows[key] = identity
        secure_atomic_text(target, json.dumps(rows, ensure_ascii=False, indent=2) + "\n")


def libraries():
    for name, expected in _read().items():
        path = Path(name)
        try:
            if path.is_dir() and path.resolve() == path:
                volume = _volume(path)
                if expected == volume.get("uuid", ""):
                    yield path, "ready", volume
                    continue
                yield path, "different disk", {}
                continue
        except (OSError, ValueError, RuntimeError):
            pass
        yield path, "offline", {}


def registered_roots():
    try:
        return [p for p, status, _ in libraries() if status == "ready"]
    except (OSError, ValueError):
        # A damaged optional registry must not hide ordinary local models.
        return []


def _normalize(text):
    return re.sub(r"[ _-]+", "", text.casefold())


def model_path(query):
    """Resolve one registered model without contacting providers or selecting a fuzzy winner."""
    from .library import inventory
    from .llamacpp import PREFIX
    if query.startswith("@"):
        from .library import read
        from .llamacpp import identifier
        saved = read().get("aliases", {}).get(query[1:].lower())
        if not saved:
            raise ValueError("Unknown GGUF alias. See modai storage list")
        return identifier(saved).removeprefix(PREFIX)

    matches = sorted({name.removeprefix(PREFIX) for name, *_ in inventory()
                      if _normalize(query) in _normalize(Path(name).name)})
    if not matches:
        raise ValueError("No matching model. Check modai storage and connect the registered disk.")
    if len(matches) > 1:
        raise ValueError("More than one match. Specify a longer filename or use an absolute path.\n"
                         + "\n".join(matches[:10]))
    return matches[0]


def _uncached(handle):
    if sys.platform == "darwin":
        import fcntl
        try:
            fcntl.fcntl(handle, fcntl.F_NOCACHE, 1)
        except OSError:
            pass  # Some disk drivers do not support this hint.


def _copy_verified(src, dest, step=None):
    """step(bytes, checking) is told about every block, first while writing and then while reading back."""
    digest = hashlib.sha256()
    with src.open("rb") as reader, dest.open("xb") as writer:
        _uncached(reader)
        _uncached(writer)
        while block := reader.read(CHUNK):
            digest.update(block)
            writer.write(block)
            if step:
                step(len(block), False)
        writer.flush()
        os.fsync(writer.fileno())
    actual = hashlib.sha256()
    with dest.open("rb") as saved:
        _uncached(saved)
        while block := saved.read(CHUNK):
            actual.update(block)
            if step:
                step(len(block), True)
    if digest.digest() != actual.digest():
        raise ValueError(f"Copy verification failed for {src.name}")
    return actual.hexdigest()


def copy_model(source, dest, *, root=None, step=None, move=False):
    """Copy a verified GGUF set to DEST/MODAI/Models/NAME, or to ROOT/NAME for a folder the user picked.

    move: on the same disk the files are renamed, which needs no space. From another disk the originals are deleted
    only after the copy was read back, compared and registered, and only if they did not change meanwhile.
    """
    from .gguf_info import inspect_model
    from .llamacpp import PREFIX, identifier

    first = Path(identifier(str(source)).removeprefix(PREFIX))
    info, shards = inspect_model(first)
    dest = Path(dest).expanduser().resolve(strict=True)
    if not dest.is_dir():
        raise ValueError("Select an existing folder or mounted volume")
    identity = _volume(dest).get("uuid", "")
    root = dest / "MODAI" / "Models" if root is None else Path(root)
    if root.parent.is_symlink() or root.is_symlink():
        raise ValueError("Choose a destination without linked MODAI folders")
    rename = move and all(shard.stat().st_dev == dest.stat().st_dev for shard in shards)
    before = [(s.st_size, s.st_mtime_ns, s.st_ino) for s in map(Path.stat, shards)]
    if not rename and shutil.disk_usage(dest).free < info["model_bytes"] + RESERVE:
        raise ValueError("Insufficient space for all shards and 512 MiB of headroom")
    name = re.sub(r"-00001-of-\d{5}$", "", first.stem, flags=re.I)
    if not name or name in {".", ".."}:
        raise ValueError("Invalid GGUF file name")
    target = root / name
    if target.exists() or target.is_symlink():
        raise ValueError(f"Destination already exists. Use storage add if complete: {target}")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.stat().st_dev != dest.stat().st_dev:
        raise ValueError("Destination volume changed")
    incoming = Path(tempfile.mkdtemp(dir=root, prefix=".modai-copy-"))
    created = incoming.stat()
    moved = []
    try:
        for i, shard in enumerate(shards, 1):
            if rename:
                os.rename(shard, incoming / shard.name)
                moved.append(shard)
                continue
            if step:
                _copy_verified(shard, incoming / shard.name, step)
                continue
            print(f"[{i}/{len(shards)}] {shard.name} · copying and verifying", file=sys.stderr, flush=True)
            checksum = _copy_verified(shard, incoming / shard.name)
            print(f"SHA-256 {checksum}", file=sys.stderr, flush=True)
        copied, _ = inspect_model(incoming / first.name)
        if info != copied or _volume(dest).get("uuid", "") != identity:
            raise ValueError("Destination or model changed during copy")
        if target.exists() or target.is_symlink():
            raise ValueError("Destination appeared during copy")
        incoming.rename(target)
        moved = []
    finally:
        for shard in moved:  # an interrupted move puts every file back
            os.rename(incoming / shard.name, shard)
        if incoming.is_dir() and not incoming.is_symlink() and os.path.samestat(created, incoming.stat()):
            shutil.rmtree(incoming)
    try:
        _change(target, expected=identity)
    except BaseException:  # not registered: leave everything as it was before
        if rename:
            for shard in shards:
                os.rename(target / shard.name, shard)
            target.rmdir()
        else:
            shutil.rmtree(target)
        raise
    if move and not rename and before == [(s.st_size, s.st_mtime_ns, s.st_ino) for s in map(Path.stat, shards)]:
        for shard in shards:
            shard.unlink()
    return target / first.name


def main(argv):
    parser = argparse.ArgumentParser(prog="modai storage", description="GGUF libraries on local and external disks")
    actions = parser.add_subparsers(dest="action")
    actions.add_parser("list", help="Show model folders, attached disks and free space")
    lookup = actions.add_parser("path", help="Print the first shard path of a unique registered model")
    lookup.add_argument("name", nargs="?", default="")
    for name, doc in (("add", "Register a model folder"), ("remove", "Forget a folder without deleting files")):
        actions.add_parser(name, help=doc).add_argument("folder", type=Path)
    copy = actions.add_parser("copy", help="Copy and verify a GGUF set under DEST/MODAI/Models")
    copy.add_argument("first", type=Path)
    copy.add_argument("dest", type=Path)
    from . import library
    inspect = actions.add_parser("inspect", help="Show GGUF tensor layout without loading the model")
    inspect.add_argument("file", type=Path)
    scan = actions.add_parser("scan", help="Show complete GGUF groups and unavailable references")
    scan.add_argument("folder", nargs="?", type=Path, help="Also inspect a folder without registering it")
    scan.add_argument("--home", action="store_true", help="Include a bounded search under your home")
    link = actions.add_parser("reconnect", help="Confirm a moved model on its original disk")
    link.add_argument("old", type=Path)
    link.add_argument("new", type=Path)
    for verb, doc in (("pin", "Keep a GGUF reference without copying weights"),
                      ("forget", "Remove a saved reference only"),
                      ("compact", "Register a trusted Strata Compact lab for lab repair --library")):
        command = actions.add_parser(verb, help=doc)
        command.add_argument("file", type=Path)
        if verb == "pin":
            command.add_argument("--as", dest="alias", help="Name this reference for --gguf @NAME")
    args = parser.parse_args(argv)
    try:
        if args.action == "inspect":
            from .llamacpp import identifier, PREFIX
            from .gguf_info import inspect_model
            path = library.parts(args.file.expanduser().resolve())[0]
            info, _ = inspect_model(identifier(str(path)).removeprefix(PREFIX))
            info["measurement"] = ("GGUF tensor spans, including alignment. Active expert bytes assume "
                                   "uniform routes and no cache. No physical I/O or RAM estimate.")
            print(json.dumps(info, indent=2))
            return 0
        if args.action == "scan":
            extra = [Path.home()] if args.home else []
            if args.folder:
                folder = args.folder.expanduser().resolve()
                if not folder.is_dir() or folder == Path(folder.anchor):
                    raise ValueError("Choose an existing model folder")
                extra.append(folder)
            skipped = {}
            rows = library.inventory(extra=extra, skipped=skipped)
            for row in rows:
                print(f"{row[0]} · {library.detail(row)}")
            data = library.read()
            import shlex
            for old, new in library.relocations(rows, data["recent"]):
                print(f"Confirm move · modai storage reconnect {shlex.quote(old)} {shlex.quote(new)}")
            for directory, count in skipped.items():
                if not any(Path(r[0].removeprefix("llamacpp:")).parent == directory for r in rows):
                    print(f"Auxiliary files only ({count}) · check base weights · {directory}")
            for ref in data["recent"]:
                if "llamacpp:" + ref["path"] not in {r[0] for r in rows}:
                    print(f"offline or changed · {ref['path']}")
            for folder, status, volume in libraries():
                if status != "ready":
                    print(f"{status} · {folder}")
            if data.get("compact"):
                print(f"Qwen4 35B · Strata Compact v3 · lab repair --library · {library.compact_path()}")
            return 0
        if args.action == "reconnect":
            print(library.reconnect(args.old, args.new))
            return 0
        if args.action == "pin":
            print(library.pin(args.file, confirm=True, alias=args.alias))
            return 0
        if args.action == "forget":
            library.forget(args.file)
            print("Reference removed · files kept")
            return 0
        if args.action == "compact":
            library.register_compact(args.file)
            print("Qwen4 35B · modai lab repair --library --allow-write --trust-project-commands")
            return 0
        if args.action == "path":
            print(model_path(args.name))
            return 0
        if args.action == "copy":
            print(copy_model(args.first.expanduser(), args.dest))
            return 0
        if args.action in {"add", "remove"}:
            path = args.folder.expanduser().resolve()
            _change(path, remove=args.action == "remove")
            print(f"{'Registered' if args.action == 'add' else 'Forgot folder · files kept'} · {path}")
            return 0
        if sys.platform == "darwin":
            for mount in sorted(Path("/Volumes").iterdir()):
                if mount.is_symlink() or not mount.is_dir():
                    continue
                try:
                    v = _volume(mount)
                    free = shutil.disk_usage(mount).free / 2**30
                    print(f"{mount} · {v['bus']} {v['medium']} · {free:.1f} GiB free")
                except (OSError, ValueError):
                    continue
        print("GGUF · modai storage add FOLDER · modai storage copy FILE VOLUME · modai storage path NAME")
        print("MODAI ·", Path.home()/".local/share/modai/models")
        for ref, size, count, saved in library.inventory():
            print(f"{ref} · {library.detail((ref, size, count, saved))}")
        for path, status, volume in libraries():
            print(f"{status} · {path}")
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"MODAI storage · {exc}", file=sys.stderr)
        return 1
