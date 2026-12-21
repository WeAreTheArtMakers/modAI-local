"""Generate black-box CLI examples from a data contract outside the writer checkout."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import selectors
import subprocess as sp
import sys
import tempfile
import time
from typing import NamedTuple

from modai.security import sensitive_path


class Case(NamedTuple):
    name: str
    args: tuple[str, ...]
    exit: int
    output: str


def load_contract(root, name):
    path = root / name
    if (
        not re.fullmatch(r"[A-Za-z0-9_-]+\.json", name)
        or path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 16384
    ):
        raise ValueError("Supply a tracked top-level JSON contract")
    spec = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict):
        raise ValueError("Expected a CLI contract object")
    target = spec.get("target")
    if (
        not isinstance(target, str)
        or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,60}\.py", target)
        or sensitive_path(root / target, root)
        or target.lower().startswith("test")
        or target.endswith("_test.py")
        or target in ("conftest.py", "setup.py", "sitecustomize.py")
        or (root / target).is_symlink()
        or (root / target).exists()
    ):
        raise ValueError("Use a new top-level Python application filename")
    if spec.get("kind") == "file-digest" and set(spec) == {"kind", "target", "algorithm"}:
        if spec["algorithm"] not in ("sha256", "sha384", "sha512"):
            raise ValueError("Choose a supported digest algorithm")
    elif spec.get("kind") == "argv" and set(spec) == {"kind", "target", "task", "examples"}:
        task = spec["task"]
        if not isinstance(task, str) or not task.strip() or len(task.encode()) > 640:
            raise ValueError("Provide a short task description")
        rows = spec["examples"]
        if not isinstance(rows, list) or not 2 <= len(rows) <= 32:
            raise ValueError("Supply two to 32 independent CLI examples")
        for row in rows:
            if (
                not isinstance(row, dict)
                or set(row) != {"args", "exit", "output"}
                or not isinstance(row["args"], list)
                or len(row["args"]) > 12
                or any(not isinstance(a, str) or "\0" in a for a in row["args"])
                or not isinstance(row["exit"], int)
                or isinstance(row["exit"], bool)
                or not 0 <= row["exit"] <= 125
                or not isinstance(row["output"], str)
            ):
                raise ValueError("Invalid argv example")
        if len({tuple(r["args"]) for r in rows}) != len(rows):
            raise ValueError("Each argv example needs distinct inputs")
    else:
        raise ValueError("Unsupported CLI contract")
    return spec


def boundary_feedback(examples, hints):
    """Point out observable input boundaries, without inferring a rule from one example."""
    failed = [r for i, r in enumerate(examples, 1) if f"example {i}" in hints and r["exit"]]
    notes = []
    if any(not r["args"] for r in failed):
        notes.append("Explicitly reject an empty argument list.")
    if any(re.fullmatch(r"-[0-9]+", arg) for r in failed for arg in r["args"]):
        notes.append("Check each value against the stated range before computing. Negative integers parse successfully.")
    if failed:
        notes.append("Print errors to standard output. Never use sys.stderr.")
    valid = [r for i, r in enumerate(examples, 1) if f"example {i}" in hints and not r["exit"]]
    if valid and all(any(any(c.isspace() for c in arg) for arg in r["args"]) for r in valid):
        notes.append("All failing valid inputs contain whitespace inside an argument. "
                     "Check each argument for internal whitespace before combining the results.")
    return " ".join(notes)


def prompt(spec, hints, *, retry=0, compact=False):
    name = spec["target"]
    if spec["kind"] == "argv":
        task = f"Write one Python file {name} using only the standard library. {spec['task']}"
    else:
        alg = spec["algorithm"]
        length = hashlib.new(alg).digest_size * 2
        task = (
            f"Write a compact Python file {name}. Avoid common mistakes: do not split paths or access sys.argv[2] unless len(sys.argv)==3. Requirements:\n"
            "1. import sys,os,re,hashlib. Use one top-level try and except (OSError,ValueError) printing HATA and exit 2.\n"
            "2. Require len(sys.argv) in (2,3), otherwise raise ValueError. filename=sys.argv[1]. If os.path.islink(filename) or not os.path.isfile(filename), raise ValueError.\n"
            f"3. Stream {alg.upper()} as bytes, reading 65536 byte blocks until EOF. With just filename print lowercase hex hash. With third argv value normalize it with strip().lower(), require re.fullmatch('[a-f0-9]{{{length}}}', digest) else raise ValueError. If digest equals file hash print DOGRU. Otherwise print FARKLI and sys.exit(1)."
        )
    if hints:
        if spec["kind"] == "file-digest" and {"match", "one byte changed", "short hex"} <= set(hints):
            task += (
                "\nPrevious failure: optional digest. When len(sys.argv)==3 use sys.argv[2] "
                "as the expected digest. Compare it with the calculated hash, never with itself."
            )
        else:
            task += "\nPrevious checks failed. Correct: " + ", ".join(hints[:4])
        if spec["kind"] == "argv":
            # Spend the same small feedback budget across distinct failing
            # inputs. Avoid replaying the first failure on every recovery.
            budget = 240
            feedback = []
            for index, row in enumerate(spec["examples"], 1):
                if f"example {index}" in hints:
                    args = json.dumps(row["args"], ensure_ascii=False, separators=(",", ":"))
                    output = json.dumps(row["output"], ensure_ascii=False)
                    expected = f"\nargv {args} -> stdout {output}, exit {row['exit']}"
                    size = len(expected.encode())
                    if size <= budget:
                        feedback.append(expected)
                        budget -= size
                    if len(feedback) == 4:
                        break
            if feedback:
                task += "\nRequired behavior, empty stderr:" + "".join(feedback)
            if feedback and retry:
                # A low-temperature decoder can repeat a rejected script byte
                # for byte. Vary structure, never the externally checked task.
                styles = (
                    "Use a main function returning the numeric status. Exit with its return value.",
                    "Use a short top-level script. Print to stdout and use sys.exit with an integer.",
                    "Separate input validation from output. Avoid assertions and interactive helpers.",
                )
                task += "\nRewrite using a different approach. " + styles[(retry - 1) % len(styles)]
                task += "\n" + boundary_feedback(spec["examples"], hints)
    if spec["kind"] == "file-digest":
        return task + "\nNo functions, no markdown, no assert, no explanations. Only code."
    if compact and not hints:
        return task + "\nShort top-level Python only. No functions, comments, markdown or prose."
    return task + "\nNo markdown or explanations. Only the complete code."


def generate(spec, folder):
    if spec["kind"] == "argv":
        return [
            Case(f"example {i}", tuple(row["args"]), row["exit"], row["output"])
            for i, row in enumerate(spec["examples"], 1)
        ]
    alg = spec["algorithm"]
    size = hashlib.new(alg).digest_size * 2
    data = secrets.token_bytes(65536 * 2 + 13)
    name = "ölçüm " + secrets.token_hex(3) + ".bin"
    digest = hashlib.new(alg, data).hexdigest()
    files = {
        name: data,
        "empty": b"",
        "change": data[:-1] + bytes([data[-1] ^ 1]),
        "boundary": data[:65536],
        "prefix": data[:65535],
        "suffix": data[:65537],
    }
    for key, value in files.items():
        (folder / key).write_bytes(value)
    (folder / "link").symlink_to(name)
    (folder / "dangling").symlink_to("not-here")
    cases = [
        Case("digest " + label, (key,), 0, hashlib.new(alg, value).hexdigest())
        for (key, value), label in zip(
            files.items(), ("spaces", "empty", "binary", "boundary", "short", "long")
        )
    ]
    cases.extend(
        [
            Case("match", (name, digest), 0, "DOGRU"),
            Case("trim and lowercase", (name, " " + digest.upper() + "\t"), 0, "DOGRU"),
            Case("one byte changed", ("change", digest), 1, "FARKLI"),
            Case("mismatch", ("empty", digest), 1, "FARKLI"),
        ]
    )
    invalid = {
        "missing": ("not-here",),
        "no arguments": (),
        "directory": (".",),
        "symlink": ("link",),
        "dangling link": ("dangling",),
        "short hex": (name, digest[:-1]),
        "long hex": (name, digest + "c"),
        "nonhex": (name, "x" * size),
        "empty digest": (name, ""),
        "extra arguments": (name, digest, "extra"),
    }
    return cases + [Case(label, args, 2, "HATA") for label, args in invalid.items()]


def snapshot(folder):
    return {
        f.name: ("link", os.readlink(f))
        if f.is_symlink()
        else ("file", hashlib.sha256(f.read_bytes()).hexdigest())
        for f in folder.iterdir()
        if f.is_symlink() or f.is_file()
    }


def _run_case(command, folder, deadline):
    """Read both pipes incrementally. An accidental print loop cannot fill RAM."""
    with sp.Popen(
        command,
        cwd=folder,
        env={"HOME": str(folder), "LANG": "en_US.UTF-8"},
        stdin=sp.DEVNULL,
        stdout=sp.PIPE,
        stderr=sp.PIPE,
    ) as child:
        buffers = [bytearray(), bytearray()]
        try:
            with selectors.DefaultSelector() as sel:
                for pipe, buf in zip((child.stdout, child.stderr), buffers):
                    sel.register(pipe, selectors.EVENT_READ, buf)
                while sel.get_map():
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise TimeoutError("CLI case timed out")
                    for key, _ in sel.select(left):
                        chunk = os.read(key.fd, 8192)
                        if not chunk:
                            sel.unregister(key.fd)
                        elif len(key.data) + len(chunk) > 65536:
                            raise ValueError("CLI output limit exceeded")
                        else:
                            key.data.extend(chunk)
            code = child.wait(timeout=max(0, deadline - time.monotonic()))
            return sp.CompletedProcess(command, code, *map(bytes, buffers))
        except sp.TimeoutExpired:
            raise TimeoutError("CLI case timed out") from None
        finally:
            if child.poll() is None:
                child.kill()


def check(program, spec, deadline):
    """Use fresh binary fixtures on each pass. Never treat model text as a command."""
    with tempfile.TemporaryDirectory(prefix="modai-check-") as tmp:
        folder = Path(tmp)
        cases = generate(spec, folder)
        baseline = snapshot(folder)
        script = program.read_bytes()
        failed = []
        diagnostics = {}
        for row in cases:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Acceptance deadline")
            command = [sys.executable, "-I", "-B", str(program.resolve()), *row.args]
            if sys.platform == "darwin":
                command = [
                    "/usr/bin/sandbox-exec",
                    "-p",
                    "(version 1)(allow default)(deny network*)(deny file-write*)(deny process-fork)",
                    *command,
                ]
            result = _run_case(command, folder, min(deadline, time.monotonic() + 5))
            if program.read_bytes() != script or snapshot(folder) != baseline:
                raise ValueError("CLI modified test inputs")
            if result.returncode < 0 or b"sandbox-exec:" in result.stderr:
                raise ValueError("CLI execution interrupted")
            if (
                result.returncode != row.exit
                or result.stdout.rstrip(b"\r\n") != row.output.encode()
                or result.stderr.strip()
            ):
                failed.append(row.name)
                if spec["kind"] == "argv":
                    from .execution_repair import diagnose
                    diagnostics[row.name] = diagnose(result, row)
        checks = dict(total=len(cases), passed=len(cases) - len(failed), failed=failed)
        if diagnostics:
            checks["diagnostics"] = diagnostics
        return checks
