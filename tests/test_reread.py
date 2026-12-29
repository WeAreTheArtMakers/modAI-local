"""A model that reads one file again and again in shifted ranges gets larger pieces, a hint and in the end a stop."""
import json
from types import SimpleNamespace

from modai.core.budget import allocate
from modai.core.harness import VIEW_LIMIT, CodingHarness
from modai.models.base import ModelResponse, ToolCall
from modai.models.fake import ScriptedRuntime
from modai.orchestration.scheduler import ResourceSnapshot

CALM = ResourceSnapshot(free_percent=50)
HINT = "have now read these unchanged lines"


def test_large_window_keeps_reads_large_when_it_is_nearly_full():
    assert [allocate(16384, 2048, phase, CALM, 10, used)["tool_excerpt"]
            for phase in ("inspect", "implement", "repair") for used in (3000, 14000)] == [2000] * 6


def test_memory_pressure_still_makes_reads_smaller():
    tight = ResourceSnapshot(free_percent=17, swapout_pages_per_second=70)
    assert allocate(16384, 2048, "implement", tight, 10, 14000)["tool_excerpt"] == 1000


def test_small_windows_are_unchanged():
    assert allocate(8192, 2048, "implement", CALM, 10, 1000)["tool_excerpt"] == 1000
    assert allocate(8192, 2048, "implement", CALM, 10, 7000)["tool_excerpt"] == 500


def test_shifted_ranges_count_as_the_same_lines():
    agent = SimpleNamespace(_line_views={})

    def views(first, last, path="a.py"):
        return CodingHarness._views(agent, dict(path=path, start_line=first, end_line=last))
    assert [views(1, 50), views(40, 90), views(41, 50), views(41, 90), views(1, 50, "b.py"), views(200, 199)] == [
        1, 1, 3, 2, 1, 0]


def run(root, calls):
    root = root / "src"
    root.mkdir()
    (root / "a.py").write_text("".join(f"value_{i} = {i}\n" for i in range(1, 61)))
    runtime = ScriptedRuntime([ModelResponse(tool_calls=[ToolCall(str(i), name, args)])
                               for i, (name, args) in enumerate(calls)] + [ModelResponse(content="Done.")] * 6)
    harness = CodingHarness(runtime=runtime, workspace=root, run_dir=root.parent / "run", task="Fix value_30 in a.py",
                            allow_project_commands=False, model_retries=0, retry_backoff_seconds=0)
    return harness.run(), runtime


def shifted(n):
    return [("read", dict(path="a.py", start_line=1 + i, end_line=60)) for i in range(n)]


def test_shifted_reads_get_a_hint_and_then_stop(tmp_path):
    result, runtime = run(tmp_path, shifted(20))
    assert len(runtime.requests) == VIEW_LIMIT
    assert result.status == "needs_attention" and "without an edit" in result.final
    texts = [json.dumps(r["messages"]) for r in runtime.requests]
    assert [HINT in t for t in texts] == [False] * 3 + [True] * 3


def test_reading_a_file_in_order_twice_is_fine(tmp_path):
    pieces = [("read", dict(path="a.py", start_line=n, end_line=n + 9)) for n in range(1, 60, 10)]
    _, runtime = run(tmp_path, pieces + [("read", {**a, "end_line": a["end_line"] - 1}) for _, a in pieces])
    assert HINT not in json.dumps(runtime.requests[-1]["messages"])


def test_an_edit_starts_the_count_again(tmp_path):
    edit = [("edit", dict(path="a.py", edits=[dict(old="value_30 = 30", new="value_30 = 31")]))]
    _, runtime = run(tmp_path, shifted(2) + edit + [("read", dict(path="a.py", start_line=5 + i, end_line=60)) for i in range(2)])
    assert HINT not in json.dumps(runtime.requests[-1]["messages"])
