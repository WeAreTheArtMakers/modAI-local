"""Bound speculative reads and measure I/O for one private predictive worker."""

from __future__ import annotations

from pathlib import Path
import json
import math

from .storage import _volume


def profile(path, probe, cache_mib):
    """Prefer measured latency to product names. Never persist volume identifiers."""
    volume = _volume(Path(path))
    bus = str(volume.get("bus", "")).lower()
    kind = "local"
    if volume:
        kind = "external"
        if "secure digital" in bus or bus in ("sd", "sdxc", "sdio", "mmc"):
            kind = "card"
        elif volume.get("medium") == "HDD":
            kind = "rotating"
        elif volume.get("medium") == "SSD":
            kind = "external_ssd"

    tail = probe.get("p95_ms")
    sampled = isinstance(tail, (float, int)) and math.isfinite(tail) and tail >= 0
    if kind in ("rotating", "card") or (sampled and tail >= 5):
        readers, mode = 2, "serial_friendly"
    elif not sampled or tail > 1 or kind == "external":
        readers, mode = 4, "balanced"
    else:
        readers, mode = 8, "low_latency"
    return dict(
        medium=kind,
        mode=mode,
        readers=readers,
        sampled=sampled,
        p95_ms=tail if sampled else None,
        demand_only=readers < 8 or cache_mib <= 256,
    )


def worker_profile(plan, architecture, cache_mib):
    """Apply the tight-device queue ceiling to calibration too."""
    if architecture == "deepseek2" and 0 < cache_mib <= 128:
        return dict(plan, readers=min(4, plan["readers"]), demand_only=True)
    return plan


def native_options(plan):
    readers = plan["readers"]
    if readers not in (2, 4, 8):
        raise ValueError("Invalid expert reader count")
    return {
        "MODAI_MOE_LOCALITY": "1",
        "MODAI_IO_READERS": str(readers),
        **({"MODAI_IO_DEMAND_ONLY": "1"} if plan["demand_only"] else {}),
    }


def setup(session, spec, *, low_memory, persistent, limit):
    """Keep normal retry and checkpoint prompts stable. Only condense boilerplate."""
    info = session.receipt["ssd"]
    plan = dict(info["storage_profile"])
    compact = (
        low_memory
        and not persistent
        and spec["kind"] == "argv"
        and info["architecture"] == "deepseek2"
        and (info["expert_bytes_per_token_no_cache"] or 0) >= 256 << 20
    )
    session.receipt["io_governor"] = dict(
        storage=plan,
        compact_first=compact,
        limit_bytes=(limit << 30) if limit is not None else None,
    )
    # A tight budget may not fit two long generations. Use the existing
    # pressure recovery profile before the first call on eligible contracts.
    if (
        compact
        and limit is not None
        and limit <= 256
        and spec.get("examples")
        and all(row["exit"] == 0 for row in spec["examples"])
    ):
        plan.update(readers=min(plan["readers"], 4), demand_only=True)
        session.client.storage_profile = plan
        session.receipt["io_governor"].update(expression=True, budget_first=True)
    print(
        f"SSD · {plan['medium']} · {plan['mode']} · "
        f"{'compact' if compact else 'standard'} prompt",
        flush=True,
    )


def instruction(receipt, spec, hints):
    # Preserve the full user requirement. Failure examples and structural
    # instructions on a retry must not be dropped to save reads.
    policy = receipt.get("io_governor", {})
    if (
        not policy.get("compact_first")
        or hints
        or any(c["stage"] == "candidate" for c in receipt["calls"])
    ):
        return None
    # One short public example can disambiguate order, delimiters and repeats.
    # Prefer one with a repeated argument. Any example shows what args holds
    # without sending the suite. Never read the project's independent tests.
    examples = []
    for number, row in enumerate(spec.get("examples", ()), 1):
        args = row["args"]
        if row["exit"] or not args:
            continue
        data = json.dumps(args, ensure_ascii=False, separators=(",", ":"))
        output = json.dumps(row["output"], ensure_ascii=False)
        example = f"\nargv {data} -> {output}"
        if len(example.encode()) <= 72:
            examples.append((len(args) == len(set(args)), -len(set(args)), len(example), number, example))
    if examples:
        *_, number, example = min(examples)
        policy["public_example"] = number
        return spec["task"] + example
    return spec["task"]


def stop_reason(receipt, *, before_trial=False, require_sample=False):
    """A per-process soft threshold. Polls can overshoot, never claim a device quota."""
    policy = receipt.get("io_governor")
    if not policy or not policy["limit_bytes"]:
        return None
    used = receipt.get("io", {}).get("child_read_bytes")
    if used is None or receipt.get("io", {}).get("counter_missing"):
        if require_sample:
            return "SSD worker read counters unavailable"
        return None
    remaining = policy["limit_bytes"] - used
    if remaining <= 0:
        return "SSD worker read budget reached"
    if before_trial:
        # Avoid paying for a repeat when even the last attempt no longer fits.
        prior = [
            c.get("child_read_bytes")
            for c in receipt["calls"]
            if c["stage"] == "candidate"
        ]
        if prior and (prior[-1] or 0) > remaining:
            return "SSD read budget insufficient for a measured retry"
    return None


def pace(plan, used, now, free, swap):
    """Yield only after concurrent sustained reads and swap activity on a tight host."""
    previous = plan.get("sample")
    if used is None:
        plan.pop("sample", None)
        plan["streak"] = 0
        return False
    plan["sample"] = (now, used)
    if not previous or now <= previous[0] or used < previous[1]:
        plan["streak"] = 0
        return False
    rate = int((used - previous[1]) / (now - previous[0]))
    plan["peak_sampled_bytes_s"] = max(plan.get("peak_sampled_bytes_s", 0), rate)
    tight = (
        free is not None and 15 <= free < 35 and swap is not None and 128 <= swap < 512
    )
    plan["streak"] = plan.get("streak", 0) + 1 if tight and rate >= 64 << 20 else 0
    if plan["streak"] < 2:
        return False
    plan["streak"] = 0
    return True


def recovery_plan(session, spec, resumed):
    """A new process after resource pressure can use a smaller reader queue."""
    plan = session.receipt.get("io_governor", {})
    if not resumed or not plan:
        return
    storage = plan["storage"]
    storage.update(readers=min(4, storage["readers"]), demand_only=True)
    session.client.storage_profile = storage
    plan["pressure_recovery"] = True
    print(f"SSD · resume · reader limit {storage['readers']}", flush=True)
    if plan["compact_first"] and all(e["exit"] == 0 for e in spec["examples"]):
        plan["expression"] = True


EXPRESSION_INSTRUCTION = (
    "Python 3. Return one expression whose value is printed. args is the list of command line arguments "
    "without the program name, so args[0] is the first argument. "
    "Available modules: collections, itertools, json, math, re, sys. "
    "No print, imports, comments or markdown."
)


def bind_promised(text, details):
    """The short instruction promises args and some modules. Bind only those the program uses but never defines."""
    import ast
    import symtable

    tree = ast.parse(text)
    if any(isinstance(n, ast.ImportFrom) and (n.module == "__future__" or any(a.name == "*" for a in n.names))
           for n in tree.body):
        return text
    used, tables = set(), [symtable.symtable(text, "<candidate>", "exec")]
    bound = {s.get_name() for s in tables[0].get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
    while tables:
        table = tables.pop()
        tables += table.get_children()
        used |= {s.get_name() for s in table.get_symbols() if s.is_referenced() and s.is_global()
                 or table.get_type() == "module" and s.is_referenced()}
        bound |= {s.get_name() for s in table.get_symbols() if s.is_declared_global() and s.is_assigned()}
    missing = used - bound
    names = {"collections", "itertools", "json", "math", "re", "sys"} & missing
    if "args" in missing:
        names |= set() if "sys" in bound else {"sys"}
    lines = ["import " + name for name in sorted(names)]
    if "args" in missing:
        lines.append("args = sys.argv[1:]")
    if not lines:
        return text
    details["bound_names"] = sorted(names | ({"args"} & missing))
    return "\n".join(lines) + "\n" + text


def render_expression(text, details):
    """Wrap a complete model expression in an argv entry point. Never evaluate in-process."""
    import ast
    import hashlib

    if not text:
        return None
    tree = ast.parse(text)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.Expr):
        return bind_promised(text, details)
    expr = tree.body[0].value
    modules = {"collections", "itertools", "json", "math", "re", "sys"}
    used = {
        n.id
        for n in ast.walk(expr)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
    }
    if not used.intersection({"args", "sys"}):
        return text
    imports = sorted((modules & used) | {"sys"})
    lines = ["import " + name for name in imports]
    if "args" in used:
        lines.append("args = sys.argv[1:]")
    body = ast.unparse(expr)
    printing = (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id == "print"
    )
    lines.append(body if printing else f"print({body})")
    code = "\n".join(lines) + "\n"
    compile(code, "<cli-expression>", "exec")
    details["entry_point"] = dict(
        kind="expression", model_sha256=hashlib.sha256(text.encode()).hexdigest()
    )
    return code


def native_metrics(directory):
    """Only publish bounded aggregate counters from the owned native worker."""
    from .expert_trace import read

    metrics = {}
    try:
        mark, guesses, matches = read(directory / "modai-graph", 128).split()
        guesses, matches = int(guesses), int(matches)
        if mark == b"MPG1" and 0 <= matches <= guesses < 2**60:
            metrics["graph"] = dict(predictions=guesses, matches=matches)
    except (ValueError, OSError):
        pass
    try:
        mark, *parts = read(directory / "modai-pack", 320).split()
        values = [int(x) for x in parts]
        (
            probes,
            lz,
            zlib,
            codec,
            trials,
            packed,
            raw,
            stored,
            peak,
            hits,
            reused,
        ) = values
        if (
            mark == b"MPK1"
            and all(0 <= v < 2**60 for v in values)
            and probes == 8
            and max(lz, zlib) <= 32768 * probes
            and codec <= 3
            and packed <= trials
            and peak <= min(4 << 20, stored)
            and 8 * stored <= 7 * raw
            and raw <= packed * (2 << 20)
            and reused <= hits * (2 << 20)
        ):
            metrics["compression"] = dict(
                mode=("bypass", "sampling", "lz4", "zlib")[codec],
                sample_bytes=probes * 32768,
                lz4_bytes=lz,
                zlib_bytes=zlib,
                attempts=trials,
                packed=packed,
                original_bytes=raw,
                encoded_bytes=stored,
                peak_payload_bytes=peak,
                hits=hits,
                reused_bytes=reused,
            )
    except (ValueError, OSError):
        pass
    try:
        mark, *fields = read(directory / "modai-tier", 320).split()
        cap, peak, requests, total, puts, hits, saved, bad = map(int, fields)
        if (
            mark == b"MHT1"
            and cap in (2 << 20, 4 << 20, 8 << 20)
            and 0 <= peak <= cap
            and 0 <= puts <= requests
            and 0 <= hits <= requests
            and 0 <= saved <= total < 2**60
            and saved <= hits * (2 << 20)
            and bad in (0, 1)
        ):
            metrics["host_tier"] = dict(
                cap_bytes=cap,
                peak_bytes=peak,
                requests=requests,
                requested_bytes=total,
                admissions=puts,
                hits=hits,
                served_bytes=saved,
                integrity_fallback=bool(bad),
            )
    except (ValueError, OSError):
        pass
    return metrics
