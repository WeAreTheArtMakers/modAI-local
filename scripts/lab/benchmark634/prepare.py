"""Build single-commit, history-free benchmark repositories. Does not run project code."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
UPSTREAM = {
    "toolz": ("pytoolz/toolz", "55ce42dc3b6f786ed9d4e38633cc5cfe3622a526"),
    "funcy": ("Suor/funcy", "d2b98600021ef2d6760ca7db84b266decb4f2e3b"),
    "boltons": ("mahmoud/boltons", "e66cade323f5c11cebb4bd0f099e634b245adccd"),
    "humanize": ("python-humanize/humanize", "013969a1f7eef437f3c5e13dbd76b5466008fab8"),
    "more": ("more-itertools/more-itertools", "38a26e64cb4527d8130cc1c64bb182cd3841946e"),
    "semver": ("python-semver/python-semver", "16c420da874501465030eb61d11012751910d4fc"),
    "jmespath": ("jmespath/jmespath.py", "2812594e69d43098ef60f81f4efc404c071b0418"),
    "schedule": ("dbader/schedule", "82a43db1b938d8fdf60103bd41f329e06c8d3651"),
    "colorama": ("tartley/colorama", "841634ed2a0da5d5ac2d867db533da8131266cb2"),
    "sorted": ("grantjenks/python-sortedcontainers", "3ac358631f58c1347f1d6d2d92784117db0f38ed"),
}
TEST_COMMITS = {
    "toolz": ["d2eba0374a452c2b18fe188b04527e22bda3548c"],
    "funcy": ["6637a4fd263a0614bd681727662e1cb5fab56f73"],
    "boltons": ["c1c25da365cf14878cf5317147e7a09b5d124df5", "ec1ff9f6728f5f857402b294c218be731c62af5f"],
    "humanize": ["0a06a3d4a12113cd5f3d0df0cfbb3e27d92499eb"],
}
# Keep only the indicated source and test slices in the remaining projects.
SLICES = {
    "humanize": ["src/humanize", "tests/test_lists.py"],
    "more": ["more_itertools", "tests/test_recipes.py"],
    "semver": ["src/semver", "tests/test_bump.py"],
    "jmespath": ["jmespath", "tests/__init__.py", "tests/test_functions.py"],
    "schedule": ["schedule"],
    "colorama": ["colorama"],
    "sorted": ["src/sortedcontainers"],
}
# The preparation process stays outside MODAI. These mutations are never given to the solver.
FAULTS = {
    "more": [("more_itertools/recipes.py", "elif n == 1:", "elif n != 1:")],
    "semver": [("semver/version.py", "return cls(self._major + 1)", "return cls(self._major - 1)")],
    "jmespath": [("jmespath/functions.py", "search.endswith(suffix)", "search.endswth(suffix)"),
                 ("jmespath/visitor.py", "original_result == 0", "original_result != 0")],
    "schedule": [("schedule/__init__.py", "self.jobs.remove(job)", "self.jobs.remov(job)")],
    "colorama": [("colorama/ansitowin32.py", 'if len(params) == 0:', 'if len(params) != 0:')],
    "sorted": [("sortedcontainers/sortedlist.py", "stop_idx = start_idx + stop - start",
                "stop_idx = start_idx + stop + start")],
}
EXTRA = {
    "jmespath": """import jmespath

def test_ends():
    assert jmespath.search("ends_with(@, 'b')", "ab")

def test_invert():
    assert jmespath.search('!@', 0) is False
""",
    "schedule": """from schedule import Scheduler

def test_cancel():
    s = Scheduler()
    a = s.every(7).minutes.do(int)
    b = s.every(2).days.do(str)
    s.cancel_job(a)
    assert s.jobs == [b]

def test_clear():
    s = Scheduler()
    s.every().day.do(int)
    s.clear()
    assert not s.jobs
""",
    "sorted": """from sortedcontainers import SortedList

def test_slice():
    assert SortedList([3, 5, 1, 4, 2])[1:3] == [2, 3]

def test_add():
    seq = SortedList([4, 1])
    seq.add(3)
    assert list(seq) == [1, 3, 4]
""",
}


def git(path, *args, data=None):
    return subprocess.run(["git", "-C", str(path), *args], input=data, stdout=subprocess.PIPE,
                          check=True).stdout


def prepare(base, name):
    remote, rev = UPSTREAM[name]
    archive = base / "history" / remote.split("/")[1]
    if not archive.exists():
        archive.parent.mkdir(exist_ok=True)
        git(base, "clone", "--no-checkout", "--filter=blob:none",
            "https://github.com/" + remote + ".git", str(archive))
    target = base / "cases" / name
    target.mkdir(parents=True)
    git(target, "init", "-q")
    # Git checks out only the pinned paths. No upstream objects enter the new .git.
    paths = SLICES.get(name, [])
    subprocess.run(["tar", "-x", "-C", str(target)], check=True,
                   input=git(archive, "archive", rev, *paths))
    for test in TEST_COMMITS.get(name, []):
        patterns = ["tests/test_lists.py"] if name == "humanize" else ["tests"] if name == "boltons" else [
            "tests/*.py", "*/tests/*.py"]
        git(target, "apply", "-", data=git(archive, "show", "--format=", test, "--", *patterns))
    if (target / "src").exists() and name in SLICES:
        for package in (target / "src").iterdir():
            package.rename(target / package.name)
    if name == "humanize":
        (target / "humanize/_version.py").write_text('__version__ = "0+local"\n')
    if name == "colorama":
        for test in (target / "colorama/tests").glob("*_test.py"):
            if test.name not in {"ansi_test.py", "ansitowin32_test.py"}:
                test.unlink()
    if name in EXTRA:
        (target / "test_behavior.py").write_text(EXTRA[name])
    for source, old, new in FAULTS.get(name, []):
        file = target / source
        text = file.read_text()
        if text.count(old) != 1:
            raise ValueError(f"{name}: expected one anchor")
        file.write_text(text.replace(old, new))
    git(target, "add", "-f", ".")
    git(target, "-c", "user.name=Lab", "-c", "user.email=lab@example.org", "commit", "-qm", "baseline")
    return receipt(target, name)


def receipt(target, name):
    remote, rev = UPSTREAM[name]
    return dict(name=name, upstream=remote, revision=rev, test_commits=TEST_COMMITS.get(name, []),
                scope="slice" if name in SLICES else "full",
                kind="mutation" if name in FAULTS else "historical",
                tree=git(target, "rev-parse", "HEAD^{tree}").decode().strip(),
                holdout=hashlib.sha256((HERE / "holdouts" / (name + ".py")).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    work = args.directory.resolve()
    work.mkdir(parents=True, exist_ok=True)
    manifest = [prepare(work, name) for name in UPSTREAM]
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
