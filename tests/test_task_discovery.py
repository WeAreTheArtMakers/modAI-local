"""Behavior-level requests must be grounded in failed protected tests."""
import json
from pathlib import Path
import subprocess
import tempfile

import pytest

import orchestrator
from modai.core import task_discovery as discovery
from modai.core.harness import CodingHarness
from modai.core.staged_repair import _divisor, _edit, _examples, _input_scales, execute
from modai.models.base import ModelResponse
from modai.models.fake import ScriptedRuntime
from modai.orchestration.durable import isolated_copy
from modai.quality.independent import snapshot


def answer(value):
    return ModelResponse(content=json.dumps({"expression": value}))


@pytest.fixture
def lab(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(Path, "home", lambda: root)
    src, run = root / "source", root / "run"
    src.mkdir()
    run.mkdir()
    (src / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    (src / "money.py").write_text("def units(n):\n    return n - 1\n")
    (src / "tax.py").write_text("from money import units\n\ndef total(n):\n    return units(n) * 2\n")
    (src / "labels.py").write_text("def key(text):\n    return text.upper()\n")
    (src / "test_billing.py").write_text(
        "from money import units as quantity\nfrom tax import total\n\n"
        "def test_billing_receipt():\n    assert total(3) == 8\n\n"
        "def test_billing_stock():\n    assert quantity(3) == 4\n\n")
    (src / "test_search.py").write_text(
        "import labels as tags\n\n"
        "def test_unicode_lookup():\n    assert tags.key('Straße') == 'strasse'\n")
    state = dict(workspace=str(src), isolated=True, offline=True, discovery={},
                 staged=dict(targets=[], accepted={}, failures=[]))

    def start(task, *responses):
        if "base_commit" not in state:
            for cmd in (["init", "-q"], ["add", "."],
                        ["-c", "user.name=Test", "-c", "user.email=test@example.org",
                         "-c", "commit.gpgsign=false", "commit", "-qm", "base"]):
                subprocess.run(["git", *cmd], cwd=src, check=True)
        h = CodingHarness(runtime=ScriptedRuntime(responses), workspace=isolated_copy(src, run, state),
                          run_dir=run, task=task)
        h.coding_tools.protected = state.setdefault("test_baseline", snapshot(src, "guarded"))
        return h
    return src, state, start


def test_discovers_runtime_bindings_and_spares_downstream_source(lab):
    src, state, start = lab
    (src / "test_search.py").unlink()
    h = start("Fix incorrect billing calculations", answer("n + 1"))
    report = execute(h, state, lambda: None)
    assert report.status == "completed", report.final
    assert state["staged"]["targets"] == ["money.py:units", "tax.py:total"]
    assert list(state["staged"]["satisfied"]) == ["tax.py"]
    assert report.changed_paths == ["money.py"] and len(h.runtime.requests) == 1
    assert state["staged"]["accepted"]["money.py"]["replay_cases"] == 1
    assert (src / "tax.py").read_bytes() == (h.workspace / "tax.py").read_bytes()
    assert (src / "money.py").read_text().endswith("n - 1\n")


def test_resume_reuses_witnesses_without_repeating_rejected_methods(lab, monkeypatch):
    src, state, start = lab
    (src / "test_billing.py").unlink()
    task = "Fix Unicode matching. Unrelated symptom."
    h = start(task, answer("lower"), answer("lower"))
    report = execute(h, state, lambda: None)
    assert report.status == "paused" and not report.changed_paths
    assert state["staged"]["failures"][1]["reason"].startswith("Already rejected")
    first, second = h.runtime.requests
    assert "Unrelated" not in first["messages"][-1]["content"]
    assert "lower" in first["response_format"]["properties"]["expression"]["enum"]
    assert "lower" not in second["response_format"]["properties"]["expression"]["enum"]
    assert _examples(h.workspace, "labels.py:key", "test_search.py::test_unicode_lookup") == [
        "key('Straße') == 'strasse'"]
    monkeypatch.setattr(discovery, "_batch", lambda *a: pytest.fail("unnecessary rescan"))
    h = start(task, answer("casefold"))
    report = execute(h, state, lambda: None)
    assert report.status == "completed", report.final
    assert state["discovery"]["reused"] == 1
    assert "lower" not in h.runtime.requests[0]["response_format"]["properties"]["expression"]["enum"]
    assert state["staged"]["targets"] == ["labels.py:key"]
    assert (src / "labels.py").read_text().endswith("text.upper()\n")
    h = start("Different behavior")
    report = execute(h, state, lambda: None)
    assert report.status == "paused" and not h.runtime.requests


@pytest.mark.parametrize("case", ["passing", "unrelated", "shadowed", "setup", "wrong_assert", "multiple",
                                  "skipped", "wrong_file", "untrusted", "timeout"])
def test_no_write_without_unambiguous_failing_call(lab, case):
    src, state, start = lab
    test = src / "test_search.py"
    if case == "passing":
        (src / "labels.py").write_text("def key(text):\n    return text.casefold()\n")
    if case == "unrelated":
        test.unlink()
    if case == "shadowed":
        test.write_text("from labels import key\ndef key(text): return None\n"
                        "def test_unicode():\n    assert key('one') == 'two'\n")
    if case == "wrong_assert":
        test.write_text("from labels import key\ndef test_unicode():\n"
                        "    assert key('one') == 'ONE'\n    assert 2 == 3\n")
    if case == "multiple":
        test.write_text("from labels import key\ndef test_unicode():\n    assert key('one') == key('two')\n")
    if case == "setup":
        test.write_text(test.read_text().replace("lookup()", "lookup(missing_fixture)"))
    if case == "skipped":
        test.write_text(test.read_text().replace("    assert", "    import pytest\n    pytest.skip()\n    assert"))
    if case == "wrong_file":
        (src / "duplicate.py").write_text("def key(text):\n    return text.upper()\n")
        test.write_text("from labels import key\nfrom duplicate import key\n"
                        "def test_unicode():\n    assert key('one') == 'one'\n")
    h = start("Fix Unicode matching")
    if case == "untrusted":
        h.allow_project_commands = False
    if case == "timeout":
        h.deadline = 1
    report = execute(h, state, lambda: None)
    assert report.status == "paused", report.final
    assert not report.changed_paths and not h.runtime.requests and not state["staged"]["accepted"]
    assert not subprocess.check_output(["git", "status", "--porcelain"], cwd=h.workspace)


def test_selection_limits_and_turkish_prompt(lab):
    src, _, _ = lab
    (src / "test_many.py").write_text("from money import units\n" + "".join(
        f"def test_catalog_{i}():\n    assert units({i}) == 1\n" for i in range(discovery.LIMIT + 4)))
    candidates, count = discovery.shortlist(src, "guarded", snapshot(src, "guarded"), "Başarısız testleri bul ve düzelt")
    assert len(candidates) == discovery.LIMIT < count
    examples, _ = discovery.shortlist(src, "guarded", snapshot(src, "guarded"), "Straße eşleştirmesini düzelt")
    assert list(examples) == ["test_search.py::test_unicode_lookup"]


@pytest.mark.parametrize("flags", [[], ["--staged"], ["--allow-cloud"], ["--probe-inputs"], ["--plan"],
                                   ["--internet"], ["--model", "cloud:x"], ["--mode", "orchestra"]])
def test_cli_discovery_rejects_incompatible_modes(flags):
    base = ["--discover", "--no-internet", "--allow-write", "--trust-project-commands"]
    if "--internet" in flags:
        base.remove("--no-internet")
    if flags:
        base += ["--auto-mode"]
    assert orchestrator.main([*base, *flags, "Fix failing tests"]) != 0


def test_discover_rejects_explicit_files():
    with pytest.raises(ValueError, match="without paths"):
        discovery.shortlist(None, "guarded", {}, "Fix money.py:units")


def test_focus_keeps_related_units_and_excludes_external_symptom():
    task = "Fix accounting. Convert durations from seconds into hours. Adjust color balance."
    hint = discovery.focus(task, "test_money.py::test_accounting", "assert bill(3600) == 1",
                           "Compute hours from elapsed seconds.")
    assert "hours" in hint and "accounting" in hint and "color" not in hint


def test_decimal_slot_uses_utf8_byte_offsets_and_keeps_other_literals():
    old = "return 2 ** (-gün / 12) + 12"
    raw = ("def f(gün):\n    " + old + "\n").encode()
    _, changed = _edit(raw, old, answer("24"), "f", discovered=True)
    assert changed == raw.replace(b"/ 12", b"/ 24")
    assert _divisor("return x / 2 + y / 4") is None
    assert _divisor("return x / 0") is None
    for value in ("0", "-1", "12", "0.5", "x / 24", "1_000", "0003"):
        with pytest.raises(ValueError):
            _edit(raw, old, answer(value), "f", discovered=True)


def test_operator_reply_preserves_both_operands():
    old = "return x > 0 or y < 1"
    raw = ("def f(x, y):\n    " + old + "\n").encode()
    _, changed = _edit(raw, old, answer("and"), "f", discovered=True)
    assert changed == raw.replace(b" or ", b" and ")


def test_discovery_rechecks_exact_target_on_resume(lab):
    src, state, start = lab
    (src / "test_billing.py").unlink()
    h = start("Fix Unicode matching")
    report = execute(h, state, lambda: None)
    assert report.status == "paused" and state["discovery"]["witnesses"]
    state["discovery"]["witnesses"]["labels.py:key"]["start"] += 1
    h = start("Fix Unicode matching", answer("casefold"))
    report = execute(h, state, lambda: None)
    assert report.status == "paused" and "evidence changed" in report.final
    assert not h.runtime.requests and not report.changed_paths


def test_scale_candidates_do_not_include_expected_answer_or_current_scale():
    assert _input_scales(["total([(0, 1), (3, 12), (24, 1)]) == 72"], "total", 3) == ["1", "12", "24"]
    assert not _input_scales(["total(3) == 4"], "total", 4)
    assert not _input_scales(["other(3, 5) == 4"], "total", 4)


def test_nested_temporary_checkout_keeps_project_relative_node_ids(lab, monkeypatch):
    src, state, start = lab
    (src / "test_billing.py").unlink()
    # A parent project's pytest configuration must not change the observed node IDs.
    (src.parent / "pytest.ini").write_text("[pytest]\n")
    monkeypatch.setattr(tempfile, "tempdir", str(src.parent))
    h = start("Fix Unicode matching", answer("casefold"))
    report = execute(h, state, lambda: None)
    assert report.status == "completed", report.final
    assert state["staged"]["accepted"]["labels.py"]["test"] == "test_search.py::test_unicode_lookup"
