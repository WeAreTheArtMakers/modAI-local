"""Keep list and search row budgets consistent, including empty directories."""
import pytest

from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy
from modai.core.relation_repair import limit_options, validated


@pytest.mark.parametrize("method,key", [("ls", "entries"), ("find", "matches")])
@pytest.mark.parametrize("count,limit", [(0,-1), (0,-8), (6,-2), (6,-1), (6,0), (6,1), (6,6), (6,7)])
def test_listing_limit(tmp_path, method, key, count, limit):
    folder = tmp_path / "src"
    folder.mkdir()
    names = [f"src/{n}.txt" for n in range(count)]
    for name in names:
        (tmp_path / name).touch()
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities()), tmp_path / "logs")
    page = getattr(tools, method)(path="src", limit=limit)
    assert page[key] == names[:max(0, limit)]
    assert page["truncated"] is (count > max(0, limit))


def test_budget_policy_rejects_false_fixes():
    old = "    def ls(self, path: str, limit: int = 3):"
    code = "class A:\n" + old + "\n        return []"
    case = {"relation": ["negative_limit", "A", "ls"]}
    assert limit_options() == ["max(0, limit)", "max(limit, 0)"]
    for item in ("abs(limit)", "min(0, limit)", "0", "limit"):
        assert not validated(case, {"strategy": item}, code, old)
    assert validated(case, {"strategy": "max(0, limit)"}, code, old)
