"""A small insertion still uses the normal edit and verification pipeline."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modai.core.ssd_edit import insertion, propose
from modai.models.base import ModelResponse
from modai.models import metal

BLOCK = "def twice(value):\n    return value * 2"
PLAN = ("x.py", BLOCK, 1)
SCHEMAS = [{"function": {"name": "edit"}}]


def test_source_must_be_explicit_current_unique_and_unsteered(tmp_path):
    tools = SimpleNamespace(mutated_paths=set(), read=Mock(return_value={"content": "import os\n"+BLOCK}))
    h = SimpleNamespace(ssd_focused=True, narrow_edit=True, focused_source=("x.py", BLOCK),
                        coding_tools=tools, session=SimpleNamespace(pending=lambda: False, aborted=False),
                        task="Edit only x.py twice(value). Insert before line 3", workspace=tmp_path)
    assert insertion(h, SCHEMAS) == PLAN
    h.task = "Sadece düzenle x.py twice(value). 3. satırdan önce ekle"
    assert insertion(h, SCHEMAS) == PLAN
    h.task += ". Insert before line 2"
    assert insertion(h, SCHEMAS) is None
    assert insertion(h, []) is None
    h.task = "Edit only x.py twice(value). Insert before line 1"
    assert insertion(h, SCHEMAS) is None
    h.task = "Insert before line 3"
    h.session.aborted = True
    assert insertion(h, SCHEMAS) is None
    h.session.aborted = False
    tools.read.return_value = {"content": BLOCK+"\n"+BLOCK}
    assert insertion(h, SCHEMAS) is None
    tools.read.return_value = {"content": "import os\n"+BLOCK}
    (tmp_path / "AGENTS.md").write_text("Project-specific instructions")
    assert insertion(h, SCHEMAS) is None


def test_convert_one_insertion_into_an_exact_edit():
    response = ModelResponse(content="if value is None:\n    return 0")
    runtime = SimpleNamespace(generate=Mock(return_value=response))
    reply, ok = propose(runtime, "Handle None", PLAN)
    assert ok and not reply.content and len(reply.tool_calls) == 1
    call = reply.tool_calls[0]
    assert call.name == "edit" and call.arguments["path"] == "x.py"
    assert call.arguments["edits"] == [{"old": BLOCK, "new":
        "def twice(value):\n    if value is None:\n        return 0\n    return value * 2"}]
    assert runtime.generate.call_args.args[1] == []


@pytest.mark.parametrize("response", [
    ModelResponse(content="return 0", truncated=True),
    ModelResponse(content="return 0", stop_reason="length"),
    ModelResponse(content="return 0", tool_calls=[Mock()]),
    ModelResponse(content="if x:"), ModelResponse(content=""), ModelResponse(content="\npass\n"*19),
])
def test_incomplete_or_mixed_reply_never_becomes_an_edit(response):
    runtime = SimpleNamespace(generate=Mock(return_value=response))
    assert not propose(runtime, "Handle None", PLAN)[1]


def test_post_load_wait_restarts_after_paging(monkeypatch):
    clock = [0]
    samples = iter([0, 0, 501, 0, 0, 0])
    monkeypatch.setattr(metal.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(metal.time, "sleep", lambda seconds: clock.__setitem__(0, clock[0]+seconds))
    monkeypatch.setattr(metal, "host_overload", lambda: None)
    monkeypatch.setattr(metal, "sample", lambda s: {"thermal": "fair"})
    monkeypatch.setattr(metal, "mac_resource_snapshot", lambda **kw:
                        SimpleNamespace(free_percent=35, swapout_pages_per_second=next(samples)))
    assert metal.settle_ssd_server(100, lambda: False) == 2.5
    with pytest.raises(metal.InferencePaused):
        metal.settle_ssd_server(100, lambda: True)


def test_small_window_measures_the_actual_insertion_and_runs_pytest(tmp_path):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    from modai.quality.independent import snapshot

    project = tmp_path / "repo"
    project.mkdir()
    (project / "x.py").write_text("# Example\n" + BLOCK + "\n")
    (project / "test_calc.py").write_text("from x import twice\ndef test_none(): assert twice(None) == 0\n")
    runtime = ScriptedRuntime([])
    runtime.model = "llamacpp:sample"
    runtime.generate = Mock(return_value=ModelResponse(content="if value is None:\n    return 0"))
    h = CodingHarness(runtime=runtime, workspace=project, run_dir=tmp_path / "run",
                      context_size=2048, compaction_reserve_tokens=800, allow_project_commands=True,
                      task="Edit only x.py. Fix twice(value). Insert before line 3 to handle None.",
                      write_allowed=True)
    h.coding_tools.protected = snapshot(project, "guarded")
    h.focus_local = h.ssd_focused = True
    result = h.run()
    assert result.status == "completed", result.final
    assert result.final == "Insertion passed protected tests."
    assert runtime.generate.call_count == 1
    assert "if value is None" in (project / "x.py").read_text()
