"""Readiness history is advisory. Source generation and delivery are still live."""
from collections import Counter
import itertools
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modai.core import compact_cli as cli, compact_program, readiness_memory as cache
from modai.core.compact_create import validate
from modai.core.compact_skills import environment
from modai.models import compact, window_store
from modai.models.magnitude import StrataClient
from modai.models.readiness import check
from modai.orchestration.governor import MemoryGovernor
from modai.orchestration.scheduler import InferencePaused, ResourceSnapshot


def quiet():
    return ResourceSnapshot(free_percent=36, swapout_pages_per_second=0, thermal="nominal")


@pytest.fixture
def probe(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "fingerprint", lambda engine: "b"*64 if engine.language == ".py" else "a"*64)
    client = StrataClient(compact.MODEL, 60)
    engine = client.compact = Mock(quality="report", language=".py", governor=MemoryGovernor({}, quiet))
    engine.active.is_set.return_value = False
    engine.readiness_memory = cache.ReadinessMemory(tmp_path / "evidence")
    engine.record = {"generations": []}
    engine.answer = "result = 7"
    engine.live = "OK"

    def respond(messages, limit):
        engine.record["generations"].append(dict(output_tokens=3, visible=True))
        return (engine.live if limit == 6 else engine.answer), dict(completion_tokens=3)
    engine.generate.side_effect = respond
    try:
        yield client
    finally:
        client.http.close()


def run(client):
    record = {}
    check(client, compact.MODEL, record, 60, probe=quiet)
    return record


@pytest.mark.parametrize("reply,passed", [("result = 7", True), ("broken", False)])
def test_live_ok_and_pressure_checks_required_on_hit(probe, reply, passed):
    e = probe.compact
    e.answer = reply
    first = run(probe)
    before = e.governor.record["samples"]
    second = run(probe)
    assert first["quality_memory"]["stored"] is True and second["quality_memory"]["status"] == "hit"
    assert second["code_quality"]["passed"] is passed and second["code_quality"]["output_tokens"] == 0
    assert [call.args[1] for call in e.generate.call_args_list] == [6, 24, 6]
    assert e.governor.record["samples"] >= before + 4
    path, = e.readiness_memory.directory.glob("*.json")
    assert not path.stat().st_mode & 0o077
    assert set(json.loads(path.read_text())) == {"key", "language", "timestamp", "passed", "tokens", "checksum"}
    assert reply not in path.read_text()
    e.live = "bad"
    with pytest.raises(InferencePaused, match="no complete OK"):
        run(probe)


def test_strict_never_admits_from_memory(probe):
    run(probe)
    probe.compact.quality = "strict"
    probe.compact.answer = "bad"
    with pytest.raises(InferencePaused, match="coding challenge failed"):
        run(probe)
    assert probe.compact.generate.call_count == 4


def test_refresh_language_and_opt_out(probe):
    e = probe.compact
    run(probe)
    e.readiness_memory.refresh = True
    e.answer = "bad"
    fresh = run(probe)
    assert fresh["quality_memory"]["status"] == "refresh"
    e.readiness_memory.refresh = False
    assert run(probe)["code_quality"]["passed"] is False
    e.language = ".swift"
    assert run(probe)["quality_memory"]["status"] == "miss"
    e.readiness_memory = None
    assert "quality_memory" not in run(probe)
    assert e.generate.call_count == 9


@pytest.mark.parametrize("bad", ["invalid", "future", "expired", "negative", "changed", "link", "world", "big"])
def test_bad_memory_forces_a_new_probe(probe, bad, monkeypatch):
    e = probe.compact
    now = 120000
    monkeypatch.setattr(cache.time, "time", lambda: now)
    if bad == "negative":
        e.answer = "incorrect"
    run(probe)
    path, = e.readiness_memory.directory.glob("*.json")
    if bad == "invalid":
        path.write_text("[]")
    elif bad in ("future", "expired", "negative"):
        now += {"future": -1, "expired": cache.TTL, "negative": cache.FAILURE_TTL}[bad]
    elif bad == "changed":
        path.write_text(path.read_text().replace("true", "false"))
    elif bad == "link":
        path.rename(path.with_suffix(".old"))
        path.symlink_to(path.with_suffix(".old"))
    elif bad == "world":
        path.chmod(0o644)
    else:
        path.write_text("x"*2049)
    assert run(probe)["quality_memory"]["status"] != "hit"
    assert e.generate.call_count == 4


@pytest.mark.parametrize("change", [dict(incomplete=True), dict(visible=False), dict(rejected=True), dict(output_tokens=2)])
def test_uncertain_quality_is_never_saved(probe, change):
    e = probe.compact
    original = e.generate.side_effect

    def generate(messages, limit):
        answer = original(messages, limit)
        e.record["generations"][-1].update(change)
        return answer
    e.generate.side_effect = generate
    run(probe)
    assert not list(e.readiness_memory.directory.iterdir())


def test_environment_key_ignores_task_but_tracks_writer(monkeypatch, tmp_path):
    monkeypatch.setattr(window_store, "identity", lambda engine, scope, ids, length: repr(scope))
    e = SimpleNamespace(language=".py", control=tmp_path, adaptive_ssd=True, ceiling=64,
                        guide=None, task="private prompt")
    before = cache.fingerprint(e)
    assert e.task not in before
    e.task = "changed"
    assert cache.fingerprint(e) == before
    for name, value in (("language", ".swift"), ("ceiling", 128), ("guide", True), ("adaptive_ssd", False)):
        old = getattr(e, name)
        setattr(e, name, value)
        assert cache.fingerprint(e) != before
        setattr(e, name, old)


@pytest.mark.parametrize("language", [".py", ".swift"])
def test_two_new_cli_backends_and_refresh_validation(language):
    from orchestrator import build_parser
    parser = build_parser()
    flags = ["--model", compact.MODEL, "--auto-mode", "--mode", "solo", "--trust-project-commands",
             "--no-internet", "--allow-write", "--low-memory", "--strata-lab", "/lab",
             "--compact-create", "project"+language, "--compact-refresh", "--compact-synthesize",
             "--compact-grammar", "--compact-checkpoint", "/store", "--compact-candidates", "2", "task"]
    for extra in ([], ["--compact-learn"], ["--compact-quality", "report"],
                  ["--compact-learn", "--compact-quality", "strict"]):
        with pytest.raises(ValueError):
            validate(parser.parse_args(flags + extra))
    validate(parser.parse_args(flags + ["--compact-learn", "--compact-quality", "report"]))


@pytest.mark.parametrize("language", [".py", ".swift"])
def test_closed_cli_space(language):
    programs = {compact_program.render(ops, language) for ops in itertools.product(*cli.MENUS)}
    assert len(programs) == 90
    if language == ".py":
        for source in programs:
            compile(source, "demo.py", "exec")
    assert environment("key", language) != environment("key", ".applescript")
    with pytest.raises(ValueError):
        compact_program.render(["stdin", "word", "raw code", "count"], language)


@pytest.mark.parametrize("ops,text,expected", [
    (("stdin","line","unique","last"), "a\nb\na", "b"),
    (("stdin","integer","sort","first"), "bad 3 -75 2", "-75"),
    (("stdin","word","keep","minimum"), "z c p", "c"),
    (("stdin","word","sort","last"), "   ", ""),
])
def test_python_black_box(ops, text, expected):
    cmd = [sys.executable, "-I", "-c", cli.render(ops, ".py")]
    assert subprocess.check_output(cmd, text=True, input=text, timeout=6) == expected + "\n"


def test_cli_search_never_invents_a_missing_rank():
    guide = SimpleNamespace(choices=["argument","integer","keep","first"],
        ranks=[{"argument":4, "stdin":9}, {"integer":0}, {"keep":2, "unique":6}, {"first":5}])
    wanted = cli.requirements("Return the last distinct integer from stdin")
    assert list(compact_program.plans(guide, wanted, Counter())) == [tuple(guide.choices)]


@pytest.mark.parametrize("prefix,rejected", [
    ("TheUser'srequest: ", True), ("The user’s task: ", True), ("User prompt: ", True),
    ("let request = ", False), ("print(", False), ("// User prompt: ", False),
    ("request: ", False), ('let label = "User prompt: ', False),
])
def test_reject_only_quoted_task_with_an_invalid_prose_heading(prefix, rejected):
    from modai.models.execution import Progress
    task = "Create a tiny local command for listing document titles"
    progress = Progress(task, ".swift", set())
    progress.reset(list(range(8)))
    start = prefix if '"' in prefix else prefix + '"'
    assert progress.observe(9, start + 'unrelated words"') is None
    assert progress.observe(10, start + task + '"') == ("echo" if rejected else None)


@pytest.mark.parametrize("op", ["minimum", "maximum"])
def test_extrema_avoid_redundant_sets_only_with_ranked_permission(op):
    first = ("argument", "integer", "unique", op)
    guide = SimpleNamespace(choices=first, ranks=[{"argument":1, "stdin":4}, {"integer":3},
        {"unique":0, "sort":1, "keep":8}, {op:0}])
    task = f"Read stdin and print the {op} integer"
    wanted = cli.requirements(task)
    assert list(compact_program.plans(guide, wanted, Counter(), cli=True))[:2] == [
        first, ("stdin", "integer", "keep", op)]
    explicit = cli.requirements(task + " after taking unique values")
    assert list(compact_program.plans(guide, explicit, Counter(), cli=True))[1][2] == "unique"
    del guide.ranks[2]["keep"]
    assert all(row[2] != "keep" for row in compact_program.plans(guide, wanted, Counter(), cli=True))


def test_unavailable_apple_compiler_has_distinct_environment(monkeypatch):
    original = Path.stat
    def absent(path, *args, **kwargs):
        if path == Path("/usr/bin/osacompile"):
            raise FileNotFoundError(str(path))
        return original(path, *args, **kwargs)
    def present(path, *args, **kwargs):
        if path == Path("/usr/bin/osacompile"):
            return original(Path(sys.executable))
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "stat", absent)
    missing = environment("example", ".applescript")
    monkeypatch.setattr(Path, "stat", present)
    assert missing != environment("example", ".applescript")
