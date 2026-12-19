"""Acceptance checks for the local, read-only integrity utility."""

from pathlib import Path
from hashlib import sha256
import subprocess
import sys
import tempfile


def main():
    script = Path(__file__).resolve().with_name("dosya_kontrol.py")
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        empty = folder / "bos.bin"
        empty.write_bytes(b"")
        file = folder / "ölçüm 01.bin"
        file.write_bytes(bytes(range(256)) * 1025 + b"\x00")
        link = folder / "link"
        link.symlink_to(file)
        reference = sha256(file.read_bytes()).hexdigest()

        def verify(name, args, code, expected=None):
            before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
            res = subprocess.run(
                [sys.executable, "-I", "-B", str(script), *map(str, args)],
                cwd=folder,
                capture_output=True,
                timeout=5,
                text=True,
                env={"HOME": tmp, "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
            )
            after = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
            ok = (
                res.returncode == code
                and before == after
                and "Traceback" not in res.stderr
            )
            ok = ok and (
                res.stdout.strip() == expected
                if expected is not None
                else bool((res.stderr + res.stdout).strip())
            )
            results.append((name, ok))
            print(
                "OK" if ok else "FAIL",
                name,
                "" if ok else (res.returncode, res.stdout[:120], res.stderr[:90]),
            )

        verify("binary, Unicode filename, several blocks", [file], 0, reference)
        verify("empty file", [empty], 0, sha256(b"").hexdigest())
        verify("known match", [file, reference], 0, "DOGRU")
        verify("normalization", [file, " " + reference.upper() + "  "], 0, "DOGRU")
        verify("mismatch", [empty, reference], 1, "FARKLI")
        for desc, args in [
            ("missing", ["missing.bin"]),
            ("missing argument", []),
            ("directory", [folder]),
            ("symlink", [link]),
            ("short digest", [file, "e9"]),
            ("invalid digest", [file, "x" * 64]),
            ("empty digest", [file, ""]),
            ("extra args", [empty, reference, "x"]),
        ]:
            verify(desc, args, 2)
        file.write_bytes(file.read_bytes() + b"!")
        verify("one byte changed", [file, reference], 1, "FARKLI")
    print(f"{sum(ok for _,ok in results)}/{len(results)}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
