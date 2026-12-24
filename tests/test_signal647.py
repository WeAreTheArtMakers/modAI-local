"""Ending MODAI from outside also ends the model process that it started."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

SCRIPT = """
import atexit, subprocess, sys, time
import orchestrator
orchestrator.end_on_signal()
child = subprocess.Popen(["sleep", "60"])
atexit.register(lambda: (child.terminate(), child.wait()))
print(child.pid, flush=True)
time.sleep(60)
"""


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGHUP])
def test_a_signal_runs_the_clean_up(number):
    root = Path(__file__).resolve().parents[1]
    proc = subprocess.Popen([sys.executable, "-c", SCRIPT], cwd=root, stdout=subprocess.PIPE, text=True,
                            preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_DFL))
    child = int(proc.stdout.readline())
    try:
        proc.send_signal(number)
        assert proc.wait(timeout=10) == 128 + number
        time.sleep(0.1)
        with pytest.raises(ProcessLookupError):
            os.kill(child, 0)
    finally:
        proc.kill()
        try:
            os.kill(child, signal.SIGKILL)
        except ProcessLookupError:
            pass
