"""Match isolated, tested repairs to the next task. No prompts or paths in scores."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
from statistics import median

from modai.core.project_history import verified
from modai.core.review_repair import missing_key_request
from modai.core.work_plan import FILE, language, task_language


def problem(task):
    names = re.findall(r"\b[A-Z][a-zA-Z]{1,48}(?:Error|Warning)\b", task)
    if len(set(names)) == 1:
        return names[0]
    if not names and missing_key_request(task):
        return "KeyError"
    return None


def _seconds(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0 < value <= 31_536_000
    )


class ProjectExperience:
    """Collect comparable observations in the existing history pass."""

    def __init__(
        self,
        task,
        candidates,
        *,
        low_memory=False,
        contexts=None,
        cloud=False,
        oracle=None,
    ):
        self.candidates = set(candidates)
        self.language = task_language(task)
        self.files = set(FILE.findall(task))
        self.directories = {str(Path(p).parent) for p in self.files if "/" in p}
        self.problem = problem(task)
        self.low_memory = low_memory
        self.contexts = contexts or {}
        self.cloud = cloud
        self.oracle = oracle
        self.buckets = defaultdict(lambda: defaultdict(list))
        self.failures = set()

    def observe(self, state, paths):
        # tested_runs has already validated delivery bytes, test verdicts and provenance.
        model = state["model"]
        if (
            model not in self.candidates
            or not state.get("auto_mode")
            or not state.get("isolated")
            or not paths
            or state.get("search_stage")
            or state.get("parent_job")
            or state.get("strategy")
        ):
            return
        changed = {p for p in paths if isinstance(p, str)}
        if not changed or (
            self.language != "unknown" and language(changed) != self.language
        ):
            return
        if not self.cloud:
            if bool(state.get("low_memory")) != self.low_memory:
                return
            if (
                model in self.contexts
                and state.get("effective_context") != self.contexts[model]
            ):
                return
        case = state.get("review_case") or {}
        if self.problem and (
            not isinstance(case, dict)
            or case.get("exception") != self.problem
            or not isinstance(case.get("path"), str)
            or case["path"] not in changed
        ):
            return
        if self.oracle:
            probes = state.get("probes")
            if not isinstance(probes, dict) or probes.get("oracle") != self.oracle:
                return
            checks = state["verification"].get("checks", [])
            if not isinstance(checks, list) or not any(
                isinstance(c, dict)
                and c.get("name") == "acceptance"
                and c.get("verdict") in ("PASS", "FAIL")
                for c in checks
            ):
                return
        passed = verified(state)
        elapsed = state.get("elapsed_seconds")
        active = None
        if passed:
            report = state["delivery"]
            duration = report.get("total_seconds", report.get("seconds"))
            if _seconds(duration) and _seconds(elapsed) and duration < elapsed:
                active = round(elapsed - duration, 3)
        else:
            # A repeated replay of the same failed edit must not dominate a model.
            if (
                not isinstance(state.get("base_commit"), str)
                or not state["base_commit"]
            ):
                return
            failure = (
                model,
                state["base_commit"],
                tuple(sorted(changed)),
                str(case.get("node", "")) if isinstance(case, dict) else "",
            )
            if failure in self.failures:
                return
            self.failures.add(failure)
        scopes = []
        if self.files & changed:
            scopes.append("file")
        if self.directories.intersection(str(Path(p).parent) for p in changed):
            scopes.append("directory")
        if self.language != "unknown":
            scopes.append("language")
        if self.problem or self.oracle:
            scopes.append("scenario")
        for scope in scopes:
            rows = self.buckets[scope][model]
            if len(rows) < 12:
                rows.append((passed, active))

    def decision(self):
        """Two observations before promotion. Prefer quality, then support, then latency."""
        result = dict(
            problem=self.problem,
            language=self.language,
            low_memory=self.low_memory,
            scope=None,
            models=[],
            selected=None,
        )
        for scope in ("file", "directory", "language", "scenario"):
            entries = self.buckets[scope]
            if not entries:
                continue
            rows = []
            for model, points in entries.items():
                wins = sum(ok for ok, _ in points)
                times = [t for ok, t in points if ok and t is not None]
                rows.append(
                    dict(
                        model=model,
                        passed=wins,
                        attempts=len(points),
                        score=round((wins + 1) / (len(points) + 2), 6),
                        median_non_delivery_seconds=median(times) if times else None,
                    )
                )
            rows.sort(
                key=lambda r: (
                    -r["score"],
                    -r["attempts"],
                    r["median_non_delivery_seconds"]
                    if r["median_non_delivery_seconds"] is not None
                    else float("inf"),
                    r["model"],
                )
            )
            if not result["models"]:
                result.update(scope=scope, models=rows)
            if sum(len(p) for p in entries.values()) >= 2 and rows[0]["passed"]:
                result.update(scope=scope, models=rows, selected=rows[0]["model"])
                break
        return result
