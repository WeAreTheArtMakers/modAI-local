"""A project's location must not change which descendants the user can see."""
import ast

import pytest

from modai.core.relation_repair import validated
from modai.quality import relocation
from modai.quality.review_relations import sites
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy


@pytest.mark.parametrize("method", ["ls", "find"])
def test_external_parent_is_irrelevant_but_internal_exclusions_still_apply(tmp_path, method):
    for parent in ("ordinary", "build", "coverage", "dist", "node_modules", ".venv"):
        root = tmp_path / parent / "repo"
        root.mkdir(parents=True)
        (root / "src").mkdir()
        (root / "src" / "visible.txt").write_text("visible", encoding="utf-8")
        for inner in ("build", "dist", "node_modules", ".venv"):
            (root / "src" / inner).mkdir()
            (root / "src" / inner / "hidden.txt").touch()
        tools = CodingTools(root, ToolPolicy(Capabilities()), tmp_path / "logs")
        run = getattr(tools, method)
        key = "entries" if method == "ls" else "matches"
        assert [p.rstrip("/") for p in run()[key]] == ["src", "src/visible.txt"]
        assert run(path="src")[key] == ["src/visible.txt"]
        assert run(limit=1)["truncated"] is True
        assert run(path="src/build")[key] == []


class Catalog:
    def __init__(self, workspace):
        self.workspace = workspace

    def ls(self):
        return {"entries": [child.name for child in self.workspace.rglob("*")
                            if not {"artifacts"}.intersection(child.parts)],
                "truncated": False}


def test_relocation_varies_parent_from_exclusion_set_and_copies_no_content(tmp_path):
    directory = tmp_path.resolve() / "fixture"
    directory.mkdir()
    (directory / "file").write_text("original", encoding="utf-8")
    view = Catalog(directory)
    seen = []

    def rerun(mirror):
        assert (mirror.workspace / "file").read_bytes() == b""
        seen.append(mirror.workspace)
        return mirror.ls()

    assert relocation.check(Catalog.ls, view, view.ls(), rerun) is False
    assert any(p.parent.name == "artifacts" for p in seen)
    assert all(not p.exists() for p in seen)
    assert view.workspace == directory and (directory / "file").read_text(encoding="utf-8") == "original"
    for entry in ("../other", "/", "", "missing"):
        result = dict(entries=[entry], truncated=False)
        assert relocation.check(Catalog.ls, view, result, lambda *_: pytest.fail("unsafe path")) is None


def test_only_the_iterator_filter_is_eligible_and_candidate_must_be_a_path_expression():
    text = ('class Files:\n'
            '    def find(self):\n'
            '        ignored = {"cache"}\n'
            '        for entry in self.workspace.rglob("*"):\n'
            '            if len(entry.parts) > 4: continue\n'
            '            if ignored.intersection(entry.parts): continue\n')
    assert list(sites(ast.parse(text).body[0])) == [("relocation", "find", 6)]
    case = dict(relation=["relocation", "Files", "find"], line=6)
    old = text.splitlines()[5]
    edit = validated(case, {"expression": "entry.relative_to(self.workspace).parts"}, text, old)
    assert edit["new"] == "            if ignored.intersection(entry.relative_to(self.workspace).parts): continue"
    for wrong in ("entry.parts", "entry.unlink()", "self.workspace.parts + entry.parts",
                  "entry.relative_to(self.workspace).parts or True", "a = 1", "outside.parts"):
        assert not validated(case, {"expression": wrong}, text, old)


@pytest.mark.parametrize("second", ["entry", "other"])
def test_shared_expression_is_revalidated_for_each_loop_or_whole_proposal_is_discarded(tmp_path, second):
    from modai.core.harness import CodingHarness
    from modai.core.review_repair import propose
    from modai.models.base import ModelResponse
    from modai.models.fake import ScriptedRuntime

    root = tmp_path / "app"
    root.mkdir()
    text = ('class Listing:\n'
            '    def ls(self):\n'
            '        for entry in self.workspace.rglob("*"):\n'
            '            if any(p in {"skip"} for p in entry.parts): continue\n'
            '    def find(self):\n'
            f'        for {second} in self.workspace.rglob("*"):\n'
            '            if {"skip"}.intersection(' + second + '.parts): continue\n')
    path = root / "listing.py"
    path.write_text(text, encoding="utf-8")
    spec = dict(node="test_view.py::test_start", path="listing.py", exception="RelocationError")
    case = dict(spec, line=4, relation=["relocation", "Listing", "ls"],
                related=[dict(spec, line=7, relation=["relocation", "Listing", "find"])])
    runtime = ScriptedRuntime([
        ModelResponse(content='{"expression":"entry.relative_to(self.workspace).parts"}'),
        ModelResponse(content='{"expression":""}'),
    ])
    agent = CodingHarness(workspace=root, run_dir=tmp_path / "run", task="Review project",
                          runtime=runtime, max_auto_skills=0)
    agent.coding_tools.protected = {}
    reply = propose(agent, case, 1)
    assert path.read_text(encoding="utf-8") == text
    if second == "entry":
        assert len(runtime.requests) == 1
        assert len(reply.tool_calls[0].arguments["edits"]) == 2
    else:
        assert len(runtime.requests) == 2
        assert reply is None
