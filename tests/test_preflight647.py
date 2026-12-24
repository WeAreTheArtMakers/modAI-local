"""Judge a model from its headers, without downloading it."""
import io
import json
import struct

import pytest

from modai.models import preflight as f
from modai.ssd_cli import main

GB = f.GB


def gguf(meta, tensors, pad=0):
    """A header. tensors: (name, shape, bytes). Returns the header and the declared file size."""
    text = lambda s: struct.pack("<Q", len(s)) + s.encode()
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(meta) + 1)
    for key, value in meta.items():
        out += text(key) + (struct.pack("<I", 8) + text(value) if isinstance(value, str) else struct.pack("<II", 4, value))
    out += text("tokenizer.x") + struct.pack("<I", 8) + text("x" * pad)
    offset = 0
    for name, shape, size in tensors:
        out += text(name) + struct.pack("<I", len(shape)) + struct.pack(f"<{len(shape)}Q", *shape) + struct.pack("<IQ", 0, offset)
        offset += size
    out += b"\0" * (-len(out) % 32)
    return out, len(out) + offset


def model(arch, expert, shared, layers=4, used=2, kept=(8, 8, 4, 4), pad=0, extra=()):
    meta = {"general.architecture": arch, f"{arch}.block_count": layers, f"{arch}.expert_count": 8, f"{arch}.expert_used_count": used}
    return gguf(meta, [("token_embd.weight", (4, 4), shared),
                       *[(f"blk.{i}.ffn_up_exps.weight", (4, 4, kept[i], 1), expert * kept[i]) for i in range(layers)], *extra], pad)


class Reply(io.BytesIO):
    status = 206


def site(files, asked, status=206):
    def opener(request, timeout):
        asked.append((request.full_url, request.headers.get("Range")))
        if "/api/models/" in request.full_url:
            return Reply(json.dumps([dict(type="file", path=p, size=s) for p, (_, s) in files.items()]).encode())
        body = files[request.full_url.split("/resolve/main/")[1]][0]
        last = int(request.headers["Range"].split("-")[1])
        reply = Reply(body[:last + 1])
        reply.status = status
        return reply
    return opener


def english(turkish, text):
    return text


def test_pruned_layers_and_a_long_header(capsys):
    # 4 layers, 2 experts each, 100 MB per expert = 800 MB. Pruning makes the file smaller, not the reads.
    asked = []
    files = {"big.gguf": model("deepseek4", 100 * 10**6, 9 * GB, pad=5 << 20), "mmproj-big.gguf": (b"", GB)}
    assert f.report("some/model", "", english, opener=site(files, asked), ram=16 * GB, free=100 * GB) == 1
    text = capsys.readouterr().out
    assert "NOT SUITABLE" in text and "Up to 800 MB" in text and "9.0 GB always stay" in text
    assert "does not support this architecture: deepseek4" in text and "mmproj-big.gguf" in text
    assert [r for _, r in asked[1:]] == ["bytes=0-4194303", "bytes=0-16777215"]


def test_verdicts():
    def info(routed=310, stays=3, size=24, arch="qwen4exp"):
        return dict(architecture=arch, model_bytes=size * GB, routed_bytes=(size - stays) * GB, tensor_bytes=dict(ngram=0),
                    routed_bytes_per_token=routed * 10**6)
    ram = 17 * GB
    assert f.judge(info(), ram, 60 * GB)[0] == "yes"
    assert f.judge(info(routed=640), ram, 60 * GB)[0] == "slow"
    assert f.judge(info(routed=1800), ram, 60 * GB)[0] == "no"
    assert f.judge(info(stays=7), ram)[0] == "slow"
    assert f.judge(info(), ram, 40 * GB) == ("no", [("disk", 24 * GB, 40 * GB)])
    assert f.judge(info(size=8), ram)[1][0][0] == "fits"
    dense = dict(info(), routed_bytes=0, routed_bytes_per_token=0)
    assert f.judge(dense, ram)[1][0][0] == "dense"


def test_first_shard_with_only_metadata(capsys):
    meta = {"general.architecture": "qwen4exp", "qwen4exp.block_count": 1, "qwen4exp.expert_count": 8,
            "qwen4exp.expert_used_count": 2, "split.no": 0, "split.count": 2}
    files = {"q/m-00001-of-00002.gguf": gguf(meta, []),
             "q/m-00002-of-00002.gguf": gguf({"split.no": 1, "split.count": 2}, [
                 ("blk.0.ffn_up_exps.weight", (4, 4, 8), 20 * GB), ("output.weight", (4, 4), 2 * GB)])}
    assert f.report("https://huggingface.co/some/model", "", english, opener=site(files, []), ram=17 * GB, free=90 * GB) == 1
    assert "Up to 5000 MB" in capsys.readouterr().out
    del files["q/m-00002-of-00002.gguf"]
    with pytest.raises(ValueError, match="Parts are missing"):
        f.report("some/model", "", english, opener=site(files, []), ram=17 * GB, free=90 * GB)


def test_a_server_without_ranges_and_other_addresses(capsys):
    files = {"a.gguf": model("qwen4exp", 10**6, GB)}
    f.report("some/model", "", english, opener=site(files, [], status=200), ram=17 * GB, free=90 * GB)
    assert "does not send parts of a file" in capsys.readouterr().out
    with pytest.raises(ValueError, match="Unexpected address"):
        f.fetch("https://example.org/a.gguf", 10)


def test_command_rejects_a_wrong_name(tmp_path, capsys):
    assert main(["check", "not a model"], workspace=tmp_path, runs=tmp_path, run_main=None) == 1
    assert "owner/name" in capsys.readouterr().err


def test_expert_shapes_with_a_trailing_one_are_supported(tmp_path):
    from modai.models.gguf_info import inspect_model
    meta = {"general.architecture": "qwen4exp", "qwen4exp.block_count": 1, "qwen4exp.expert_count": 8, "qwen4exp.expert_used_count": 2}
    rows = []
    for tail in ((), (1,)):
        data, size = gguf(meta, [("per_layer_token_embd.weight", (4, 16, *tail), 256), ("blk.0.ffn_up_exps.weight", (4, 4, 8, *tail), 512)])
        path = tmp_path / f"m{len(tail)}.gguf"
        path.write_bytes(data + bytes(size - len(data)))
        info = inspect_model(path)[0]
        rows.append([info[k] for k in ("supports_ssd", "tensor_bytes", "expert_bytes_per_token_no_cache", "routed_bytes_per_token", "lookup_rows")])
    assert rows[0] == rows[1] and rows[0][0] is True and rows[0][2] == rows[0][3] == 128


def test_an_announced_drafting_block_must_be_in_the_file(tmp_path):
    from modai.models.gguf_info import draft_tokens, inspect_model
    flags = "draft-mtp --spec-draft-n-max --spec-draft-n-ubatch"
    meta = {"general.architecture": "qwen4exp", "qwen4exp.block_count": 2, "qwen4exp.expert_count": 8,
            "qwen4exp.expert_used_count": 2, "qwen4exp.nextn_predict_layers": 1}
    rows = [("per_layer_token_embd.weight", (4, 16), 256), ("blk.0.ffn_up_exps.weight", (4, 4, 8), 512)]
    for extra, wanted in (([], 0), ([("blk.1.nextn.eh_proj.weight", (4, 4), 64)], 2)):
        data, size = gguf(meta, rows + extra)
        path = tmp_path / f"m{wanted}.gguf"
        path.write_bytes(data + bytes(size - len(data)))
        info = inspect_model(path)[0]
        assert info["supports_ssd"] and draft_tokens(info, flags) == wanted
