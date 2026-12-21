"""Reproduce the pinned Flash layout analysis using ~11 MB of bounded HTTPS reads.

From the repository root run python -m scripts.lab.deepseek636.headers.
The local model library never makes these requests.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import urllib.request

from modai.models.gguf_info import inspect_indexes


REVISION = "4af51a45a574c17eff8f0565aa6d512eb5e05334"
ROOT = "https://huggingface.co/magnitudedev/DeepSeek-V4.1-Flash-1214-GGUF"
SIZES = (43180896256, 41759543296, 36203401216, 10510667776, 110595297280, 6530621440)


def fetch(url, size, length):
    request = urllib.request.Request(url, headers={"Range": f"bytes=0-{length - 1}"})
    with urllib.request.urlopen(request, timeout=45) as response:
        if (response.status != 206 or not response.url.startswith("https://")
                or response.headers.get("Content-Range") != f"bytes 0-{length - 1}/{size}"):
            raise ValueError("Server did not honor the bounded GGUF range")
        data = response.read(length + 1)
    if len(data) != length or not data.startswith(b"GGUF"):
        raise ValueError("Bad header range")
    return data


def main():
    with TemporaryDirectory() as tmp:
        paths = []
        for i, size in enumerate(SIZES, 1):
            name = f"DeepSeek-V4.1-Flash-1214-IQ2_XXS-{i:05d}-of-00006.gguf"
            path = Path(tmp) / (name + ".header")
            path.write_bytes(fetch(f"{ROOT}/resolve/{REVISION}/IQ2_XXS/{name}",
                                   size, (8 << 20) if i == 1 else (512 << 10)))
            paths.append(path)
        info = inspect_indexes(paths, full_sizes=SIZES)
        info.update(revision=REVISION, header_bytes=sum(p.stat().st_size for p in paths))
        print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
