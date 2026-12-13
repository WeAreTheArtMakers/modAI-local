"""Regression coverage for research and documented case-insensitive labels."""

import hashlib
import json
from unittest.mock import Mock

import pytest

from modai.core import research
from modai.core.harness import CodingHarness
from modai.core.line_repair import normalization_edit
from modai.models.base import ModelResponse
from modai.models.fake import ScriptedRuntime
from modai.quality.input_audit import discover


@pytest.mark.parametrize(
    "value",
    [
        "İkili arama için bisect_left kullanımını incele",
        "I\u0307kili arama",
        "ikili arama",
        "İKİLİ ARAMA",
    ],
)
def test_readme_topic(value):
    assert research.topics(value) == ["bisect"]
    assert research.topics("priority queue and " + value) == ["bisect", "heapq"]


def test_generic_research_fallback_and_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path.resolve()
    fetch = Mock(
        side_effect=[
            b"<p>Use pytest to check an assertion</p>",
            b'{"info":{"name":"pytest","version":"8.0"}}',
        ]
    )
    monkeypatch.setattr(research, "download", fetch)
    (root / "pytest.ini").touch()
    rows = research.collect(root, "Find a bug in my private project", online=True)
    assert [call.args[0] for call in fetch.call_args_list] == list(research.urls("pytest"))
    assert all(r["selection"] == "project" and r["source"] == "live" for r in rows)
    research.remember(
        root,
        dict(
            status="completed",
            verification={"verdict": "PASS"},
            delivery={"verdict": "PASS"},
            research=rows,
        ),
    )
    explicit = research.collect(root, "Check the project", ["pytest"])
    assert all("selection" not in r and r["source"] == "verified-cache" for r in explicit)
    assert research.collect(root, "İkili arama")[0]["topic"] == "bisect"
    with pytest.raises(ValueError, match="public topics"):
        research.collect(root, "Review", ["unknown"])


def test_fallback_uses_known_project_files(tmp_path):
    root = tmp_path.resolve()
    (root / "requirements.txt").write_text("httpx @ https://private.invalid/file\n")
    (root / "conftest.py").symlink_to(root / "requirements.txt")
    with pytest.raises(ValueError, match="No matching documentation"):
        research.collect(root, "Review my code")
    (root / "package.json").touch()
    assert research.project_topics(root) == ["nodejs"]
    (root / "tsconfig.json").touch()
    assert research.project_topics(root) == ["typescript"]
    (root / "requirements.txt").write_text("Pillow>=10.0\n")
    assert research.project_topics(root) == ["pillow"]


def test_doc_variant_reproduced_and_repaired(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    root = tmp_path.resolve()
    target = root / "lookup.py"
    code = (
        "def labels(value):\n    text = value.casefold()\n"
        "    return ['city'] if 'istanbul' in text else []\n"
    )
    target.write_text(code)
    test = root / "test_lookup.py"
    test.write_text(
        "import lookup as search\ndef test_lookup():\n    assert search.labels('visit istanbul') == ['city']\n"
    )
    protected = {test.name: hashlib.sha256(test.read_bytes()).hexdigest()}
    assert discover(root, protected, "guarded", trusted=True) is None
    (root / "README.md").write_text("Visit İstanbul", encoding="utf-8")
    with pytest.raises(PermissionError):
        discover(root, protected, "guarded", trusted=False)
    contract = discover(root, protected, "guarded", trusted=True)
    assert contract["audit_line"] == 2 and contract["target"] == "lookup.py:labels"
    assert [case["args"][0] for case in contract["cases"]] == [
        "visit istanbul",
        "VISIT ISTANBUL",
        "visit İstanbul",
    ]
    runtime = ScriptedRuntime(
        [ModelResponse(json.dumps({"find": "i\u0307stanbul", "replacement": "istanbul"}))]
    )
    agent = CodingHarness(
        runtime=runtime, workspace=root, run_dir=root / ".run", task="Find and fix a bug"
    )
    agent.coding_tools.protected = protected
    agent.probes = contract
    agent.audit_failure = "documented spelling"
    assert agent._verify().verdict == "FAIL"
    assert agent.run().status == "completed"
    assert target.read_text() == code.replace("casefold()", r"casefold().replace('i\u0307', 'i')")
    assert hashlib.sha256(test.read_bytes()).hexdigest() == protected[test.name]
    assert discover(root, protected, "guarded", trusted=True) is None


def test_no_repair_with_failing_control(tmp_path):
    root = tmp_path.resolve()
    (root / "README.md").write_text("İstanbul", encoding="utf-8")
    (root / "lookup.py").write_text(
        "def labels(value):\n    text = value.lower()\n    return ['city'] if value == 'istanbul' else []\n"
    )
    (root / "test_lookup.py").write_text(
        "from lookup import labels\ndef test_city():\n    assert labels('istanbul') == ['city']\n"
    )
    assert discover(root, ["test_lookup.py"], "guarded", trusted=True) is None


def test_reject_wrong_or_overbroad_repair():
    stmt = "text = value.casefold()"
    for pair in [("i", "i\u0307"), ("\u0307", ""), ("i", "a"), ("", ""), (None, "x")]:
        assert (
            normalization_edit(stmt, dict(zip(("find", "replacement"), pair)), "ikili", "İkili") is None
        )
    pair = {"find": "i\u0307", "replacement": "i"}
    for invalid in [stmt + " # note", "return value", "a=1; " + stmt, "a = value.upper()"]:
        assert normalization_edit(invalid, pair, "ikili", "İkili") is None


@pytest.mark.parametrize("other", ["['foreign']", "['city', 'new']", "None"])
def test_different_result_is_not_a_missing_label(tmp_path, other):
    root = tmp_path.resolve()
    (root / "README.md").write_text("İstanbul", encoding="utf-8")
    (root / "lookup.py").write_text(
        f"def labels(value):\n    text = value.lower()\n    return ['city'] if text == 'istanbul' else {other}\n"
    )
    (root / "test_lookup.py").write_text(
        "from lookup import labels\ndef test_city():\n    assert labels('istanbul') == ['city']\n"
    )
    assert discover(root, ["test_lookup.py"], "guarded", trusted=True) is None


def test_documentation_must_be_local_and_small(tmp_path):
    from modai.quality.case_probe import documented_words

    root = tmp_path.resolve()
    source = root / "unrelated"
    source.write_text("İstanbul", encoding="utf-8")
    doc = root / "README.md"
    doc.symlink_to(source)
    assert not documented_words(root)
    doc.unlink()
    doc.write_text("İstanbul" + " " * 512000, encoding="utf-8")
    assert not documented_words(root)
    doc.write_text("İstanbul, Welcome", encoding="utf-8")
    assert documented_words(root) == {"istanbul": "İstanbul"}


def test_audit_workspace_stays_on_the_selected_revision():
    from modai.tools.policy import Capabilities, ToolPolicy

    policy = ToolPolicy(Capabilities(write=True, test=True))
    policy.validate_command(["git", "status", "--short"])
    with pytest.raises(PermissionError, match="pull"):
        policy.validate_command(["git", "pull"])
