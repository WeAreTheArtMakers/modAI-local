"""Two small CLI contracts sharing a clean Git base, with withheld subprocess cases."""

import json
from pathlib import Path
import subprocess
import sys

TASKS = {
    "distinct": (
        "Print the number of distinct command line arguments. Count case-sensitive values. No arguments prints 0.",
        [
            ([], "0"),
            (["cat", "CAT", "cat"], "2"),
            (["two words"], "1"),
            (["x", "x"], "1"),
        ],
        [
            (["", "", " "], "2"),
            (["--test", "a", "b", "a"], "3"),
            (["ç", "Ç", "ç"], "2"),
            (["one two", "one", "two"], "3"),
        ],
    ),
    "lengths": (
        "Print the sum of the character counts of all command line arguments. No arguments prints 0.",
        [([], "0"), (["ab", "CCC"], "5"), (["a b"], "3"), (["x", "x"], "2")],
        [
            (["", "", " "], "1"),
            (["--test", "a", "b", "a"], "9"),
            (["ç", "Ç", "ç"], "3"),
            (["one two", "one", "two"], "13"),
        ],
    ),
}


def create(root):
    root.mkdir(parents=True)
    for name, (task, examples, _) in TASKS.items():
        spec = dict(
            kind="argv",
            task=task,
            target=f"{name}.py",
            examples=[
                dict(args=args, output=value, exit=0) for args, value in examples
            ],
        )
        (root / f"{name}.json").write_text(json.dumps(spec, indent=2) + "\n")
    checks = {name: cases for name, (_, _, cases) in TASKS.items()}
    (root / "test_cli.py").write_text(f"""from pathlib import Path
import subprocess
import sys


def test_one_delivered_program():
    cases = {checks!r}
    names = [name for name in cases if Path(__file__).with_name(name+".py").exists()]
    assert len(names) == 1
    for args, expected in cases[names[0]]:
        path = Path(__file__).with_name(names[0]+".py")
        p = subprocess.run([sys.executable, "-I", "-B", str(path), *args], capture_output=True,
                           text=True, timeout=4)
        assert (p.returncode, p.stdout, p.stderr) == (0, expected+"\\n", "")
""")
    for cmd in (
        ["init", "-q"],
        ["add", "distinct.json", "lengths.json", "test_cli.py"],
        [
            "-c",
            "user.name=MODAI Lab",
            "-c",
            "user.email=lab@example.invalid",
            "commit",
            "-qm",
            "Add behavior contracts and independent tests",
        ],
    ):
        subprocess.run(["git", *cmd], cwd=root, check=True)


if __name__ == "__main__":
    create(Path(sys.argv[1]).resolve())
