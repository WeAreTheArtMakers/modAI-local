import os
from pathlib import Path

import pytest

from modai.core import cli_contract as flow
from modai.models import expert_trace, llamacpp
from test_metal_auto import Trial, project, receipts  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("version,direct,expected", [("646", True, "1"), ("645", True, "1"), ("644", True, "1"), ("644", False, None), ("642", True, None)])
def test_only_the_new_worker_receives_direct_bank_writes(tmp_path, monkeypatch, version, direct, expected):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_LLAMA_SERVER", raising=False)
    # A setting in the user's shell must not reach the private worker.
    monkeypatch.setenv("MODAI_DIRECT_BANK", "1")
    folder = expert_trace.runtime(version)
    folder.mkdir(parents=True)
    server = folder / "llama-server"
    server.write_text("#!/bin/sh\nexit 3\n")
    server.chmod(0o700)
    model = tmp_path / "m.gguf"
    model.write_bytes(b"GGUF")
    client = llamacpp.LlamaCppClient(llamacpp.identifier(str(model)), 5, 1024)
    client.metal_profile = client.ssd_profile = client.predictive = True
    client.expert_cache_mib, client.ssd_architecture, client.direct_bank = 128, "deepseek2", direct
    seen = {}

    def launch(cmd, **options):
        seen.update(options["env"], binary=cmd[0])
        raise OSError("stop here")

    monkeypatch.setattr(llamacpp.subprocess, "Popen", launch)
    with pytest.raises(OSError, match="stop here"):
        client.start(1024)
    assert seen["binary"] == str(server.resolve())
    assert seen.get("MODAI_DIRECT_BANK") == expected
    # Only the worker measured with small GPU blocks receives that setting.
    assert seen.get("GGML_OP_OFFLOAD_MIN_BATCH") == ("2" if version in ("645", "646") else None)
    assert seen["MODAI_HOST_TIER"] == "1" and seen["MODAI_MOE_GRAPH"] == "1"


def test_new_worker_is_preferred_with_its_replay_tool(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MODAI_LLAMA_SERVER", raising=False)
    for version in ("642", "644", "645", "646"):
        folder = expert_trace.runtime(version)
        folder.mkdir(parents=True)
        for name in ("llama-server", "modai-expert-replay"):
            (folder / name).touch(mode=0o700)
    assert llamacpp.server_binary(ssd=True) == str(folder / "llama-server")
    assert expert_trace.companion().parent == folder
    assert os.path.basename(folder) in (ROOT / "scripts/predictive/build.sh").read_text()


def test_bank_writes_stay_limited_to_shared_metal_memory():
    code = (ROOT / "scripts/predictive/bank.h").read_text()
    assert 'getenv("MODAI_DIRECT_BANK")' in code and 'rfind("MTL", 0)' in code
    # Private and mapped Metal buffers carry a suffix after an underscore.
    assert "name.find('_') != std::string::npos" in code


def test_only_the_synchronized_caller_may_write_in_place():
    patch = (ROOT / "scripts/predictive/prepare.py").read_text()
    assert "idle ? shared_bank(r.dst, r.offs + done) : nullptr" in patch
    assert "bool idle = false" in patch
    assert patch.count("uploads, true)") == 1
    # The second caller waits for the GPU before it may write in place.
    second = patch.index("ggml_backend_synchronize(backend);\n        }\n        pimpl->reader->upload")
    assert patch.index("const bool direct = moe_cache_reader::direct_bank();") < second


def test_a_repaired_success_is_not_remembered_as_a_failure(project):
    args, runs = project
    args.cycles = 1
    answer = "print(sys.argv[1].upper())\n"
    for _ in range(2):
        trial = Trial(answer)
        assert flow.execute(args, runs, trial) == 0
        assert "example 1" not in trial.prompts[0]
    last = receipts(runs)[-1]
    assert last["remembered_failures"] == 0
    # The same answer is repaired again. It is not dismissed as a duplicate.
    assert last["attempts"][0]["status"] == "accepted"
    assert last["attempts"][0]["execution_repair"]["kind"] == "missing_sys"


def test_a_failed_repair_remembers_the_answer_and_its_repair(project):
    args, runs = project
    args.cycles = 1
    answer = "print(sys.argv[1])\n"
    assert flow.execute(args, runs, Trial(answer)) == 1
    again = Trial(answer)
    assert flow.execute(args, runs, again) == 1
    last = receipts(runs)[-1]
    assert last["remembered_failures"] == 2
    assert last["attempts"][0]["status"] == "duplicate"
    assert "example 1" in again.prompts[0]
