"""Reverse-declared APIs, row maps, dependency invalidation and path isolation."""
from dataclasses import replace
import hashlib
from pathlib import Path

import pytest

from modai.core import function_synthesis as synth
from modai.core import adaptive_solver, transform_solver
from modai.core.compact_create import fresh


def contracts(root):
    (root / "ndjson").mkdir()
    (root / "ndjson/__init__.py").touch()
    file = root / "test_rows.py"
    file.write_bytes((Path(__file__).resolve().parents[1] / "scripts/lab/ndjson/contracts.py").read_bytes())
    protected = {file.name: hashlib.sha256(file.read_bytes()).hexdigest()}
    return synth.discover(root, protected, file.name), protected


def build(specs, hints=None):
    rows, recipes = [], {}
    sources = synth.build(specs, lambda: None, rows, hints=hints or {}, recipes=recipes,
                          ranks=[("map", "json")] * len(specs))
    return sources, rows, recipes


def test_package_dependency_order_and_common_prefix(tmp_path):
    specs, protected = contracts(tmp_path)
    sources, rows, recipes = build(specs)
    assert [r["order"] for r in rows] == [3, 2, 1]
    assert [r["parents"] for r in rows] == [[1], [2], []]
    assert rows[0]["depth"] == 3
    assert "from ndjson.stream import normalize" in sources[specs[0].path]
    assert "from ndjson.record import canonical" in sources[specs[1].path]
    assert sum("for _row" in text for text in sources.values()) == 1
    assert len(recipes) == 3
    hints = {name: [item] for name, item in recipes.items()}
    same, stats, _ = build(specs, hints)
    assert same == sources and all(r["reused"] and not r["steps"] for r in stats)
    # Reordering callers must not change the meaning of a stored edge.
    again, stats, _ = build(list(reversed(specs)), hints)
    assert again == sources and all(r["reused"] for r in stats)
    hints[adaptive_solver.key(specs[0])][0]["requires"] = {"wrong": "stale"}
    same, stats, _ = build(specs, hints)
    assert same == sources and not stats[0]["reused"] and stats[0]["rejected_hints"]
    with pytest.raises(ValueError):
        synth.discover(tmp_path, protected)
    (tmp_path / specs[1].path).write_text("original")
    with pytest.raises(ValueError, match="fresh"):
        synth.discover(tmp_path, protected, "test_rows.py")


def test_graph_refuses_missing_prerequisites(tmp_path):
    specs, _ = contracts(tmp_path)
    with pytest.raises(transform_solver.Unsolved):
        build(specs[:2])
    poisoned = replace(specs[2], examples=tuple((args, "unsupported" + expected)
                                               for args, expected in specs[2].examples))
    with pytest.raises(transform_solver.Unsolved):
        build([*specs[:2], poisoned])


def test_graph_postpones_unknown_api(tmp_path, monkeypatch):
    specs, _ = contracts(tmp_path)
    monkeypatch.setattr(transform_solver, "next_node", lambda pending, *rest: max(pending) if 0 not in pending else 0)
    files, rows, _ = build(specs)
    assert len(files) == 3 and rows[0]["deferrals"] == 1 and all(r["checked"] for r in rows)


def test_new_package_rechecks_symlinks(tmp_path):
    specs, protected = contracts(tmp_path)
    assert all(fresh(tmp_path, s.path) for s in specs)
    (tmp_path / "ndjson").rename(tmp_path / "real")
    (tmp_path / "ndjson").symlink_to(tmp_path / "real", target_is_directory=True)
    with pytest.raises(ValueError):
        synth.discover(tmp_path, protected, "test_rows.py")
    assert not fresh(tmp_path, specs[0].path)


@pytest.mark.parametrize("bad", ["../outside.py", "a/b/c.py", "x/../a.py", "json/abc.py",
                                  "modai/bad.py", "tests/test_secret.py", "/tmp/a.py", "ok//bad.py"])
def test_no_ambiguous_package_paths(tmp_path, bad):
    assert not fresh(tmp_path, bad)
