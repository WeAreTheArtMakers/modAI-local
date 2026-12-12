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


def test_panel_tls_link_and_certificate(tmp_path):
    import shutil
    import ssl
    import subprocess

    if not shutil.which("openssl"):
        pytest.skip("requires openssl to issue a temporary test certificate")
    root = tmp_path.resolve()
    key, cert = root / "key.pem", root / "cert.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-newkey",
            "rsa:2048",
            "-x509",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        capture_output=True,
        check=True,
        timeout=15,
    )
    http, link = server(root, root, port=0, cert=cert, key=key)
    url, token = link.split("#")
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try:
        assert url.startswith("https://127.0.0.1:")
        context = ssl.create_default_context(cafile=str(cert))
        with httpx.Client(base_url=url, verify=context, trust_env=False) as client:
            assert (
                client.get("/jobs", headers={"Authorization": "Bearer " + token}).json()
                == []
            )
    finally:
        http.shutdown()
        http.server_close()
