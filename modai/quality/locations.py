"""Rank Python statements by executed failing and passing pytest cases (Ochiai)."""

import json
import math
import subprocess
import sys
from pathlib import Path

from modai.core.decisions import test_file
from modai.quality.edits import scopes
from modai.quality.contracts import infer
from modai.quality.pytest_policy import pytest_seconds, replay_env
from modai.security import sensitive_path


def rank(records, root, profile):
    total = sum(failed for _, failed, _ in records)
    stats, defs = {}, {}
    for _, failed, lines in records:
        for name, number in lines:
            stats.setdefault((name, number), [0, 0])[int(failed)] += 1
    rows = []
    for (name, number), (passed, failed) in stats.items():
        if not failed or test_file(name) or not name.endswith(".py"):
            continue
        path = root / name
        if (
            not path.is_relative_to(root)
            or path.resolve() != path
            or ".git" in path.parts
            or not path.is_file()
            or path.stat().st_size > 500000
            or sensitive_path(path, root, profile)
        ):
            continue
        if name not in defs:
            try:
                defs[name] = scopes(path.read_bytes())
            except (SyntaxError, ValueError, RecursionError):
                continue
        function = next((s for x, y, s in defs[name] if x < number <= y), None)
        rows.append(
            dict(
                path=name,
                line=number,
                function=function,
                failed=failed,
                passed=passed,
                score=round(failed / math.sqrt(total * (passed + failed)), 6),
            )
        )
    return sorted(
        rows,
        key=lambda row: (
            -row["score"],
            row["function"] is None,
            row["path"],
            row["line"],
        ),
    )[:24]


def locate(root, profile, data_flow=False, *, deadline=None):
    timeout = pytest_seconds(deadline)
    output = root.parent / "coverage.json"
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(Path(__file__).with_name("trace_runner.py")),
                str(output),
                *(["--flow"] if data_flow else []),
            ],
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            env=replay_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Trace exceeded {timeout:g} seconds") from exc
    if (
        proc.returncode not in (0, 1)
        or output.is_symlink()
        or not output.is_file()
        or output.stat().st_size > 16000000
    ):
        raise ValueError("Check pytest collection, environment and trace size")
    records, flow = json.loads(output.read_text(encoding="utf-8"))
    report = dict(
        tests=len(records),
        failures=sum(r[1] for r in records),
        sites=rank(records, root, profile),
        examples=infer(records, root, profile),
    )
    if data_flow:
        allowed = {row["path"] for row in report["sites"]}
        edges = []
        for source, target, label in flow:
            if source[0] not in allowed or target[0] not in allowed:
                continue
            edge = {"from": source, "to": target, "via": label}
            if edge not in edges:
                edges.append(edge)
            if len(edges) >= 32:
                break
        report["data_flow"] = edges
    return report
