"""Change the expert cache of a running worker with the free memory of the Mac.

The rule follows the boundary idea of Magnitude (Apache-2.0): give memory back at once when other programs
need it, and take it again in single steps only after a calm time that doubles with every setback.
The admission gate and the pressure limits of MODAI stay as they are. This only runs between them."""
from pathlib import Path

from .expert_cache import RESERVE_MIB, SIZES, largest, room_mib

SMALLEST = 128
PAGING = 512    # swapped pages per second, the limit the watcher already uses
TIGHT = 20      # percent free. The worker stops below 15.
SETTLE = 4.0    # seconds until the numbers show the last change
CALM = 20.0     # seconds without paging before one step up


class LiveCache:
    def __init__(self, size, directory):
        self.size, self.directory = size, Path(directory)
        self.changed = self.calm = None
        self.setbacks = 0
        self.log = []

    def decide(self, snap, now):
        """The size that fits now, or None to keep the current one."""
        rate, free = snap.swapout_pages_per_second, snap.free_percent
        if rate is None or free is None or not snap.total_bytes:
            return None
        if self.changed is not None and now - self.changed < SETTLE:
            return None
        if rate >= PAGING or free < TIGHT:
            self.calm = None
            return max(SMALLEST, self.size // 2) if self.size > SMALLEST else None
        if rate > 0:
            self.calm = None
            return None
        if self.calm is None:
            self.calm = now
        bigger = self.size * 2
        if bigger > largest() or now - self.calm < CALM * 2 ** min(self.setbacks, 4):
            return None
        total = snap.total_bytes >> 20
        spare = total * free // 100 - max(RESERVE_MIB, total // 4)
        return bigger if bigger - self.size <= spare else None

    def step(self, snap, now):
        want = self.decide(snap, now)
        if want is None:
            return None
        if want > self.size and (room := room_mib()) is not None and want - self.size > room:
            return None  # growing would take the memory of other programs
        note = self.directory / "modai-cache.tmp"
        try:
            note.write_text(f"{want}\n")
            note.replace(self.directory / "modai-cache")
        except OSError:
            return None
        self.setbacks += want < self.size
        self.log.append(dict(at=round(now, 1), old=self.size, new=want, free=snap.free_percent,
                             swap_pages_s=snap.swapout_pages_per_second))
        del self.log[:-40]
        self.size, self.changed, self.calm = want, now, None
        return want

    def confirmed(self):
        """The size the worker reports, or None before its first change."""
        try:
            return int((self.directory / "modai-cache-size").read_text(encoding="ascii")[:8])
        except (OSError, ValueError):
            return None
