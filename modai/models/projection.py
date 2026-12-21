"""CPU-only projection check for the optional Compact lab.

Executed by the isolated control Python. GGUF is used for locating the bytes
only. Decode Q8_0 blocks here, without the Metal kernels or their tile offsets.
"""
from __future__ import annotations

import math
from pathlib import Path
import struct
import sys


def hidden_rows(stream, count, n):
    rows = []
    for _ in range(count):
        header = stream.read(4)
        if len(header) != 4:
            raise ValueError("Incomplete activation record")
        width, = struct.unpack("<I", header)
        if width not in (2, 4):
            raise ValueError("Unknown activation type")
        raw = stream.read(n * width)
        if len(raw) != n * width:
            raise ValueError("Incomplete activation vector")
        vector = struct.unpack(f"<{n}" + ("f" if width == 4 else "e"), raw)
        if not all(map(math.isfinite, vector)) or not any(vector):
            raise ValueError("Invalid activation")
        rows.append(vector)
    if stream.read(1):
        raise ValueError("Unexpected activation record")
    return rows


def project(blocks, hidden):
    import numpy as np
    # Each 32-element block starts with a little-endian FP16 scale.
    raw = blocks.reshape(len(blocks), -1, 34)
    scale = raw[:, :, :2].copy().view("<f2").astype(np.float64)
    weights = scale * raw[:, :, 2:].view(np.int8)
    return hidden @ weights.reshape(len(weights), -1).T


def run(control, weights, directory):
    sys.path.insert(0, str(control / "third_party/strata-gguf-py"))
    import gguf
    import numpy as np

    with (directory / "head.bin").open("rb") as stream:
        hidden = np.asarray(hidden_rows(stream, 3, 2048), dtype=np.float64)
    reader = gguf.GGUFReader(str(weights))
    tensor, = (item for item in reader.tensors if item.name == "output.weight")
    if (tensor.tensor_type.name != "Q8_0" or tuple(tensor.shape) != (2048, 248320)
            or tensor.data.dtype != np.uint8 or tensor.data.shape != (248320, 2176)):
        raise ValueError("Unexpected Compact head layout")
    rows = np.empty((3, 248320), dtype="<f4")
    for start in range(0, rows.shape[1], 512):
        span = slice(start, start + 512)
        rows[:, span] = project(tensor.data[span], hidden)
    if not np.isfinite(rows).all():
        raise ValueError("Nonfinite CPU projection")
    with (directory / "cpu.f32").open("xb") as output:
        output.write(rows.tobytes())


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
