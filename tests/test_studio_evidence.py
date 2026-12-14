"""Studio and terminal must agree, including when the last run was interrupted."""

import hashlib
import json
from pathlib import Path
import threading

import pytest

import orchestrator
from modai.orchestration.panel import server
from modai.orchestration.studio import overview, read_run

ID = "20261214-101000-111111"


@pytest.fixture
def saved(tmp_path):
    root = tmp_path.resolve() / "customer-private"
    root.mkdir()
    runs = root.parent / "runs"
    folder = runs / ID
    folder.mkdir(parents=True)
    patch = folder / "changes.patch"
    patch.write_bytes(b"private source")
    base = "a" * 40
    state = dict(
        workspace=str(root),
        engine="coding-harness",
        model="lmstudio:private-model",
        status="completed",
        phase="complete",
        isolated=True,
        write_allowed=True,
        task="private task",
        final="private transcript",
        base_commit=base,
        patch=str(patch),
        changed_paths=["private.py"],
        usage=dict(local_tokens=345, cloud_tokens=0),
        elapsed_seconds=100,
        metrics=dict(model_calls=1),
        verification=dict(verdict="PASS", checks=[dict(name="private_check", verdict="PASS")]),
        delivery=dict(
            verdict="PASS",
            seconds=75,
            base_commit=base,
            checks=[dict(name="pytest", verdict="PASS"), dict(name="test_integrity", verdict="PASS")],
            sha256=hashlib.sha256(patch.read_bytes()).hexdigest(),
            pytest_counts=dict(passed=12),
            timings=dict(pytest=64),
            pytest_workers=2,
        ),
    )

    def save():
        (folder / "state.json").write_text(json.dumps(state))

    save()
    return runs, root, state, save


def test_report_is_read_only_project_scoped_and_matches_studio(saved, monkeypatch, capsys):
    runs, root, state, save = saved
    before = (runs / ID / "state.json").read_bytes()
    (row,) = overview(runs, root, [])["runs"]
    assert row["evidence"]["outcome"] == "Verified patch"
    assert row["evidence"]["share"] == 75
    assert row["evidence"]["command"] == f"modai --verify-delivery {ID} --trust-project-commands"
    assert "--inspect-run" in read_run(runs, root, ID, {"id": ID})["evidence"]["command"]
    monkeypatch.setattr(orchestrator, "RUNS", runs)
    monkeypatch.setattr(
        orchestrator, "Orchestrator", lambda *a, **k: pytest.fail("unexpected inference")
    )
    args = ["--workspace", str(root), "--studio-report", ID]
    assert orchestrator.main(args) == 0
    report = capsys.readouterr().out
    assert report == row["report"] and "75%" in report and "64 s / 2" in report
    assert all(value not in report for value in ("private", ID, str(root), "a" * 40, "Bearer"))
    assert (runs / ID / "state.json").read_bytes() == before
    for invalid in [
        args + ["--allow-write"],
        args + ["--internet"],
        args + ["do something"],
        args[:-1] + ["../" + ID],
        ["--workspace", str(root.parent), "--studio-report", ID],
    ]:
        assert orchestrator.main(invalid) != 0
        assert not capsys.readouterr().out


@pytest.mark.parametrize(
    "change",
    [
        "replace",
        "missing",
        "link",
        "large",
        "base",
        "review",
        "checks",
        "timeout",
        "failed",
        "cloud",
        "incomplete",
        "missing_pytest",
        "acceptance",
        "live",
    ],
)
def test_no_false_positive_patch(saved, change):
    runs, root, state, save = saved
    patch = Path(state["patch"])
    delivery = state["delivery"]
    if change == "replace":
        patch.write_bytes(b"modified")
    elif change == "missing":
        patch.unlink()
    elif change == "link":
        patch.rename(root / "elsewhere")
        patch.symlink_to(root / "elsewhere")
    elif change == "large":
        patch.write_bytes(b"a" * 2_000_001)
        delivery["sha256"] = hashlib.sha256(patch.read_bytes()).hexdigest()
    elif change == "base":
        delivery["base_commit"] = "b" * 40
    elif change == "review":
        state.update(
            cloud_review=True, opinions={"review": {"decision": "approve", "sha256": "0" * 64}}
        )
    elif change == "checks":
        delivery["checks"][-1]["verdict"] = "FAIL"
    elif change == "timeout":
        delivery["pytest_timed_out"] = True
    elif change == "failed":
        delivery["pytest_counts"]["failed"] = 1
    elif change == "cloud":
        state.update(cloud_uncertain=True)
    elif change == "incomplete":
        delivery["checks"] = []
    elif change == "missing_pytest":
        delivery["checks"].pop(0)
    elif change == "acceptance":
        state["probes"] = {"cases": [{"input": "private"}]}
    save()
    row = read_run(runs, root, ID, {"id": ID} if change == "live" else None)
    assert "Verified patch" not in row["report"]
    assert row["evidence"]["command"] == f"modai --inspect-run {ID}"


def test_pause_timeout_and_ambiguous_cloud_do_not_retry_automatically(saved):
    runs, root, state, save = saved
    Path(state.pop("patch")).unlink()
    state.update(status="paused", phase="interrupted", delivery_ticket={"sha256": "0" * 64})
    state.pop("delivery")
    save()
    assert "--recover-delivery" in read_run(runs, root, ID)["evidence"]["command"]
    state.update(
        status="needs_attention",
        phase="delivery_failed",
        delivery=dict(verdict="FAIL", pytest_timed_out=True, base_commit=state["base_commit"]),
    )
    save()
    assert "--recover-delivery" in read_run(runs, root, ID)["evidence"]["command"]
    state.update(cloud_uncertain=True)
    save()
    assert "--inspect-run" in read_run(runs, root, ID)["evidence"]["command"]
    state.pop("delivery")
    state.update(
        status="paused",
        phase="paused",
        cloud_uncertain=False,
        elapsed_seconds=float("nan"),
        review_progress=dict(partial=True, done=200, total=810),
    )
    save()
    e = read_run(runs, root, ID)["evidence"]
    assert e["discovery"] == "200/810" and e["share"] is None and e["elapsed"] is None
    assert e["outcome"] == "Paused" and "not passing" in e["hint"]


def test_failed_write_without_tools_is_not_a_rejected_patch(saved):
    runs, root, state, save = saved
    Path(state.pop("patch")).unlink()
    state.pop("delivery")
    state.update(
        status="needs_attention",
        phase="needs_attention",
        metrics=dict(model_calls=3, tool_calls=0),
        changed_paths=[],
        verification=dict(verdict="FAIL", checks=[dict(name="artifact_change", verdict="FAIL")]),
    )
    save()
    row = read_run(runs, root, ID)
    assert row["evidence"]["outcome"] == "No edit recorded"
    assert "Recorded tool calls: 0" in row["report"]
    assert "not recorded (not recorded)" not in row["report"]
    assert "--inspect-run" in row["evidence"]["command"]
    for metrics in (dict(model_calls=3), dict(model_calls=1, tool_calls=1)):
        state["metrics"] = metrics
        save()
        assert read_run(runs, root, ID)["evidence"]["outcome"] == "Checks failed"


def test_studio_export_and_session_switch_on_mobile(saved):
    from playwright.sync_api import sync_playwright

    runs, root, state, save = saved
    second = runs / "20261214-101001-111111"
    second.mkdir()
    (second / "state.json").write_text(
        json.dumps(
            dict(
                state,
                status="paused",
                phase="paused",
                patch=None,
                delivery={},
                review_progress=dict(done=200, total=810, partial=True),
            )
        )
    )
    http, link = server(runs, root, port=0)
    worker = threading.Thread(target=http.serve_forever, daemon=True)
    worker.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(accept_downloads=True)
            page.set_default_timeout(5000)
            page.goto(link)
            page.wait_for_selector("#download")
            assert "#" not in page.url
            assert page.inner_text("#outcome") == "Paused"
            assert "200/810" in page.inner_text("#view")
            page.select_option("#sessions", ID)
            assert page.inner_text("#outcome") == "Verified patch"
            page.click("summary")
            for width in (320, 390, 768, 1440):
                page.set_viewport_size(dict(width=width, height=900))
                assert page.evaluate("document.documentElement.scrollWidth") <= width
            with page.expect_download() as pending:
                page.click("#download")
            download = pending.value
            assert download.suggested_filename == "modai-evidence.md"
            assert download.path().read_text() == read_run(runs, root, ID)["report"]
            browser.close()
    finally:
        http.shutdown()
        http.server_close()
        worker.join(2)
