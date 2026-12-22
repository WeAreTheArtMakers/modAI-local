import io
import json
import subprocess
import sys

import pytest

import orchestrator
from modai import ssd_cli
from modai.models import library
from modai.models.inference_journal import Progress
from scripts.build_macos import ROOT, build

SPEC = dict(kind="argv", target="app.py", task="Uppercase the first argument.",
            examples=[dict(args=["a"], exit=0, output="A"), dict(args=["b"], exit=0, output="B")])


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    root, runs, model = tmp_path / "repo", tmp_path / "runs", tmp_path / "m.gguf"
    root.mkdir()
    runs.mkdir()
    model.write_bytes(b"GGUF")
    (root / "task.json").write_text(json.dumps(SPEC))
    for cmd in (["init", "-q"], ["add", "."],
                ["-c", "user.name=T", "-c", "user.email=t@example.org", "commit", "-qm", "x"]):
        subprocess.run(["git", *cmd], cwd=root, check=True)
    monkeypatch.setattr(ssd_cli, "worker", lambda: "644")
    return root.resolve(), runs, model


def receipt(runs, name, root, model, status, **extra):
    (runs / name).mkdir()
    state = dict(engine="cli-contract", model=f"llamacpp:{model}", offline=True, status=status, workspace=str(root),
                 checkpoint=dict(stage="pending", failed=[]), cli_spec_name="task.json", **extra)
    (runs / name / "state.json").write_text(json.dumps(state))


def call(lab, *argv, code=0):
    seen = []
    result = ssd_cli.main(list(argv), workspace=lab[0], runs=lab[1], run_main=lambda full: seen.append(full) or code)
    return result, seen


def test_run_needs_explicit_trust_without_a_terminal(lab, capsys):
    result, seen = call(lab, "run", "--model", str(lab[2]))
    assert result == 1 and not seen
    assert "--trust-project-commands" in capsys.readouterr().err


def test_run_expands_to_valid_offline_options(lab):
    result, (full,) = call(lab, "run", "--model", str(lab[2]), "--trust-project-commands", "--fresh")
    assert result == 0 and full[:2] == ["--workspace", str(lab[0])]
    args = orchestrator.build_parser().parse_args(full)
    assert args.no_internet and args.metal and args.ssd and args.auto_mode and args.predictive_cache
    assert args.trust_project_commands and args.allow_write and args.fresh_inference
    assert args.gguf == str(lab[2]) and args.cli_contract == "task.json" and args.resume is None
    assert args.io_budget_gib == 256 and not args.allow_cloud and not args.resume_automatically


def test_resume_finds_the_paused_run_model_and_contract(lab):
    root, runs, model = lab
    receipt(runs, "20260101-000000-000001", root, model, "paused")
    receipt(runs, "20260101-000000-000002", root.parent, model, "paused")
    result, (full,) = call(lab, "resume", "--trust-project-commands")
    args = orchestrator.build_parser().parse_args(full)
    assert args.resume == "20260101-000000-000001" and args.gguf == str(model)
    # A later finished run means there is nothing left to continue.
    receipt(runs, "20260101-000000-000003", root, model, "completed")
    result, seen = call(lab, "resume", "--trust-project-commands")
    assert result == 1 and not seen


def test_an_interrupted_run_explains_how_to_continue(lab, capsys):
    root, runs, model = lab

    def interrupted(full):
        receipt(runs, "20260101-000000-000001", root, model, "paused")
        return 1
    assert ssd_cli.main(["run", "--model", str(model), "--trust-project-commands"],
                        workspace=root, runs=runs, run_main=interrupted) == 1
    assert "modai ssd resume" in capsys.readouterr().out


@pytest.mark.parametrize("change,message", [
    ("dirty", "pending edits"), ("missing", "is missing"), ("untracked", "Commit other.json")])
def test_project_problems_are_explained_before_the_model_starts(lab, capsys, change, message):
    root, _, model = lab
    contract = "task.json"
    if change == "dirty":
        (root / "note.txt").write_text("x")
    elif change == "missing":
        contract = "none.json"
    else:
        contract = "other.json"
        (root / contract).write_text(json.dumps(SPEC))
    result, seen = call(lab, "run", contract, "--model", str(model), "--trust-project-commands")
    assert result == 1 and not seen and message in capsys.readouterr().err


def test_model_choice_never_guesses_between_aliases(lab, monkeypatch):
    root, runs, model = lab
    other = model.with_name("n.gguf")
    other.write_bytes(b"GGUF")
    monkeypatch.setattr(library, "ssd_candidate", lambda path: True)
    monkeypatch.setattr(library, "read", lambda: dict(aliases=dict(one=str(model), two=str(other))))
    with pytest.raises(ValueError, match="--model @one, --model @two"):
        ssd_cli.choose_model(None, runs)
    receipt(runs, "20260101-000000-000001", root, other, "completed")
    assert ssd_cli.choose_model(None, runs) == str(other)


def test_status_names_the_next_step_and_starts_nothing(lab, monkeypatch, capsys):
    monkeypatch.setattr(ssd_cli.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(ssd_cli.platform, "machine", lambda: "arm64")
    from modai.orchestration import scheduler
    monkeypatch.setattr(scheduler, "mac_resource_snapshot", lambda **kw: scheduler.ResourceSnapshot())
    monkeypatch.setattr(ssd_cli, "worker", lambda: None)
    result, seen = call(lab, "status", "--model", str(lab[2]))
    assert result == 1 and not seen
    assert capsys.readouterr().out.rstrip().endswith("modai ssd setup")
    monkeypatch.setattr(ssd_cli, "worker", lambda: "642")
    assert call(lab, "status", "--model", str(lab[2]))[0] == 0
    out = capsys.readouterr().out
    assert "6.44 is faster" in out and out.rstrip().endswith("modai ssd run")


def test_setup_never_downloads_without_consent(lab, monkeypatch, capsys):
    monkeypatch.setattr(ssd_cli, "worker", lambda: "642")
    monkeypatch.setattr(ssd_cli.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(ssd_cli.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(ssd_cli.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(ssd_cli.subprocess, "run", lambda *a, **k: pytest.fail("started"))
    assert call(lab, "setup")[0] == 1
    assert "--yes" in capsys.readouterr().err


def test_failing_project_tests_stop_the_run_before_the_model(lab, capsys):
    root, _, model = lab
    test = root / "test_project.py"

    def commit(body):
        test.write_text(body)
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.org", "commit", "-qm", "t"],
                       cwd=root, check=True)
    commit("def test_broken():\n    assert False\n")
    result, seen = call(lab, "run", "--model", str(model), "--trust-project-commands")
    error = capsys.readouterr().err
    assert result == 1 and not seen
    assert "test_project.py::test_broken" in error and "not started" in error
    assert len(call(lab, "run", "--model", str(model), "--trust-project-commands", "--skip-test-check")[1]) == 1
    # A test for the program that MODAI is about to write may fail now.
    commit("from pathlib import Path\n\n\ndef test_app():\n    assert Path('app.py').is_file()\n")
    assert ssd_cli.baseline_failures(root, "app.py") == []
    commit("def test_fine():\n    assert True\n")
    assert ssd_cli.baseline_failures(root, "app.py") == []
    assert len(call(lab, "run", "--model", str(model), "--trust-project-commands")[1]) == 1
    commit("import time\n\n\ndef test_slow():\n    time.sleep(30)\n")
    assert ssd_cli.baseline_failures(root, "app.py", seconds=2) is None


def test_main_dispatches_the_short_command(lab, monkeypatch):
    seen = {}
    monkeypatch.setattr(ssd_cli, "main", lambda argv, **kw: seen.update(argv=argv, **kw) or 7)
    assert orchestrator.main(["--workspace", str(lab[0]), "ssd", "status"]) == 7
    assert seen["argv"] == ["status"] and seen["workspace"] == str(lab[0])


def test_progress_is_silent_in_logs():
    log = io.StringIO()
    Progress(10, {}, log).show(4)
    assert log.getvalue() == ""
    log.isatty = lambda: True
    line = Progress(10, dict(decode=dict(tokens=8, seconds=2, read_bytes=7e9)), log)
    line.show(8)
    line.clear()
    assert "8 tokens · 4.0 tokens/s · 7 GB read" in log.getvalue() and log.getvalue().endswith("\r\033[K")


def test_installer_contains_the_worker_build_files(tmp_path):
    import zipfile
    build(tmp_path)
    names = zipfile.ZipFile(tmp_path / "modai-macos.zip").namelist()
    for path in (ROOT / "scripts/predictive").iterdir():
        if path.is_file():
            assert "MODAI/app/scripts/predictive/" + path.name in names
