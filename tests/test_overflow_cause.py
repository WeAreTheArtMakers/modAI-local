"""An overflow caused by a flex row that will not wrap names the row, not only the item it pushes out.

Observed (Gemma 4 E2B, a bakery menu): three items with min-width 250px in a row that
`@media (min-width: 768px) { .bread-list { flex-wrap: nowrap; } }` kept on one line. The hint said to add
max-width and overflow-x to the item; three repairs did exactly that and the tablet layout stayed broken.
"""

import json
from pathlib import Path

from modai.core.harness import CodingHarness
from modai.models.fake import ScriptedRuntime
from modai.quality.project import CheckResult, VerificationReport
from tools.browser_gate import overflow_fix

CSS = """.bread-list {
    display: flex;
    gap: 20px;
    flex-wrap: wrap;
}

.bread-item {
    flex: 1;
    min-width: 250px;
}

@media (min-width: 768px) {
    .bread-list {
        flex-wrap: nowrap;
    }
}
"""
ERROR = ("tablet (768x1024): horizontal overflow 966>768 — likely offender: div.bread-item (element width 292px, "
         "overflow 198px). Cause: its flex row div.bread-list does not wrap (3 items, min-width 250px each). Fix: set "
         "flex-wrap: wrap on .bread-list, also inside @media rules that set nowrap, or lower min-width on .bread-item.")


def test_the_hint_names_the_row_when_a_row_is_the_cause():
    assert overflow_fix({"selector": "div.bread-item", "minWidth": "250px",
                         "row": {"selector": "div.bread-list", "items": 3}}) == ERROR.split("overflow 198px). ")[1]
    assert overflow_fix({"selector": "table.tools-table", "row": None}) == (
        "Fix: add max-width:100%; overflow-x:auto or clip with overflow:hidden.")


def test_the_repair_shows_the_media_rule_that_sets_nowrap(tmp_path: Path):
    (tmp_path / "styles.css").write_text(CSS, encoding="utf-8")
    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="Build a responsive landing page", retry_backoff_seconds=0)
    report = VerificationReport("FAIL", [CheckResult("browser_quality", "FAIL", [ERROR], {})], 1, [])
    payload = json.loads(harness._build_repair_context(report).split("\n\nMake the smallest")[0])
    entry = payload["failures"][0]["errors"][0]
    assert entry["cause"]["selector"] == "div.bread-list"
    assert entry["cause"]["rules"] == [{"file": "styles.css", "line": 13,
                                        "code": ".bread-list {\n        flex-wrap: nowrap;\n}"}]
    assert entry["recommended_actions"][0].startswith("set 'flex-wrap: wrap' on 'div.bread-list'")


BOX_ERROR = ("mobile (390x844): horizontal overflow 412>390 — likely offender: div.bread-item (element width 392px, "
             "overflow 22px). Cause: padding and border add 42px to its width (box-sizing: content-box), so it is wider "
             "than its container (350px). Fix: add box-sizing: border-box to .bread-item, or to *, *::before, *::after.")


def test_padding_on_a_full_width_box_is_named_as_the_cause():
    """Observed (take 9): `.bread-item { min-width: 100%; padding: 20px; border: 1px }` overflowed every phone."""
    offender = {"selector": "div.bread-item", "box": {"extra": 42, "inner": 350}, "row": None}
    assert overflow_fix(offender) == BOX_ERROR.split("overflow 22px). ")[1]


def test_the_repair_for_a_content_box_overflow_asks_for_border_box(tmp_path: Path):
    (tmp_path / "styles.css").write_text(".bread-item {\n    min-width: 100%;\n    padding: 20px;\n}\n", encoding="utf-8")
    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="Build a responsive landing page", retry_backoff_seconds=0)
    report = VerificationReport("FAIL", [CheckResult("browser_quality", "FAIL", [BOX_ERROR], {})], 1, [])
    payload = json.loads(harness._build_repair_context(report).split("\n\nMake the smallest")[0])
    entry = payload["failures"][0]["errors"][0]
    assert entry["recommended_actions"][0].startswith("add 'box-sizing: border-box' to 'div.bread-item'")
    assert "cause" not in entry and entry["source"]["file"] == "styles.css"
