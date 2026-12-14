"""Project-scoped, cooperative control of live auto-mode turns."""

import fcntl
import ipaddress
import json
import os
import re
import secrets
import ssl
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from modai.security import secure_atomic_text


class Control:
    def __init__(self, folder, workspace):
        self.folder = folder
        self.workspace = str(workspace)
        self.key = secrets.token_hex(16)
        self.request = folder / ("pause-" + self.key)
        self.lock = os.open(
            folder / "live.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
        )
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.update(0, "starting")
        except BaseException:
            os.close(self.lock)
            raise

    def update(self, turn, status):
        secure_atomic_text(
            self.folder / "live.json",
            json.dumps(
                dict(
                    workspace=self.workspace,
                    key=self.key,
                    turn=turn,
                    status=status,
                    updated=int(time.time()),
                )
            ),
        )

    def boundary(self, turn, deadline, aborted=lambda: False):
        if self.request.exists():
            self.update(turn, "paused")
            while (
                self.request.exists()
                and not aborted()
                and (not deadline or time.monotonic() < deadline)
            ):
                time.sleep(0.25)
        self.update(turn, "running")

    def close(self):
        try:
            self.request.unlink(missing_ok=True)
            (self.folder / "live.json").unlink(missing_ok=True)
        finally:
            os.close(self.lock)


def jobs(runs, workspace):
    for path in runs.glob("*/live.json"):
        folder = path.parent
        if not re.fullmatch(r"[\w-]{1,120}", folder.name) or path.resolve() != path:
            continue
        try:
            with (folder / "live.lock").open("rb") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    continue  # stale metadata after a crash
                except BlockingIOError:
                    pass
                meta = json.loads(path.read_text(encoding="utf-8"))
                if meta["workspace"] != str(workspace) or not re.fullmatch(
                    "[a-f0-9]{32}", meta["key"]
                ):
                    continue
                request = folder / ("pause-" + meta["key"])
                yield (
                    dict(
                        id=folder.name,
                        turn=meta["turn"],
                        updated=meta["updated"],
                        status=meta["status"],
                        requested=request.exists(),
                    ),
                    request,
                )
        except (ValueError, KeyError, TypeError, OSError):
            continue


def server(runs, workspace, host="127.0.0.1", port=8765, cert=None, key=None):
    ip = ipaddress.IPv4Address(host)
    local = any(
        ip in ipaddress.ip_network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    )
    if not ip.is_loopback and (not local or not (cert and key)):
        raise ValueError(
            "Use loopback or a private LAN IPv4 address with --panel-cert and --panel-key"
        )
    if bool(cert) != bool(key) or not 0 <= port <= 65535:
        raise ValueError("Check panel TLS options and port")
    context = None
    if cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
    token = secrets.token_urlsafe(32)
    page = Path(__file__).with_name("panel.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            self.request.settimeout(5)
            if context:
                self.request = context.wrap_socket(self.request, server_side=True)
            super().setup()

        def reply(self, status, data=b"", mime="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("Host") != address:
                return self.reply(403)
            if self.path == "/" and self.command == "GET":
                return self.reply(200, page, "text/html; charset=utf-8")
            if not secrets.compare_digest(
                self.headers.get("Authorization", "").encode(),
                ("Bearer " + token).encode(),
            ):
                return self.reply(403)
            current = list(jobs(runs, workspace))
            if self.command == "GET" and self.path == "/overview":
                from .studio import overview
                data = overview(runs, workspace, [job for job, _ in current])
                return self.reply(200, json.dumps(data).encode())
            if self.command == "GET" and self.path == "/jobs":
                return self.reply(200, json.dumps([job for job, _ in current]).encode())
            if self.command == "POST" and self.headers.get("Origin") == url:
                for job, request in current:
                    if self.path == "/pause/" + job["id"]:
                        secure_atomic_text(request, "pause")
                        return self.reply(204)
                    if self.path == "/resume/" + job["id"]:
                        request.unlink(missing_ok=True)
                        return self.reply(204)
            self.reply(404)

        do_POST = do_GET

    http = ThreadingHTTPServer((host, port), Handler)
    address = f"{host}:{http.server_port}"
    url = ("https" if cert else "http") + "://" + address
    return http, url + "#" + token


def serve(runs, workspace, args):
    http, link = server(
        runs,
        workspace,
        args.panel_host,
        args.panel_port,
        args.panel_cert,
        args.panel_key,
    )
    with http:
        print("MODAI · Private session link · Ctrl+C to close\n" + link, flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            return
