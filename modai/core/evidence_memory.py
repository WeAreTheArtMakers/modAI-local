"""Small, project-scoped working sets derived from immutable delivery evidence."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re

from modai.core.project_history import tested_runs, verified
from modai.security import redact, sensitive_path


def _proof(state, runs):
    report = state.get("delivery", {})
    path = Path(state.get("patch", ""))
    if (
        not verified(state)
        or report.get("verdict") != "PASS"
        or path.name != "changes.patch"
        or path.parent.parent != runs
        or path.parent.is_symlink()
        or path.is_symlink()
        or path.stat().st_size > 1_000_000
        or report.get("base_commit") != state.get("base_commit")
        or not state.get("base_commit")
    ):
        return False
    return hashlib.sha256(path.read_bytes()).hexdigest() == report.get("sha256")


def lessons(project, runs, state, profile):
    """Prefer the same source or type of work. No raw error text, task or model prose."""
    category = state.get("model_plan", {}).get("category")
    targets = {row.get("target") for row in state.get("work_plan", [])}
    targets.update(state.get("changed_paths", []))
    ranked, seen = [], set()
    for old, paths in tested_runs(project, runs):
        try:
            if (
                old.get("opinions")
                or not old.get("isolated")
                or old.get("handoff", {}).get("profile", "guarded") != profile
            ):
                continue
            matches = targets.intersection(paths)
            if not matches and (not category or category != old["model_plan"].get("category")):
                continue
            name = next(
                (
                    p
                    for p in sorted(matches or paths)
                    if re.fullmatch(r"[\w./-]{1,120}", p)
                    and not Path(p).is_absolute()
                    and ".." not in Path(p).parts
                    and not sensitive_path(project / p, project, profile)
                ),
                None,
            )
            if not name:
                continue
            if verified(old):
                if not _proof(old, runs):
                    continue
                outcome = "verified"
                proof = old["delivery"]["sha256"][:12]
            else:
                evidence = old.get("rollback", {}).get("failed_checks") or old["verification"]
                if not any(
                    c.get("name") in {"pytest", "pytest_impact", "acceptance", "pytest_replay"}
                    and c.get("verdict") == "FAIL"
                    for c in evidence["checks"]
                ):
                    continue
                outcome, proof = "failed", ""
            case = (old.get("review_case") or {}).get("relation", [])
            relation = case[0] if case and re.fullmatch(r"[a-z_]{1,40}", case[0]) else "edit"
            signature = name, relation, outcome
            if signature in seen:
                continue
            seen.add(signature)
            model = old["model"].rsplit("/", 1)[-1][:52]
            if not re.fullmatch(r"[\w.:-]+", model):
                model = "local"
            row = redact(f"{outcome} {relation} · {name} · {model} {proof}").strip()
            ranked.append((not bool(matches), row))
            if len(ranked) == 12:
                break
        except (AttributeError, ValueError, TypeError, KeyError, IndexError, OSError):
            continue
    return [v for _, v in sorted(ranked, key=lambda pair: pair[0])[:4]]


def assemble(size, history, hints, examples):
    """Reserve space for each available layer before filling unused capacity."""
    # Characters/4 is the harness estimate. Limit UTF-8 bytes too for non-ASCII notes.
    limit = min(4096, max(256, size // 8 * 4))
    layers = {
        "decisions": [s for s in hints if s.startswith("decision")],
        "evidence": examples,
        "archive": [s for s in hints if not s.startswith("decision")],
        "project": [history] if history else [],
    }
    groups = {k: [redact(s)[:640] for s in values[:6] if s] for k, values in layers.items() if values}
    chunks, counts = [], {}
    for i in range(6):
        for key, rows in groups.items():
            if i >= len(rows):
                continue
            available = limit - sum(counts.values())
            share = min(available, max(1, limit // len(groups))) if i == 0 else available
            piece = (key + " · " + rows[i] + "\n").encode()[:share].decode(errors="ignore")
            if len(piece.strip()) > len(key) + 3:
                counts[key] = counts.get(key, 0) + len(piece.encode())
                chunks.append(piece)
    return "".join(chunks).rstrip(), dict(
        limit_bytes=limit, used_bytes=sum(counts.values()), layers=counts, retrieved=len(examples)
    )


def failed_nodes(project, runs, baseline, changed, exclude=(), profile="guarded"):
    """Never replay a saved command. Admit only unchanged protected pytest identifiers."""
    from modai.quality.review import _test_id

    failures = {}
    for state, paths in tested_runs(project, runs):
        try:
            if (
                verified(state)
                or not state.get("isolated")
                or not set(changed).intersection(paths)
                or state.get("handoff", {}).get("profile", "guarded") != profile
            ):
                continue
            evidence = state.get("rollback", {}).get("failed_checks") or state["verification"]
            if evidence.get("verdict") != "FAIL":
                continue
            nodes = set()
            for check in evidence["checks"]:
                if check.get("name") not in {"pytest", "pytest_impact"} or check.get("verdict") != "FAIL":
                    continue
                for error in check.get("errors", [])[:4]:
                    # Select the parent test for all parameter sets. Never replay parameter text.
                    nodes.update(re.findall(r"(?:^|\n)FAILED ([\w./-]+\.py::[\w:]+)(?=\[|\s|$)", error[:8000]))
            for node in sorted(nodes):
                path = node.partition("::")[0]
                if (
                    node not in exclude
                    and _test_id(node, baseline)
                    and not sensitive_path(project / path, project, profile)
                    and not Path(path).is_absolute()
                    and ".." not in Path(path).parts
                    and state["test_baseline"].get(path) == baseline[path]
                    and baseline[path]
                ):
                    failures[node] = failures.get(node, 0) + 1
        except (AttributeError, KeyError, ValueError, TypeError):
            continue
    return sorted(failures, key=lambda n: -failures[n])[:2]
