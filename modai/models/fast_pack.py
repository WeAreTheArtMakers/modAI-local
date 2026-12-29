"""Pack the most used experts of a model file for a faster drive (read by the two-drive worker, MODAI_FAST_COPY).

NAME.pack holds whole 16 KiB pages without gaps, in the order of the model file; NAME.map has one bit for each page.
The size is known before the first byte is written: pages * 16384 for the pack and 24 + ceil((pages of the model + 1) / 8)
for the map. A sparse copy used before took 1.3 to 5.9 times its data on APFS and filled the disk.
"""
from __future__ import annotations

from collections import defaultdict
import os
from pathlib import Path
import shutil
import struct

from modai.models.gguf_info import index

PAGE = 16384
KEEP_FREE = 20_000_000_000  # bytes that must stay free on the fast drive
CHUNK = 512  # pages


def experts(model: Path) -> dict:
    """{(layer, expert): [(first byte, end)]} of one model file."""
    layers, found = [], defaultdict(list)
    count = index(model, expert_layers=layers)["experts_per_layer"]
    for layer, start, end in layers:
        one, rest = divmod(end - start, count)
        if rest:
            raise ValueError("The experts of this model cannot be separated")
        for number in range(count):
            found[layer, number].append((start + number * one, start + (number + 1) * one))
    return found


def choose(blocks: dict, uses: dict, limit: int) -> set:
    """Pages of the most used experts, never more than limit bytes. Pages shared by neighbours are counted once."""
    pages: set = set()
    for block in sorted(blocks, key=lambda b: (-uses.get(b, 0), b)):
        if uses.get(block, 0) <= 0:
            break
        new = {p for start, end in blocks[block] for p in range(start // PAGE, (end - 1) // PAGE + 1)} - pages
        if (len(pages) + len(new)) * PAGE > limit:
            break
        pages |= new
    return pages


def map_bytes(model_size: int) -> int:
    return 24 + (model_size // PAGE + 8) // 8


def needed(pages, model_size: int) -> int:
    """Exact size of both files, each rounded up to the 4 KiB blocks of the disk."""
    return len(pages) * PAGE + -(-map_bytes(model_size) // 4096) * 4096


def budget(folder: Path, wanted: int, model_size: int) -> int:
    """Bytes the pack may have: what was wanted, or less when the drive would keep under 20 GB free."""
    existing = folder
    while not existing.exists():
        existing = existing.parent
    room = shutil.disk_usage(existing).free - KEEP_FREE - map_bytes(model_size) - 4096
    return max(0, min(wanted, room))


def write(model: Path, folder: Path, pages: set) -> int:
    """Write and compare every page. Nothing is left behind after an error. Returns the bytes of both files."""
    before = model.stat()
    total = needed(pages, before.st_size)
    if not pages:
        raise ValueError("Nothing to copy: no recorded uses or not enough room on the fast drive")
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free - total < KEEP_FREE:
        raise ValueError(f"The copy needs {total / 1e9:.1f} GB and 20 GB must stay free")
    pack, table = folder / f"{model.name}.pack", folder / f"{model.name}.map"
    if pack.exists() or table.exists():
        raise ValueError(f"{pack} exists already")
    part, ordered, bits = folder / f".{model.name}.part", sorted(pages), bytearray((before.st_size // PAGE + 8) // 8)
    try:
        with open(model, "rb", buffering=0) as source, open(part, "w+b", buffering=0) as target:
            at = first = 0
            while first < len(ordered):
                last = first + 1
                while last < len(ordered) and last - first < CHUNK and ordered[last] == ordered[last - 1] + 1:
                    last += 1
                size = (last - first) * PAGE
                data = os.pread(source.fileno(), size, ordered[first] * PAGE).ljust(size, b"\0")
                if os.pwrite(target.fileno(), data, at) != size or os.pread(target.fileno(), size, at) != data:
                    raise OSError("The copy differs from the model")
                if at // 2_000_000_000 != (at + size) // 2_000_000_000 and shutil.disk_usage(folder).free < KEEP_FREE:
                    raise OSError("Another program filled the drive, the copy was stopped")
                at, first = at + size, last
            os.fsync(target.fileno())
        after = model.stat()
        if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
            raise OSError("The model changed during the copy")
        for page in ordered:
            bits[page // 8] |= 1 << page % 8
        part.rename(pack)
        # The worker looks for the map, so it comes last.
        table.write_bytes(b"MFC2" + struct.pack("<IQQ", PAGE, before.st_size, before.st_mtime_ns) + bytes(bits))
    except BaseException:
        for path in (part, pack, table):
            path.unlink(missing_ok=True)
        raise
    return total
