"""Independent checks include red baselines and a false-positive control."""
import hashlib
import json
import subprocess

import pytest

from modai import delivery_lab as lab


def delivery(root):
    project = root / "project"
    project.mkdir()
    def git(*args):
        return subprocess.check_output(["git", "-C", str(project), *args], timeout=8)
    git("init", "-q")
    (project / "test_app.py").write_text("from app import twice\ndef test_public(): assert twice(2)==4\n")
    (project / "app.py").write_text("def twice(x): return x\n")
    git("add", ".")
    git("-c", "user.name=Unit", "-c", "user.email=test@example.org", "commit", "-qm", "initial")
    commit = git("rev-parse", "HEAD").decode().strip()
    (project / "app.py").write_text("def twice(x): return x + x\n")
    patch = git("diff")
    git("restore", "app.py")
    (root / "changes.patch").write_bytes(patch)
    state = root / "state.json"
    state.write_text(json.dumps(dict(workspace=str(project), base_commit=commit, status="completed",
          verification={"verdict": "PASS"}, delivery=dict(base_commit=commit, verdict="PASS",
          sha256=hashlib.sha256(patch).hexdigest()), changed_paths=["app.py"], test_baseline={"test_app.py": "test"})))
    return project, state


@pytest.mark.parametrize("expected", [12, 99])
def test_holdout_runs_in_third_clone(tmp_path, expected):
    project, state = delivery(tmp_path.resolve())
    sealed = f"from app import twice\ndef test_hidden(): assert twice(6)=={expected}\n".encode()
    report = lab.check_run(project, state, sealed, 60, ["app.py"])
    assert report["baseline"]["failed"] == 1 and report["project"]["green"]
    assert report["false_positive"] == (expected != 12)
    assert report["verdict"] == ("PASS" if expected == 12 else "FAIL")
    assert (project / "app.py").read_text() == "def twice(x): return x\n"
    assert not (project / "test_acceptance.py").exists()


def test_wrong_patch_or_misplaced_holdout_is_incomplete(tmp_path):
    project, state = delivery(tmp_path.resolve())
    (tmp_path / "changes.patch").write_bytes(b"broken")
    with pytest.raises(ValueError, match="digest"):
        lab.check_run(project, state, b"", 1, ["app.py"])
    args = ["--project", str(project), "--state", str(state), "--trust-project-commands",
            "--sha256", "0" * 64, "--holdout"]
    for path in (state, project / "test_app.py"):
        assert lab.main([*args, str(path)]) == 2
    with pytest.raises(ValueError, match="change set"):
        lab.check_run(project, state, b"", 1, ["test_app.py"])
