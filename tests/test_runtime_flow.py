import json

from modai.quality.locations import locate


def test_only_failed_flow_without_values(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "prices.py").write_text(
        "def read(value): return value.upper()\n"
        "def charge(code): return len(code)\n"
        "def checkout(value): return charge(read(value))\n"
        "def healthy(): return charge(read('ok'))\n"
    )
    (root / "test_prices.py").write_text(
        "from prices import checkout, healthy\n"
        "def test_error(): assert checkout('sensitive-discount') == 0\n"
        "def test_ok(): assert healthy() == 2\n"
    )
    report = locate(root, "guarded", data_flow=True)
    assert report["failures"] == 1
    assert any(e["from"][2] == "read" and e["to"][2] == "charge" and e["via"] == "code"
               for e in report["data_flow"])
    assert "healthy" not in json.dumps(report["data_flow"])
    assert "sensitive-discount" not in (tmp_path / "coverage.json").read_text().lower()
