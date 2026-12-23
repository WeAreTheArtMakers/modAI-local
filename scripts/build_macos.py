"""Build a reproducible macOS installer from tracked MODAI runtime files."""
from pathlib import Path
import argparse
import hashlib
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging/macos"


def build(out):
    source = (ROOT / "modai/__init__.py").read_text(encoding="utf-8")
    version = re.search(r'^__version__ = "(\d+\.\d+\.\d+)"$', source, re.M)[1]
    out.mkdir(parents=True, exist_ok=True)
    archive = out / "modai-macos.zip"
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    selected = [p for p in paths if p and (
        ("/" not in p and p.endswith(".py")) or p.startswith(("modai/", "prompts/", "resources/", "tools/", "scripts/predictive/"))
        or p in {"run.sh", "config.example.json", "THIRD_PARTY_NOTICES.md", "COPYRIGHT", "LICENSE", "Modelfile",
                 "scripts/benchmark_cloud.py"})]
    files = {"app/" + p: (ROOT / p).read_bytes() for p in selected}
    files["app/requirements.lock"] = (PACKAGING / "requirements.lock").read_bytes()
    files["Install MODAI.command"] = (PACKAGING / "Install.command").read_text().replace("@VERSION@", version).encode()
    files["FILES.sha256"] = "".join(f"{hashlib.sha256(data).hexdigest()}  {p}\n"
                                     for p, data in sorted(files.items())).encode()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for p, data in sorted(files.items()):
            entry = zipfile.ZipInfo("MODAI/" + p, (2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100755 if p in ("app/run.sh", "Install MODAI.command") else 0o100644) << 16
            package.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
    bootstrap = out / "install.sh"
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    bootstrap.write_text((PACKAGING / "install.sh").read_text().replace("@VERSION@", version)
                         .replace("@SHA256@", digest), encoding="utf-8")
    bootstrap.chmod(0o755)
    (out / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in (archive, bootstrap)))
    print(f"v{version} · {len(files)} files · {digest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    build(parser.parse_args().out)
