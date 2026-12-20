"""Host-neutral regression coverage for the optional 6.24 Metal controller."""
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modai.core import compact_handoff as handoff
from modai.models import compact, conversion, grammar
from modai.models.base import ModelResponse
from modai.orchestration.scheduler import InferencePaused

LAB = Path(__file__).resolve().parents[1] / "scripts" / "compact"


@pytest.mark.parametrize("lang,line,ok", [
    (".applescript", "set n to 2\nreturn (n + 1)", True),
    (".applescript", "return \"one ]\"", True),
    (".applescript", "display notification \"hello\"", True),
    (".applescript", "set n is 4", False),
    (".applescript", "display syntax", False),
    (".applescript", "This is code", False),
    (".applescript", "return (\"unfinished", False),
    (".applescript", "-- nothing", False),
    (".py", "def f(x):\n    return x + 1", True),
    (".py", "here is some code", False),
    (".py", "x = (4]", False),
    (".swift", "let name = \"hi\"\nprint(name)", True),
    (".swift", "struct S {", False),
    (".swift", "I am a Swift program", False),
])
def test_language_boundaries(lang, line, ok):
    assert grammar.viable(line, lang, final=True) is ok


def test_partial_fence_must_be_closed():
    for s in ("di", "display", "display no", "display notification \"hi", "return 7\n``"):
        assert grammar.viable(s, ".applescript", fenced=True)
        assert not grammar.viable(s, ".applescript", final=True, fenced=True)
    assert grammar.viable("return 7\n```", ".applescript", final=True, fenced=True)
    assert not grammar.viable("<|im_start|>", ".swift")


def test_ranked_prefix_and_split_utf8():
    g = grammar.Guide.__new__(grammar.Guide)
    g.tokens = ["The", "set", "Ġn", "Ġto", "Ġ42", "Ġ\"", "Ã", "©", "\""]
    g.table = grammar.byte_map()
    g.language = ".applescript"
    g.reset([], False)
    assert g.choose([0, 1]) == 1
    assert g.choose([248046]) == -1
    g.reset([1, 2, 3], False)
    for token in [5, 6, 7, 8, 248046]:
        assert g.choose([token]) == 0
    assert g.raw.decode() == 'set n to "é"'
    assert g.stats() == dict(steps=5, changed=0, deepest_rank=0)


def ranking(first=0):
    return ("R " + " ".join(map(str, [first, *range(1, 1024)])) + "\n").encode()


def test_guide_requires_exact_native_echo_and_real_eos():
    g = Mock()
    g.choose.side_effect = [5, 0]
    send = Mock()
    pipe = BytesIO(ranking()+b"PAUSED\nT 5\n"+ranking(248044)+b"T 248044\nDONE 2 6 0 1 stop\n")
    ids, stats = compact.receive(pipe, 6, 4, threading.Event(), allow_save=True, guide=g, send=send)
    assert ids == [5] and stats["stop_id"] == 248044
    assert [c.args[0] for c in send.call_args_list] == ["PICK 5", "PICK 0"]


@pytest.mark.parametrize("data", [
    b"T 1\nDONE 1 6 1 1 saved\n", ranking(1), ranking(248320),
    ranking()+b"T 2\nDONE 1 6 1 1 saved\n", ranking()+b"DONE 0 6 1 1 blocked\n",
    ranking()+ranking(), ranking()+b"T 1\nDONE 1 6 1 1 blocked\n",
])
def test_wrong_guide_receipts_fail_closed(data):
    g = Mock()
    g.choose.return_value = 1
    with pytest.raises(InferencePaused):
        compact.receive(BytesIO(data), 6, 1, threading.Event(), allow_save=True, guide=g, send=Mock())


def test_no_legal_choice_discards_entire_candidate():
    g = Mock()
    g.choose.side_effect = [1, -1]
    data = ranking()+b"T 1\n"+ranking()+b"DONE 1 6 0 2 blocked\n"
    ids, stats = compact.receive(BytesIO(data), 6, 4, threading.Event(), allow_save=True, guide=g, send=Mock())
    assert not ids and stats["rejected"] == "grammar"


def test_expert_bounds_and_digest(tmp_path):
    data = [(i % 256, 7, 3, 2, 1, i * 10, 10, 5) for i in range(10240)]
    assert conversion.check_experts(data, 102400) == len(data)
    for row in [(1, 7, 3, 2, 1, 0, 10, 5), (0, 7, 3, 2, 1, 0, 10, 11), (0, 7, 3, 2, 1, 8, 10, 5)]:
        with pytest.raises(ValueError):
            conversion.check_experts([row]+data[1:], 102400)
    with pytest.raises(ValueError):
        conversion.check_experts(data, 102399)
    p = tmp_path / "asset"
    p.write_bytes(b"original")
    h = conversion.digest(p)
    p.write_bytes(b"changed")
    with pytest.raises(ValueError):
        conversion.digest(p, h)


def test_cli_modes_are_explicit(monkeypatch):
    import orchestrator
    from modai.models import fidelity
    check = Mock(return_value={"passed": True})
    monkeypatch.setattr(fidelity, "conversion_report", check)
    base = ["--strata-lab", "/trusted", "--compact-integrity"]
    for opts in [["--compact-replay"], ["--compact-ssd"], ["--compact-grammar"], ["--allow-write"]]:
        assert orchestrator.main(base+opts)
    check.assert_not_called()
    assert orchestrator.main(base) == 0
    check.assert_called_once_with("/trusted", None)
    assert orchestrator.main(["--compact-grammar"])
    assert orchestrator.main(["--compact-handoff", "relative.gguf"])


@pytest.mark.skipif(not shutil.which("c++"), reason="C++ unavailable")
def test_demand_plan_under_a_single_slot_budget(tmp_path):
    source = tmp_path / "plan.cpp"
    source.write_text(r"""
#include "dense_cache.hpp"
#include <cassert>
using namespace modai_dense;
struct MockPage {
    std::vector<unsigned char> bytes;
    bool save(const void* src,size_t n) {
        bytes.resize(n); std::memcpy(bytes.data(),src,n); return true;
    }
    bool load(void* dst,size_t n) {
        std::memcpy(dst,bytes.data(),n); return true;
    }
};
int main() {
    Cache<MockPage> cache;
    Stats st;
    cache.configure(block);
    cache.plan(true);
    cache.resize(block,st);
    std::vector<unsigned char> dst(block);
    auto read = [&](size_t off,size_t n,void* p) { std::memset(p,int(off),n); };
    for (int pass=0;pass<3;++pass) {
        cache.begin();
        cache.fetch(1,MiB,dst.data(),read,st);
        cache.fetch(2,block,dst.data(),read,st);
        assert(dst.front()==2 && dst.back()==2);
    }
    assert(st.hits==1 && st.saved==block && st.peak<=block);
    assert(cache.anticipate(1, MiB) && !cache.anticipate(2,block));
    cache.resize(0,st);
    assert(!cache.anticipate(1,MiB) && cache.reserved()==0);
}
""")
    binary = tmp_path / "probe"
    flags = []
    if sys.platform == "darwin":
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        flags = ["-isystem", sdk + "/usr/include/c++/v1"]
    subprocess.run(["c++", "-std=c++17", *flags, "-I", LAB, source, "-o", binary], check=True, timeout=60)
    subprocess.run([binary], check=True, timeout=20)


def test_complete_keyword_preferred_to_dead_end_and_no_open_fence():
    g = grammar.Guide.__new__(grammar.Guide)
    g.tokens, g.table, g.language = ["I", "if"], grammar.byte_map(), ".applescript"
    g.reset([], False)
    assert g.choose([0, 1]) == 1
    assert not grammar.viable("if ( {\n\n ```", ".applescript", fenced=True)
    assert not grammar.viable("if", ".applescript", final=True)


def test_ssd_report_only_counts_completed_windows(tmp_path):
    from modai.models.dense_report import summarize
    log = tmp_path / "io"
    log.write_text("MODAI advice: requests=9 accepted=2\nMODAI compact: rows=1\n"
                   "MODAI dense: bytes=90 max=80 hits=2 saved=10 reserved=8 peak=16 lost=0 dropped=0 failed=0\n"
                   "MODAI timing: stage=decode rows=1 ms=1.000 next=64\n"
                   "MODAI advice: requests=100 accepted=99\n")
    data = summarize(log)
    assert data["hints_requested"] == 9 and data["hints_accepted"] == 2
    assert data["avoided_percent"] == 10


def test_handoff_requires_current_matching_writer_profile(tmp_path, monkeypatch):
    import time
    from modai.models import calibration as cal
    from modai.models.skill_probe import STAGES
    from modai.orchestration.scheduler import ResourceSnapshot

    file = tmp_path / "local.gguf"
    file.write_bytes(b"GGUF example")
    model = "llamacpp:" + str(file)
    path = tmp_path / "profile"
    monkeypatch.setattr(cal, "profile_path", lambda: path)
    monkeypatch.delenv("MODAI_LLAMA_GPU_LAYERS", raising=False)
    snap = ResourceSnapshot(total_bytes=16 * cal.GIB, free_percent=45, swapout_pages_per_second=0)
    row = dict(model=model, stamp=str(file.stat().st_mtime_ns), bytes=file.stat().st_size,
               status="pass", seconds=2, context=4096, gpu_layers="auto", retries=0,
               min_free=30, swap_growth=0, capabilities={k: {"pass": True, "mode": "tool"} for k in STAGES},
               tasks=[dict(task=t, **{"pass": True}) for t in cal.TASKS])
    def write(timestamp):
        path.write_text(json.dumps(dict(version=2, hardware=cal.hardware(snap), time=timestamp, results=[row])))
    write(time.time())
    assert handoff.qualified(model, snap)["role"] == "writer"
    write(0)
    assert not handoff.qualified(model, snap)
    write(time.time())
    file.write_bytes(b"GGUF changed size")
    assert not handoff.qualified(model, snap)


@pytest.mark.parametrize("reason", ["cloud", "changed", "partial", "passed", "disabled", "uncalibrated", "pressure", "accepted"])
def test_handoff_one_offline_attempt_only_after_release(reason, tmp_path, monkeypatch):
    file = (tmp_path / "mini.gguf").resolve()
    file.write_bytes(b"GGUF small")
    target = "llamacpp:" + str(file)
    state = dict(isolated=True, offline=True, cloud_allowed=reason=="cloud", base_commit="abc",
                 changed_paths=["a"] if reason=="changed" else [])
    engine = Mock()
    search = SimpleNamespace(state=state, engine=engine, handoff=None if reason=="disabled" else target,
        history=dict(trials=[] if reason=="partial" else [dict(result="passed" if reason=="passed" else "format")]),
        plan=["direct"], persist=Mock())
    h = Mock(deadline=None, workspace=tmp_path, compact_create="app.py", _model_calls=1)
    h.coding_tools.mutated_paths = set()
    h.session.pending.return_value = False
    h.session.aborted = False
    monkeypatch.setattr(handoff, "MemoryGovernor", Mock())
    monkeypatch.setattr(handoff, "server_binary", lambda: "llama-server")
    monkeypatch.setattr(handoff, "_unchanged", lambda *a: True)
    monkeypatch.setattr(handoff, "measure", lambda: SimpleNamespace(
        total_bytes=16 << 30, free_percent=35, thermal="nominal",
        swapout_pages_per_second=65 if reason == "pressure" else 0))
    monkeypatch.setattr(handoff.calibration, "fits", lambda *a: True)
    monkeypatch.setattr(handoff, "qualified", lambda *a: None if reason=="uncalibrated"
                        else dict(context=2048, gpu_layers="auto"))
    monkeypatch.setattr(handoff, "integrity", lambda *a: SimpleNamespace(verdict="PASS"))
    verify = Mock(return_value=("passed", []))
    monkeypatch.setattr(handoff, "evaluate", verify)
    def client(*a):
        engine.close.assert_called_once()
        return Mock()
    monkeypatch.setattr(handoff, "LlamaCppClient", client)
    scheduler = Mock()
    scheduler.generate.return_value = ModelResponse(content="value = 3")
    monkeypatch.setattr(handoff, "LocalInferenceScheduler", lambda *a, **kw: scheduler)
    response = handoff.run(search, h, [{"role": "user", "content": "task"}], 128)
    if reason == "accepted":
        assert response.tool_calls[0].arguments["content"] == "value = 3\n"
        assert state["compact_writer"] == target
        assert handoff.run(search, h, [], 128) is None
        scheduler.generate.assert_called_once()
        verify.assert_called_once()
    else:
        assert response is None
        scheduler.generate.assert_not_called()


@pytest.mark.skipif(not shutil.which("c++"), reason="C++ unavailable")
def test_native_rank_finite_ties_and_pause(tmp_path):
    src = tmp_path / "rank.cpp"
    src.write_text(r"""
#include "interrupt.hpp"
#include "ranked.hpp"
int main() {
    std::vector<float> scores(248320, 0);
    scores[5000] = 2;
    scores[6000] = 2;
    try {
        int pick = modai_rank(scores.data(), int(scores.size()));
        std::printf("chosen %d\n", pick);
        return 0;
    } catch (...) { return 1; }
}
""")
    binary = tmp_path / "rank"
    flags = []
    if sys.platform == "darwin":
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        flags = ["-isystem", sdk + "/usr/include/c++/v1"]
    subprocess.run(["c++", "-std=c++17", *flags, "-I", LAB, src, "-o", binary], check=True, timeout=60)
    p = subprocess.run([binary], input="PAUSE\nPICK 1\nRESUME\n", text=True, capture_output=True, timeout=10)
    assert p.returncode == 0 and p.stdout.startswith("R 5000 6000 0 1 ")
    assert p.stdout.endswith("PAUSED\nchosen 6000\n")
    for invalid in ("PICK 1024", "PICK 2 extra", "PICK -2", "QUIT"):
        assert subprocess.run([binary], input=invalid+"\n", capture_output=True, text=True, timeout=10).returncode


def test_missing_terminal_marker_never_promotes_grammar(monkeypatch):
    g = Mock()
    g.choose.return_value = 0
    bad = ranking(248046) + b"T 248046\nDONE 1 6 1 1 saved\n"
    with pytest.raises(InferencePaused):
        compact.receive(BytesIO(bad), 6, 1, threading.Event(), allow_save=True, guide=g, send=Mock())


@pytest.mark.parametrize("line,ok", [
    ('open "x"', True), ("open the app folder.", False), ("run the build script", False),
    ("use scripting additions", True), ("use the app tag.", False), ('use framework "Foundation"', True),
    ('display notification "Ready!"', True), ("launch the app and wait", False),
])
def test_command_words_do_not_admit_instructions(line, ok):
    assert grammar.viable(line, ".applescript", final=True) == ok


@pytest.mark.parametrize("line,ok", [
    ("open the  -- help", False), ("set x to -- comment", False), ("set x to (1 --", False),
    ('return "a--b" -- text', True), ('open "x" -- help', True), ("-- description", True),
])
def test_comment_commits_apple_statement(line, ok):
    assert grammar.viable(line, ".applescript") == ok


def test_concise_apple_candidate_diversifies_from_external_commands():
    g = grammar.Guide.__new__(grammar.Guide)
    g.tokens, g.table, g.language = ["Open", "return", "Use"], grammar.byte_map(), ".applescript"
    g.reset([], False)
    assert g.choose([0, 1]) == 0
    g.reset([], False, concise=True)
    assert g.choose([0, 2, 1]) == 2


def test_short_condition_rejects_prose_before_waiting_for_completion():
    assert not grammar.viable("If the user is unsure, ask for help", ".applescript")
    assert grammar.viable('if {"?", "x"} contains x then return 1', ".applescript", final=True)
    assert not grammar.viable("if " + "condition " * 30, ".applescript")


def test_invalid_punctuation_outside_apple_strings():
    assert not grammar.viable("if (: @", ".applescript")
    assert grammar.viable('return "(: @"', ".applescript", final=True)
