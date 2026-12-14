"""Reproduce read-only contract violations without modifying the protected test."""
import ast
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from modai.core.relation_repair import boundary_options, validated
from modai.core.review_repair import propose
from modai.quality.review import replay, review_group
from modai.quality.review_relations import compare, sites
from modai.quality.independent import snapshot
from modai.models.base import ModelResponse
from modai.orchestration.durable import git
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy


@pytest.mark.parametrize("name", ["find", "ls"])
def test_listing_distinguishes_exact_fit_from_more_files(tmp_path, name):
    root = tmp_path / "project"
    root.mkdir()
    tools = CodingTools(root, ToolPolicy(Capabilities()), tmp_path / "logs")
    read = getattr(tools, name)
    key = "matches" if name == "find" else "entries"
    for count in range(4):
        result = read(limit=2)
        assert result["truncated"] is (count > 2)
        assert result[key] == ["0", "1"][:count]
        (root / str(count)).touch()


def test_real_search_handles_option_shaped_patterns(tmp_path):
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities()), tmp_path / "logs")
    (tmp_path / "use.md").write_text("modai --auto-model\nÇalışma\n", encoding="utf-8")
    for pattern in ("--auto-model", "--help", "-{0}modai", "Çal.şma"):
        result = tools.grep(pattern, glob="*.md")
        assert bool(result["matches"]) == (pattern != "--help")
        assert result["truncated"] is False


def test_unobserved_or_unstable_results_cannot_pass():
    assert compare("regex_option", {"matches": "", "truncated": False}, {"pattern": "abc"}, None) is None
    baseline = {"entries": ["a", "b"], "truncated": False}
    assert compare("page_boundary", baseline, {}, lambda limit: {"entries": [], "truncated": False}) is None
    # A superficial change to the flag would hide actual overflow.
    def no_flag(limit):
        return {"entries": baseline["entries"][:limit], "truncated": False}
    assert compare("page_boundary", baseline, {}, no_flag) is None
    assert compare("page_boundary", dict(baseline, truncated=True), {}, no_flag) is None


def test_counterexamples_prune_bad_comparisons_and_ambiguous_edits():
    accepted = boundary_options()
    assert "> limit" in accepted and ">= limit" not in accepted
    old = "        args.extend([pattern, str(folder)])"
    spec = {"relation": ["regex_option", "ReadOnly", "grep"]}
    assert not validated(spec, {"token": "-F"}, old, old)
    assert not validated(spec, {"token": "--"}, old + "\n" + old, old)
    assert not list(sites(ast.parse("class Other:\n    def grep(self, pattern): return 0").body[0]))


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "app"
    root.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for key in ("MODAI_REVIEW_MAX_TESTS", "PYTEST_ADDOPTS", "MODAI_PYTEST_TIMEOUT"):
        monkeypatch.delenv(key, raising=False)
    git(root, "init", "-q")
    (root / "files.py").write_text(
        'class Directory:\n'
        '    def __init__(self, root): self.root = root\n'
        '    def ls(self, limit=5):\n'
        '        entries = []\n'
        '        for item in sorted(self.root.rglob("*")):\n'
        '            entries.append(item.name)\n'
        '            if len(entries) >= limit:\n'
        '                break\n'
        '        return {"entries": entries, "truncated": len(entries) >= limit}\n'
        '    def find(self, limit=5):\n'
        '        rows = [x.name for x in sorted(self.root.rglob("*"))][:limit]\n'
        '        return {"matches": rows, "truncated": len(rows) >= limit}\n', encoding="utf-8")
    (root / "test_list.py").write_text(
        'from files import Directory\n'
        'def test_read(tmp_path):\n'
        '    for name in ["a", "b", "c"]: (tmp_path / name).touch()\n'
        '    view = Directory(tmp_path)\n'
        '    assert view.ls()["entries"] == view.find()["matches"]\n', encoding="utf-8")
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "case")
    return root


def test_group_replays_every_member_and_never_writes_partial_proposal(project):
    from modai.core.harness import CodingHarness
    from modai.models.fake import ScriptedRuntime
    from modai.quality.review import investigate

    baseline = snapshot(project, "guarded")
    case = investigate(project, baseline, "guarded", trusted=True, deadline=None,
                       record=lambda *args, **kwargs: None, cancelled=lambda: False, batch=True)
    assert len(review_group(case)) == 2
    assert replay(project, baseline, case, trusted=False).verdict == "FAIL"
    answer = ModelResponse(content=json.dumps({"condition": "> limit"}))
    for abstain in (True, False):
        replies = [answer, ModelResponse(content='{"condition":""}') if abstain else answer]
        agent = CodingHarness(workspace=project, run_dir=project.parent / str(abstain),
                              task="Find and repair multiple bugs", runtime=ScriptedRuntime(replies),
                              max_auto_skills=0)
        agent.coding_tools.protected = baseline
        result = propose(agent, case, 1)
        assert not git(project, "status", "--porcelain")
        if abstain:
            assert result is None
            continue
        assert len(result.tool_calls) == 1
        changes = result.tool_calls[0].arguments
        assert len(changes["edits"]) == 2
        agent.coding_tools.edit(changes["path"], changes["edits"][:1])
        assert replay(project, baseline, case, trusted=True).verdict == "FAIL"
        agent.coding_tools.edit(changes["path"], changes["edits"][1:])
        passed = replay(project, baseline, case, trusted=True)
        assert passed.verdict == "PASS" and len(passed.details["diagnostics"]) == 2
    with patch("modai.quality.review._run", side_effect=AssertionError("bad group executed")):
        for related in ([], [case], [case["related"][0]] * 4, [dict(case["related"][0], path="other.py")]):
            assert replay(project, baseline, dict(case, related=related), trusted=True).verdict == "FAIL"
        invalid = dict(review_group(case)[0], relation=None)
        assert replay(project, baseline, invalid, trusted=True).verdict == "FAIL"


def test_missing_observation_never_counts_as_repair(project):
    baseline = snapshot(project, "guarded")
    case = dict(node="test_list.py::test_read", path="files.py", exception="PageBoundaryError",
                line=8, relation=["page_boundary", "Missing", "ls"])
    assert replay(project, baseline, case, trusted=True).verdict == "FAIL"
