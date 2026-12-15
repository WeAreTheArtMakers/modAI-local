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
from modai.models.ollama import OllamaRuntime, ToolCompatibilityError
from modai.models.skill_probe import rehearsal, writer_ready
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
    return Path.home() / ".modai" / "calibration-v2.json"


def hardware(snapshot):
    return [platform.system(), platform.machine(), os.cpu_count(), snapshot.total_bytes]


def engine(name):
    return (
        "llama.cpp"
        if name.startswith(CPP)
        else "LM Studio"
        if name.startswith(LM)
        else "Ollama"
    )


def inventory(settings, selected=()):
    """Use local catalogs only. No model pulling, JIT cloud aliases or remote endpoints."""
    rows, issues = {}, []
    targets = (
        {engine(m) for m in selected}
        if selected
        else {"llama.cpp", "Ollama", "LM Studio"}
    )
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
        if host in ("http://localhost:1234", "http://127.0.0.1:1234") and shutil.which(
            "lms"
        ):
            client = LMStudioClient(host, timeout=3)
            try:
                models = client.list()["models"]
                busy = any(m["loaded"] for m in models)
                for m in models:
                    if m.get("size_bytes"):
                        rows[m["model"]] = (
                            m["size_bytes"],
                            str(m.get("variant")),
                            busy,
                        )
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
                    busy = bool(
                        client.get("/api/ps").raise_for_status().json()["models"]
                    )
                    for row in (
                        client.get("/api/tags").raise_for_status().json()["models"]
                    ):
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
            50,
            max(
                0,
                (snapshot.free_percent if snapshot.free_percent is not None else 60)
                - 10,
            ),
        )
        return size <= snapshot.total_bytes * limit / 100
    return True


def candidates(report, rows, snapshot, cap, available, *, guided=False, excluded=None):
    """A profile must still match this machine, model and all checked scenarios."""
    if (
        report["version"] != 2
        or report["hardware"] != hardware(snapshot)
        or not 0 <= time.time() - report["time"] <= 30 * 86400
    ):
        return []
    choices = []
    for result in report["results"]:
        if not isinstance(result, dict):
            continue
        name = result.get("model")
        if (
            not isinstance(name, str)
            or name not in available
            or name not in rows
            or result.get("status") not in ("pass", "failed")
        ):
            continue
        size, stamp, busy = rows[name]
        context = result.get("context")
        layers = result.get("gpu_layers")
        seconds = result.get("seconds")
        retries = result.get("retries")
        growth = result.get("swap_growth")
        if (
            (size, stamp) != (result.get("bytes"), result.get("stamp"))
            or not isinstance(context, int)
            or not 2048 <= context <= min(cap, 8192)
            or not isinstance(seconds, (int, float))
            or isinstance(seconds, bool)
            or not 0 < seconds < math.inf
            or not isinstance(retries, int)
            or isinstance(retries, bool)
            or retries < 0
            or (
                growth is not None
                and (
                    not isinstance(growth, int)
                    or isinstance(growth, bool)
                    or growth < 0
                )
            )
            or not isinstance(layers, str)
            or not re.fullmatch("auto|[0-9]{1,4}", layers)
            or (
                name.startswith(CPP)
                and os.getenv("MODAI_LLAMA_GPU_LAYERS", layers) != layers
            )
        ):
            continue
        if result["status"] != "pass" or role(result) not in (
            ("writer", "guided") if guided else ("writer",)
        ):
            if excluded is not None:
                excluded.add(name)
            continue
        if busy or not fits(size, snapshot):
            if excluded is not None:
                excluded.add(name)
            continue
        choices.append(
            {
                "role": role(result),
                **{
                    k: result.get(k)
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
                },
            }
        )
    if excluded is not None:
        excluded.difference_update(r["model"] for r in choices)
    return sorted(
        choices,
        key=lambda r: (
            r["role"] != "writer",
            r["retries"],
            (r["swap_growth"] or 0) // (128 * 1024**2),
            r["seconds"],
            r["bytes"],
        ),
    )


def recommended(settings, available, probe, *, guided=False, excluded=None):
    path = profile_path()
    try:
        if not path.is_file() or path.stat().st_size > 256000:
            return []
        report = json.loads(path.read_text(encoding="utf-8"))
        if not any(
            isinstance(row, dict)
            and isinstance(row.get("model"), str)
            and row["model"] in available
            for row in report["results"]
        ):
            return []
        rows, _ = inventory(settings)
        return candidates(
            report,
            rows,
            probe(),
            settings.context_size,
            available,
            guided=guided,
            excluded=excluded,
        )
    except (
        KeyError,
        ValueError,
        OSError,
        TypeError,
        OverflowError,
        AttributeError,
        RecursionError,
    ):
        return []


def role(row):
    stages = row.get("capabilities")
    tasks = row.get("tasks")
    if (
        not writer_ready(stages)
        or not isinstance(tasks, list)
        or len(tasks) != len(TASKS)
        or [
            t.get("task")
            for t in tasks
            if isinstance(t, dict) and t.get("pass") is True
        ]
        != list(TASKS)
    ):
        return "unqualified"
    return (
        "writer" if all(t.get("mode") == "tool" for t in stages.values()) else "guided"
    )


class Meter:
    def __init__(self, runtime, row):
        self.runtime, self.row = runtime, row
        row.update(calls=0, input_tokens=0, output_tokens=0)

    def generate(self, *args, **kwargs):
        response = None
        try:
            response = self.runtime.generate(*args, **kwargs)
            return response
        except ToolCompatibilityError as exc:
            response = getattr(exc, "rejected", None)
            raise
        finally:
            if response:
                self.row["calls"] += 1
                self.row["input_tokens"] += response.usage.input_tokens
                self.row["output_tokens"] += response.usage.output_tokens
                self.row["tokens"] += response.usage.total_tokens


def exercise(runtime, row, *, cloud=False):
    scheduler = Meter(runtime, row)
    for task, (goal, signature, old, names, failure, inputs) in TASKS.items():
        cases = [example(task, vector, "boundary") for vector in inputs]
        private = [[13, -8, 0, 2], [-7, -7]] if task == "sum" else [[8, -3], [-8, 3]]
        checks = cases + [example(task, vector, "held-out") for vector in private]
        started = time.monotonic()
        for attempt in range(2):
            response = request(
                scheduler,
                goal,
                signature,
                old,
                failure,
                retry_cases=cases if attempt else None,
            )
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
    stages = row["capabilities"] = {}
    rehearsal(scheduler, structured_only=cloud, stages=stages)
    row["retries"] += sum(stage["attempts"] - 1 for stage in stages.values())
    row["role"] = role(row)
    row["status"] = "failed" if row["role"] == "unqualified" else "pass"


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

    def reading():
        snapshot = probe()
        reading = sample(snapshot)
        readings.append(reading)
        if reading["thermal"] == "critical":
            raise InferencePaused("thermal pressure: critical")
        return snapshot

    def observe():
        # Between calls, a freshly loaded model can still be paging. Wait
        # without generating, unloading or repeating a completed turn.
        snapshot = reading()
        if row["tokens"]:
            for delay in (2, 4, 8, 8):
                if (
                    not memory_pressure(snapshot)
                    or row.get("settle_seconds", 0) + delay > 60
                ):
                    break
                row["settle_seconds"] = row.get("settle_seconds", 0) + delay
                time.sleep(delay)
                snapshot = reading()
        return snapshot

    start = time.monotonic()
    client = slot = None
    ollama_slot = None
    try:
        client = local_client(
            settings, name, timeout=min(settings.model_timeout_seconds, 120)
        )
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
        scheduler = LocalInferenceScheduler(
            writer, prepare=prepare, probe=observe, pace={}
        )
        exercise(scheduler, row)
        reason = memory_pressure(observe())
        if reason:
            raise InferencePaused(reason)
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
            int(c)
            for c in (
                args.calibration_contexts or str(args.context_size or 4096)
            ).split(",")
        )
    )
    layers = list(
        dict.fromkeys(
            (
                args.calibration_layers or os.getenv("MODAI_LLAMA_GPU_LAYERS", "auto")
            ).split(",")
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
            version=2,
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
        snapshot = mac_resource_snapshot()
        ranked = candidates(report, rows, snapshot, settings.context_size, rows)
        report["recommended"] = ranked[0] if ranked else None
        bounded = candidates(
            report, rows, snapshot, settings.context_size, rows, guided=True
        )
        report["guided"] = [r for r in bounded if r["role"] == "guided"]
        if any(r["status"] != "skipped" for r in report["results"]):
            secure_atomic_text(path, json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))
        return 0 if ranked or report["guided"] else 1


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
        and not state.get("changed_paths")
        and not state.get("transfer_from")
    ):
        for other in plan.get("alternatives", []):
            if (
                other["model"] != state["model"] and not other["model"].startswith("cloud:")
                and 0 < other["bytes"] <= current["bytes"] * 0.9
                and 0 < other["context"] <= previous
            ):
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


def recover_pressure(state, settings, pinned, deadline, probe, *, clock=time.monotonic, sleep=time.sleep):
    """Called after releasing our writer. Never change the plan on a failed admission."""
    from copy import deepcopy
    from modai.orchestration.telemetry import host_overload
    plan = state.get("model_plan", {})
    size = state.get("effective_context", state.get("context_cap", 4096))
    recovery = state.setdefault("pressure_recovery", {})
    same = state.get("resume_automatically") and not recovery.get("retried_same")
    switch = (not pinned and not plan.get("pressure_switch") and plan.get("calibration")
              and plan.get("alternatives") and not state.get("changed_paths") and not state.get("transfer_from"))
    if not (switch or size > 4096 or same):
        return False
    start = clock()
    end = min(deadline, start + 48)
    quiet = 0
    discovery = state.get("discovery") or {}
    # After a burst, avoid reloading a local writer on a single short lull.
    compact = (same and state.get("low_memory") and len(discovery.get("witnesses", {})) == 1
               and state.get("model", "").startswith("llamacpp:") and size > 2048 and size <= 4096
               and 0 < discovery.get("prompt_estimate", 0) <= 768)
    required = 5 if compact else 3
    recovery.update(action="paused", samples=0, required_quiet=required)
    for _ in range(12):
        if clock() >= end or time.time() >= state.get("expires_at", float("inf")) or host_overload():
            break
        snap = probe(sample_swap=True) if probe is mac_resource_snapshot else probe()
        heat = sample(snap)["thermal"] if probe is mac_resource_snapshot else snap.thermal
        rate = snap.swapout_pages_per_second
        if heat in {"critical", "serious"}:
            break
        healthy = (snap.free_percent is not None and snap.free_percent >= 30
                   and rate is not None and rate < 128)
        quiet = quiet + 1 if healthy else 0
        recovery.update(samples=recovery["samples"] + 1, quiet=quiet, free_percent=snap.free_percent)
        if quiet >= required:
            break
        sleep(min(3, max(0, end - clock())))
    recovery["wait_seconds"] = round(clock() - start, 3)
    if quiet < required or clock() >= end:
        return False
    proposal = {**state, "model_plan": deepcopy(plan)}
    if switch:
        names = [row["model"] for row in plan["alternatives"] if not row["model"].startswith("cloud:")]
        fresh = recommended(settings, names, lambda: snap) if names else []
        proposal["model_plan"]["alternatives"] = sorted(
            (row for row in fresh if row["model"] in names and row["role"] == "writer"),
            key=lambda row: row["bytes"])
    reduced = reduce_pressure(proposal, not switch)
    if not reduced and compact:
        proposal["context_cap"] = 2048
        reduced = True
    profile = proposal["model_plan"].get("calibration") or {}
    if (not reduced and not same or not fits(profile.get("bytes", 0), snap)
            or clock() >= end or time.time() >= state.get("expires_at", float("inf"))):
        return False
    if proposal["model"] != state["model"]:
        plan.update(pressure_switch=True, calibration=profile)
        state.update(model=proposal["model"], dynamic_load=proposal["dynamic_load"])
        recovery["action"] = "smaller_writer"
    elif reduced:
        recovery["action"] = "lower_context"
        if compact:
            recovery["retried_same"] = True
    else:
        recovery.update(action="same_writer", retried_same=True)
    state["context_cap"] = proposal.get("context_cap", size) if reduced else size
    return True


def run_cloud(settings, token_limit=None):
    """Explicit fixed challenges only. Never update the local model profile."""
    from modai.models.cloud_coder import CodingTransport
    from providers import CloudRequestError, MissingAPIKey

    if not settings.cloud_enabled or not settings.cloud_model:
        raise ValueError("Configure /cloud setup first")
    if token_limit is not None and not 1000 <= token_limit <= 10**9:
        raise ValueError("Cloud token budget must be between 1000 and 1000000000")
    limit = min(
        token_limit or settings.cloud_token_budget, settings.cloud_token_budget, 12000
    )
    row = dict(
        provider=settings.cloud_provider,
        model=settings.cloud_model,
        transport="api",
        token_budget=limit,
        tokens=0,
        retries=0,
        tasks=[],
        status="error",
        estimated_usd=None,
        model_confirmed=None,
    )
    inbound = settings.cloud_input_usd_per_million
    outbound = settings.cloud_output_usd_per_million
    started = time.monotonic()

    class ProbeTransport(CodingTransport):
        def chat(self, **kwargs):
            # Reserve a conservative bound for these short, ASCII-only prompts.
            prompt = len(json.dumps(kwargs["messages"]).encode()) + 128
            output = kwargs["options"]["num_predict"]
            if row["tokens"] + prompt + output > limit:
                raise CloudRequestError(self.provider, "token_budget")
            if settings.cloud_usd_limit is not None:
                reserve = (prompt * inbound + output * outbound) / 1_000_000
                if (row["estimated_usd"] or 0) + reserve > settings.cloud_usd_limit:
                    raise CloudRequestError(self.provider, "cost_budget")
            result = super().chat(**kwargs)
            if result.get("model_verified") is False:
                raise CloudRequestError(self.provider, "model_mismatch")
            confirmed = result.get("model_verified") is True
            row["model_confirmed"] = confirmed and row["model_confirmed"] is not False
            if inbound is not None and outbound is not None:
                row["estimated_usd"] = (
                    (row["input_tokens"] + result["prompt_eval_count"]) * inbound
                    + (row["output_tokens"] + result["eval_count"]) * outbound
                ) / 1_000_000
            return result

    try:
        transport = ProbeTransport(
            settings.cloud_provider,
            settings.cloud_model,
            min(120, settings.model_timeout_seconds),
        )
        exercise(
            OllamaRuntime(
                transport,
                settings.cloud_model,
                options={"temperature": 0},
                stream=False,
            ),
            row,
            cloud=True,
        )
        if row["tokens"] > limit:
            row.update(status="error", reason="token_budget")
        if (
            settings.cloud_usd_limit is not None
            and (row["estimated_usd"] or 0) > settings.cloud_usd_limit
        ):
            row.update(status="error", reason="cost_budget")
    except MissingAPIKey:
        row.update(reason="missing_api_key")
    except CloudRequestError as exc:
        row.update(reason=exc.code)
    except Exception as exc:
        row.update(reason=type(exc).__name__)
    row.update(seconds=round(time.monotonic() - started, 3))
    print(json.dumps(row, indent=2))
    return int(row["status"] != "pass")
