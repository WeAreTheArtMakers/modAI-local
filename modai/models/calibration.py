"""Local hardware profiles. Measure bounded edits without reading the caller's project."""

from __future__ import annotations

import fcntl
import json
import math
import os
import platform
import re
import shutil
import sys
import time
from pathlib import Path

import httpx

from modai.core.expression_repair import request, validated
from modai.models.llamacpp import PREFIX as CPP, catalog, identifier
from modai.models.lmstudio import PREFIX as LM, LMStudioClient
from modai.models.local import local_client, local_http
from modai.models.ollama import OllamaRuntime
from modai.models.residency import ModelSlot, OllamaSlot
from modai.orchestration.scheduler import (
    InferencePaused,
    LocalInferenceScheduler,
    mac_resource_snapshot,
    memory_pressure,
)
from modai.orchestration.telemetry import sample
from modai.quality.probes import EDGES, PAIRS, example
from modai.security import secure_atomic_text

GIB = 1024**3
TASKS = {
    "sum": (
        "Include every invoice item, including negative discounts and empty invoices.",
        "def total(items):",
        "return sum(items[:1])",
        ["items"],
        "total([0, -1]) expected -1, got 0",
        EDGES,
    ),
    "gap": (
        "Return the absolute distance between two signed integers in either order.",
        "def gap(a, b):",
        "return a - b",
        ["a", "b"],
        "gap(2, 7) expected 5, got -5",
        PAIRS,
    ),
}


def profile_path():
    return Path.home() / ".modai" / "calibration-v1.json"


def hardware(snapshot):
    return [platform.system(), platform.machine(), os.cpu_count(), snapshot.total_bytes]


def engine(name):
    return "llama.cpp" if name.startswith(CPP) else "LM Studio" if name.startswith(LM) else "Ollama"


def inventory(settings, selected=()):
    """Use local catalogs only. No model pulling, JIT cloud aliases or remote endpoints."""
    rows, issues = {}, []
    targets = {engine(m) for m in selected} if selected else {"llama.cpp", "Ollama", "LM Studio"}
    if "llama.cpp" in targets:
        if shutil.which(os.getenv("MODAI_LLAMA_SERVER") or "llama-server"):
            files = {name for name, _ in catalog(settings.model)}
            files.update(identifier(m) for m in selected if m.startswith(CPP))
            for name in files:
                try:
                    stat = Path(name.removeprefix(CPP)).stat()
                    rows[name] = (stat.st_size, str(stat.st_mtime_ns), False)
                except OSError:
                    continue
        else:
            issues.append("llama.cpp unavailable")
    if "LM Studio" in targets:
        host = settings.lmstudio_host.rstrip("/")
        if host in ("http://localhost:1234", "http://127.0.0.1:1234") and shutil.which("lms"):
            client = LMStudioClient(host, timeout=3)
            try:
                models = client.list()["models"]
                busy = any(m["loaded"] for m in models)
                for m in models:
                    if m.get("size_bytes"):
                        rows[m["model"]] = (m["size_bytes"], str(m.get("variant")), busy)
            except (httpx.HTTPError, RuntimeError, ValueError, KeyError):
                issues.append("LM Studio catalog unavailable")
            finally:
                client.http.close()
        else:
            issues.append("LM Studio requires lms and local port 1234")
    if "Ollama" in targets:
        host = settings.host.rstrip("/")
        if re.fullmatch(r"http://(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?", host):
            try:
                with httpx.Client(base_url=host, timeout=3, trust_env=False) as client:
                    busy = bool(client.get("/api/ps").raise_for_status().json()["models"])
                    for row in client.get("/api/tags").raise_for_status().json()["models"]:
                        name = row["name"]
                        if (
                            not row.get("size")
                            or not row.get("digest")
                            or "embed" in name.lower()
                            or row.get("remote_model")
                            or row.get("remote_host")
                            or name.startswith((LM, CPP, "cloud:"))
                            or re.search(r"(:|-|@)cloud(?:$|:)", name, re.I)
                        ):
                            continue
                        rows[name] = (row["size"], row["digest"], busy)
            except (httpx.HTTPError, ValueError, KeyError):
                issues.append("Ollama catalog unavailable")
        else:
            issues.append("Ollama requires a local HTTP endpoint")
    return rows, issues


def fits(size, snapshot):
    # A conservative admission heuristic, not a conversion of pressure to free bytes.
    if memory_pressure(snapshot):
        return False
    if snapshot.total_bytes:
        limit = min(
            50, max(0, (snapshot.free_percent if snapshot.free_percent is not None else 60) - 10)
        )
        return size <= snapshot.total_bytes * limit / 100
    return True


def candidates(report, rows, snapshot, cap, available):
    """A profile must still match this machine, model and all checked scenarios."""
    if (
        report["version"] != 1
        or report["hardware"] != hardware(snapshot)
        or not 0 <= time.time() - report["time"] <= 30 * 86400
    ):
        return []
    choices = []
    for result in report["results"]:
        name = result["model"]
        if name not in available or name not in rows or result.get("status") != "pass":
            continue
        size, stamp, busy = rows[name]
        context = result["context"]
        layers = result.get("gpu_layers")
        if (
            busy
            or (size, stamp) != (result["bytes"], result["stamp"])
            or not fits(size, snapshot)
            or not isinstance(context, int)
            or not 2048 <= context <= min(cap, 8192)
            or not math.isfinite(result["seconds"])
            or result["seconds"] <= 0
            or not isinstance(layers, str)
            or not re.fullmatch("auto|[0-9]{1,4}", layers)
            or (name.startswith(CPP) and os.getenv("MODAI_LLAMA_GPU_LAYERS", layers) != layers)
            or len(result["tasks"]) != len(TASKS)
            or [r["task"] for r in result["tasks"] if r["pass"] is True] != list(TASKS)
        ):
            continue
        choices.append(
            {
                k: result[k]
                for k in (
                    "model",
                    "context",
                    "gpu_layers",
                    "bytes",
                    "seconds",
                    "retries",
                    "swap_growth",
                    "min_free",
                )
            }
        )
    return sorted(
        choices,
        key=lambda r: (
            r["retries"],
            (r["swap_growth"] or 0) // (128 * 1024**2),
            r["seconds"],
            r["bytes"],
        ),
    )


def recommended(settings, available, probe):
    path = profile_path()
    try:
        if not path.is_file() or path.stat().st_size > 256000:
            return []
        report = json.loads(path.read_text(encoding="utf-8"))
        if not any(row["model"] in available and row["status"] == "pass" for row in report["results"]):
            return []
        rows, _ = inventory(settings)
        return candidates(report, rows, probe(), settings.context_size, available)
    except (KeyError, ValueError, OSError, TypeError, OverflowError, AttributeError, RecursionError):
        return []


def measure(settings, name, meta, context, layers, probe=mac_resource_snapshot):
    size, stamp, busy = meta
    row = dict(
        model=name,
        engine=engine(name),
        bytes=size,
        stamp=stamp,
        context=context,
        gpu_layers=layers,
        concurrency=1,
        tasks=[],
        retries=0,
        tokens=0,
        status="skipped",
    )
    initial = probe()
    if busy or not fits(size, initial):
        row["reason"] = "backend already in use" if busy else "insufficient headroom"
        return row
    readings = []

    def observe():
        snapshot = probe()
        reading = sample(snapshot)
        readings.append(reading)
        if reading["thermal"] == "critical":
            raise InferencePaused("thermal pressure: critical")
        return snapshot

    start = time.monotonic()
    client = slot = None
    ollama_slot = None
    try:
        client = local_client(settings, name, timeout=min(settings.model_timeout_seconds, 120))
        prepare = None
        if name.startswith(CPP):
            client.low_memory = True
            client.gpu_layers, client.cpu_only = layers, layers == "0"

            def prepare():
                client.start(context)
        elif name.startswith(LM):
            slot = ModelSlot(settings.lmstudio_host, 120, lambda *_: None)

            def prepare():
                slot.activate(client, name, context)
        else:
            details = client.show(name)
            if (
                getattr(details, "remote_host", None)
                or getattr(details, "remote_model", None)
                or "completion" not in (details.capabilities or [])
            ):
                row["reason"] = "requires idle local completion model"
                return row
            ollama_slot = OllamaSlot(client, name)

            def prepare():
                ollama_slot.prepare()
                if not ollama_slot.owned:
                    raise InferencePaused("Ollama backend already in use")

        writer = OllamaRuntime(
            client,
            name,
            stream=False,
            keep_alive="30s",
            options={"num_ctx": context, "temperature": 0, "think": False},
        )
        scheduler = LocalInferenceScheduler(writer, prepare=prepare, probe=observe, pace={})
        for task, (goal, signature, old, names, failure, inputs) in TASKS.items():
            cases = [example(task, vector, "boundary") for vector in inputs]
            private = [[13, -8, 0, 2], [-7, -7]] if task == "sum" else [[8, -3], [-8, 3]]
            checks = cases + [example(task, vector, "held-out") for vector in private]
            started = time.monotonic()
            for attempt in range(2):
                response = request(
                    scheduler, goal, signature, old, failure, retry_cases=cases if attempt else None
                )
                row["tokens"] += response.usage.total_tokens
                answer = validated(response, names, checks)
                if answer:
                    break
                if not attempt:
                    row["retries"] += 1
            row["tasks"].append(
                {
                    "task": task,
                    "pass": bool(answer),
                    "attempts": attempt + 1,
                    "cases": len(checks),
                    "seconds": round(time.monotonic() - started, 3),
                }
            )
            reason = memory_pressure(observe())
            if reason:
                raise InferencePaused(reason)
        row["status"] = "pass" if all(t["pass"] for t in row["tasks"]) else "failed"
    except InferencePaused as exc:
        row.update(status="paused", reason=str(exc)[:180])
    except Exception as exc:
        # Backend exceptions can include prompts, URLs or credentials.
        row.update(status="error", reason=type(exc).__name__)
    finally:
        if slot:
            slot.close()
        if client:
            if ollama_slot:
                try:
                    ollama_slot.close()
                except Exception:
                    row.update(status="error", reason="Ollama unload failed")
            local_http(client).close()

        def measured(key, fn):
            return fn((s[key] for s in readings if s[key] is not None), default=None)

        peak_swap = measured("swap_used_bytes", max)
        passed = sum(t["pass"] for t in row["tasks"])
        elapsed = time.monotonic() - start
        row.update(
            seconds=round(elapsed, 3),
            seconds_per_pass=round(elapsed / passed, 3) if passed else None,
            min_free=measured("free_percent", min),
            peak_backend_rss=measured("backend_rss_bytes", max),
            peak_process_rss=measured("process_rss_bytes", max),
            swap_growth=max(0, peak_swap - initial.swap_used_bytes)
            if peak_swap is not None and initial.swap_used_bytes is not None
            else None,
        )
    return row


def run(settings, args):
    """One modest profile by default. Larger comparison grids require explicit flags."""
    if args.context_size is not None and not 2048 <= args.context_size <= 8192:
        raise ValueError("Calibration requires a context between 2048 and 8192")
    contexts = list(
        dict.fromkeys(
            int(c) for c in (args.calibration_contexts or str(args.context_size or 4096)).split(",")
        )
    )
    layers = list(
        dict.fromkeys(
            (args.calibration_layers or os.getenv("MODAI_LLAMA_GPU_LAYERS", "auto")).split(",")
        )
    )
    if len(contexts) > 3 or not all(2048 <= c <= 8192 for c in contexts):
        raise ValueError("Choose up to three contexts between 2048 and 8192")
    if len(layers) > 4 or not all(re.fullmatch(r"auto|[0-9]{1,4}", n) for n in layers):
        raise ValueError("Choose up to four llama.cpp layer counts or auto")
    wanted = list(
        dict.fromkeys(
            identifier(n) if n.startswith(CPP) else n
            for n in (args.calibration_model or ([args.model] if args.model else []))
        )
    )
    if len(wanted) > 8:
        raise ValueError("Choose up to eight local models")
    path = profile_path()
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another calibration is running") from None
        rows, issues = inventory(settings, wanted)
        if not wanted:
            for backend in ("llama.cpp", "LM Studio", "Ollama"):
                subset = [n for n in rows if engine(n) == backend]
                if subset:
                    wanted.append(min(subset, key=lambda n: (rows[n][0], n)))
        report = dict(
            version=1,
            hardware=hardware(mac_resource_snapshot()),
            time=int(time.time()),
            results=[],
            issues=issues,
        )
        for name in wanted:
            if name not in rows:
                issues.append(f"Not installed locally: {name}")
                continue
            for ctx in contexts:
                for layer in layers if name.startswith(CPP) else ["auto"]:
                    result = measure(settings, name, rows[name], ctx, layer)
                    report["results"].append(result)
                    print(
                        f'{engine(name)} · {ctx} · {layer} · {result["status"]} · '
                        f'{result.get("seconds", 0)} s · {result.get("reason", "")}',
                        file=sys.stderr,
                    )
        ranked = candidates(report, rows, mac_resource_snapshot(), settings.context_size, rows)
        report["recommended"] = ranked[0] if ranked else None
        if any(r["status"] != "skipped" for r in report["results"]):
            secure_atomic_text(path, json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))
        return 0 if ranked else 1


def reduce_pressure(state, explicit):
    """Retry only with a smaller verified writer or a strictly lower context."""
    plan = state.get("model_plan", {})
    current = plan.get("calibration", {})
    previous = state.get("effective_context", state.get("context_cap", 4096))
    if (
        not explicit
        and current
        and current["model"] == state["model"]
        and not plan.get("pressure_switch")
    ):
        for other in plan.get("alternatives", []):
            if other["bytes"] <= current["bytes"] * 0.9 and other["context"] <= previous:
                plan.update(calibration=other, pressure_switch=True)
                state.update(
                    model=other["model"],
                    context_cap=other["context"],
                    dynamic_load=other["model"].startswith(LM),
                )
                return True
    if previous > 4096:
        state["context_cap"] = 4096
        return True
    return False
