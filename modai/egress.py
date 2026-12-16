"""Every network connection MODAI opens beyond this computer, recorded locally.

Local models answer on loopback; anything else leaves the machine. The ledger
wraps socket.create_connection, which urllib and httpx both call, so a request
is recorded whichever client library opened it. It records where and why, never
what: no request or response content is stored. Programs MODAI starts as
separate processes (git, lms, codex, claude) open their own connections and are
not covered.
"""
from __future__ import annotations

import ipaddress
import json
import os
import socket
import threading
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

_purpose: ContextVar[str] = ContextVar("modai_egress_purpose", default="")
_entries: deque[dict] = deque(maxlen=1000)
_lock = threading.Lock()
_state = {"original": None, "log": None, "total": 0}


def scope(host):
    """loopback · lan · internet. Only loopback stays on this computer."""
    name = str(host).strip("[]").casefold()
    if name in {"localhost", "localhost.localdomain"}:
        return "loopback"
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return "lan" if name.endswith((".local", ".lan", ".home.arpa")) else "internet"
    if address.is_loopback:
        return "loopback"
    return "internet" if address.is_global else "lan"


def record(host, port):
    where = scope(host)
    if where == "loopback":
        return
    entry = {"time": datetime.now().astimezone().isoformat(timespec="seconds"), "host": str(host),
             "port": port, "scope": where, "purpose": _purpose.get()}
    with _lock:
        _entries.append(entry)
        _state["total"] += 1
        log = _state["log"]
    if log is not None:
        try:
            # Owner-only, append-only history of connections; no content, no task text.
            descriptor = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass  # The in-memory ledger still holds the entry for this session.


def install(log_path: Path | None = None):
    """Idempotent. Later calls only change where the history is appended."""
    with _lock:
        _state["log"] = log_path
        if _state["original"] is not None:
            return
        _state["original"] = socket.create_connection

    def create_connection(address, *args, **kwargs):
        try:
            record(address[0], address[1])
        except Exception:
            pass  # Recording must never break a connection.
        return _state["original"](address, *args, **kwargs)

    socket.create_connection = create_connection


@contextmanager
def purpose(label):
    """Name why the connections opened inside this block are needed."""
    token = _purpose.set(label)
    try:
        yield
    finally:
        _purpose.reset(token)


def mark():
    with _lock:
        return _state["total"]


def since(position):
    """Entries recorded after mark() returned position (within the in-memory window)."""
    with _lock:
        newer = _state["total"] - position
        return list(_entries)[-newer:] if newer > 0 else []


def session():
    with _lock:
        return list(_entries)


def hosts(entries):
    return list(dict.fromkeys(entry["host"] for entry in entries))
