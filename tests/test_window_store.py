"""Cold restart, exact image checks, and rejection of incomplete or stale state."""
import io
import json
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modai.models.compact import MODEL, CompactEngine, receive
from modai.models.window_store import WindowStore, identity
from modai.orchestration.scheduler import InferencePaused


@pytest.fixture
def store(tmp_path):
    current = WindowStore(tmp_path / "private", tmp_path / "app")
    current.transfer.write(b"image data")
    yield current
    current.close()


def test_image_survives_a_new_controller(store, tmp_path):
    assert store.save("model", [100, 23]) == 10
    assert store.path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(BlockingIOError):
        WindowStore(store.path.parent, tmp_path / "app")
    store.close()
    new = WindowStore(store.path.parent, tmp_path / "app")
    try:
        ids, digest = new.load("model", 8)
        assert ids == [100, 23]
        new.verify_restored(digest)
        new.transfer.write(b"x")
        with pytest.raises(InferencePaused, match="differs"):
            new.verify_restored(digest)
    finally:
        new.close()


@pytest.mark.parametrize("change", ["digest", "cut", "append", "owner", "metadata", "link", "bytes", "position"])
def test_image_rejected_before_restore(store, change):
    store.save("match", [9])
    path = store.path
    original = path.read_bytes()
    if change == "link":
        path.rename(path.with_suffix(".other"))
        path.symlink_to(path.with_suffix(".other"))
    elif change == "owner":
        path.chmod(0o644)
    else:
        transforms = {
            "digest": original[:-1] + bytes([original[-1] ^ 1]),
            "cut": original[:-3], "append": original + b"x", "metadata": b"invalid\n",
            "bytes": original.replace(b"image", b"Image"), "position": original.replace(b"[9]", b"[8]")
        }
        path.write_bytes(transforms[change])
    with pytest.raises((InferencePaused, OSError)):
        store.load("match", 10)


def test_save_atomic_even_on_full_disk(store, monkeypatch):
    store.save("task", [3])
    original = store.path.read_bytes()
    monkeypatch.setattr(os, "replace", Mock(side_effect=OSError("no space")))
    with pytest.raises(OSError):
        store.save("task", [3, 4])
    assert store.path.read_bytes() == original
    assert list(store.path.parent.iterdir()) == [store.path]


@pytest.mark.parametrize("ids", [[], [False], [-1], [248320], [248044], [248046], list(range(8))])
def test_reject_eos_or_out_of_range_prefix(store, ids):
    store.save("task", ids)
    with pytest.raises(InferencePaused):
        store.load("task", 8)


def test_identity_mismatch(store):
    assert store.load("task", 8) == ([], None)
    store.save("task", [1])
    with pytest.raises(InferencePaused):
        store.load("new", 8)


def test_directory_controls(tmp_path):
    repo = tmp_path / "app"
    repo.mkdir()
    public = tmp_path / "public"
    public.mkdir()
    public.chmod(0o755)
    for value in (repo, repo / "inside", public, Path("relative")):
        with pytest.raises(ValueError):
            WindowStore(value, repo)


def test_storage_key_scopes_build_project_weights_and_prompt(tmp_path, monkeypatch):
    assets = ["token_type.json", "merges.txt", "vocab.json", "tokenizer.json", "chat_template.jinja",
              "Qwen4-35B-A3B-Compact.strata", "Compact.gguf", "ple", "binary",
              "tools/strata_tokenizer.py", "serve/frontend.py", "metal/attention.metal"]
    for name in assets:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("A")
    e = SimpleNamespace(pack=tmp_path, control=tmp_path, weights=tmp_path / "Compact.gguf",
                        ple=tmp_path / "ple", binary=tmp_path / "binary")
    scope = {"task": "one", "base_commit": "abc"}
    key = identity(e, scope, [1, 2], 16)
    assert key == identity(e, scope, [1, 2], 16)
    with monkeypatch.context() as env:
        env.setenv("STRATA_METAL_PROMPT", "different-kernel")
        assert key != identity(e, scope, [1, 2], 16)
    assert key != identity(e, scope, [1, 3], 16)
    assert key != identity(e, scope, [1, 2], 17)
    assert key != identity(e, dict(scope, base_commit="other"), [1, 2], 16)
    for name in assets:
        (tmp_path / name).write_text("different")
        new = identity(e, scope, [1, 2], 16)
        assert new != key
        key = new


def test_partial_state_is_not_a_stop():
    frame = b"T 1\nDONE 1 4 2 3 saved\n"
    with pytest.raises(InferencePaused):
        receive(io.BytesIO(frame), 4, 1, threading.Event())
    with pytest.raises(InferencePaused):
        receive(io.BytesIO(frame), 4, 2, threading.Event(), allow_save=True)
    tokens, metrics = receive(io.BytesIO(frame), 4, 1, threading.Event(), allow_save=True)
    assert tokens == [1] and metrics["saved"]


@pytest.mark.parametrize("flags", [
    ["--compact-checkpoint", "relative"], ["--compact-restart-after", "1"],
    ["--compact-checkpoint", "/tmp/check", "--compact-restart-after", "0"],
    ["--compact-checkpoint", "/tmp/check", "--compact-restart-after", "9"],
])
def test_cli_requires_safe_scope(flags):
    from modai.core.compact_create import validate
    from orchestrator import build_parser
    args = build_parser().parse_args(["--auto-mode", "--allow-write", "--mode", "solo", "--model", MODEL,
        "--low-memory", "--no-internet", "--no-project-memory", "--trust-project-commands",
        "--strata-lab", "/tmp/lab", "--compact-create", "Demo.swift", *flags, "Create a demo"])
    with pytest.raises(ValueError):
        validate(args)


def simulated_engine(store, monkeypatch):
    """Stub only per-segment inference. Use the real store and controller."""
    engine = CompactEngine.__new__(CompactEngine)
    engine.scope = {}
    engine.store = store
    engine.stopped = threading.Event()
    engine.receipt = {"saves": 0, "restores": 0, "restarts": 0}
    engine.restart_after = 1
    engine.process = SimpleNamespace(pid=41)
    engine.event = Mock()
    engine.governor = Mock()
    engine._reap = Mock()
    engine.send = Mock()
    def start(deadline):
        assert os.fstat(store.transfer.fileno()).st_size == 0
        engine.process = SimpleNamespace(pid=42, stdout=io.BytesIO(b"RESTORED 3\n"))
    engine.start = start
    monkeypatch.setattr("modai.models.window_store.identity", lambda *a: "key")
    return engine


def test_restart_continues_only_after_roundtrip(store, monkeypatch):
    engine = simulated_engine(store, monkeypatch)
    def run(verb, ids, limit):
        if verb == "SAVE":
            assert limit == 1 and ids == [1, 2, 3]
            store.transfer.seek(0)
            store.transfer.write(b"fresh")
            return [17], dict(saved=True, prefill_ms=6, decode_ms=3)
        assert verb == "NEXT" and ids == [1, 2, 3, 17]
        assert engine.receipt["verified_cells"] == 3
        return [18, 19], dict(prefill_ms=0, decode_ms=9)
    engine._segment = run
    tokens, metrics = engine._durable([1, 2, 3], 12)
    assert tokens == [17, 18, 19] and metrics["output_tokens"] == 4
    assert metrics["prefill_ms"] == 6 and metrics["decode_ms"] == 12
    engine._reap.assert_called_once()
    engine.send.assert_called_once_with("RESTORE 3")
    assert engine.receipt["restarts"] == engine.receipt["restores"] == 1


def test_first_token_survives_interruption_without_test_restart(store, monkeypatch):
    engine = simulated_engine(store, monkeypatch)
    engine.restart_after = None

    def interrupt(verb, ids, limit):
        if verb == "SAVE":
            assert limit == 1
            store.transfer.seek(0)
            store.transfer.write(b"only valid image")
            return [17], dict(saved=True, prefill_ms=5, decode_ms=1)
        assert verb == "NEXT" and limit == 8
        raise InferencePaused("timer")

    engine._segment = interrupt
    with pytest.raises(InferencePaused, match="timer"):
        engine._durable([1, 2, 3], 12)
    assert store.load("key", 12)[0] == [17]
    engine._reap.assert_not_called()


def test_missing_next_image_cannot_overwrite_valid_prefix(store, monkeypatch):
    store.save("key", [17])
    engine = simulated_engine(store, monkeypatch)
    engine.process.stdout = io.BytesIO(b"RESTORED 3\n")
    engine._segment = Mock(return_value=([9] * 8, dict(saved=True, prefill_ms=0, decode_ms=2)))
    with pytest.raises(InferencePaused, match="snapshot size"):
        engine._durable([1, 2, 3], 12)
    assert store.load("key", 12)[0] == [17]


def test_new_invocation_does_not_replay_prompt_or_restart_twice(store, monkeypatch):
    store.save("key", [7, 8])
    engine = simulated_engine(store, monkeypatch)
    engine.process.stdout = io.BytesIO(b"RESTORED 4\n")
    engine._segment = Mock(return_value=([9], dict(prefill_ms=0, decode_ms=4)))
    tokens, metrics = engine._durable([1, 2, 3], 7)
    engine._segment.assert_called_once_with("NEXT", [1, 2, 3, 7, 8], 5)
    assert metrics["resumed_tokens"] == 2 and tokens == [7, 8, 9]
    engine._reap.assert_not_called()


@pytest.mark.parametrize("ack", [b"", b"RESTORED 2\n", b"RESTORED 3", b"READY 2048 stop\n"])
def test_wrong_restore_receipt_cannot_release_tokens(store, monkeypatch, ack):
    store.save("key", [7])
    engine = simulated_engine(store, monkeypatch)
    engine.process.stdout = io.BytesIO(ack)
    engine._segment = Mock()
    with pytest.raises(InferencePaused):
        engine._durable([1, 2, 3], 12)
    engine._segment.assert_not_called()


def test_valid_receipt_but_different_byte_cannot_release_tokens(store, monkeypatch):
    store.save("key", [7])
    engine = simulated_engine(store, monkeypatch)
    engine.process.stdout = io.BytesIO(b"RESTORED 3\n")
    engine.send = lambda line: store.transfer.write(b"changed")
    engine._segment = Mock()
    with pytest.raises(InferencePaused, match="differs"):
        engine._durable([1, 2, 3], 12)
    engine._segment.assert_not_called()


def test_repeated_greedy_output_stops_before_replacing_prefix(store, monkeypatch):
    engine = simulated_engine(store, monkeypatch)
    prefix = list(range(10)) * 2
    store.save("key", prefix)
    engine._restore = Mock()

    def step(verb, ids, limit):
        store.transfer.seek(0)
        store.transfer.write(b"new")
        start = len(ids) - 3
        return [i % 10 for i in range(start, start + limit)], dict(saved=True, prefill_ms=0, decode_ms=1)

    engine._segment = step
    with pytest.raises(InferencePaused, match="repeating"):
        engine._durable([1, 2, 3], 64)
    assert engine.receipt["repetition_at"] == 36
    assert store.load("key", 64)[0] == prefix + list(range(8))


def test_existing_loop_cannot_be_resumed(store, monkeypatch):
    engine = simulated_engine(store, monkeypatch)
    store.save("key", list(range(8)) * 3)
    engine._restore = Mock()
    with pytest.raises(InferencePaused, match="Repeated"):
        engine._durable([1, 2, 3], 64)
    engine._restore.assert_not_called()


def test_crashed_writer_and_second_controller_use_real_private_pipes(tmp_path, monkeypatch):
    """No GPU needed. Exercise descriptor inheritance, an abrupt EOF and a fresh CLI controller."""
    lab = tmp_path / "lab"
    stage = lab / "staged"
    stage.mkdir(parents=True)
    weights = tmp_path / "metal/compact/Compact.gguf"
    weights.parent.mkdir(parents=True)
    weights.touch()
    ple = tmp_path / "Qwen4-35B-A3B-PLE-Q4.gguf"
    ple.touch()
    binary = stage / "strata"
    binary.write_text(r"""#!/usr/bin/env python3
import os, sys
fd = int(os.environ["MODAI_IMAGE_FD"])
print("READY 2048 stop", flush=True)
restored = False
for command in sys.stdin:
    command = command.strip()
    if command == "SAVE 1 1,2,3":
        os.write(fd, b"first")
        print("T 17\nDONE 1 3 5 1 saved", flush=True)
    elif command == "RESTORE 3":
        os.lseek(fd, 0, 0)
        assert os.read(fd, 6) == b"first"
        restored = True
        print("RESTORED 3", flush=True)
    elif command == "NEXT 8 1,2,3,17":
        if not restored:
            os.write(fd, b"partial")
            print("T 99", flush=True)
            os._exit(1)
        print("T 18\nT 248046\nDONE 2 4 0 1 stop", flush=True)
    else:
        sys.exit(1)
""")
    binary.chmod(0o700)
    (lab / "compact.json").write_text(json.dumps(dict(
        args=[str(weights), "--modai-solo", "--ple", str(ple)], exe=str(binary),
        env={"MODAI_DENSE_CACHE_MIB": 64}, model_name=MODEL.split(":")[1])))
    state = dict(workspace=str(tmp_path / "app"), compact_create="Demo.py", test_baseline={"test": "sha"},
                 base_commit="commit", task="one")
    monkeypatch.setattr("modai.models.window_store.identity", lambda *a: "key")
    for attempt in range(2):
        engine = CompactEngine(lab, {})
        engine.governor = Mock()
        engine.governor.budget.return_value = (64, 64)
        try:
            engine.persist(tmp_path / "private", state, None, Mock())
            engine.start(time.monotonic() + 10)
            if not attempt:
                with pytest.raises(InferencePaused, match="stop receipt"):
                    engine._durable([1, 2, 3], 12)
            else:
                ids, row = engine._durable([1, 2, 3], 12)
                assert ids == [17, 18] and row["resumed_tokens"] == 1 and row["prefill_ms"] == 0
                assert engine.receipt["restores"] == 1
        finally:
            engine.close()


@pytest.mark.parametrize("extension,language", [("py", "python"), ("swift", "swift"), ("applescript", "applescript")])
def test_checkpoint_does_not_rewrite_prompt_or_generated_source(store, monkeypatch, extension, language, tmp_path):
    from modai.models import compact
    from modai.core.compact_create import project
    from modai.models.base import ModelResponse

    engine = simulated_engine(store, monkeypatch)
    engine.writer = True
    filename = "Program." + extension
    engine.scope = {"compact_create": filename, "task": "create a file"}
    engine.record, engine.control, engine.pack = {}, None, None
    engine._durable = Mock(return_value=([17, 18], {}))
    codec = Mock(side_effect=[[1, 2], "generated here\n"])
    monkeypatch.setattr(compact, "codec", codec)
    text, usage = engine.generate([dict(role="user", content="create a file")], 16)
    assert codec.call_args_list[0].args[-1] == {"messages": [dict(role="user", content="create a file")]}
    assert compact.LANGUAGES[Path(filename).suffix] == language
    assert usage == {"prompt_tokens": 2, "completion_tokens": 3}
    response = ModelResponse(content=text)
    assert project(response, tmp_path, filename)
    assert response.tool_calls[0].arguments["content"] == "generated here\n"


def test_cancelled_restart_does_not_wait_for_another_sample():
    from modai.orchestration.governor import MemoryGovernor

    stop = threading.Event()
    stop.set()
    probe = Mock()
    with pytest.raises(InferencePaused, match="cancelled"):
        MemoryGovernor({}, probe).budget(time.monotonic() + 60, 64, stop)
    probe.assert_not_called()


@pytest.mark.parametrize("name,body", [("Demo.applescript", "// Demo.app"), ("Demo.swift", "  // Demo\n// x"),
                                       ("Demo.applescript", "//\nAppleScript"),
                                       ("Demo.py", "#!/usr/bin/python3\n# To do"), ("Demo.applescript", "-- Empty")])
def test_filename_placeholder_cannot_reach_the_checkout(tmp_path, name, body):
    from modai.core.compact_create import project
    from modai.models.base import ModelResponse

    reply = ModelResponse(content=body)
    assert not project(reply, tmp_path, name)
    assert not reply.tool_calls and not (tmp_path / name).exists()
