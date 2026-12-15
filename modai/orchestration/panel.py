"""Project-scoped, cooperative control of live auto-mode turns."""

import fcntl
import hashlib
import subprocess
import ipaddress
import json
import os
import re
import secrets
import ssl
import time
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from modai.security import secure_atomic_text
from .pairing import Pairing, private_ip, remote_options


class Control:
    def __init__(self, folder, workspace, *, steerable=False):
        self.steerable = steerable
        self.folder = folder
        self.workspace = str(workspace)
        self.key = secrets.token_hex(16)
        self.request = folder / ("pause-" + self.key)
        self.guide = folder / ("guide-" + self.key)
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
                    steerable=self.steerable,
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
        if self.steerable and self.guide.exists() and not self.request.exists():
            from .studio_review import instruction
            try:
                with os.fdopen(os.open(self.guide, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
                    return instruction(stream.read(4001).decode())
            finally:
                self.guide.unlink(missing_ok=True)

    def close(self):
        try:
            self.request.unlink(missing_ok=True)
            self.guide.unlink(missing_ok=True)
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
                        steerable=meta.get("steerable") is True,
                    ),
                    request,
                )
        except (ValueError, KeyError, TypeError, OSError):
            continue


def server(runs, workspace, host="127.0.0.1", port=8765, cert=None, key=None, *,
           show_diff=False, accept_tasks=False, profile="guarded", desktop=None,
           pairing=None, phone=False):
    ip = ipaddress.IPv4Address(host)
    local = private_ip(host)
    if (desktop or (pairing and not phone)) and not ip.is_loopback:
        raise ValueError("Desktop controls require loopback")
    if phone and (not pairing or not cert or desktop):
        raise ValueError("Device pairing requires TLS and a separate desktop console")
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
    actions = threading.Lock()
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

        def send_json(self, data):
            return self.reply(200, json.dumps(data).encode())

        def read_post(self):
            # Even an unavailable action must consume its bounded body before
            # closing TLS, or a late packet can reset the connection on reply.
            lengths = self.headers.get_all("Content-Length", ["0"])
            if ("Transfer-Encoding" in self.headers or len(lengths) != 1
                    or not re.fullmatch(r"[0-9]{1,10}", lengths[0])):
                raise ValueError
            n = int(lengths[0])
            if n > 8192:
                raise ValueError
            payload = self.rfile.read(n)
            if len(payload) != n:
                raise ValueError
            return payload

        def body(self, payload):
            if not payload or self.headers.get_content_type() != "application/json":
                raise ValueError
            body = json.loads(payload)
            if not isinstance(body, dict):
                raise ValueError
            return body

        def do_GET(self):
            if self.headers.get("Host") != address:
                return self.reply(403)
            if self.path == "/" and self.command == "GET":
                return self.reply(200, page, "text/html; charset=utf-8")
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                return self.reply(403)
            credential = auth[7:]
            if phone and self.command == "POST" and self.path in {"/pair", "/claim"}:
                if self.headers.get("Origin") != url:
                    return self.reply(403)
                try:
                    return self.send_json((pairing.begin if self.path == "/pair" else pairing.claim)(credential))
                except ValueError:
                    return self.reply(403)
            if phone:
                if not pairing.authorized(credential):
                    return self.reply(403)
            elif not secrets.compare_digest(credential.encode(), token.encode()):
                return self.reply(403)
            current = list(jobs(runs, workspace))
            if self.command == "GET" and self.path == "/overview":
                from .studio import overview
                data = overview(runs, workspace, [job for job, _ in current])
                data["features"] = {"diff": show_diff, "tasks": accept_tasks}
                if desktop:
                    try:
                        data["desktop"] = desktop.overview()
                    except (OSError, ValueError, KeyError, TypeError):
                        data["desktop"] = {"error": True}
                if pairing and not phone:
                    data["pairing"] = dict(pairing.overview(), diff=pairing.diff, tasks=pairing.tasks)
                return self.send_json(data)
            if show_diff and self.command == "GET" and self.path.startswith("/diff/"):
                from .studio import read_run
                name = self.path.removeprefix("/diff/")
                live = next((j for j, _ in current if j["id"] == name), None)
                try:
                    patch = read_run(runs, workspace, name, live, include_diff=True)["diff"]
                except ValueError:
                    return self.reply(404)
                return self.send_json({"diff": patch, "sha256": hashlib.sha256(patch.encode()).hexdigest()})
            if self.command == "GET" and self.path == "/jobs":
                return self.reply(200, json.dumps([job for job, _ in current]).encode())
            if self.command == "POST" and self.headers.get("Origin") == url:
                try:
                    payload = self.read_post()
                    if desktop and self.path.startswith("/desktop/"):
                        return self.send_json(desktop.action(self.path, self.body(payload), bool(current)))
                    if pairing and not phone:
                        if self.path == "/invite":
                            return self.send_json({"qr": [list(row) for row in pairing.issue().matrix_iter()]})
                        match = re.fullmatch(r"/(approve|revoke)/([0-9]{6})", self.path)
                        if match:
                            pairing.manage(match[2], match[1] == "approve")
                            return self.reply(204)
                    text = None
                    if accept_tasks and (self.path == "/queue" or self.path.startswith("/guide/")):
                        from .studio_review import instruction
                        body = self.body(payload)
                        if set(body) != {"task"}:
                            return self.reply(400)
                        text = instruction(body["task"])
                    with actions:
                        return self.change(text)
                except (ValueError, RecursionError, TypeError, KeyError):
                    return self.reply(400)
                except (RuntimeError, OSError, subprocess.SubprocessError):
                    return self.reply(409)
            self.reply(404)

        def change(self, text):
            if text and self.path == "/queue":
                from .task_queue import TaskQueue
                queue = TaskQueue(workspace, profile, runs)
                pending = [j for j in queue.jobs() if j["status"] == "pending"]
                if len(pending) >= 10 or any(j["task"] == text for j in pending):
                    return self.reply(409)
                job = queue.add(text, {})
                return self.reply(201, json.dumps({"id": job["id"]}).encode())
            for job, request in jobs(runs, workspace):
                guide = request.with_name(request.name.replace("pause-", "guide-", 1))
                if self.path == "/pause/" + job["id"] and not guide.exists():
                    secure_atomic_text(request, "pause")
                    return self.reply(204)
                if self.path == "/resume/" + job["id"]:
                    request.unlink(missing_ok=True)
                    return self.reply(204)
                if text and self.path == "/guide/" + job["id"]:
                    if (not job["steerable"] or job["status"] != "paused"
                            or not job["requested"] or guide.exists()):
                        return self.reply(409)
                    secure_atomic_text(guide, text)
                    request.unlink()
                    return self.reply(202)
            self.reply(404)

        do_POST = do_GET

    http = ThreadingHTTPServer((host, port), Handler)
    address = f"{host}:{http.server_port}"
    url = ("https" if cert else "http") + "://" + address
    return http, url if phone else url + "#" + token


def serve(runs, workspace, args, profile="guarded", catalog=None):
    from contextlib import ExitStack
    from .desktop import Desktop

    if args.studio_run and profile == "legacy":
        raise ValueError("Studio workers require guarded or strict privacy")
    desktop = None
    if args.studio_run or args.studio_memory or args.studio_apply:
        desktop = Desktop(workspace, runs, profile, catalog=catalog if args.studio_run else None,
                          memory=args.studio_memory or args.studio_run, apply=args.studio_apply)
    with ExitStack() as stack:
        pairing = None
        host, port, cert, key = args.panel_host, args.panel_port, args.panel_cert, args.panel_key
        if args.remote:
            host, cert, key = remote_options(args)
            pairing = Pairing(args.device_minutes)
            pairing.diff, pairing.tasks = args.studio_diff, args.studio_tasks
            mobile, pairing.url = server(runs, workspace, host, port, cert, key,
                                         show_diff=args.studio_diff, accept_tasks=args.studio_tasks,
                                         profile=profile, pairing=pairing, phone=True)
            stack.enter_context(mobile)
            threading.Thread(target=mobile.serve_forever, daemon=True).start()
            stack.callback(mobile.shutdown)
            host, port, cert, key = "127.0.0.1", 0, None, None
        http, link = server(runs, workspace, host, port, cert, key,
                            show_diff=args.studio_diff or args.studio_apply,
                            accept_tasks=args.studio_tasks or args.studio_run,
                            profile=profile, desktop=desktop, pairing=pairing)
        stack.enter_context(http)
        print("MODAI Studio · Private link · Ctrl+C to close\n" + link, flush=True)
        if pairing:
            print(f"Phone · code review {args.studio_diff} · task input {args.studio_tasks} · "
                  f"{pairing.ttl//60} min · scan within 2 min, then match the code on this Mac.")
            pairing.issue().terminal(compact=True)
            print("Use the Mac link to approve or revoke devices.", flush=True)
        if args.studio_run:
            print("Mac can start isolated local queue jobs. Closing Studio does not stop a running job.")
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            return
