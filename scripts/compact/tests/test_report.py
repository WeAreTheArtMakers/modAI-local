"""Public behavioral contract for the three missing APIs."""
from label_text import normalize_label
from report_status import status_label
from report_model import model_label


def test_labels():
    assert normalize_label(text="Completed") == "completed"
    assert normalize_label(text="Running") == "running"
    assert normalize_label(text="Needs_Attention") == "needs_attention"
    assert normalize_label(text="\t  Test  MODEL\nOne  ") == "test model one"
    assert normalize_label(text=" Straße   42 ") == "straße 42"
    assert normalize_label(text=" \t ") == ""
    assert normalize_label(text="QWEN4:35B/v3") == "qwen4:35b/v3"


def test_status():
    assert status_label(record='{"status":"completed","model":"demo"}') == "completed"
    assert status_label(record='{"model":"small","status":"active"}') == "active"
    assert status_label(record='{"model":"local","status":"failed"}') == "failed"
    assert status_label(record='{"status":"  Paused  For  Review ","model":"abc"}') == "paused for review"
    assert status_label(record='{"model":"x","status":"NEEDS_ATTENTION","task":"ignore"}') == "needs_attention"
    assert status_label(record='{"status":"Straße  OK","model":"Y"}') == "straße ok"


def test_model():
    assert model_label(record='{"status":"completed","model":"local"}') == "local"
    assert model_label(record='{"model":"qwen","status":"running"}') == "qwen"
    assert model_label(record='{"model":"small","status":"failed"}') == "small"
    assert model_label(record='{"status":"unknown","model":"  Llama  3:8B "}') == "llama 3:8b"
    assert model_label(record='{"model":" Straße   É ","status":"ok","task":"private"}') == "straße é"
    assert model_label(record='{"status":"active","model":"Strata:QWEN4-35B-A3B-Compact"}') == "strata:qwen4-35b-a3b-compact"


def test_cli(tmp_path, capsys):
    import json
    import run_report

    path = tmp_path / "run.json"
    path.write_text('{"status":"  OK ","model":" QWEN   4 ","task":"private"}')
    assert run_report.main([str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "ok", "model": "qwen 4"}
    for bad in ("private", "{}", "null", '{"status":[],"model":"private"}', "x" * (2**21 + 1)):
        path.write_text(bad)
        assert run_report.main([str(path)]) == 1
        captured = capsys.readouterr()
        assert not captured.out and "private" not in captured.err
