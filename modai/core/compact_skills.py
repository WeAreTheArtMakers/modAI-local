"""Read only verified, local operation identifiers, never execute a stored program."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import shutil
import sys

from .compact_program import MENUS, render


def sha(data):
    return hashlib.sha256(data).hexdigest()


def environment(project_key, language=".applescript"):
    # project_key covers the base commit (including dependency manifests),
    # protected tests, writer identity and language. Also bind the compiler
    # and lowering implementation to avoid inheriting stale successes.
    compiler = {".applescript": "/usr/bin/osacompile", ".swift": shutil.which("swiftc"),
                ".py": sys.executable}[language]
    if compiler:
        # History inspection can run on hosts without the target toolchain.
        # A missing compiler must never match a measured compiler identity.
        try:
            path = Path(compiler).resolve()
            info = path.stat()
            compiler = (str(path), info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        except (FileNotFoundError, PermissionError):
            compiler = None
    files = ["compact_program.py"] + ([] if language == ".applescript" else ["compact_cli.py"])
    lowering = [sha(Path(__file__).with_name(name).read_bytes()) for name in files]
    return sha(json.dumps([project_key, platform.system(), platform.release(), platform.machine(),
                           platform.mac_ver()[0], sys.version, language, compiler, lowering]).encode())


def verified_skills(current, scope, language=".applescript"):
    counts = Counter()
    paths = sorted(current.parent.glob("*/state.json"), reverse=True)
    for path in [p for p in paths if p.parent != current][:64]:
        try:
            if (path.parent.is_symlink() or path.is_symlink() or not path.is_file()
                    or path.stat().st_size > 2 << 20):
                continue
            state = json.loads(path.read_bytes())
            delivery, evidence = state["delivery"], state["compact_experience"]
            patch = path.parent / "changes.patch"
            if (state["status"] != "completed" or delivery["verdict"] != "PASS" or state.get("compact_writer")
                    or evidence["learn"] is not True or state["patch"] != str(patch)
                    or patch.is_symlink() or not patch.is_file() or patch.stat().st_size > 65536):
                continue
            data = patch.read_bytes()
            if sha(data) != delivery["sha256"]:
                continue
            added = b"".join(line[1:] for line in data.splitlines(keepends=True)
                             if line.startswith(b"+") and not line.startswith(b"+++ "))
            for trial in evidence["trials"][:3]:
                if (trial["strategy"] != "synthesis" or trial["result"] != "passed"
                        or trial["environment"] != scope):
                    continue
                ops = trial["operations"]
                if (not isinstance(ops, list) or len(ops) != len(MENUS) or render(ops, language).encode() != added
                        or sha(added) != trial["digest"]):
                    continue
                counts.update(enumerate(ops))
                break
        except (KeyError, ValueError, TypeError, OSError, RecursionError):
            continue
    return counts
