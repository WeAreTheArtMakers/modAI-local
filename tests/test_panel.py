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


def test_studio_is_authenticated_project_only_and_omits_raw_data(tmp_path):
    import json

    root = tmp_path.resolve()
    folder = root / "20261214-101000-111111"
    folder.mkdir()
    state = dict(workspace=str(root), engine="coding-harness", model="lmstudio:google/gemma-4-e2b",
                 status="completed", phase="complete", task="never echo this", final="private",
                 changed_paths=["src/app.py", ".env", "../private", "secrets.json"],
                 work_plan=[dict(kind="objective", status="passed", title="private")],
                 delivery=dict(verdict="PASS", seconds=5, pytest_counts=dict(passed=2)),
                 verification=dict(checks=[dict(name="pytest", errors=["private"], verdict="PASS")]))
    (folder / "state.json").write_text(json.dumps(state))
    other = root / "20261214-101001-222222"
    other.mkdir()
    (other / "state.json").write_text(json.dumps(dict(state, workspace="/other")))
    http, link = server(root, root, port=0)
    url, token = link.split("#")
    worker = threading.Thread(target=http.serve_forever, daemon=True)
    worker.start()
    try:
        with httpx.Client(base_url=url, trust_env=False) as client:
            assert client.get("/overview").status_code == 403
            client.headers["Authorization"] = "Bearer " + token
            result = client.get("/overview")
            assert result.status_code == 200 and "never echo" not in result.text and "private" not in result.text
            row, = result.json()["runs"]
            assert row["files"] == ["src/app.py"] and row["passed"] == 2 and not row["live"]
            assert client.get("/").headers["Cache-Control"] == "no-store"
    finally:
        http.shutdown()
        http.server_close()
        worker.join(3)


@pytest.mark.parametrize("enabled,steerable", [(False, True), (True, False), (True, True)])
def test_guidance_requires_explicit_link_and_paused_local_run(tmp_path, enabled, steerable):
    root = tmp_path.resolve()
    folder = root / "job"
    folder.mkdir()
    control = Control(folder, root, steerable=steerable)
    http, link = server(root, root, port=0, accept_tasks=enabled)
    url, token = link.split("#")
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    result = []
    try:
        with httpx.Client(base_url=url, trust_env=False) as client:
            action = "/guide/job"
            task = {"task": "Check discounts"}
            assert client.post(action, json=task).status_code == 403
            client.headers["Authorization"] = "Bearer " + token
            assert client.post(action, json=task).status_code == 404
            client.headers["Origin"] = url
            assert client.get("/diff/job").status_code == 404
            assert client.post(action, json=task).status_code == (409 if enabled else 404)
            if enabled:
                for body in [{"task": " "}, {"task": "a" * 1001}, {"task": "password=abc"},
                             {"task": "Run", "args": ["--allow-cloud"]}, {"task": 123}]:
                    assert client.post("/queue", json=body).status_code == 400
            else:
                assert client.post("/queue", json=task).status_code == 404
            assert client.post("/pause/job").status_code == 204
            waiter = threading.Thread(target=lambda: result.append(control.boundary(1, time.monotonic() + 8)))
            waiter.start()
            for _ in range(80):
                if client.get("/jobs").json()[0]["status"] == "paused":
                    break
                time.sleep(.02)
            if enabled and steerable:
                assert client.post(action, json=task).status_code == 202
                assert client.post(action, json=task).status_code == 409
            else:
                assert client.post(action, json=task).status_code == (409 if enabled else 404)
                client.post("/resume/job")
            waiter.join(3)
            assert result == [task["task"] if enabled and steerable else None]
            assert not control.guide.exists()
            assert task["task"] not in client.get("/jobs").text
    finally:
        control.close()
        http.shutdown()
        http.server_close()
        thread.join(2)


def test_panel_consumes_bounded_post_before_replying_to_unavailable_action(tmp_path):
    """An unread POST body can reset the TLS connection before the 404 arrives."""
    from io import BytesIO

    http, link = server(tmp_path, tmp_path, port=0)
    url, token = link.split("#")

    def request(headers, payload):
        raw = (f"POST /desktop/note HTTP/1.1\r\nHost: {url.split('://')[1]}\r\n"
               f"Authorization: Bearer {token}\r\nOrigin: {url}\r\n"
               f"Content-Type: application/json\r\n{headers}\r\n\r\n").encode()
        handler = http.RequestHandlerClass.__new__(http.RequestHandlerClass)
        handler.rfile = BytesIO(raw + payload)
        handler.wfile = BytesIO()
        handler.handle_one_request()
        return int(handler.wfile.getvalue().split()[1]), handler.rfile.tell() - len(raw)

    try:
        assert request("Content-Length: 2", b"{}") == (404, 2)
        assert request("Content-Length: 3", b"{}") == (400, 2)
        assert request("Content-Length: 8193", b"{}") == (400, 0)
        assert request("Content-Length: 2\r\nContent-Length: 1", b"{}") == (400, 0)
        assert request("Transfer-Encoding: chunked", b"0\r\n\r\n") == (400, 0)
    finally:
        http.server_close()
