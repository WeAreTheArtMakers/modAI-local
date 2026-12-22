"""Add a CLI request and an independent library cross-check to clean benchmark exports."""

import json
from pathlib import Path
import subprocess
import sys


TASKS = {
    "toolz": (
        "histogram.py",
        "Print the frequency of each command line argument as a JSON object, in first appearance order. Use default JSON spacing. No arguments prints {}.",
        [
            ([], "{}"),
            (["x"], '{"x": 1}'),
            (["a", "b", "a"], '{"a": 2, "b": 1}'),
            (["New York", "new"], '{"New York": 1, "new": 1}'),
        ],
        "toolz/tests",
        "from toolz import frequencies",
        "json.dumps(frequencies(args))",
    ),
    "more": (
        "collapse.py",
        "Print command line arguments separated by |, removing consecutive duplicates only. Preserve order. No arguments prints a blank line.",
        [
            ([], ""),
            (["A", "A", "B", "A"], "A|B|A"),
            (["a", "A"], "a|A"),
            (["one two", "one two"], "one two"),
        ],
        "tests",
        "from more_itertools import unique_justseen",
        "'|'.join(unique_justseen(args))",
    ),
}


def prepare(name, root):
    target, task, examples, tests, imports, expected = TASKS[name]
    held = [
        ["b", "b", "a", "a", "b"],
        ["", "", " ", " "],
        ["ı", "i", "ı", "ı"],
        ["--help", "2", "--help", "2"],
        ["x"] * 20,
        ["file name", "file", "name"],
    ]
    contract = root / "task.json"
    checks = root / tests / "test_project_cli.py"
    if not checks.parent.is_dir() or any(
        p.exists() for p in (contract, checks, root / target, root / ".git")
    ):
        raise SystemExit("Use a fresh export of the pinned upstream tree")
    contract.write_text(
        json.dumps(
            dict(
                kind="argv",
                target=target,
                task=task,
                examples=[
                    dict(args=args, output=value, exit=0) for args, value in examples
                ],
            ),
            indent=2,
        )
        + "\n"
    )
    checks.write_text(f"""import json
from pathlib import Path
import subprocess
import sys

import pytest
{imports}


@pytest.mark.parametrize("args", {held!r})
def test_cli(args):
    path = Path(__file__).resolve().parents[{len(Path(tests).parts)}] / "{target}"
    result = subprocess.run([sys.executable, "-I", "-B", str(path), *args],
                            timeout=4, text=True, capture_output=True)
    assert (result.returncode, result.stdout, result.stderr) == (0, {expected} + "\\n", "")
""")
    for command in (
        ["init", "-q"],
        ["add", "."],
        [
            "-c",
            "user.name=MODAI Lab",
            "-c",
            "user.email=lab@example.invalid",
            "commit",
            "-qm",
            "Record upstream and CLI checks",
        ],
    ):
        subprocess.run(["git", *command], cwd=root, check=True)


if __name__ == "__main__":
    prepare(sys.argv[1], Path(sys.argv[2]).resolve())
