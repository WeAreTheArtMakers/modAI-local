"""Local Studio actions. Never attach this controller to a LAN listener."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

from modai.core.project_history import decisions
from modai.security import redact
from providers import contains_obvious_secret
from .durable import git
from .studio import read_run
from .studio_review import instruction
from .task_queue import TaskQueue


def safe(value):
    return isinstance(value, str) and not contains_obvious_secret(value) and redact(value) == value


class Desktop:
    def __init__(self, root, runs, profile, *, catalog=None, memory=False, apply=False):
        self.root, self.runs = root, runs
        self.catalog = catalog
        self.models = {}
        self.memory, self.apply = memory, apply
        self.queue = TaskQueue(root, profile, runs) if catalog else None
        self.worker = None
        self.lock = threading.Lock()

    def _pending(self):
        return [job for job in self.queue.jobs() if job["status"] not in ("aborted", "completed")]

    def overview(self):
        result = dict(memory=self.memory, apply=self.apply, runner=bool(self.catalog))
        if self.memory:
            result["notes"] = [v for v in decisions(self.root)[-20:] if safe(v) and len(v) <= 400]
        if self.queue:
            pending = self._pending()
            result["count"] = len(pending)
            result["jobs"] = [
                dict(id=j["id"], status=j["status"], task=j["task"][:1000] if safe(j["task"]) else "[private]")
                for j in pending[:10]
            ]
            result["running"] = bool(self.worker and self.worker.poll() is None)
            result["exit"] = self.worker.poll() if self.worker else None
        return result

    def discover(self):
        if not self.catalog:
            raise ValueError
        models = {}
        available = []
        for name, description in self.catalog():
            if not safe(name) or not name.isprintable() or len(name) > 1024 or name.startswith("-"):
                continue
            if name.lower().endswith((":cloud", "-cloud")) or name.startswith(("http:", "https:")):
                continue
            key = hashlib.sha256(name.encode()).hexdigest()
            models[key] = name
            title = Path(name).name if name.startswith("llamacpp:") else name
            available.append(dict(id=key, name=title, detail=description if safe(description) else "local"))
        self.models = models
        return available

    def start(self, identifier, model):
        if not self.queue or model not in self.models or (self.worker and self.worker.poll() is None):
            raise ValueError
        jobs = self._pending()
        if (not jobs or jobs[0]["id"] != identifier or jobs[0]["run"] or jobs[0]["status"] != "pending"
                or not safe(jobs[0]["task"]) or len(jobs[0]["task"]) > 1000
                or git(self.root, "rev-parse", "HEAD").decode().strip() != jobs[0]["head"]):
            raise ValueError
        entry = Path(__file__).resolve().parents[2] / "orchestrator.py"
        args = [sys.executable, str(entry), "--workspace", str(self.root),
                "--queue-run", "1", "--queue-expect", identifier,
                "--auto-mode", "--no-internet", "--allow-write", "--trust-project-commands",
                "--model", self.models[model], "--mode", "solo", "--num-ctx", "4096",
                "--low-memory", "--max-hours", "1"]
        self.worker = subprocess.Popen(args, cwd=entry.parent, stdin=subprocess.DEVNULL,
                                       start_new_session=True)

    def apply_reviewed(self, name, fingerprint, live):
        if not self.apply or live or (self.worker and self.worker.poll() is None):
            raise ValueError
        row = read_run(self.runs, self.root, name, include_diff=True)
        raw = row["diff"].encode()
        if not fingerprint or hashlib.sha256(raw).hexdigest() != fingerprint:
            raise ValueError
        if (not (self.root / ".git").exists()
                or git(self.root, "rev-parse", "HEAD").decode().strip() != row["base"]
                or git(self.root, "status", "--porcelain", "--untracked-files=all")):
            raise ValueError
        if re.search(rb"(?m)^(?:new file mode (?!100644)|old mode |new mode |deleted file mode |Submodule )", raw):
            raise ValueError
        # Use exactly the approved bytes; never reopen a patch for the actual write.
        for options in (["--check", "--index"], []):
            result = subprocess.run(["git", "apply", *options, "-"], cwd=self.root,
                                    input=raw, capture_output=True, timeout=20,
                                    env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
            if result.returncode:
                raise ValueError

    def action(self, path, body, live):
        with self.lock:
            if path == "/desktop/models" and not body:
                return {"models": self.discover()}
            if path == "/desktop/note" and self.memory and set(body) == {"note"}:
                decisions(self.root, instruction(body["note"]))
            elif path == "/desktop/start" and set(body) == {"job", "model"}:
                if live:
                    raise ValueError
                self.start(body["job"], body["model"])
            elif path == "/desktop/apply" and set(body) == {"run", "sha256"}:
                self.apply_reviewed(body["run"], body["sha256"], live)
            else:
                raise ValueError
            return {"ok": True}
