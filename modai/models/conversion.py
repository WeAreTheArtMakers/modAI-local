"""Read-only audit of the pinned Strata Compact v3 conversion, run by the control Python."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import time

STRATA = "8719b8a8062958b26345759020c6f72317ef1a1acd83df2387ca032cf226cbf7"
PLE = "2d98fe1c307fa80497dfc5e10ac47afddee0154a210f420431fe51831cda2c60"
READER = "865e77a4ba87ec00ad95aac9747b42ff8b4400d337f6bab50eabc611106a2dcd"
TOKENIZER = "acfb8b5f1aefe5b6705cb33f4bd82e0525efcd6c26658f26a15397696983262e"
TEMPLATE = "33d8fe1cbc49b3320af4afe54b00b9cb14dbf26745e2284fa601bbf46eb958e0"


def require(ok, label):
    if not ok:
        raise ValueError(f"Conversion check failed at {label}")


def digest(path, expected=None):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1 << 20):
            h.update(block)
    value = h.hexdigest()
    if expected:
        require(value == expected, path.name)
    return value


def check_tokenizer(hf, pack):
    src = hf / "tokenizer-compat"
    digest(src / "tokenizer.json", TOKENIZER)
    digest(src / "chat_template.jinja", TEMPLATE)
    tokenizer = json.loads((src / "tokenizer.json").read_bytes())
    vocab = json.loads((pack / "vocab.json").read_bytes())
    meta = json.loads((pack / "tokenizer.json").read_bytes())
    require(len(vocab) == 248320 and set(vocab.values()) == set(range(248320)), "vocabulary")
    require(all(vocab.get(t) == i for t, i in tokenizer["model"]["vocab"].items()), "token mapping")
    require(all(vocab.get(t["content"]) == t["id"] for t in tokenizer["added_tokens"]), "special tokens")
    merges = (pack / "merges.txt").read_text().splitlines()
    require(merges == tokenizer["model"]["merges"], "merge order")
    require((src / "chat_template.jinja").read_text() == (pack / "chat_template.jinja").read_text(), "chat template")
    generation = json.loads((hf / "generation_config.json").read_bytes())
    require(meta["pre"] == "qwen4" and not meta["add_bos_token"] and meta["vocab_size"] == len(vocab)
            and meta["special_ids"]["tokenizer.ggml.eos_token_id"] == 248046
            and set(generation["eos_token_id"]) == {248044, 248046}, "chat stops")
    return dict(vocabulary=len(vocab), merges=len(merges), added_tokens=len(tokenizer["added_tokens"]),
                normalized_template_match=True)


def check_experts(entries, span):
    require(len(entries) == 40 * 256, "expert count")
    extents = []
    for index, (expert, gu, down, _, _, start, size, split, *_) in enumerate(entries):
        require(expert == index % 256 and gu in range(9) and down in range(9)
                and 0 <= start <= span - size and 0 < split < size, f"expert {index}")
        extents.append((start, start + size))
    extents.sort()
    require(all(a[1] <= b[0] for a, b in zip(extents, extents[1:])), "overlapping experts")
    return len(entries)


def audit(control, trunk, ple, rebuilt=None):
    start = time.monotonic()
    source = ple.parent / "Qwen4-35B-A3B-Compact.strata"
    hf = ple.parent / "hf"
    pack = trunk.parent / "pack/tokenizer"
    paths = [trunk, ple, source, *sorted(pack.glob("*"))]

    def stamp():
        return [(s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns) for s in map(Path.stat, paths)]

    before = stamp()
    digest(control / "tools/qwen4_strata_reader.py", READER)
    tok = check_tokenizer(hf, pack)
    hashes = dict(strata=digest(source, STRATA), ple=digest(ple, PLE), gguf=digest(trunk))
    if rebuilt is not None:
        require(not rebuilt.samefile(trunk) and digest(rebuilt) == hashes["gguf"], "independent rebuild")
    sys.path[:0] = [str(control / "tools"), str(control / "third_party/strata-gguf-py")]
    import gguf
    import numpy as np
    import qwen4_strata_reader as q4
    from qwen4_gguf_meta import ple_keys
    model = q4.Strata(str(source))
    experts = check_experts(model.dir, model.sec[4][1])
    reader = gguf.GGUFReader(str(trunk))
    tensors = {t.name: t for t in reader.tensors}
    require(len(tensors) == len(reader.tensors) == 1021, "tensor inventory")
    require(reader.fields["qwen4exp.strata_experts"].contents() == str(source), "expert source")
    for name, array in ple_keys(str(ple), gguf).items():
        require(list(reader.fields["qwen4exp.ple." + name].contents()) == list(array), "PLE " + name)
    require(list(reader.fields["qwen4exp.ple.layers"].contents()) == [1], "PLE layer")
    totals = {}
    checked = set()

    def compare(name, values, indices=None):
        tensor = tensors[name]
        kind = tensor.tensor_type
        data = tensor.data if indices is None else tensor.data[indices]
        values = np.ascontiguousarray(values, dtype=np.float32)
        expected = gguf.quants.quantize(values, kind) if kind.name != "F32" else values
        require(data.shape == expected.shape and data.tobytes() == expected.tobytes(), name)
        decoded = gguf.quants.dequantize(data, kind) if kind.name != "F32" else data
        require(np.isfinite(decoded).all(), "nonfinite " + name)
        delta = decoded.astype(np.float64) - values
        stats = totals.setdefault(kind.name, dict(elements=0, squared_error=0., signal=0., max_abs=0.))
        stats["squared_error"] += float(np.sum(delta * delta))
        stats["signal"] += float(np.sum(values.astype(np.float64) ** 2))
        stats["elements"] += values.size
        stats["max_abs"] = max(stats["max_abs"], float(np.max(np.abs(delta))))
        checked.add(name)
        return decoded

    # Fixed activations exercise every router, independent of the private generation.
    signal = np.random.default_rng(624).standard_normal((8, 2048), dtype=np.float32)
    lm = "model.language_model."
    routes = 0
    indices = [0, 1, 31, 511, 512, 1023, 32767, 65536, 124160, 248043, 248046, 248319]
    for dest, key in (("token_embd.weight", lm + "embed_tokens.weight"), ("output.weight", "lm_head.weight")):
        compare(dest, q4.fwht128_cols(model.get_rows(key, indices)), indices)
    for layer in range(40):
        base = f"blk.{layer}."
        src = f"{lm}layers.{layer}."
        router = model.get(src + "mlp.gate.weight")
        out = compare(base + "ffn_gate_inp.weight", router)
        def rank(weights):
            return np.argsort(-(signal @ weights.T), axis=1, kind="stable")[:, :8]
        require(np.array_equal(rank(router), rank(out)), f"router {layer}")
        routes += len(signal)
        compare(base + "hc_attn_norm.weight", 1. + model.get(src + "attn_hyper_connection.hc_norm.weight"))
        if layer % 4 == 3:
            compare(base + "attn_q_norm.weight", 1. + model.get(src + "self_attn.q_norm.weight"))
            key, dest = "self_attn.q_proj.weight", "attn_q.weight"
        else:
            # Reassemble the 16 interleaved pairs into the two tiled heads.
            bias = model.get(src + "linear_attn.dt_bias").reshape(16, 2).T.reshape(-1)
            compare(base + "ssm_dt.bias", bias)
            key, dest = "linear_attn.in_proj_qkv.weight", "attn_qkv.weight"
        rows = [0, 255, 1023, 2047, 4095, 4096, 4224, 6144, 8191]
        origin = rows if layer % 4 == 3 else [
            i if i < 4096 else 4096 + (2 * ((i - 4096) // 128 % 16) + (i - 4096) // 2048) * 128 + i % 128
            for i in rows]
        compare(base + dest, q4.fwht128_cols(model.get_rows(src + key, origin)), rows)
    for kind in ("key", "value"):
        name = lm + "layers.1.ple." + kind + "_proj.weight"
        ids = [0, 1, model.tensors[name]["shape"][0] - 1]
        compare("blk.1.ple_" + kind + ".weight", q4.fwht128_cols(model.get_rows(name, ids)), ids)
    for stats in totals.values():
        stats["relative_l2"] = (stats.pop("squared_error") / stats.pop("signal")) ** .5
    require(before == stamp(), "asset changed while checking")
    return dict(passed=True, hashes=hashes, rebuild_compared=rebuilt is not None, tokenizer=tok,
                experts=experts, layers=40, router_trials=routes, tensors=len(tensors),
                compared_tensors=len(checked), quantization=totals, seconds=round(time.monotonic()-start, 3))


if __name__ == "__main__":
    for key in ("Q4S_MANIFEST", "Q4S_DENSE", "Q4S_ROT", "Q4S_Q8"):
        os.environ.pop(key, None)
    print(json.dumps(audit(*map(Path, sys.argv[1:]))))
