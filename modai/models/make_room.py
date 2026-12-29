"""Make room for a model slowly, before it starts.

A streamed model locks several GB within seconds. macOS then has to move pages of other programs in a hurry,
swaps, and the memory guard stops the start. This helper asks for the same memory in small steps and waits
while pages go to the disk. macOS picks the pages that were not used for the longest time. The helper then
ends, which leaves its memory free for the model. It runs as its own process, so nothing stays behind."""
from __future__ import annotations

import json
import mmap
import os
import re
import shutil
import subprocess
import sys
import time

from .memory_room import MIB, measure

STEP = 64           # MiB per step
SWAP_GROWTH = 1000  # MiB of used swap
SWAPPED_OUT = 3000  # MiB written to swap in total
SECONDS = 150
FAST = 60           # MiB per second to the disk. Wait while it is faster
DISK_LEFT = 20 << 30


def _numbers():
    def sysctl(name):
        return subprocess.check_output(["/usr/sbin/sysctl", "-n", name], text=True, timeout=3)
    used = re.search(r"used = ([\d.]+)M", sysctl("vm.swapusage"))
    out = re.search(r"Swapouts:\s+(\d+)", subprocess.check_output(["/usr/bin/vm_stat"], text=True, timeout=3))
    return float(used[1]), int(out[1]) * mmap.PAGESIZE / MIB, int(sysctl("kern.memorystatus_vm_pressure_level"))


def make_room(target, *, numbers=_numbers, room=measure, clock=time.monotonic, sleep=time.sleep,
              take=None, disk=lambda: shutil.disk_usage("/").free):
    """Hold memory until room plus the held part reaches target MiB. Returns what happened."""
    held, start = [], clock()
    take = take or (lambda: _take(STEP))
    swap0, out0, _ = numbers()
    before = room()["room"]
    last, at, why, most = out0, start, "enough", 0
    while True:
        now = room()["room"]
        if now + len(held) * STEP >= target:
            break
        swap, out, level = numbers()
        moment = clock()
        rate = (out - last) / max(0.05, moment - at)
        last, at, most = out, moment, max(most, rate)
        if swap - swap0 > SWAP_GROWTH or out - out0 > SWAPPED_OUT:
            why = "swap"
        elif level >= 4:
            why = "pressure"
        elif moment - start > SECONDS:
            why = "time"
        elif disk() < DISK_LEFT:
            why = "disk"
        if why != "enough":
            break
        if rate > FAST:
            sleep(1.0)
            continue
        held.append(take())
        sleep(0.15)
    swap, out, _ = numbers()
    return dict(target=target, before=before, held=len(held) * STEP, reason=why, seconds=round(clock() - start, 1),
                swap_growth=round(swap - swap0), swapped_out=round(out - out0), fastest=round(most)), held


def _take(mib):
    block = mmap.mmap(-1, mib * MIB)
    for _ in range(mib):
        block.write(os.urandom(MIB))  # random, or macOS would compress this instead of old pages
    return block


def prepare(target, timeout=SECONDS + 30):
    """Run the helper as a child. None when it cannot run. The caller starts the model right after it."""
    if sys.platform != "darwin":
        return None
    row = measure()
    if not row or row["room"] >= target:
        return None
    try:
        done = subprocess.run([sys.executable, "-m", "modai.models.make_room", str(int(target))], text=True,
                              capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        return json.loads(done.stdout.splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


if __name__ == "__main__":
    result, _held = make_room(min(int(sys.argv[1]), 6144))
    print(json.dumps(result), flush=True)
