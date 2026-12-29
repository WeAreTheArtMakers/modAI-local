"""Adjust context before loading, then rebalance evidence and generation at each turn."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

LOW_MEMORY_CONTEXT = 8192
STREAMED_CONTEXT = 32768


@lru_cache(maxsize=8)
def _streamed(path, _size, _mtime):
    from modai.models.gguf_info import STREAMED, index
    try:
        return index(Path(path))["arch"] in STREAMED
    except (OSError, ValueError):
        return False


def context_ceiling(model):
    """The largest context of low-memory mode. Streamed hybrid models keep a small state: 32K costs about 0.3 GB more than 8K."""
    from modai.models.llamacpp import PREFIX
    if not str(model).startswith(PREFIX):
        return LOW_MEMORY_CONTEXT
    path = Path(str(model).removeprefix(PREFIX)).expanduser()
    try:
        stat = path.stat()
    except OSError:
        return LOW_MEMORY_CONTEXT
    return STREAMED_CONTEXT if _streamed(str(path), stat.st_size, stat.st_mtime_ns) else LOW_MEMORY_CONTEXT


def is_streamed(model):
    return context_ceiling(model) > LOW_MEMORY_CONTEXT


def project_window(model):
    """Context of a project task with a model from the SSD. Small hybrid states make 16K cheap, others keep the old limit."""
    return 16384 if is_streamed(model) else 2048


def pressure_window(context, level):
    """A smaller window hardly saves memory for a streamed model, so only strong pressure halves it."""
    return min(context, 8192) if level >= 2 else context


def load_context(requested, snapshot):
    free = snapshot.free_percent
    if free is not None and free < 18:
        return min(4096, requested)
    if (free is not None and free < 30) or (snapshot.total_bytes and snapshot.total_bytes <= 8 * 2**30):
        return min(6144, requested)
    return requested


def allocate(context, maximum, phase, snapshot, latency, used):
    free = snapshot.free_percent
    pressure = free is not None and (free < 20 or (free < 30 and (snapshot.swapout_pages_per_second or 0) >= 64))
    slow = latency > 90
    dense = used >= context * 0.7
    target = {"inspect": 768, "implement": 2048, "repair": 1024}[phase]
    output = min(maximum, target, context // 3, 768 if pressure else 1024 if slow else 2048)
    history = min(context // 8, 400 if phase == "inspect" else 200 if phase == "implement" else 128)
    evidence = min(context // 3, 1800 if phase == "inspect" else 1300 if phase == "repair" else 1000)
    if dense or pressure:
        history //= 2
        evidence //= 2
    if context >= 16384:
        # The project code shown at the start fills 70% of this window. Halving the reads then showed a 297-line file in
        # 13 pieces, and compaction dropped the first ones before the last arrived. Old reads make room instead.
        evidence = 1000 if pressure else 2000
        # In an empty project the first step writes a file. 768 tokens cut that call in half, twice, and the run ended.
        # The window is allocated once, so a longer answer takes no more memory.
        output = min(maximum, 2048)
    return dict(phase=phase, output=output, history=history, tool_excerpt=evidence,
                reserve=min(context // 2, output + 384), free_percent=free, pressure=pressure,
                previous_seconds=round(latency, 2), dense=dense)


def task_context(cap, snapshot, *, write, files, task_chars, previous=0, review=False, streamed=False):
    """Select a discrete prompt budget. Never exceed the configured or loaded cap."""
    pressure = snapshot.free_percent is not None and snapshot.free_percent < 30
    complex_task = files > 1 or task_chars > 700 or previous >= 3400 or review
    desired = 8192 if complex_task else 4096 if write or previous or task_chars > 200 else 2048
    if pressure or snapshot.total_bytes and snapshot.total_bytes <= 8 * 2**30:
        desired = 8192 if streamed else min(desired, 4096)
    elif streamed and not complex_task:
        desired = 8192
    elif complex_task and cap > 8192:
        # Reading costs time on every cold start, so the largest window waits until a task has filled the middle one.
        desired = 32768 if previous >= 12000 else 16384
    for n in (32768, 16384, 8192, 4096, 2048):
        if n <= min(cap, desired):
            return n
    return cap


def adapt_resources(snapshot, state):
    """Latch pressure until two consecutive healthy samples. Context changes at attempt boundaries."""
    policy = state.setdefault("resource_policy", {})
    free, rate = snapshot.free_percent, snapshot.swapout_pages_per_second or 0
    heat = getattr(snapshot, "thermal", None)
    if heat == "serious" or (free is not None and (free < 18 or (free < 30 and rate >= 32))):
        policy.update(level=2, healthy=0)
    elif free is not None and free < 27:
        policy.update(level=max(1, policy.get("level", 0)), healthy=0)
    elif free is not None and free >= 30 and rate < 16:
        policy["healthy"] = min(2, policy.get("healthy", 0) + 1)
        if policy["healthy"] == 2:
            policy["level"] = 0
    else:
        policy["healthy"] = 0
    level = policy.get("level", 0)
    policy.update(cap=(None, 6144, 4096)[level], delay=(0, 1, 4)[level])
    return policy


def tune_progress(budget, policy, repeats):
    """Back off repeated actions without truncating the next corrective edit."""
    if policy is None:
        return
    pressure = budget["pressure"] or policy.get("level", 0) >= 1
    delay = min(8, repeats * (4 if pressure else 2))
    policy["progress_delay"] = delay
    budget["progress_delay"] = delay
    if repeats:
        budget["history"] //= 2
        budget["tool_excerpt"] = min(budget["tool_excerpt"], 400 if pressure else 800)
