"""How much memory a model can take before macOS has to move other programs.

The free percentage of macOS counts the memory of running programs as free. It only leaves out locked and
compressed pages. A streamed model locks several GB within seconds, so the percentage can say 66% while
almost all of that belongs to programs. This module only measures and explains. It never blocks a start."""
from __future__ import annotations

import re
import subprocess
import sys

MIB = 1 << 20
FIELDS = dict(free="Pages free", files="File-backed pages", programs="Anonymous pages",
              locked="Pages wired down", compressed="Pages occupied by compressor",
              stored="Pages stored in compressor")


def parse(text):
    """MiB per kind of page from vm_stat, or None when a number is missing."""
    size = re.search(r"page size of (\d+) bytes", text)
    row = {}
    for name, label in FIELDS.items():
        found = re.search(rf"^{re.escape(label)}:\s+(\d+)\.", text, re.M)
        if not size or not found:
            return None
        row[name] = int(found[1]) * int(size[1]) // MIB
    # Free pages and the file cache can be handed over without touching a program. This is an upper bound:
    # part of the file cache is in use and is read again.
    row["room"] = row["free"] + row["files"]
    return row


def measure():
    if sys.platform != "darwin":
        return None
    try:
        return parse(subprocess.check_output(["/usr/bin/vm_stat"], text=True, timeout=3, stderr=subprocess.DEVNULL))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def compare(row, needed_mib):
    """Add what a start needs and how much of it must come from other programs."""
    if not row or not needed_mib:
        return row
    return {**row, "needed": needed_mib, "short": max(0, needed_mib - row["room"])}


def note(row, *, turkish=False):
    """One plain sentence when programs have to make way, otherwise None."""
    if not row or not row.get("short"):
        return None
    need, room, short = (f"{row[k] / 1024:.1f}" for k in ("needed", "room", "short"))
    if turkish:
        need, room, short = (x.replace(".", ",") for x in (need, room, short))
        return (f"Model yaklaşık {need} GB istiyor, programlara dokunmadan en fazla {room} GB var. "
                f"macOS en az {short} GB'lık program belleğini sıkıştırabilir veya diske taşıyabilir. Mac yavaşlayabilir, model durabilir.")
    return (f"The model needs about {need} GB, and at most {room} GB is available without touching other programs. "
            f"macOS may compress at least {short} GB of their memory or move it to the disk. The Mac can become slow and the model may stop.")
