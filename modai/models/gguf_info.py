"""Read the GGUF v3 index only, never map model weights. Python 3.10+."""

from pathlib import Path
import re
import struct

LITE_UBATCH = 16
LEARNING_UBATCH = 2
# One prompt pass this wide reads each routed expert at most once per layer.
PASS_UBATCH = 128
# Expert mixtures whose dense part fits in memory while the experts stay on the SSD.
STREAMED = {"qwen4exp", "qwen3next"}


def index(path, full_size=None, *, expert_spans=None, expert_layers=None, first=None):
    stat = path.stat()
    size = full_size or stat.st_size
    # Keep one small sequential window. Skip unneeded tokenizer values and
    # numeric arrays, even when a single metadata entry spans many MiB.
    with path.open("rb", buffering=0) as f:
        offset, base, window = 0, 0, b""
        limit = min(64 << 20, stat.st_size)

        def take(n, keep=True):
            nonlocal offset, base, window
            if n < 0 or offset + n > limit:
                raise ValueError("Incomplete or oversized GGUF index")
            pos = offset
            offset += n
            if not keep:
                return
            if n > 65536:
                raise ValueError("Oversized GGUF index key")
            if pos + n > base + len(window):
                f.seek(pos)
                base = pos
                window = f.read(min(65536, limit - pos))
            if offset > base + len(window):
                raise ValueError("Incomplete GGUF")
            return window[pos-base:offset-base]

        def num(fmt):
            return struct.unpack("<" + fmt, take(struct.calcsize("<" + fmt)))[0]

        def string(keep=True):
            data = take(num("Q"), keep)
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
                    take(count * struct.calcsize("<" + formats[elem]), False)
                elif elem == 8:
                    for _ in range(count):
                        take(num("Q"), False)
                else:
                    for _ in range(count):
                        value(elem, False, depth + 1)
                return None
            if t not in formats:
                raise ValueError("Unknown GGUF type")
            return num(formats[t])

        if take(4) != b"GGUF" or num("I") != 3:
            raise ValueError("Expected GGUF v3")
        n, count = num("Q"), num("Q")
        if not 0 <= n < 100000 or count > 20000:
            raise ValueError("Invalid header")
        meta = {}
        for _ in range(count):
            key = string()
            needed = key in ("general.architecture", "general.type", "general.alignment", "split.no",
                             "split.count", "split.tensors.count") or key.endswith((
                ".block_count", ".expert_count", ".expert_used_count", ".nextn_predict_layers",
                ".context_length", ".ple.ngram_size"))
            entry = value(num("I"), needed)
            if needed:
                meta[key] = entry
        alignment = meta.get("general.alignment", 32)
        if not isinstance(alignment, int) or not (0 < alignment <= 4096):
            raise ValueError("Invalid tensor alignment")
        tensors = []
        for _ in range(n):
            name, rank = string(), num("I")
            if not 1 <= rank <= 4:
                raise ValueError("Invalid rank")
            shape = [num("Q") for _ in range(rank)]
            while len(shape) > 1 and shape[-1] == 1:
                shape.pop()  # some writers always store four dimensions
            typ = num("I")
            tensors.append((num("Q"), name, shape, typ))
        start = (offset + alignment - 1) // alignment * alignment
    tensors.sort()
    if not tensors and (meta.get("split.count") or 1) < 2:
        raise ValueError("Invalid header")  # only the first shard of a set may carry nothing but metadata
    if tensors and tensors[0][0] != 0:
        raise ValueError("Unexpected first tensor offset")
    groups = {"shared": 0, "experts": 0, "ngram": 0}
    arch = meta.get("general.architecture", first["arch"] if first else None)
    if arch is not None and (not isinstance(arch, str) or not arch.isprintable()):
        raise ValueError("Invalid GGUF architecture")

    def number(field):
        v = meta.get(f"{arch}.{field}")
        if v is not None and (not isinstance(v, int) or not 0 <= v <= 2**31):
            raise ValueError("Invalid GGUF scalar metadata")
        return v

    experts = number("expert_count")
    used = number("expert_used_count")
    # Split GGUF writers normally only include geometry in shard zero.
    # Never infer expert geometry from the name of a file or from another model.
    if first:
        if (arch != first["arch"] or experts not in (None, first["experts_per_layer"])
                or used not in (None, first["active_per_layer"])):
            raise ValueError("Conflicting GGUF expert metadata")
        experts, used = first["experts_per_layer"], first["active_per_layer"]
    if used and experts and used > experts:
        raise ValueError("Invalid GGUF expert count")
    exp_tensors = 0
    per_layer = {}
    routed = {}  # layer -> [bytes, bytes of one expert]. Pruned files keep another count in some layers
    lookup_rows = 0
    for i, (offset, name, shape, typ) in enumerate(tensors):
        end = tensors[i + 1][0] if i + 1 < n else size - start
        if not 0 <= offset < end <= size - start:
            raise ValueError("Invalid declared size or offsets")
        block = re.match(r"blk\.(\d+)\..*_exps\.weight$", name)
        if block and (kept := shape[-1]) > 1:
            row = routed.setdefault(int(block[1]), [0, 0])
            row[0] += end - offset
            row[1] += (end - offset) // kept
        if name == "per_layer_token_embd.weight":
            group = "ngram"
            if len(shape) == 2:
                lookup_rows += shape[-1]
        elif "_exps." in name and experts and shape[-1] == experts:
            group = "experts"
            if expert_spans is not None:
                expert_spans.append((path, start + offset, start + end))
            exp_tensors += 1
            if layer := re.match(r"blk\.(\d+)\.", name):
                key = int(layer[1])
                if expert_layers is not None:
                    expert_layers.append((key, start + offset, start + end))
                per_layer[key] = per_layer.get(key, 0) + end - offset
        else:
            group = "shared"
        groups[group] += end - offset
    active_bytes = None
    if arch in STREAMED and number("block_count") and used and experts:
        layers = number("block_count") - (number("nextn_predict_layers") or 0)
        if not 0 < layers <= 4096 or used > experts:
            raise ValueError("Invalid GGUF expert layout")
        if all(i in per_layer for i in range(layers)):
            active_bytes = sum(per_layer[i] for i in range(layers)) * used // experts
    return dict(
        arch=arch,
        kind=meta.get("general.type"),
        size=size,
        tensors=n,
        data_start=start,
        split=meta.get("split.no"),
        split_count=meta.get("split.count"),
        total_tensors=meta.get("split.tensors.count"),
        experts_per_layer=experts,
        active_per_layer=used,
        expert_tensors=exp_tensors,
        expert_layers=per_layer,
        routed_layers=routed,
        block_count=number("block_count"),
        draft_layers=number("nextn_predict_layers") or 0,
        draft_block=any(".nextn." in name for _, name, _, _ in tensors),
        lookup_rows=lookup_rows,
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
    return inspect_indexes(paths, expert_spans=expert_spans), paths


def inspect_indexes(paths, *, full_sizes=None, expert_spans=None):
    """Inspect ordered shards or isolated header captures. Never load a partial model."""
    if not 1 <= len(paths) <= 128 or (full_sizes is not None and len(paths) != len(full_sizes)):
        raise ValueError("Invalid GGUF shard count")
    if full_sizes is not None and expert_spans is not None:
        raise ValueError("Header captures cannot be used for I/O probes")
    rows = []
    for i, path in enumerate(paths):
        size = None if full_sizes is None else full_sizes[i]
        if full_sizes is not None and (
            not isinstance(size, int) or isinstance(size, bool) or size < path.stat().st_size
        ):
            raise ValueError("Invalid declared GGUF size")
        rows.append(index(path, size, expert_spans=expert_spans, first=rows[0] if rows else None))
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
    arch = rows[0]["arch"]
    count, used, layers = (rows[0][k] for k in ("experts_per_layer", "active_per_layer", "block_count"))
    active = None
    deepseek_lite = (arch == "deepseek2" and len(rows) == 1 and (layers, count, used) == (27, 64, 6)
                     and rows[0]["expert_tensors"] == 78 and set(rows[0]["expert_layers"]) == set(range(1, 27)))
    if (arch in {"deepseek41", *STREAMED} or deepseek_lite) and count and used and layers:
        stop = layers - rows[0]["draft_layers"]
        if not 0 < stop <= 4096:
            raise ValueError("Invalid GGUF block count")
        expected = range(int(deepseek_lite), stop)
        present = {i for row in rows for i in row["expert_layers"]}
        if present.issuperset(expected):
            active = sum(row["expert_layers"].get(i, 0) for row in rows for i in expected) * used // count
    routed = [(i, *pair) for row in rows for i, pair in row["routed_layers"].items()]
    return dict(
        architecture=rows[0]["arch"],
        routed_bytes=sum(total for _, total, _ in routed),
        routed_bytes_per_token=sum(one for i, _, one in routed if i < (layers or 0) - rows[0]["draft_layers"]) * (used or 0),
        index_only=any(row["index_only"] for row in rows),
        lookup_rows=sum(row["lookup_rows"] for row in rows),
        expert_tensors=sum(row["expert_tensors"] for row in rows),
        shards=len(paths),
        model_bytes=sum(r["size"] for r in rows),
        index_bytes=sum(r["data_start"] for r in rows),
        tensor_bytes=spans,
        ngram_order=rows[0]["ngram_order"],
        expert_bytes_per_token_no_cache=active,
        context_declared=rows[0]["context"],
        expert_count=rows[0]["experts_per_layer"],
        # Different layer byte widths cannot share one homogeneous slot bank.
        # Equal widths may still have different types, so this is a lower bound.
        expert_bank_bytes_per_route=(
            sum(width // count for width in set(rows[0]["expert_layers"].values()))
            if deepseek_lite else None
        ),
        experts_used=rows[0]["active_per_layer"],
        draft_layers=rows[0]["draft_layers"],
        # Some converted files still announce the drafting block but do not contain it. The worker aborts then.
        draft_missing=bool(rows[0]["draft_layers"]) and not any(row["draft_block"] for row in rows),
        supports_ssd=bool(full_sizes is None and (deepseek_lite or
                          (arch == "qwen4exp" and spans["ngram"] and spans["experts"]) or
                          (arch in STREAMED - {"qwen4exp"} and active))),
    )


def lite_admission(info, ubatch=LITE_UBATCH):
    """Plan for a cold microbatch as well as Metal allocations on shared memory."""
    import math

    # Approximate unique routes if each token chose independently. This is
    # an admission margin, not an assertion about physical residency or I/O.
    missed = 1 - info["experts_used"] / info["expert_count"]
    cold = math.ceil(info["tensor_bytes"]["experts"] * (1 - missed**ubatch) / (1 << 20))
    return dict(ubatch=ubatch, cold_experts_mib=cold,
                admission_mib=info["estimate"]["metal_mib"] + 1024 + cold)


def predictive_admission(info):
    """Evaluate prompt blocks in one layer-by-layer pass over file-backed weights.

    A token-by-token prompt sends every route through the small device banks and
    rereads evicted experts. A wide block leaves the banks to generation. Its
    mapped weights are clean pages, so the admission margin stays the one for
    a single-token bank or bounded pair.
    """
    row_bytes = info.get("expert_bank_bytes_per_route") or 0
    minimum = LEARNING_UBATCH * info["experts_used"] * row_bytes
    small = minimum > (info["expert_cache_mib"] << 20)
    chosen = lite_admission(info, 1 if small else LEARNING_UBATCH)
    return dict(chosen, ubatch=PASS_UBATCH, two_token_min_bytes=minimum,
                decode_banks="single_token" if small else "bounded_pair", policy="layer_pass")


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
    # Some models carry a small block that guesses the next tokens. The model then checks
    # the guesses together, so wrong ones cost time but never change the text.
    info["draft_tokens"] = draft_tokens(info, help_text)
    info["copy_tokens"] = copy_tokens(info, help_text)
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
            if info["architecture"] == "qwen3next":
                # 2 GiB was not faster than 1 GiB with an 80B model, but pushed other programs out of memory.
                cache_cap = min(cache_cap or 1024, 1024)
            info["adaptive_cache"] = choose(mac_resource_snapshot(sample_swap=True), probe, cache_cap)
            cache_mib = info["adaptive_cache"]["selected_mib"]
        else:
            cache_mib = 128  # return the same explicit runtime diagnostic below
    if cache_mib not in (0, 128, 256, 512, 1024, 2048, 3072, 4096, 5120, 6144):
        raise ValueError("Choose auto, 0, 128, 256, 512, 1024, 2048, 3072, 4096, 5120 or 6144 MiB for the expert cache")
    info["expert_cache_mib"] = cache_mib
    if available and cache_mib:
        from .io_governor import profile
        probe = info.get("adaptive_cache", {}).get("probe", {})
        info["storage_profile"] = profile(paths[0], probe, cache_mib)
    from .expert_cache import admitted, room_mib
    error = None
    if not available:
        error = "SSD mode needs supported Qwen4, Qwen3-Next or DeepSeek V2 Lite weights and a compatible llama-server."
    elif info["architecture"] == "deepseek2" and not cache_mib:
        error = "DeepSeek V2 Lite needs a bounded --moe-cache-mib expert cache."
    elif cache_mib and not info["runtime_flags"]["--moe-cache-mib"]:
        error = "The selected llama-server lacks --moe-cache-mib."
    else:
        try:
            extra = () if info["architecture"] == "qwen4exp" else (info["architecture"],)
            info["estimate"] = fit_estimate(Path(binary), paths[0], context, cache_mib, *extra)
            info["read_block"] = read_block(info, context) if cache_mib else READ_BLOCK
            drafting = WIDE_MIB * (info["read_block"] > READ_BLOCK) + (DRAFT_MIB * bool(info["draft_tokens"]) + COPYING.get(info["architecture"], 0) * bool(info["copy_tokens"])) if cache_mib else 0
            info["estimate"]["metal_mib"] += drafting
            while True:
                if info["architecture"] == "deepseek2":
                    info["prefill_policy"] = lite_admission(info)
                    info["predictive_prefill"] = predictive_admission(info)
                row = info.get("adaptive_cache")
                if row and "room_mib" not in row:
                    row["room_mib"] = room_mib()
                # A start locks this much within seconds. Beyond the room, macOS has to swap other programs out.
                fits = not row or row["room_mib"] is None or info["estimate"]["metal_mib"] <= row["room_mib"]
                if not row or cache_mib <= 128 or fits and admitted(info, row["host_mib"], row["free_percent"]):
                    break
                if not fits and "real_room" not in row["reasons"]:
                    row["reasons"].append("real_room")
                # A large bank must not make the memory gate wait for room a smaller one has.
                cache_mib //= 2
                row.update(selected_mib=cache_mib, ceiling_mib=cache_mib)
                if fits and "admission" not in row["reasons"]:
                    row["reasons"].append("admission")
                info["expert_cache_mib"] = cache_mib
                info["storage_profile"] = profile(paths[0], row["probe"], cache_mib)
                info["estimate"] = fit_estimate(Path(binary), paths[0], context, cache_mib, *extra)
                info["estimate"]["metal_mib"] += drafting
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            error = str(exc)[:250]
    if error:
        info["unavailable_reason"] = error
    info["ssd_profile_available"] = not error
    info["measurement"] = "GGUF byte spans and runtime estimates. No generation or measured RAM usage."
    if "adaptive_cache" in info:
        info["measurement"] += " Read latency is a short file sample, not decoding throughput."
    return info


# Measured growth of the worker in MiB for blocks of 65 tokens.
COPYING = {"qwen4exp": 192, "qwen3next": 576}
DRAFT_TOKENS = 2
COPY_TOKENS = 64  # a corrected function repeats most of the old one, which is in the prompt
COPY_MATCH = 12  # equal tokens that start a copy. With 6, similar CSS rules caused wrong copies and new text was 15% slower
READ_BLOCK = 512
WIDE_BLOCK = 2048  # reads a long prompt 1.5 (2-bit) to 1.8 (4-bit) times as fast as 512, because every expert is loaded once per block
WIDE_MIB = 160  # measured growth of the worker with the larger block
WIDE_ROUTE = 700_000_000  # expert bytes per token. Measured with the 2-bit (291 MB) and the 4-bit model (630 MB)
DRAFT_MIB = 192  # KV cache and buffers of the drafting block. The fit tool does not count them


def read_block(info, context):
    """How many prompt tokens a streamed model reads in one pass."""
    small = 0 < info.get("routed_bytes_per_token", 0) <= WIDE_ROUTE
    return WIDE_BLOCK if info["architecture"] == "qwen4exp" and small and context >= WIDE_BLOCK * 2 else READ_BLOCK


def draft_tokens(info, help_text):
    """How many tokens the built-in drafting block may guess. 0 turns it off."""
    import os
    if not info.get("draft_layers") or info.get("draft_missing") or info["architecture"] != "qwen4exp" or not all(
            s in help_text for s in ("draft-mtp", "--spec-draft-n-max", "--spec-draft-n-ubatch")):
        return 0
    wanted = os.getenv("MODAI_SSD_DRAFTS", str(DRAFT_TOKENS))
    if wanted not in ("0", "1", "2", "3", "4"):
        raise ValueError("MODAI_SSD_DRAFTS must be 0 to 4")
    return int(wanted)


def copy_tokens(info, help_text):
    """How many tokens may be copied from the text so far and checked in one pass. 0 turns it off."""
    import os
    if info["architecture"] not in COPYING or not all(
            s in help_text for s in ("ngram-simple", "--spec-ngram-simple-size-n", "--spec-ngram-simple-size-m")):
        return 0
    wanted = os.getenv("MODAI_SSD_COPY", str(COPY_TOKENS))
    if wanted not in ("0", "8", "16", "32", "48", "64"):
        raise ValueError("MODAI_SSD_COPY must be 0, 8, 16, 32, 48 or 64")
    return int(wanted)


def draft_flags(count, copy=0):
    """Copies come first, the model's own drafting block fills in where nothing repeats."""
    kinds = ["ngram-simple"] * bool(copy) + ["draft-mtp"] * bool(count)
    if not kinds:
        return ()
    return ("--spec-type", ",".join(kinds),
            *(("--spec-draft-n-max", str(count), "--spec-draft-n-ubatch", "32",
               "--spec-draft-type-k", "q8_0", "--spec-draft-type-v", "q8_0") if count else ()),
            *(("--spec-ngram-simple-size-n", str(COPY_MATCH), "--spec-ngram-simple-size-m", str(copy)) if copy else ()))


MMAP_FLAGS = (
    "--load-mode",
    "mmap",
    "--lazy-mode",
    "on",
)
ATTENTION_FLAGS = (
    "--flash-attn",
    "on",
    "--cache-type-k",
    "q8_0",
    "--cache-type-v",
    "q8_0",
)
SSD_FLAGS = (*MMAP_FLAGS, "-ot", "per_layer_token_embd=CPU", *ATTENTION_FLAGS)


def ssd_flags(cache_mib, architecture="qwen4exp"):
    # DeepSeek V2 Lite has no PLE table. Verify Q8 attention support with the fit tool.
    flags = SSD_FLAGS if architecture == "qwen4exp" else (*MMAP_FLAGS, *ATTENTION_FLAGS)
    if cache_mib:
        return (
            *flags,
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
    return flags


def fit_estimate(server, first, context, cache_mib, architecture="qwen4exp"):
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
        "32" if architecture == "deepseek2" else "192",
        "-ub",
        str(LITE_UBATCH) if architecture == "deepseek2" else "128",
        "-t",
        "1" if architecture == "deepseek2" else "2",
        "-tb",
        "1" if architecture == "deepseek2" else "2",
        "--no-repack",
        *ssd_flags(cache_mib, architecture),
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
        json.dumps([base_key, (*ssd_flags(info["expert_cache_mib"], info["architecture"]),
                               *draft_flags(info["draft_tokens"], info["copy_tokens"])), signatures]).encode()
    ).hexdigest()
    return info, key
