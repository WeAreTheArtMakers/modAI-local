"""A file write must fit into the answer limit of every step in a large window."""
import pytest

from modai.core.budget import allocate
from modai.orchestration.scheduler import ResourceSnapshot


@pytest.mark.parametrize("phase", ["inspect", "implement", "repair"])
@pytest.mark.parametrize("free,latency", [(70, 0), (70, 120), (18, 0)])
def test_large_window_leaves_room_for_a_whole_write(phase, free, latency):
    snap = ResourceSnapshot(16 << 30, free, swapout_pages_per_second=0)
    row = allocate(16384, 2048, phase, snap, latency, 3000)
    allowed = max(4000, int(row["output"] * 2.5) // 500 * 500)  # characters the write tool accepts, see harness.py
    assert row["output"] == 2048 and row["output"] * 2.5 >= allowed
    assert row["reserve"] == 2048 + 384


def test_small_windows_keep_their_limits():
    snap = ResourceSnapshot(16 << 30, 70, swapout_pages_per_second=0)
    assert allocate(4096, 2048, "inspect", snap, 0, 100)["output"] == 768
    assert allocate(8192, 1024, "implement", snap, 0, 100)["output"] == 1024
