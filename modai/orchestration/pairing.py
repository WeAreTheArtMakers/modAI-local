"""One-time private LAN invites. Only the loopback console can issue or approve them."""
import hashlib
import ipaddress
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time


def private_ip(host):
    ip = ipaddress.IPv4Address(host)
    return any(ip in ipaddress.ip_network(net)
               for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def remote_options(args):
    host = args.panel_host
    if host == "127.0.0.1":
        host = os.getenv("MODAI_PANEL_HOST") or ""
        if not host and sys.platform == "darwin":
            for interface in ("en0", "en1"):
                try:
                    value = subprocess.check_output(
                        ["/usr/sbin/ipconfig", "getifaddr", interface],
                        timeout=2, stderr=subprocess.DEVNULL, text=True).strip()
                    if private_ip(value):
                        host = value
                        break
                except (ValueError, OSError, subprocess.SubprocessError):
                    continue
    if not host or not private_ip(host):
        raise ValueError("Select the Mac's private LAN IPv4 address with --panel-host")
    base = Path.home() / ".modai" / "studio"
    cert = Path(args.panel_cert or os.getenv("MODAI_PANEL_CERT") or base / "cert.pem").expanduser()
    key = Path(args.panel_key or os.getenv("MODAI_PANEL_KEY") or base / "key.pem").expanduser()
    if not cert.is_file() or not key.is_file():
        raise ValueError(
            f"Remote requires a TLS certificate trusted on your phone for {host}. "
            "Use --panel-cert FILE --panel-key FILE or ~/.modai/studio/{cert,key}.pem. "
            "For this Mac only, run modai studio."
        )
    return host, cert, key


def digest(text):
    return hashlib.sha256(text.encode()).digest()


class Pairing:
    def __init__(self, minutes=60, clock=time.monotonic):
        if not 5 <= minutes <= 480:
            raise ValueError("Use --device-minutes 5–480")
        self.ttl = minutes * 60
        self.diff = self.tasks = False
        self.clock = clock
        self.lock = threading.Lock()
        self.invite = None
        self.devices = {}
        self.url = ""

    def _prune(self):
        now = self.clock()
        self.devices = {k: v for k, v in self.devices.items() if v["until"] > now}
        if self.invite and self.invite[1] <= now:
            self.invite = None

    def issue(self):
        import segno
        with self.lock:
            self._prune()
            ticket = secrets.token_urlsafe(32)
            self.invite = (digest(ticket), self.clock() + 120)
            return segno.make_qr(self.url + "#pair=" + ticket, error="m")

    def begin(self, ticket):
        with self.lock:
            self._prune()
            if not self.invite or not secrets.compare_digest(self.invite[0], digest(ticket)) or len(self.devices) >= 8:
                raise ValueError
            self.invite = None
            code = f"{secrets.randbelow(1000000):06d}"
            while code in self.devices:
                code = f"{secrets.randbelow(1000000):06d}"
            claim = secrets.token_urlsafe(32)
            self.devices[code] = dict(key=digest(claim), status="pending", until=self.clock()+120)
            return {"code": code, "claim": claim}

    def _lookup(self, credential):
        self._prune()
        key = digest(credential)
        return next((d for d in self.devices.values() if secrets.compare_digest(key, d["key"])), None)

    def claim(self, credential):
        with self.lock:
            device = self._lookup(credential)
            if not device or device["status"] == "connected":
                raise ValueError
            if device["status"] == "pending":
                return {"pending": True}
            token = secrets.token_urlsafe(32)
            device.update(key=digest(token), status="connected", until=self.clock()+self.ttl)
            return {"token": token, "minutes": self.ttl//60}

    def authorized(self, token):
        with self.lock:
            device = self._lookup(token)
            return bool(device and device["status"] == "connected")

    def manage(self, code, allow):
        with self.lock:
            self._prune()
            device = self.devices.get(code)
            if not device:
                raise ValueError
            if not allow:
                del self.devices[code]
            elif device["status"] == "pending":
                device["status"] = "approved"
            else:
                raise ValueError

    def overview(self):
        with self.lock:
            self._prune()
            return {"devices": [
                dict(code=k, status=v["status"], seconds=max(0, int(v["until"]-self.clock())))
                for k,v in self.devices.items()
            ], "invite": max(0, int(self.invite[1]-self.clock())) if self.invite else 0,
                "minutes": self.ttl//60}
