import threading
import time
from pathlib import Path

import httpx
import pytest

from modai.orchestration.panel import Control, jobs, server


def test_private_server_and_live_boundary(tmp_path):
    root = tmp_path.resolve()
    folder = root / "job-01"
    folder.mkdir()
    with pytest.raises(ValueError):
        server(root, root, "0.0.0.0", 0)
    with pytest.raises(ValueError):
        server(root, root, "192.168.1.2", 0)
    control = Control(folder, root)
    http, link = server(root, root, port=0)
    url, token = link.split("#")
    worker = threading.Thread(target=http.serve_forever, daemon=True)
    worker.start()
    try:
        with httpx.Client(base_url=url, trust_env=False) as client:
            assert client.get("/jobs").status_code == 403
            assert token not in client.get("/").text
            assert not list(jobs(root, Path("/elsewhere")))
            client.headers["Authorization"] = "Bearer " + token
            assert client.get("/jobs").json()[0]["turn"] == 0
            assert client.post("/pause/job-01").status_code == 404
            client.headers["Origin"] = url
            assert client.post("/pause/job-01").status_code == 204
            waiter = threading.Thread(
                target=control.boundary, args=(3, time.monotonic() + 5)
            )
            waiter.start()
            for _ in range(80):
                if client.get("/jobs").json()[0]["status"] == "paused":
                    break
                time.sleep(0.01)
            else:
                pytest.fail("pause did not reach turn boundary")
            assert waiter.is_alive()
            assert client.post("/resume/job-01").status_code == 204
            waiter.join(2)
            assert not waiter.is_alive()
            assert client.get("/jobs").json()[0]["status"] == "running"
            assert client.post("/shell/job-01").status_code == 404
    finally:
        control.close()
        http.shutdown()
        http.server_close()
    assert not list(jobs(root, root))
