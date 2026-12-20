"""Read the GGUF v3 index only, never map model weights. Python 3.10+."""

from pathlib import Path
import re
import struct


def index(path, full_size=None, *, expert_spans=None):
    stat = path.stat()
    size = full_size or stat.st_size
    with path.open("rb") as f:

        def read(n):
            if n < 0 or f.tell() + n > min(64 << 20, stat.st_size):
                raise ValueError("Incomplete or oversized GGUF index")
            data = f.read(n)
            if len(data) != n:
                raise ValueError("Incomplete GGUF")
            return data

        def num(fmt):
            return struct.unpack("<" + fmt, read(struct.calcsize("<" + fmt)))[0]

        def string(keep=True):
            data = read(num("Q"))
            return data.decode() if keep else None

        def value(t, keep=True, depth=0):
            formats = {
                0: "B",
                1: "b",
                2: "H",
                3: "h",
                4: "I",
                5: "i",
                6: "f",
                7: "?",
                10: "Q",
                11: "q",
                12: "d",
            }
            if t == 8:
                return string(keep)
            if t == 9 and depth < 3:
                elem, count = num("I"), num("Q")
                if count > 2_000_000:
                    raise ValueError("Excessive metadata array")
                if elem in formats:
                    read(count * struct.calcsize("<" + formats[elem]))
                else:
                    for _ in range(count):
                        value(elem, False, depth + 1)
                return None
            if t not in formats:
                raise ValueError("Unknown GGUF type")
            return num(formats[t])

        if read(4) != b"GGUF" or num("I") != 3:
            raise ValueError("Expected GGUF v3")
        n, count = num("Q"), num("Q")
        if not 0 < n < 100000 or count > 20000:
            raise ValueError("Invalid header")
        meta = {}
        for _ in range(count):
            key = string()
            meta[key] = value(num("I"), not key.startswith("tokenizer"))
        alignment = meta.get("general.alignment", 32)
        if not isinstance(alignment, int) or not (0 < alignment <= 4096):
            raise ValueError("Invalid tensor alignment")
        tensors = []
        for _ in range(n):
            name, rank = string(), num("I")
            if not 1 <= rank <= 4:
                raise ValueError("Invalid rank")
            shape = [num("Q") for _ in range(rank)]
            typ = num("I")
            tensors.append((num("Q"), name, shape, typ))
        start = (f.tell() + alignment - 1) // alignment * alignment
    tensors.sort()
    if tensors[0][0] != 0:
        raise ValueError("Unexpected first tensor offset")
    groups = {"shared": 0, "experts": 0, "ngram": 0}
    arch = meta.get("general.architecture")
    if arch is not None and (not isinstance(arch, str) or not arch.isprintable()):
        raise ValueError("Invalid GGUF architecture")

    def number(field):
        v = meta.get(f"{arch}.{field}")
        if v is not None and (not isinstance(v, int) or not 0 <= v <= 2**31):
            raise ValueError("Invalid GGUF scalar metadata")
        return v

    experts = number("expert_count")
    used = number("expert_used_count")
    exp_tensors = 0
    per_layer = {}
    for i, (offset, name, shape, typ) in enumerate(tensors):
        end = tensors[i + 1][0] if i + 1 < n else size - start
        if not 0 <= offset < end <= size - start:
            raise ValueError("Invalid declared size or offsets")
        if name == "per_layer_token_embd.weight":
            group = "ngram"
        elif "_exps." in name and experts and shape[-1] == experts:
            group = "experts"
            if expert_spans is not None:
                expert_spans.append((path, start + offset, start + end))
            exp_tensors += 1
            if layer := re.match(r"blk\.(\d+)\.", name):
                key = int(layer[1])
                per_layer[key] = per_layer.get(key, 0) + end - offset
        else:
            group = "shared"
        groups[group] += end - offset
    active_bytes = None
    if arch == "qwen4exp" and number("block_count") and used and experts:
        layers = number("block_count") - (number("nextn_predict_layers") or 0)
        if not 0 < layers <= 4096 or used > experts:
            raise ValueError("Invalid GGUF expert layout")
        if all(i in per_layer for i in range(layers)):
            active_bytes = sum(per_layer[i] for i in range(layers)) * used // experts
    return dict(
        arch=arch,
        size=size,
        tensors=n,
        data_start=start,
        split=meta.get("split.no"),
        split_count=meta.get("split.count"),
        total_tensors=meta.get("split.tensors.count"),
        experts_per_layer=experts,
        active_per_layer=used,
        expert_tensors=exp_tensors,
        context=number("context_length"),
        ngram_order=number("ple.ngram_size"),
        byte_spans=groups,
        estimated_expert_bytes_per_token_no_cache_no_mtp=active_bytes,
        index_only=stat.st_size < size,
    )


def inspect_model(first, *, expert_spans=None):
    """Resolve a split GGUF from its first shard. The directory is never searched."""
    first = Path(first).expanduser()
    match = re.fullmatch(r"(.+)-(\d{5})-of-(\d{5})\.gguf", first.name, re.I)
    if match and (match[2] != "00001" or not 1 <= int(match[3]) <= 128):
        raise ValueError("Select the first GGUF shard")
    paths = (
        [first]
        if not match
        else [
            first.with_name(f"{match[1]}-{i:05d}-of-{match[3]}.gguf")
            for i in range(1, int(match[3]) + 1)
        ]
    )
    if not all(p.is_file() for p in paths):
        raise ValueError("Incomplete GGUF shard set")
    rows = [index(p, expert_spans=expert_spans) for p in paths]
    if not rows[0]["arch"]:
        raise ValueError("No GGUF architecture. Select base weights, not a patch.")
    n_tensors = sum(row["tensors"] for row in rows)
    for i, row in enumerate(rows):
        if (
            (row["split_count"] or 1) != len(rows)
            or len(rows) > 1
            and row["split"] != i
            or row["arch"] not in (rows[0]["arch"], None)
            or row["total_tensors"] not in (None, n_tensors)
        ):
            raise ValueError("Inconsistent GGUF shard metadata")
    spans = {k: sum(row["byte_spans"][k] for row in rows) for k in ("ngram", "shared", "experts")}
    return dict(
        architecture=rows[0]["arch"],
        shards=len(paths),
        model_bytes=sum(r["size"] for r in rows),
        tensor_bytes=spans,
        ngram_order=rows[0]["ngram_order"],
        expert_bytes_per_token_no_cache=rows[0]["estimated_expert_bytes_per_token_no_cache_no_mtp"],
        context_declared=rows[0]["context"],
        expert_count=rows[0]["experts_per_layer"],
        experts_used=rows[0]["active_per_layer"],
        supports_ssd=bool(rows[0]["arch"] == "qwen4exp" and spans["ngram"] and spans["experts"]),
    ), paths


def plan(path, context=2048, cache_mib=None, *, _model=None, _spans=None, cache_cap=None):
    import shutil
    import subprocess
    from modai.models.llamacpp import server_binary

    if not 1024 <= context <= 131072:
        raise ValueError("Use 1024 to 131072 tokens for a memory estimate")
    spans = _spans if _spans is not None else ([] if cache_mib == "auto" else None)
    info, paths = _model or inspect_model(path, expert_spans=spans)
    binary = server_binary(ssd=True)
    help_text = ""
    if binary:
        try:
            help_text = subprocess.check_output(
                [binary, "--help"], text=True, stderr=subprocess.STDOUT, timeout=15
            )
        except (subprocess.SubprocessError, OSError):
            info["runtime_error"] = "Could not read llama-server --help"
    flags = ["--load-mode", "--lazy-mode", "--override-tensor", "--moe-cache-mib"]
    info["runtime_flags"] = {f: f in help_text for f in flags}
    info["lookup_supported"] = all(s in help_text for s in
        ("--spec-type", "ngram-simple", "--spec-draft-n-max", "--spec-ngram-simple-size-m"))
    info["volume_free_bytes"] = shutil.disk_usage(paths[0].parent).free
    info["non_ngram_file_bytes"] = info["model_bytes"] - info["tensor_bytes"]["ngram"]
    available = info["supports_ssd"] and all(info["runtime_flags"][k] for k in flags[:3])
    if cache_mib is None:
        cache_mib = 1024 if info["runtime_flags"]["--moe-cache-mib"] and available else 0
    if cache_mib == "auto":
        from .expert_cache import choose, probe_spans
        from modai.orchestration.scheduler import mac_resource_snapshot
        if available and info["runtime_flags"]["--moe-cache-mib"]:
            probe = probe_spans(spans)
            info["adaptive_cache"] = choose(mac_resource_snapshot(sample_swap=True), probe, cache_cap)
            cache_mib = info["adaptive_cache"]["selected_mib"]
        else:
            cache_mib = 128  # return the same explicit runtime diagnostic below
    if cache_mib not in (0, 128, 256, 512, 1024, 2048, 3072, 4096, 5120, 6144):
        raise ValueError("Choose auto, 0, 128, 256, 512, 1024, 2048, 3072, 4096, 5120 or 6144 MiB for the expert cache")
    info["expert_cache_mib"] = cache_mib
    error = None
    if not available:
        error = (
            "SSD mode needs a complete qwen4exp model with N-gram weights and a compatible llama-server."
        )
    elif cache_mib and not info["runtime_flags"]["--moe-cache-mib"]:
        error = "The selected llama-server lacks --moe-cache-mib."
    else:
        try:
            info["estimate"] = fit_estimate(Path(binary), paths[0], context, cache_mib)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            error = str(exc)[:250]
    if error:
        info["unavailable_reason"] = error
    info["ssd_profile_available"] = not error
    info["measurement"] = "GGUF byte spans and runtime estimates. No generation or measured RAM usage."
    if "adaptive_cache" in info:
        info["measurement"] += " Read latency is a short file sample, not decoding throughput."
    return info


SSD_FLAGS = (
    "--load-mode",
    "mmap",
    "--lazy-mode",
    "on",
    "-ot",
    "per_layer_token_embd=CPU",
    "--flash-attn",
    "on",
    "--cache-type-k",
    "q8_0",
    "--cache-type-v",
    "q8_0",
)


def ssd_flags(cache_mib):
    if cache_mib:
        return (
            *SSD_FLAGS,
            "--cpu-moe",
            "--moe-cache-mib",
            str(cache_mib),
            "--moe-cache-cpu-share",
            "0",
            "--fit",
            "off",
            "-ngl",
            "all",
        )
    return SSD_FLAGS


def fit_estimate(server, first, context, cache_mib):
    """Test tokenizer compatibility with the server's own companion, without loading weights."""
    import subprocess

    tool = server.resolve().with_name("llama-fit-params")
    if not tool.is_file():
        raise ValueError("Install matching llama-fit-params next to llama-server for SSD mode")
    cmd = [
        str(tool),
        "--offline",
        "--fit-print",
        "on",
        "-m",
        str(first.resolve()),
        "-c",
        str(context),
        "-np",
        "1",
        "-b",
        "192",
        "-ub",
        "128",
        "-t",
        "2",
        "-tb",
        "2",
        "--no-repack",
        *ssd_flags(cache_mib),
    ]
    result = subprocess.run(
        cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=45, text=True, errors="replace"
    )
    if result.returncode:
        if "unknown pre-tokenizer" in result.stderr:
            raise ValueError(
                "Unsupported GGUF tokenizer. Update llama.cpp or select a newer MODAI_LLAMA_SERVER."
            )
        raise ValueError(
            "llama-fit-params rejected the model or settings. Check the GGUF and llama.cpp build."
        )
    rows = {}
    for name, model, state, compute in re.findall(
        r"(?m)^(MTL\d+|Metal\d+|Host)\s+(\d+)\s+(\d+)\s+(\d+)", result.stdout
    ):
        rows[name] = dict(weights_mib=int(model), context_mib=int(state), compute_mib=int(compute))
    metal = [v for k, v in rows.items() if k != "Host"]
    if not metal or not any(item["weights_mib"] for item in metal):
        raise ValueError("No Metal weight estimate from llama-fit-params")
    return dict(context=context, devices=rows, metal_mib=sum(sum(v.values()) for v in metal))


def ssd_settings(path, base_key, context=2048, cache_mib=None, *, cache_cap=None):
    import hashlib
    import json

    spans = [] if cache_mib == "auto" else None
    model = inspect_model(path, expert_spans=spans)
    info = plan(path, context, cache_mib, _model=model, _spans=spans, cache_cap=cache_cap)
    if not info["ssd_profile_available"]:
        raise ValueError(info["unavailable_reason"])
    _, paths = model
    signatures = []
    for shard in paths:
        stamp = shard.stat()
        signatures.append(
            (str(shard.resolve()), stamp.st_size, stamp.st_ino, stamp.st_mtime_ns, stamp.st_ctime_ns)
        )
    key = hashlib.sha256(
        json.dumps([base_key, ssd_flags(info["expert_cache_mib"]), signatures]).encode()
    ).hexdigest()
    return info, key
