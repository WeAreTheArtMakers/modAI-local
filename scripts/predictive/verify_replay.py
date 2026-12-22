"""Validate the local replay executable with small deterministic routing sequences."""

from pathlib import Path
import subprocess
import sys
import tempfile


def check(binary):
    binary = binary.resolve(strict=True)
    row = "MTR1 1 27 64 20 1 1 0 1024 2 4 6 8 10 12\n"
    hit = row.replace(" 1 1 0 1024", " 1 1 6 1024")
    reset = "MTR1 1 27 64 20 -1 0 0 1024\n"
    invalid = (
        "",
        row.replace(" 2 4", " 4 4"),
        row.replace(" 2 4", " -1 4"),
        row.replace(" 2 4", " 64 4"),
        row.replace("MTR1 1", "MTR1 9"),
        row.replace(" 27 64", " 27 0"),
        row.replace(" 27 64", " 0 64"),
        row.replace(" 27 64", " 9999999 64"),
        row.replace(" 20 1", " 20 27"),
        row.replace(" 20 1", " 20 -2"),
        row + row.replace(" 20 ", " 21 "),
        row + row.replace(" 1024 ", " 2 "),
        row + "strange",
        row * 8193,
    )
    with tempfile.TemporaryDirectory() as cwd:

        def run(data, mode="639"):
            return subprocess.run(
                [binary, mode],
                text=True,
                input=data,
                capture_output=True,
                timeout=10,
                env={"MODAI_MOE_PREDICT": "1"},
                cwd=cwd,
            )

        for bad in invalid:
            if run(bad).returncode != 2:
                raise RuntimeError("Expected invalid expert trace to be rejected")
        for mode in ("638", "639", "half", "double", "640", "640-half", "640-double", "641", "641-half", "641-double"):
            good = run(row + hit + reset + row, mode)
            if good.returncode or not good.stdout.startswith("4 18 6 6 0 "):
                raise RuntimeError("Expert slot order or reset mismatch")
        if run(row.replace(" 20 ", " 7 "), "half").returncode != 3:
            raise RuntimeError("Expected a batch larger than the cache to be rejected")
        if run(row, "unknown").returncode != 2:
            raise RuntimeError("Unknown policy accepted")
    print("26 native replay checks passed")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
