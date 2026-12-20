"""Bound peak allocations in the Compact v3 macOS conversion for Strata v0.2.35.

Run with the official control Python from its control directory, using the
same arguments as tools/qwen4_strata_to_gguf.py. Never edits the installed tool.
"""
import hashlib
from pathlib import Path
import sys

EXPECTED = "a5ff7fec8544d11deff8f7a8f2308f248bd6bf55a25509639f694d7bd5644836"


def stream_rows(ns, source, dest, output):
    model, writer = ns["S"], ns["w"]
    gguf, np, reader = ns["gguf"], ns["np"], ns["q4s"]
    tensor = model.tensors[source]
    rows, width = tensor["shape"]
    if tensor["format"] != "S8_K" or width != 2048 or rows != 248320 or sys.byteorder != "little":
        raise ValueError("Unexpected Compact v3 vocabulary matrix")
    kind = gguf.GGMLQuantizationType.Q8_0 if output else gguf.GGMLQuantizationType.BF16
    encoded = model.raw(source).reshape(rows, width // 256 * reader.SB_BYTES["S8_K"])

    def convert(block):
        decoded = reader.decode_sk(block.reshape(-1), "S8_K", model.e8p).reshape(-1, width)
        data = ns["unrot"](decoded)
        if output:
            return np.ascontiguousarray(ns["quantize"](data, kind))
        return np.ascontiguousarray(ns["bf16"](data)).view(np.uint8).reshape(len(data), -1)

    # Compare first and last rows against the actual upstream single-call
    # decoder, transform and writer on small, self-contained submatrices.
    for start in (0, rows - 32):
        block = encoded[start:start+32]
        class Slice:
            tensors = {source: dict(tensor, shape=[len(block), width])}
            e8p = model.e8p

            def raw(self, name):
                return block.reshape(-1)
        values = ns["unrot"](reader.Strata.get(Slice(), source))
        reference = ns["quantize"](values, kind) if output else ns["bf16"](values)
        if convert(block).tobytes() != reference.tobytes():
            raise RuntimeError("Incompatible row transformation")

    expected = 0
    offset = writer.temp_file.tell()
    for start in range(0, rows, 512):
        chunk = convert(encoded[start:start+512])
        if start == 0:
            expected = rows * chunk.shape[1] * chunk.itemsize
            writer.add_tensor_info(dest, (rows, chunk.shape[1]), chunk.dtype, expected, raw_dtype=kind)
        chunk.tofile(writer.temp_file)
    if writer.temp_file.tell() - offset != expected:
        raise RuntimeError("Incomplete vocabulary tensor")
    writer.write_padding(writer.temp_file, expected)
    ns["n_t"] += 1
    print("Streamed", dest, expected, "bytes, checked boundary rows", flush=True)


def main():
    path = Path("tools/qwen4_strata_to_gguf.py").resolve()
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != EXPECTED:
        raise SystemExit("Unsupported Strata converter. No output written.")
    code = raw.decode("utf-8")
    changes = {
        'gguf.GGUFWriter(TMP_OUT, arch="qwen4exp")':
            'gguf.GGUFWriter(TMP_OUT, arch="qwen4exp", use_temp_file=True)',
        'keep = []': 'keep = type("Spool", (), {"append": lambda self, x: None})()',
        'put_bf16("token_embd.weight", unrot(S.get(LM + "embed_tokens.weight")))':
            'stream_rows(globals(), LM + "embed_tokens.weight", "token_embd.weight", False)',
        'put_mat("output.weight", unrot(S.get("lm_head.weight")), q8=True)':
            'stream_rows(globals(), "lm_head.weight", "output.weight", True)',
    }
    for old, new in changes.items():
        if code.count(old) != 1:
            raise SystemExit("Unexpected conversion path")
        code = code.replace(old, new)
    sys.path.insert(0, str(path.parent))
    sys.argv[0] = str(path)
    exec(compile(code, str(path), "exec"), {"__name__": "__main__", "__file__": str(path),
                                          "stream_rows": stream_rows})


if __name__ == "__main__":
    main()
