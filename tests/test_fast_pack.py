"""The size of the packed copy is exact before it is written, and the drive never fills up."""
from collections import namedtuple
import os
import random
import struct

import pytest

from modai.models import fast_pack as f

Usage = namedtuple("Usage", "total used free")


def drive(monkeypatch, free):
    monkeypatch.setattr(f.shutil, "disk_usage", lambda path: Usage(10**12, 0, free))


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "m.gguf"
    path.write_bytes(random.Random(1).randbytes(40 * f.PAGE + 777))
    return path


def test_pack_has_the_promised_size_and_content(model, tmp_path, monkeypatch):
    drive(monkeypatch, 10**11)
    pages = {0, 1, 2, 7, 30, 31, 40}  # 40 is the short last page
    total = f.write(model, tmp_path / "fast", pages)
    pack, table = tmp_path / "fast/m.gguf.pack", (tmp_path / "fast/m.gguf.map").read_bytes()
    assert pack.stat().st_size == len(pages) * f.PAGE and len(table) == f.map_bytes(model.stat().st_size)
    assert abs(sum(p.stat().st_blocks * 512 for p in (tmp_path / "fast").iterdir()) - total) <= 8192
    data, raw = pack.read_bytes(), model.read_bytes()
    for place, page in enumerate(sorted(pages)):
        assert data[place * f.PAGE:(place + 1) * f.PAGE].rstrip(b"\0") == raw[page * f.PAGE:(page + 1) * f.PAGE].rstrip(b"\0")
        assert table[24 + page // 8] >> page % 8 & 1
    assert table[:4] == b"MFC2" and struct.unpack("<IQ", table[4:16]) == (f.PAGE, model.stat().st_size)
    assert sum(b.bit_count() for b in table[24:]) == len(pages)


def test_most_used_first_shared_pages_once_and_limit(tmp_path):
    half = f.PAGE // 2
    blocks = {(0, e): [(e * half, (e + 1) * half)] for e in range(8)}
    uses = {(0, 0): 9, (0, 1): 8, (0, 6): 7, (0, 2): 1}
    assert f.choose(blocks, uses, f.PAGE) == {0}
    assert f.choose(blocks, uses, 2 * f.PAGE) == {0, 3}
    assert f.choose(blocks, uses, 100 * f.PAGE) == {0, 1, 3}  # experts that were never used are not copied


def test_a_full_drive_makes_the_copy_smaller_or_refuses(model, tmp_path, monkeypatch):
    size = model.stat().st_size
    drive(monkeypatch, f.KEEP_FREE + 5 * f.PAGE)
    assert 0 < f.budget(tmp_path / "not/yet/there", 10**10, size) < 5 * f.PAGE
    drive(monkeypatch, f.KEEP_FREE - 1)
    assert f.budget(tmp_path, 10**10, size) == 0
    with pytest.raises(ValueError, match="20 GB must stay free"):
        f.write(model, tmp_path / "fast", {1, 2})
    assert list((tmp_path / "fast").iterdir()) == []


def test_an_error_leaves_nothing_and_an_old_copy_stays(model, tmp_path, monkeypatch):
    drive(monkeypatch, 10**11)
    real = os.pwrite
    monkeypatch.setattr(f.os, "pwrite", lambda fd, data, at: real(fd, data[:-1], at))
    with pytest.raises(OSError, match="differs"):
        f.write(model, tmp_path / "fast", {1, 2})
    assert list((tmp_path / "fast").iterdir()) == []
    monkeypatch.setattr(f.os, "pwrite", real)
    f.write(model, tmp_path / "fast", {1})
    with pytest.raises(ValueError, match="exists already"):
        f.write(model, tmp_path / "fast", {2})
    assert (tmp_path / "fast/m.gguf.pack").stat().st_size == f.PAGE
