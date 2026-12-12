"""Container entry point, never run in a developer workspace."""

import json
import os
import shutil
import subprocess as sp
import sys
import tarfile
from pathlib import Path


def run(stage, tests):
    with tarfile.open("/tree.tgz") as archive:
        archive.extractall("tree", filter="data")
    (root,) = Path("tree").iterdir()
    os.chdir(root)
    if stage in ("broken", "candidate"):
        sp.run(["git", "apply", "--reverse", "/bug.diff"], check=True)
    if stage == "candidate":
        candidate = json.loads(sys.argv[3])
        path = Path(candidate["path"])
        if (
            path.resolve() != Path.cwd() / path
            or path.suffix != ".py"
            or ".." in path.parts
            or path.is_absolute()
        ):
            raise ValueError("Unsafe candidate")
        lines = path.read_text().splitlines(keepends=True)
        line = candidate["line"] - 1
        if lines[line].rstrip("\r\n") != candidate["before"]:
            raise ValueError("Candidate line mismatch")
        lines[line] = candidate["after"] + "\n"
        path.write_text("".join(lines))
    # Source from the upstream commit, native extensions from the lab wheels.
    for name, dest in (
        ("pandas", "pandas"),
        ("matplotlib", "lib/matplotlib"),
        ("spacy", "spacy"),
    ):
        wheel = Path("/usr/local/lib/python3.8/site-packages") / name
        if Path(dest).is_dir() and wheel.is_dir():
            for src in wheel.rglob("*.so"):
                target = Path(dest) / src.relative_to(wheel)
                target.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(src, target)
            if name == "matplotlib":
                shutil.copytree(
                    wheel / "mpl-data", Path(dest) / "mpl-data", dirs_exist_ok=True
                )
    os.environ.update(
        PYTHONPATH=".:lib:src:test",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MPLBACKEND="Agg",
    )
    os.execv(sys.executable, [sys.executable, "-B", "-m", *tests])


if __name__ == "__main__":
    run(sys.argv[1], json.loads(sys.argv[2]))
