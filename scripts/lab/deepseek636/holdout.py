from pathlib import Path
import subprocess
import sys

def test_large_values_and_invalid_last_item():
    target = Path(__file__).with_name("diskplan.py")
    for args, answer, status in [
        (["99999999999999999", "1"], "100000000000000000", 0),
        (["200", "0", "-55"], "ERROR", 2),
        (["1.5"], "ERROR", 2),
        (["5"] * 24, "120", 0),
    ]:
        r = subprocess.run([sys.executable, "-I", "-B", str(target), *args],
                           cwd=target.parent, capture_output=True, timeout=3, text=True)
        assert (r.stdout.strip(), r.stderr, r.returncode) == (answer, "", status)
