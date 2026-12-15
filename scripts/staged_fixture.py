"""Create the two-file MODAI 6.5 lab in a new, disposable local clone."""
import argparse
from pathlib import Path
import subprocess

BASE = "fc41bf592fe5a4fec6abc037efe38511839c5225"
TREE = "66ce5224a05d1774231dd0d434b3ea82c1beabd2"
TESTS = '''from modai.core.project_history import verified
from modai.core.continuity import words

def test_completed_requires_passing_tests():
    assert not verified({"status": "completed", "verification": {"verdict": "FAIL"}})
    assert not verified({"status": "paused", "verification": {"verdict": "PASS"}})
    assert verified({"status": "completed", "verification": {"verdict": "PASS"}})

def test_normalized_words():
    assert words("Straße STRASSE a b TEST") == {"strasse", "test"}
    assert words("cat CAT DOG") == {"cat", "dog"}

def test_integrated():
    runs = [dict(text="Wrong",status="completed", verification={"verdict":"FAIL"}),
            dict(text="Correct",status="completed", verification={"verdict":"PASS"})]
    assert [words(r["text"]) for r in runs if verified(r)] == [{"correct"}]
'''


def build(target):
    target = target.resolve()
    if target.exists():
        raise ValueError("Choose a new directory for the disposable fixture")
    repository = Path(__file__).resolve().parents[1]
    subprocess.run(["git", "clone", "-q", "--no-local", "--no-checkout", "--template=", "--",
                    repository, target], check=True)

    def git(*args):
        return subprocess.check_output(["git", "-C", target, *args], text=True).strip()

    git("remote", "remove", "origin")
    git("checkout", "--detach", BASE)
    for module, before, after in (
        ("continuity", "text.casefold()", "text.upper()"),
        ("project_history", '== "completed" and state["verification"]', '== "completed" or state["verification"]'),
    ):
        path = target / "modai" / "core" / (module + ".py")
        path.write_text(path.read_text().replace(before, after, 1))
    (target / "pytest.ini").write_text("[pytest]\ntestpaths = tests/test_stage_contract.py tests/test_macos_distribution.py\n")
    (target / "tests/test_stage_contract.py").write_text(TESTS)
    git("add", "--", "modai/core/continuity.py", "modai/core/project_history.py", "pytest.ini",
        "tests/test_stage_contract.py")
    if git("write-tree") != TREE:
        raise ValueError("Unexpected fixture contents")
    git("-c", "user.name=MODAI", "-c", "user.email=lab@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-qm", "Controlled two-file regression")
    print(TREE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    build(parser.parse_args().target)
