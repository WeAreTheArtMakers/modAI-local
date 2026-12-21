"""Read only verified, local operation identifiers, never execute a stored program."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import sys

from .compact_program import MENUS, render


def sha(data):
    return hashlib.sha256(data).hexdigest()


def environment(project_key):
    # project_key covers the base commit (including dependency manifests),
    # protected tests, writer identity and language. Also bind the compiler
    # and lowering implementation to avoid inheriting stale successes.
    compiler = Path("/usr/bin/osacompile")
    binary = sha(compiler.read_bytes()) if compiler.is_file() else None
    lowering = sha(Path(__file__).with_name("compact_program.py").read_bytes())
    return sha(json.dumps([project_key, platform.system(), platform.release(), platform.machine(),
                           platform.mac_ver()[0], sys.version, binary, lowering]).encode())


def verified_skills(current, scope):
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
                if (not isinstance(ops, list) or len(ops) != len(MENUS) or render(ops).encode() != added
                        or sha(added) != trial["digest"]):
                    continue
                counts.update(enumerate(ops))
                break
        except (KeyError, ValueError, TypeError, OSError, RecursionError):
            continue
    return counts
