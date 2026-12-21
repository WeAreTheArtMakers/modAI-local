"""Separate output-layer arithmetic and optional external full-forward evidence."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from .compact import CompactEngine
from .fidelity import VOCAB, compare_rows, dump, fixed_inputs
from .window_store import identity


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs(prompts):
    return "".join(",".join(map(str, row)) + "\n" for row in prompts).encode("ascii")


def export_inputs(engine, path):
    target = Path(path)
    if not target.is_absolute():
        raise ValueError("Choose a new absolute file for synthetic reference inputs")
    data = inputs(fixed_inputs(engine))
    with target.open("xb") as stream:
        stream.write(data)
    return dict(rows=3, input_sha256=hashlib.sha256(data).hexdigest())


def reference(directory, requests, candidate_sha):
    """Validate inert, externally supplied rows. Never run a reference executable."""
    base = Path(directory)
    if not base.is_absolute() or base.is_symlink() or not base.is_dir():
        raise ValueError("Choose an absolute trusted reference directory")
    record, scores = base / "record.json", base / "logits.f32"
    if (any(p.is_symlink() or not p.is_file() for p in (record, scores))
            or record.stat().st_size > 4096 or scores.stat().st_size != 3 * VOCAB * 4):
        raise ValueError("Invalid external reference files")
    meta = json.loads(record.read_bytes())
    if (not isinstance(meta, dict) or meta.get("model") != "Qwen4-35B-A3B"
            or meta.get("input_sha256") != hashlib.sha256(requests).hexdigest()
            or not isinstance(meta.get("engine_sha256"), str)
            or not re.fullmatch("[a-f0-9]{64}", meta["engine_sha256"])
            or meta["engine_sha256"] == candidate_sha or meta.get("logits_sha256") != digest(scores)):
        raise ValueError("Mismatched external reference identity or inputs")
    return scores, {key: meta[key] for key in ("engine_sha256", "logits_sha256")}


def agreement(a, b, *, count=3, width=VOCAB):
    result = compare_rows(a, b, count, width)
    # Float64 CPU reductions and parallel Metal sums have different rounding.
    result.update(max_abs_limit=0.002, rmse_limit=0.0002)
    result["passed"] = all(r["top1"][0] == r["top1"][1]
                           and r["max_abs"] <= result["max_abs_limit"]
                           and r["rmse"] <= result["rmse_limit"] for r in result["rows"])
    return result


def cpu_check(engine, directory):
    start = time.monotonic()
    command = [engine.control / "python/bin/python3", "-IB", Path(__file__).with_name("projection.py"),
               engine.control, engine.weights, directory]
    task = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                          env=dict(os.environ, OPENBLAS_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="2"))
    if task.returncode:
        raise ValueError("CPU projection failed. Use the 6.25 Metal kit and matching control package")
    measured = agreement(directory / "cpu.f32", directory / "logits.f32")
    return dict(measured, seconds=round(time.monotonic() - start, 3))


def validate(lab, external=None, *, adaptive_ssd=False):
    engine = CompactEngine(lab, {})
    engine.adaptive_ssd = adaptive_ssd
    prompts = fixed_inputs(engine)
    key = identity(engine, {}, prompts, 1)
    candidate_sha = digest(engine.binary)
    source = reference(external, inputs(prompts), candidate_sha) if external else None
    with tempfile.TemporaryDirectory(prefix="modai-validate-") as tmp:
        folder = Path(tmp) / "metal"
        sample = dump(engine, engine.binary, prompts, folder, capture=True)
        head = cpu_check(engine, folder)
        result = dict(passed=head["passed"], candidate_sha256=candidate_sha,
                      capture=sample, cpu_projection=head, full_forward=None)
        if source:
            path, stamp = source
            rows = agreement(path, folder / "logits.f32")
            if reference(external, inputs(prompts), candidate_sha) != source:
                raise ValueError("External reference changed during comparison")
            result["full_forward"] = dict(rows, **stamp)
            result["passed"] &= rows["passed"]
        if identity(engine, {}, prompts, 1) != key:
            raise ValueError("Compact inputs changed during validation")
        return result
