"""Controlled tests of the real Qwen4 Metal vocabulary, before any project mutation."""
from __future__ import annotations

from array import array
import hashlib
import json
import math
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from modai.orchestration.governor import MemoryGovernor, measure
from modai.orchestration.scheduler import InferencePaused

VOCAB = 248320


def dump(engine, binary, prompts, directory, timeout=420, *, capture=False):
    """Use the upstream probe protocol. A reference process cannot acknowledge PAUSE."""
    directory = Path(directory)
    directory.mkdir(mode=0o700)
    requests, output = directory / "requests.txt", directory / "logits.f32"
    requests.write_text("".join(",".join(map(str, ids)) + "\n" for ids in prompts))
    env = dict(os.environ, STRATA_METAL_PROMPT_CHUNK="64", STRATA_HC_Q8="0", STRATA_METAL_PROMPT_MIN="1",
               STRATA_METAL_PROMPT_HOSTPIPE="0", STRATA_METAL_PROMPT_GEMM="0", STRATA_PREFILL_CPU_SHARE="0",
               MODAI_DENSE_STREAM="1", MODAI_DENSE_CACHE_MIB=str(min(engine.ceiling, 64)), Q4M_PF_MM="0")
    record = {}
    guard = MemoryGovernor(record)
    start = time.monotonic()
    guard.settle(start + timeout)
    before = measure()
    if before.swap_used_bytes is None or guard.observe(before) == "wait":
        raise InferencePaused("Parity requires stable memory and swap telemetry before startup")
    env.pop("MODAI_IMAGE_FD", None)
    env.pop("MODAI_SSD_PLAN", None)
    if engine.adaptive_ssd and binary == engine.binary:
        env["MODAI_SSD_PLAN"] = "1"
    cmd = [binary, engine.weights, "0", "--ple", engine.ple, "--requests", requests, "--logits-out", output]
    with (directory / "engine.log").open("wb") as log:
        capture_fd = None
        try:
            if capture:
                capture_fd = os.open(directory / "head.bin", os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600)
                cmd.extend(["--modai-head-fd", str(capture_fd)])
            child = subprocess.Popen(cmd, cwd=binary.parent, env=env, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=log, start_new_session=True,
                                     pass_fds=() if capture_fd is None else (capture_fd,))
        finally:
            if capture_fd is not None:
                os.close(capture_fd)
        try:
            hot = 0
            while child.poll() is None:
                snap = measure()
                guard.observe(snap)
                hot = hot + 1 if snap.swapout_pages_per_second >= 8192 else 0
                if (hot >= 3 or time.monotonic() - start > timeout or snap.swap_used_bytes is None
                        or before.swap_used_bytes is None or snap.swap_used_bytes - before.swap_used_bytes > 1536 << 20):
                    raise InferencePaused("Parity stopped at host or time limit")
            if child.returncode or output.stat().st_size != 4 * VOCAB * len(prompts):
                raise InferencePaused(f"Invalid probe result (exit {child.returncode})")
        finally:
            if child.poll() is None:
                child.kill()
            # macOS can defer process teardown while a GPU command is in flight.
            try:
                child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                record["teardown_pending"] = True
            record.update(seconds=round(time.monotonic()-start, 3), exit=child.returncode,
                          input_sha256=hashlib.sha256(requests.read_bytes()).hexdigest())
            (directory / "record.json").write_text(json.dumps(record))
    return record


def compare_rows(reference, candidate, count, width=VOCAB):
    """Compare every score, one row at a time. Missing rows cannot pass."""
    if count < 1 or width < 2:
        raise ValueError("Empty parity request")
    rows = []
    with Path(reference).open("rb") as a, Path(candidate).open("rb") as b:
        for _ in range(count):
            raw = [f.read(4 * width) for f in (a, b)]
            if any(len(v) != width * 4 for v in raw):
                raise ValueError("Incomplete logits")
            x, y = [array("f", v) for v in raw]
            if sys.byteorder != "little":
                x.byteswap()
                y.byteswap()
            if not all(map(math.isfinite, x)) or not all(map(math.isfinite, y)):
                raise ValueError("Non-finite logits")
            top = [max(range(width), key=v.__getitem__) for v in (x, y)]
            errors = [abs(l - r) for l, r in zip(x, y)]
            rows.append(dict(bit_exact=raw[0] == raw[1], top1=top, max_abs=max(errors),
                             rmse=math.sqrt(math.fsum(e * e for e in errors) / width)))
        if a.read(1) or b.read(1):
            raise ValueError("Unexpected extra logits")
    return dict(passed=all(r["bit_exact"] for r in rows), rows=rows, vocabulary=width)


def compare_dumps(reference, candidate):
    a, b = map(Path, (reference, candidate))
    prompts = (a / "requests.txt").read_bytes()
    if not prompts or prompts != (b / "requests.txt").read_bytes():
        raise ValueError("Parity requires identical token sequences")
    for location in (a, b):
        record = json.loads((location / "record.json").read_text())
        if record["exit"] != 0 or record["input_sha256"] != hashlib.sha256(prompts).hexdigest():
            raise ValueError("Missing or mismatched parity receipt")
    return compare_rows(a / "logits.f32", b / "logits.f32", len(prompts.splitlines()))


CHALLENGE = "Write one AppleScript statement that returns the integer seven. Code only."


def replay(engine, message=CHALLENGE, limit=8, timeout=600):
    """Compare a single unbroken segment with a cold restart after its first token."""
    from modai.models.compact import MODEL, codec
    from modai.models.magnitude import StrataClient
    from modai.models.window_store import WindowStore, identity
    from modai.orchestration.inference_guard import CallGuard
    from modai.orchestration.scheduler import mac_resource_snapshot
    if not 2 <= limit <= 32:
        raise ValueError("Replay needs a 2–32 token bound")
    tokens = codec(engine.control, engine.pack, {"messages": [{"role": "user", "content": message}]})
    key = identity(engine, {"diagnostic": "replay"}, tokens, limit)
    client = StrataClient(MODEL, timeout)
    client.compact = engine
    record = {}
    end = time.monotonic() + timeout

    def run():
        # Separate initial processes keep the comparison free of previous KV.
        engine.start(end)
        normal, a = engine._segment("SAVE", tokens, limit)
        engine._reap()
        engine.store.transfer.truncate(0)
        engine.start(end)
        first, partial = engine._segment("SAVE", tokens, 1)
        if not partial.get("saved"):
            raise InferencePaused("No first token for restart")
        size = engine.store.save(key, first)
        previous = engine.process.pid
        engine._reap()
        engine.store.transfer.truncate(0)
        engine.start(end)
        if engine.process.pid == previous or key != identity(engine, {"diagnostic": "replay"}, tokens, limit):
            raise InferencePaused("Replay identity changed")
        saved, digest = engine.store.load(key, limit)
        if first != saved:
            raise InferencePaused("Unexpected first token in replay")
        engine.receipt = dict(restores=0)
        engine.event = lambda *args: None
        engine._restore(len(tokens), digest)
        last, b = engine._segment("NEXT", tokens + saved, limit - 1)
        continued = saved + last
        matched = (normal == continued and a.get("stop_id") == b.get("stop_id")
                   and a.get("saved") == b.get("saved"))
        result = dict(passed=matched and b["prefill_ms"] == 0, compared_tokens=len(normal),
                      reached_stop=not a.get("saved"), restored_bytes=size, resumed_prefill_ms=b["prefill_ms"],
                      sha256=[hashlib.sha256(json.dumps(t).encode()).hexdigest() for t in (normal, continued)],
                      guard=record, **engine.receipt)
        if not matched:
            result["first_difference"] = next((i for i, (l, r) in enumerate(zip(normal, continued)) if l != r),
                                              min(len(normal), len(continued)))
        return result

    try:
        with tempfile.TemporaryDirectory(prefix="modai-replay-") as tmp:
            engine.store = WindowStore(Path(tmp), engine.lab)
            try:
                return CallGuard(client, mac_resource_snapshot, timeout, record).run(run)
            finally:
                engine.close()
    finally:
        client.http.close()


def fixed_inputs(engine):
    from modai.models.compact import codec
    messages = ["Reply only OK", CHALLENGE,
                "Create a macOS AppleScript app. Ask for text in a dialog, then show only its word count "
                "in a second dialog. Use built-ins. At most four lines.\nOnly raw source for "
                "QuickCount.applescript. No markdown."]
    prompts = [codec(engine.control, engine.pack, {"messages": [{"role": "user", "content": m}]})
               for m in messages]
    return prompts


def run_diagnostic(lab, reference=None, *, adaptive_ssd=False):
    from modai.models.compact import CompactEngine
    if not Path(lab).is_absolute():
        raise ValueError("Use an absolute path to a trusted lab")
    engine = CompactEngine(lab, {})
    engine.adaptive_ssd = adaptive_ssd
    if reference is None:
        return replay(engine)
    from modai.quality.independent import digest
    from modai.models.window_store import identity
    reference = Path(reference)
    if (not reference.is_absolute() or not reference.is_file() or reference.is_symlink()
            or reference.samefile(engine.binary) or digest(reference) == digest(engine.binary)):
        raise ValueError("Use a distinct, trusted reference window_probe")
    prompts = fixed_inputs(engine)
    with tempfile.TemporaryDirectory(prefix="modai-parity-") as tmp:
        a, b = Path(tmp) / "reference", Path(tmp) / "candidate"
        def fingerprint():
            resources = reference.parent / "metal"
            def shaders(root):
                return {str(p.relative_to(root)): digest(p) for p in root.rglob("*") if p.is_file()}
            ref = shaders(resources)
            if not ref or ref != shaders(engine.binary.parent / "metal"):
                raise ValueError("Parity requires identical Metal resources next to each executable")
            return identity(engine, {}, prompts, 1), digest(reference)
        initial = fingerprint()
        first = dump(engine, reference, prompts, a)
        if initial != fingerprint():
            raise ValueError("Parity assets changed during reference run")
        second = dump(engine, engine.binary, prompts, b)
        if initial != fingerprint():
            raise ValueError("Parity assets changed during measured run")
        return dict(compare_dumps(a, b), reference=first, candidate=second,
                    reference_sha256=initial[1], candidate_sha256=digest(engine.binary))


def code_check(engine, scheduler):
    """Check one unrelated, fixed statement as text. Never execute probe output."""
    message, pattern = {
        ".applescript": (CHALLENGE, r"(?i:return)[ \t]+7"),
        ".py": ("Assign integer seven to result in Python. One statement. Code only.", r"result\s*=\s*7"),
        ".swift": ("Declare constant result equal to seven in Swift. Code only.", r"let\s+result\s*=\s*7"),
    }[engine.language]
    engine.quality_probe = True
    try:
        reply = scheduler.generate([{"role": "user", "content": message}], [], max_output_tokens=24,
                                   think_override=False, stream_override=False)
    finally:
        engine.quality_probe = False
    if (reply.error_code not in (None, "EMPTY_VISIBLE_MODEL_RESPONSE") or reply.truncated
            or reply.stop_reason != "stop" or reply.tool_calls or reply.thinking):
        raise InferencePaused("Missing code quality receipt")
    source = reply.content.strip()
    if fence := re.fullmatch(r"```[\w+-]*[ \t]*\n([^\n]+)\n```", source):
        source = fence[1].strip()
    return dict(mode=engine.quality, passed=not reply.error_code and bool(re.fullmatch(pattern, source)),
                language=engine.language, output_tokens=reply.usage.output_tokens)


def conversion_report(lab, rebuilt=None):
    """Keep numpy, GGUF and the pinned artifact reader in the trusted control environment."""
    from modai.models.compact import CompactEngine
    engine = CompactEngine(lab, {})
    command = [engine.control / "python/bin/python3", "-IB", Path(__file__).with_name("conversion.py"),
               engine.control, engine.weights, engine.ple]
    if rebuilt is not None:
        path = Path(rebuilt)
        if not path.is_absolute() or not path.is_file() or path.is_symlink():
            raise ValueError("Use an absolute path to a separate trusted rebuild")
        command.append(path)
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=600,
                            env=dict(os.environ, OPENBLAS_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="2"))
    if result.returncode:
        detail = result.stderr.decode(errors="replace").splitlines()
        reason = detail[-1] if detail and detail[-1].startswith("ValueError: Conversion check failed at ") else "check pinned assets"
        raise ValueError(f"Compact integrity failed, {reason}")
    record = json.loads(result.stdout)
    if not isinstance(record, dict) or record.get("passed") is not True:
        raise ValueError("Incomplete Compact integrity report")
    return record
