"""Explicit foreground FIFO with durable run IDs and one worker per project/profile."""

from __future__ import annotations

import fcntl
import hashlib
import json
import time
from pathlib import Path
from uuid import uuid4

from modai.core.project_history import _notes_path
from modai.orchestration.durable import git
from modai.security import secure_atomic_text


class TaskQueue:
    def __init__(self, root, profile, runs):
        self.root = root.resolve()
        self.runs = runs
        self.folder = _notes_path(root).with_suffix(f".{profile}.queue")
        self.folder.mkdir(exist_ok=True, parents=True, mode=0o700)
        if self.folder.is_symlink():
            raise ValueError("Invalid queue folder")

    def save(self, job):
        secure_atomic_text(self.folder / (job["id"] + ".json"), json.dumps(job, ensure_ascii=False))

    def jobs(self):
        for path in sorted(self.folder.glob("*.json")):
            if path.is_symlink():
                raise ValueError("Invalid queue entry")
            job = json.loads(path.read_text(encoding='utf-8'))
            if job["id"] != path.stem or job["workspace"] != str(self.root):
                raise ValueError("Queue entry does not belong to this project")
            yield job

    def add(self, task, options, after=None):
        if not task.strip():
            raise ValueError("Expected task")
        if not (self.root / ".git").exists():
            raise ValueError("Enqueue from the Git project root")
        job = dict(
            id=f"{time.time_ns()}-{uuid4().hex[:8]}",
            status="pending",
            workspace=str(self.root),
            task=task,
            options=options,
            head=git(self.root, "rev-parse", "HEAD").decode().strip(),
            run=None,
        )
        if after:
            parent = next((item for item in self.jobs() if item["id"] == after), None)
            if not parent or parent["head"] != job["head"] or parent["status"] == "aborted":
                raise ValueError("Expected a non-aborted earlier job at the same HEAD")
            job["after"] = after
        self.save(job)
        return job

    def skip(self, identifier):
        with (self.folder / "worker.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for job in self.jobs():
                if job["id"] == identifier and job["status"] != "completed":
                    job["status"] = "aborted"
                    self.save(job)
                    return job
            raise ValueError("No matching unfinished task")

    def drain(self, agent, limit, *, wait_minutes=None, expected=None):
        original_deadline = getattr(agent, "comparison_deadline", None)
        try:
            if getattr(agent, "auto_mode", False):
                agent.comparison_deadline = time.monotonic() + agent.settings.max_hours * 3600
            return self._drain(agent, limit, wait_minutes, expected)
        finally:
            agent.comparison_deadline = original_deadline

    def _drain(self, agent, limit, wait_minutes, expected):
        if not agent.isolate or agent.settings.internet_enabled or agent.settings.cloud_enabled:
            raise ValueError("The queue requires offline isolated execution")
        requested_review = agent.independent
        with (self.folder / "worker.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("A queue worker is already active") from exc
            if wait_minutes is not None:
                until = min(agent.comparison_deadline, time.monotonic() + wait_minutes * 60)
                while not any(j["status"] not in {"completed", "aborted"} for j in self.jobs()):
                    left = until - time.monotonic()
                    if left <= 0:
                        return []
                    time.sleep(min(2, left))
            processed, finished = [], {}
            for job in self.jobs():
                if len(processed) >= limit:
                    break
                if getattr(agent, "auto_mode", False) and time.monotonic() >= agent.comparison_deadline:
                    raise ValueError("Queue time limit reached, pending jobs preserved")
                if job["status"] == "completed":
                    finished[job["id"]] = job
                    continue
                if job["status"] == "aborted":
                    continue
                if expected and (job["id"] != expected or job["status"] != "pending" or job["run"]):
                    raise ValueError("Queue changed. Review the next job in Studio.")
                if git(self.root, "rev-parse", "HEAD").decode().strip() != job["head"]:
                    raise ValueError(
                        f"HEAD changed for queued task {job['id']}. Review the queue before retrying."
                    )
                agent.parent_job = None
                if job.get("after"):
                    parent = finished.get(job["after"])
                    if not parent or not parent.get("sha256") or parent["head"] != job["head"]:
                        raise ValueError("Dependency requires a completed job with a verified patch")
                    agent.parent_job = dict(run=parent["run"], sha256=parent["sha256"])

                def bind(folder):
                    job.update(run=folder.name, status="running")
                    self.save(job)

                agent.queue_bind = bind
                agent.finish_on_pass = job["options"].get("finish",False)
                if agent.finish_on_pass and not (getattr(agent,"auto_mode",False) and agent.settings.trust_project_commands):
                    raise ValueError("Use --auto-mode --trust-project-commands for contract jobs")
                agent.independent = requested_review or job["options"].get("independent", False)
                try:
                    if job["run"]:
                        run = job["run"]
                        if Path(run).name != run or run in (".", ".."):
                            raise ValueError("Invalid queued run")
                        folder = self.runs / run
                        state = json.loads((folder / "state.json").read_text(encoding='utf-8'))
                        if (
                            state.get("workspace") != job["workspace"]
                            or state.get("task") != job["task"]
                            or state.get("parent_job") != agent.parent_job
                            or state.get("base_commit", job["head"]) != job["head"]
                            or not state.get("isolated")
                            or folder.is_symlink()
                        ):
                            raise ValueError("Run does not match queue entry")
                        if state["status"] not in {"completed", "aborted"}:
                            agent.resume(run)
                    else:
                        opts = job["options"]
                        agent.accept_target = opts.get("target")
                        agent.oracle = opts.get("oracle")
                        agent.counterexamples = opts.get("counterexamples", False)
                        agent.run_task(job["task"], write_allowed=True, allow_cloud=False)
                    state = json.loads((self.runs / job["run"] / "state.json").read_text(encoding='utf-8'))
                    job.update(status=state["status"], patch=state.get("patch"))
                    if job["status"] == "completed":
                        patch = self.runs / job["run"] / "changes.patch"
                        if state.get("patch") and patch.is_file() and not patch.is_symlink():
                            job["sha256"] = hashlib.sha256(patch.read_bytes()).hexdigest()
                        finished[job["id"]] = job
                    self.save(job)
                except (KeyboardInterrupt, OSError, ValueError, RuntimeError):
                    job["status"] = "interrupted"
                    self.save(job)
                    raise
                finally:
                    agent.independent = requested_review
                    agent.queue_bind = agent.parent_job = None
                processed.append(job)
                if job["status"] != "completed":
                    break
            if expected and not processed:
                raise ValueError("Selected queue item no longer pending")
            return processed
