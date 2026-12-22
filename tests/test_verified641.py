"""Exercise delivery with a stub generator but real Git and independent checks."""
from pathlib import Path
import json
import subprocess
import time
from types import SimpleNamespace as NS

import pytest

from modai.core import cli_contract, verified_cli
from modai.models import expert_trace, io_governor, llamacpp


def test_runtime_prefers_641_and_replays_old_traces(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_LLAMA_SERVER", raising=False)
    for version in ("640", "641"):
        directory = expert_trace.runtime(version)
        directory.mkdir(parents=True)
        for name in ("llama-server", "modai-expert-replay"):
            (directory / name).touch(mode=0o700)
    assert llamacpp.server_binary(ssd=True) == str(directory / "llama-server")
    assert llamacpp.bundled_residency() and expert_trace.companion().parent == directory
    seen = []

    def run(cmd, **kw):
        seen.append(cmd[1])
        return NS(returncode=0, stdout=b"1 6 1 1 0 9 1024")

    monkeypatch.setattr(subprocess, "run", run)
    data = b"MTR1 1 27 64 9 1 1 1 1024 2 4 6 8 10 12\n"
    for version in ("639", "640", "641"):
        seen.clear()
        assert expert_trace.replay(data, version)["policy"] == version
        assert {"641", "640", "639", "638"} <= set(seen)
        assert ("half" if version == "639" else version + "-half") in seen
    monkeypatch.setenv("MODAI_LLAMA_SERVER", str(tmp_path / "custom"))
    assert not llamacpp.bundled_residency()


def test_metrics_do_not_confuse_skipped_compression_with_saved_reads(tmp_path):
    (tmp_path / "modai-graph").write_text("MPG1 32 24")
    path = tmp_path / "modai-pack"
    path.write_text("MPK1 8 262144 261000 0 0 0 0 0 0 0 0")
    data = io_governor.native_metrics(tmp_path)
    assert data["graph"] == {"predictions": 32, "matches": 24}
    assert data["compression"]["mode"] == "bypass" and not data["compression"]["hits"]
    path.write_text("MPK1 8 180000 170000 2 1 1 100000 40000 40000 1 100000")
    assert io_governor.native_metrics(tmp_path)["compression"]["mode"] == "lz4"
    (tmp_path / "modai-graph").write_text("MPG1 32 44")
    path.write_text("MPK1 8 180000 170000 2 1 1 100000 99000 99000 1 100000")
    assert io_governor.native_metrics(tmp_path) == {}


class Generator:
    model, context, key, engine_key = "model", 1024, "key", "engine"

    def __init__(self):
        self.deadline = time.monotonic() + 90
        self.receipt = dict(
            calls=[],
            starts=0,
            key=self.key,
            ssd=dict(
                storage_profile=dict(
                    medium="local", mode="balanced", readers=4, demand_only=True
                )
            ),
        )

    def __enter__(self):
        self.receipt["starts"] += 1
        return self

    def __exit__(self, *_):
        pass

    def calibrate(self):
        self.receipt["calibration"] = dict(source="fixture")

    def ask(self, *_):
        self.receipt["calls"].append(dict(stage="candidate", complete=True))
        return "import sys\nprint(sys.argv[1].upper())\n"


@pytest.fixture
def project641(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "repo"
    root.mkdir()
    spec = dict(
        kind="argv",
        target="app.py",
        task="Uppercase the first argument.",
        examples=[
            dict(args=[word], exit=0, output=word.upper()) for word in ("cat", "dog")
        ],
    )
    (root / "task.json").write_text(json.dumps(spec))
    (root / "test_app.py").write_text(
        'from pathlib import Path\ndef test_output():\n    assert Path("app.py").exists()\n'
    )
    for cmd in (
        ["init", "-q"],
        ["add", "."],
        [
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-qm",
            "fixture",
        ],
    ):
        subprocess.run(["git", *cmd], cwd=root, check=True)
    args = NS(
        workspace=root,
        cli_contract="task.json",
        cycles=1,
        no_project_memory=False,
        expert_cache_mib=128,
        predictive_cache=True,
        low_memory=False,
        persist_kv=False,
        io_budget_gib=None,
    )
    return args, tmp_path / "runs"


def latest(runs):
    return json.loads(max(runs.glob("*/state.json")).read_text())


def test_reuse_never_skips_independent_tests_and_respects_bypass(project641):
    args, runs = project641
    assert cli_contract.execute(args, runs, Generator()) == 0
    first = latest(runs)
    ref = verified_cli.pointer(first)
    assert ref.is_file() and (ref.stat().st_mode & 0o077) == 0
    stamp = ref.read_bytes()
    resized = Generator()
    resized.key = resized.receipt["key"] = "new-cache-and-calibration"
    assert cli_contract.execute(args, runs, resized) == 0
    reused = latest(runs)
    assert reused["verified_reuse"]["status"] == "reverified"
    assert reused["metal"]["starts"] == 0 and reused["metal"]["calls"] == []
    assert reused["delivery"]["pytest_counts"]["passed"] == 1
    assert first["delivery"]["sha256"] == reused["delivery"]["sha256"]
    assert ref.read_bytes() == stamp  # reuse cannot self-renew
    args.fresh_inference = True
    assert cli_contract.execute(args, runs, Generator()) == 0
    assert latest(runs)["metal"]["starts"] == 1
    args.fresh_inference = False
    args.no_project_memory = True
    assert cli_contract.execute(args, runs, Generator()) == 0
    assert latest(runs)["metal"]["starts"] == 1


def test_exact_evidence_and_path_checks(project641):
    args, runs = project641
    assert cli_contract.execute(args, runs, Generator()) == 0
    state = latest(runs)
    pointer = verified_cli.pointer(state)
    original = pointer.read_bytes()
    folder = max(runs.glob("*/state.json")).parent

    def check(s=state, rejected=()):
        return verified_cli.lookup(runs, dict(s), ["A", "B"], rejected)

    assert check()
    for k in (
        "base_commit",
        "workspace",
        "model",
        "cli_contract",
        "test_baseline",
        "effective_context",
    ):
        assert check(dict(state, **{k: "different"})) is None
    assert check(dict(state, metal={"engine_key": "changed"})) is None
    assert check(dict(state, metal=dict(state["metal"], key="resized-cache")))
    assert check(rejected=[state["checkpoint"]["sha256"]]) is None
    for name in ("accepted.py.txt", "changes.patch", "state.json"):
        path = folder / name
        backup = path.read_bytes()
        path.write_bytes(backup + b" ")
        assert check() is None
        path.unlink()
        path.symlink_to(pointer)
        assert check() is None
        path.unlink()
        path.write_bytes(backup)
    for update in (
        dict(run="../other"),
        dict(at=1),
        dict(at=int(time.time()) + 90),
        dict(receipt="wrong"),
    ):
        pointer.write_text(json.dumps(dict(json.loads(original), **update)))
        assert check() is None
    pointer.write_bytes(original)
    assert check()


def test_recheck_failure_invalidates_pointer_and_blocks_export(project641, monkeypatch):
    args, runs = project641
    assert cli_contract.execute(args, runs, Generator()) == 0
    ref = verified_cli.pointer(latest(runs))
    from modai.quality import delivery

    monkeypatch.setattr(delivery, "replay", lambda *a, **kw: {"verdict": "FAIL"})
    assert cli_contract.execute(args, runs, Generator()) == 1
    assert latest(runs)["verified_reuse"]["status"] == "invalidated"
    assert not ref.exists() and len(list(runs.glob("*/changes.patch"))) == 1


@pytest.mark.parametrize(
    "budget,code,compact",
    [(None, 0, False), (256, 1, False), (256, 0, True), (512, 0, False)],
)
def test_budget_first_does_not_drop_nonzero_exit_requirements(budget, code, compact):
    s = NS(
        client=NS(),
        receipt=dict(
            ssd=dict(
                storage_profile=dict(
                    medium="local", mode="low_latency", readers=8, demand_only=True
                ),
                architecture="deepseek2",
                expert_bytes_per_token_no_cache=900 << 20,
            )
        ),
    )
    spec = dict(kind="argv", examples=[dict(exit=code)])
    io_governor.setup(s, spec, low_memory=True, persistent=False, limit=budget)
    policy = s.receipt["io_governor"]
    assert bool(policy.get("expression")) == compact
    assert policy["storage"]["readers"] == (4 if compact else 8)


def test_deterministic_graph_and_native_codec_checks(tmp_path):
    import os
    import shutil
    import sys

    compiler = shutil.which("c++")
    if not compiler:
        pytest.skip("C++ compiler required")
    env = os.environ.copy()
    cmd = [
        compiler,
        "-std=c++17",
        str(
            Path(__file__).resolve().parents[1] / "scripts/predictive/verify_cache.cpp"
        ),
        "-o",
        str(tmp_path / "checker"),
    ]
    if sys.platform == "darwin":
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        env.update(SDKROOT=sdk, CPLUS_INCLUDE_PATH=sdk + "/usr/include/c++/v1")
        cmd.extend(["-lcompression", "-lz"])
    subprocess.run(cmd, env=env, check=True, cwd=tmp_path, timeout=60)
    subprocess.run([tmp_path / "checker"], check=True, cwd=tmp_path, timeout=15)


@pytest.mark.parametrize(
    "flags",
    [
        "--fresh-inference",
        "--fresh-inference --resume 20261222-010101-111111",
        "--fresh-inference --expert-history argv",
    ],
)
def test_reject_unrelated_fresh_inference_flags(flags):
    import orchestrator

    assert orchestrator.main(flags.split()) != 0


def _revision(root, name, body):
    (root/name).write_text(body)
    for cmd in (["add", name], ["-c", "user.name=Test", "-c", "user.email=test@example.org",
                                "commit", "-qm", "revision"]):
        subprocess.run(["git", *cmd], cwd=root, check=True)


def test_642_reverify_on_descendant_but_regenerate_after_test_change(project641):
    args, runs = project641
    root = args.workspace
    _revision(root, "unrelated.py", "def unrelated(): return 1\n")
    assert cli_contract.execute(args, runs, Generator()) == 0
    first = latest(runs)
    assert first["cli_dependencies"]["files"] == 0
    _revision(root, "README.md", "Updated usage instructions")
    _revision(root, "unrelated.py", "def unrelated(): return 2\n")
    assert cli_contract.execute(args, runs, Generator()) == 0
    second = latest(runs)
    assert second["base_commit"] != first["base_commit"]
    assert second["verified_reuse"]["match"] == second["economy"]["route"] == "dependencies"
    assert second["delivery"]["sha256"] == first["delivery"]["sha256"]
    assert second["economy"]["worker_reads"] == second["economy"]["calls"] == 0
    assert second["economy"]["passed_tests"] == 1
    _revision(root, "test_extra.py", "def test_extra(): assert 1\n")
    assert cli_contract.execute(args, runs, Generator()) == 0
    changed = latest(runs)
    assert changed["economy"]["calls"] == 1 and "verified_reuse" not in changed
    assert changed["delivery"]["pytest_counts"]["passed"] == 2


def test_642_cross_revision_rejection_disables_family(project641, monkeypatch):
    args, runs = project641
    assert cli_contract.execute(args, runs, Generator()) == 0
    first = latest(runs)
    pointer = verified_cli.pointer(first, family=True)
    assert pointer.exists()
    _revision(args.workspace, "README.md", "New docs")
    from modai.quality import delivery
    monkeypatch.setattr(delivery, "replay", lambda *a, **kw: {"verdict": "FAIL"})
    assert cli_contract.execute(args, runs, Generator()) == 1
    failed = latest(runs)
    assert failed["verified_reuse"]["status"] == "invalidated"
    assert not pointer.exists() and len(list(runs.glob("*/changes.patch"))) == 1
