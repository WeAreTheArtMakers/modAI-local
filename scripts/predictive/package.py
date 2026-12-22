"""Pack a built worker for a release. package.py BUILT_FOLDER OUTPUT_FOLDER RELEASE_TAG"""
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent


def pack(folder, out, tag, version="645", macos=14):
    """Same input files give the same archive. Links stay links inside the folder."""
    name = f"modai-ssd-worker-{version}-arm64.tar.gz"
    out.mkdir(parents=True, exist_ok=True)

    def plain(item):
        item.uid = item.gid = item.mtime = 0
        item.uname = item.gname = ""
        return item
    with (out / name).open("wb") as raw, gzip.GzipFile("", "wb", 9, raw, 0) as zipped, \
            tarfile.open(fileobj=zipped, mode="w") as archive:
        for path in sorted(folder.iterdir()):
            archive.add(path, path.name, filter=plain)
    data = (out / name).read_bytes()
    info = dict(version=version, macos=macos, size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                url=f"https://github.com/WeAreTheArtMakers/modAI-local/releases/download/{tag}/{name}")
    (HERE / "worker.json").write_text(json.dumps(info, indent=1) + "\n")
    print(name, info["size"], info["sha256"])


if __name__ == "__main__":
    pack(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
