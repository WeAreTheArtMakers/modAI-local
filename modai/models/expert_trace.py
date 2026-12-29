"""Replay private routing samples with the trusted, weight-free companion program."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from modai.security import secure_atomic_text

MAX_BYTES = 8192 * 512
TRACE = "expert-routes.mtr"
MODES = ("639", "638", "half", "double")


def runtime(version):
    return Path.home() / ".local/share/modai/runtimes" / ("llama-b13513-modai" + version)


def companion():
    for version in ("648", "646", "645", "644", "642", "641", "640"):
        latest = runtime(version) / "modai-expert-replay"
        if latest.is_file():
            return latest
    return runtime("639") / "modai-expert-replay"


def read(path, limit):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError("Missing or oversized local evidence")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if not 0 < len(data) <= limit:
        raise ValueError("Invalid local evidence length")
    return data


def replay(data, policy="639"):
    """Reject stale or partial evidence. Byte counts cover the sampled prefix only."""
    if not data.endswith(b"\n") or len(data) > MAX_BYTES:
        raise ValueError("Incomplete expert trace")
    lines = data.splitlines()
    if len(lines) > 8192 or any(
        len(line) > 512 or not re.fullmatch(rb"MTR1 [0-9 -]+", line) for line in lines
    ):
        raise ValueError("Invalid expert trace")
    tool = companion()
    extra = ("641", "640") if tool.parent in (runtime("648"), runtime("646"), runtime("645"), runtime("644"), runtime("642"), runtime("641")) else (
        ("640",) if tool.parent == runtime("640") else ()
    )
    if policy not in ("639", "640", "641"):
        raise ValueError("Unknown expert replay policy")
    if policy not in (*extra, "639") or not tool.is_file():
        raise ValueError(f"Build the 6.{policy[1:]} or newer predictive worker to replay expert traces")
    results = {}
    reference = None
    # Neither the executable path nor options come from the receipt.
    with tempfile.TemporaryDirectory() as folder:
        for mode in extra + MODES:
            option = policy + "-" + mode if policy in extra and mode in ("half", "double") else mode
            response = subprocess.run(
                [str(tool), option],
                input=data,
                capture_output=True,
                cwd=folder,
                env={"MODAI_MOE_PREDICT": "1"},
                timeout=8,
            )
            if mode == "half" and response.returncode == 3:
                results[mode] = {"unavailable": "batch_exceeds_slots"}
                continue
            if response.returncode:
                raise ValueError("Worker rejected expert trace")
            rows, routes, observed, hits, diff, slots, direct = map(
                int, response.stdout.split()
            )
            identity = rows, routes, observed, direct
            if (
                rows != len(lines)
                or not 0 < routes <= rows * 64
                or not 0 <= observed <= routes
                or not 0 <= hits <= routes
                or not 0 <= diff <= rows
                or direct < 0
                or slots <= 0
                or (reference and reference != identity)
            ):
                raise ValueError("Inconsistent expert replay")
            if mode == policy and (diff or hits != observed):
                raise ValueError("Expert replay did not reproduce the recorded hits")
            reference = identity
            results[mode] = dict(
                hits=hits, slots=slots, hit_rate=round(hits / routes, 6)
            )
    return dict(
        status="verified",
        policy=policy,
        rows=rows,
        routes=routes,
        measured_hits=observed,
        trace_prefix_pread_bytes=direct,
        row_limit_reached=rows == 8192,
        policies=results,
        sha256=hashlib.sha256(data).hexdigest(),
    )


def collect(directory, run, policy="639"):
    try:
        data = read(Path(directory) / "modai-trace", MAX_BYTES)
        summary = replay(data, policy)
        secure_atomic_text(run / TRACE, data.decode("ascii"))
        return summary
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        # Optional metrics must never turn a good patch into a failed delivery.
        return dict(status="unavailable", reason=str(exc)[:160])


def inspect(runs, name):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9]{6}", name):
        raise ValueError("Use --replay-experts RUN_ID")
    run = runs / name
    if run.is_symlink():
        raise ValueError("Invalid trace directory")
    receipt = json.loads(read(run / "state.json", 2_000_000))
    if not isinstance(receipt, dict) or not isinstance(receipt.get("metal"), dict):
        raise ValueError("Invalid trace receipt")
    saved = receipt["metal"].get("expert_trace")
    data = read(run / TRACE, MAX_BYTES)
    if (
        not isinstance(saved, dict)
        or saved.get("status") != "verified"
        or saved.get("sha256") != hashlib.sha256(data).hexdigest()
    ):
        raise ValueError("Trace differs from the run receipt")
    try:
        return replay(data, saved.get("policy", "639"))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Expert replay timed out") from exc
