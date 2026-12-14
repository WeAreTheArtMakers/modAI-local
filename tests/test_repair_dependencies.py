"""Reused edits must agree on reachable project imports."""

from unittest.mock import patch

import pytest

from modai.quality import repair_dependencies, solutions
from modai.quality.repair_context import conditions


def profile(root, code="from fields import KEY", name="main.py", **kw):
    code += "\ndef f(d): return d[KEY] + 3\n"
    return conditions(code, [2], {}, root=root, path=name, **kw).get(2)


def test_dependency_history_separates_even_identical_patches_and_reverts(tmp_path, monkeypatch):
    monkeypatch.delenv("MODAI_REPAIR_LEARNING", raising=False)
    db = tmp_path / "history"
    fields = tmp_path / "fields.py"
    for value in ("old", "new"):
        fields.write_text(f'KEY = "{value}"\n')
        ctx = profile(tmp_path)
        if value == "new":
            assert solutions.assess(db, "k", {"e": ctx})["reason"] == "dependency_changed"
        assert solutions.record(db, "same", [("k", "e", value == "old")], contexts={("k", "e"): ctx})
    assert not solutions.assess(db, "k", {"e": ctx})["choice"]
    fields.write_text('# a comment\nKEY="old"')
    (tmp_path / "unrelated.py").write_text("extra = 1")
    assert solutions.assess(db, "k", {"e": profile(tmp_path)})["choice"] == "e"
    assert b"fields.py" not in db.read_bytes()
    fields.unlink()
    assert solutions.assess(db, "k", {"e": profile(tmp_path)})["reason"] == "dependency_changed"


def test_package_cycle_relative_alias_and_src(tmp_path):
    pkg = tmp_path / "src" / "pkg"
    pkg.mkdir(parents=True)
    init = pkg / "__init__.py"
    init.write_text("")
    (pkg / "api.py").write_text("from . import settings as cfg\nKEY = cfg.field")
    settings = pkg / "settings.py"
    settings.write_text("import pkg.api\nfield='a'")
    def current():
        return profile(tmp_path, "from pkg.api import KEY")
    original = current()
    assert original
    settings.write_text("import pkg.api\nfield='b'")
    assert current() != original
    settings.write_text("import pkg.api\nfield='a'")
    assert current() == original
    init.write_text("flag=True")
    assert current() != original


@pytest.mark.parametrize("kind", ["link", "large", "syntax", "budget", "untracked", "sensitive"])
def test_incomplete_graph_does_not_rank(tmp_path, monkeypatch, kind):
    source = tmp_path / "fields.py"
    source.write_text("KEY='a'")
    kwargs = {}
    if kind == "link":
        link = tmp_path / "api.py"
        link.symlink_to(source)
        assert profile(tmp_path, "from api import KEY") is None
        return
    if kind == "large":
        source.write_bytes(b" " * 512001)
    if kind == "syntax":
        source.write_text("KEY=(")
    if kind == "budget":
        monkeypatch.setattr(repair_dependencies, "MAX_FILES", 0)
    if kind == "untracked":
        kwargs["tracked"] = set()
    if kind == "sensitive":
        source.rename(tmp_path / "credentials.py")
        assert profile(tmp_path, "from credentials import KEY", profile="strict") is None
        return
    assert profile(tmp_path, **kwargs) is None


def test_empty_graph_cannot_match_old_unscoped_evidence(tmp_path, monkeypatch):
    monkeypatch.delenv("MODAI_REPAIR_LEARNING", raising=False)
    db = tmp_path / "db"
    code = "from fields import KEY\ndef f(d): return d[KEY] + 3\n"
    before = conditions(code, [2], {})[2]
    assert solutions.record(db, "old", [("s", "e", True)], contexts={("s", "e"): before})
    assert solutions.assess(db, "s", {"e": profile(tmp_path)})["reason"] == "dependency_changed"


def test_clone_uses_own_budget_and_checks_head(tmp_path):
    from modai.orchestration.durable import isolated_copy
    (tmp_path / ".git").mkdir()
    with patch("modai.orchestration.durable.git", side_effect=[b"", b"a", b"", b"", b"b"]) as git:
        with pytest.raises(ValueError, match="changed"):
            isolated_copy(tmp_path, tmp_path / "run", {})
        clone = git.call_args_list[2]
        assert clone.args[1] == "clone" and clone.kwargs["timeout"] == 420
        assert "--no-local" in clone.args
        assert not git.call_args_list[1].kwargs
