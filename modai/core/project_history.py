"""Local, workspace-scoped decisions, dependency names and verified history."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from statistics import median

from modai.security import redact, secure_atomic_text, sensitive_path


TESTS = {"acceptance", "pytest", "pytest_impact", "go test", "cargo test", "browser_quality", "npm test", "pnpm test", "yarn test", "bun test"}

# Only skip known foreign workspaces in this process. Never cache a verdict,
# patch, prompt or the contents of a state file.
_WORKSPACES: dict[tuple, int] = {}


def _notes_path(workspace: Path) -> Path:
    key = hashlib.sha256(str(workspace.resolve()).encode()).hexdigest()
    return Path.home() / ".modai" / "projects" / f"{key}.json"


def decisions(workspace: Path, note: str | None = None) -> list[str]:
    path = _notes_path(workspace)
    notes = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    if not isinstance(notes, list) or not all(isinstance(n, str) for n in notes):
        raise ValueError("Invalid project notes")
    if note is not None:
        note = redact(" ".join(note.split()))
        if not 1 <= len(note) <= 400:
            raise ValueError("Project note must be 1–400 characters")
        notes = [n for n in notes if n != note][-19:] + [note]
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        secure_atomic_text(path, json.dumps(notes, ensure_ascii=False))
    return notes


def history(workspace: Path, runs: Path):
    for _, state in _entries(workspace, runs):
        yield state


def _entries(workspace: Path, runs: Path, *, include_paused=False):
    key = str(workspace.resolve())
    for directory in sorted(runs.glob("*"), reverse=True)[:250]:
        path = directory / "state.json"
        try:
            if directory.is_symlink() or path.is_symlink():
                continue
            stat = path.stat()
            stamp = (stat.st_dev, stat.st_ino, stat.st_ctime_ns, stat.st_mtime_ns, stat.st_size)
            if stat.st_size > 2_000_000 or _WORKSPACES.get(stamp, hash(key)) != hash(key):
                continue
            state = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(state, dict) or not isinstance(state.get("workspace"), str):
                continue
            if len(_WORKSPACES) >= 2048:
                _WORKSPACES.clear()
            _WORKSPACES[stamp] = hash(state["workspace"])
            if (state["workspace"] == key
                    and state.get("engine") == "coding-harness"
                    and ((state.get("status") in ("completed", "needs_attention")
                          and isinstance(state.get("verification"), dict))
                         or (include_paused and state.get("status") == "paused"))):
                yield directory, state
        except (OSError, ValueError, RecursionError):
            continue


def verified(state: dict) -> bool:
    return state["status"] == "completed" and state["verification"].get("verdict") == "PASS"


def _dependencies(workspace: Path) -> list[str]:
    names = set()
    for filename in ("package.json", "requirements.txt", "pyproject.toml"):
        path = workspace / filename
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 128_000:
                continue
            text = path.read_text(encoding="utf-8")
            if filename == "package.json":
                data = json.loads(text)
                for group in ("dependencies", "devDependencies"):
                    if isinstance(data, dict) and isinstance(data.get(group), dict):
                        names.update(k for k in data[group] if re.fullmatch(r"[@\w./-]{1,64}", k))
                continue
            if filename == "pyproject.toml":
                import tomllib
                lines = tomllib.loads(text).get("project", {}).get("dependencies", [])
            else:
                lines = text.splitlines()
            for line in lines:
                match = re.match(r"^([A-Za-z0-9][\w.-]{0,63})(?=[\s\[<>=!~;]|$)", line.strip())
                if match:
                    names.add(match[1])
        except (OSError, ImportError, ValueError, AttributeError, TypeError):
            continue
    return sorted(names)[:24]


def project_memory(workspace: Path, runs: Path, profile: str) -> str:
    try:
        notes = decisions(workspace)
    except (ValueError, OSError):
        notes = []
    layout = [name for name in ("src", "app", "lib", "tests", "docs", "frontend", "backend", "packages")
              if (workspace / name).is_dir() and not (workspace / name).is_symlink()]
    changes = []
    for state in history(workspace, runs):
        paths = state.get("changed_paths")
        if not verified(state) or not isinstance(paths, list):
            continue
        safe = [name for name in paths[:12] if isinstance(name, str) and len(name) <= 150
                and not Path(name).is_absolute() and ".." not in Path(name).parts and "\0" not in name
                and not sensitive_path(workspace / name, workspace, profile)]
        if safe:
            changes.append(safe[:5])
        if len(changes) == 3:
            break
    data = {"decisions": notes[-5:][::-1], "directories": layout,
            "dependencies": _dependencies(workspace), "verified_changes": changes}
    from modai.core.handoff import recent
    summary = recent(workspace, runs, profile)
    if summary:
        data = {"handoff": summary, **data}
    return redact(json.dumps(data, ensure_ascii=False)) if any(data.values()) else ""


def performance(workspace: Path, runs: Path, snapshot, language: str) -> list[str]:
    tr = language == "tr"
    lines = ["Model · Başarı · Medyan süre · Yerel token" if tr else
             "Model · Success · Median time · Local tokens"]
    groups = {}
    last_budget = None
    last_delivery = None
    last_routing = None
    last_choice = None
    for state in history(workspace, runs):
        try:
            plan = state.get("model_plan", {})
            if (last_choice is None and isinstance(plan, dict)
                    and plan.get("selection") == "verified_experience"
                    and isinstance(plan.get("experience"), dict)):
                last_choice = plan["experience"]
            if last_routing is None and isinstance(state.get("adaptive_routing"), dict):
                last_routing = state["adaptive_routing"]
            delivery = state.get("delivery") or {}
            if not last_budget and isinstance(delivery, dict):
                budget = delivery.get("pytest_budget")
                if isinstance(budget, dict) and isinstance(budget.get("effective_seconds"), int):
                    last_budget = budget
                    last_delivery = delivery
            seconds = float(state.get("elapsed_seconds", state.get("metrics", {}).get("wall_seconds", 0)))
            usage = state.get("usage")
            tokens = usage.get("local_tokens") if isinstance(usage, dict) else None
            if type(tokens) is not int or tokens < 0:
                tokens = None
            label = str(state["model"])
            if plan.get("switched"):
                label = f"{plan['primary']} → {label}"
            if plan.get("review"):
                label += f" + {plan['review']}"
            groups.setdefault(label, []).append((verified(state), seconds, tokens))
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            continue
    for name, rows in sorted(groups.items()):
        times = [row[1] for row in rows if row[1] > 0]
        duration = f"{median(times):.1f} s" if times else "—"
        total = f"{sum(row[2] for row in rows):,}" if all(r[2] is not None for r in rows) else "—"
        lines.append(f"{name} · {sum(row[0] for row in rows)}/{len(rows)} · {duration} · {total}")
    if not groups:
        lines.append("Bu projede kayıt yok." if tr else "No runs for this project.")
    else:
        from modai.models.experience import delivery_cost, per_delivery
        costs = {}
        for cloud in (False, True):
            for state, _ in tested_runs(workspace, runs, cloud=cloud, include_transfer=True):
                if not state.get("auto_mode") or not state.get("isolated"):
                    continue
                group = costs.setdefault((state["model"], bool(state.get("transfer_from"))), [])
                if len(group) < 12:
                    group.append((verified(state), delivery_cost(state)))
        for (name, assisted), observations in sorted(costs.items()):
            wins = sum(int(ok) for ok, _ in observations)
            if not wins:
                continue
            values = per_delivery([row for _, row in observations], wins)
            label = "Doğrulanmış teslim başına" if tr else "Per verified delivery"
            if assisted:
                label += " · aktarımla" if tr else " · with transfer"
            detail = " · ".join(f"{value:g} {key}" for key, value in values.items()
                                if key != ("local_tokens" if name.startswith("cloud:") else "cloud_tokens"))
            lines.append(f"{label} · {name} · {wins}/{len(observations)} · {detail}")
    if last_choice:
        scope = last_choice.get("scope")
        model = last_choice.get("selected")
        labels = {"file": "dosya", "directory": "klasör", "language": "dil", "scenario": "senaryo"}
        if isinstance(scope, str) and scope in labels and isinstance(model, str):
            title = "Son proje deneyimi seçimi" if tr else "Last verified selection"
            lines.append(f"{title} · {model} · {labels[scope] if tr else scope}")
    if last_routing:
        writers = last_routing.get("writers")
        if isinstance(writers, dict):
            for model, row in writers.items():
                if not isinstance(row, dict) or not isinstance(row.get("counts"), dict):
                    continue
                counts = row["counts"]
                values = [row.get("requests", 0), *(counts.get(key, 0)
                          for key in ("inspection", "mutation", "verified", "failed_checks"))]
                if not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in values):
                    continue
                labels = (("çağrı", "inceleme", "düzenleme", "doğrulandı", "başarısız kontrol") if tr else
                          ("requests", "inspections", "edits", "verified", "failed checks"))
                heading = "Son Auto Mode" if tr else "Last Auto Mode"
                lines.append(f"{heading} · {model} · " +
                             " · ".join(f"{label} {n}" for n, label in zip(values, labels)))
        waits = last_routing.get("memory_rechecks")
        if isinstance(waits, int) and not isinstance(waits, bool) and 0 < waits <= 10:
            lines.append(("Bellek yeniden ölçümü" if tr else "Memory rechecks") + f" · {waits}")
        if last_routing.get("transfer"):
            lines.append("Kalibre edilmiş yazıcıya devredildi" if tr else "Transferred to a calibrated writer")
        elif last_routing.get("declined") == "memory_pressure":
            lines.append("Devir için yeterli bellek yok" if tr else "Insufficient memory for handoff")
    if last_budget:
        title = "Son pytest bütçesi" if tr else "Last pytest budget"
        label = "yakın zaman aşımı" if tr else "recent timeouts"
        timeouts = last_budget.get("recent_timeouts")
        p90 = last_budget.get("p90_seconds")
        lines.append(f"{title} · {last_budget['effective_seconds']} s · "
                     f"p90 {p90 if isinstance(p90, (int, float)) else '—'} · "
                     f"{label} {timeouts if isinstance(timeouts, int) else 0}")
    if last_delivery:
        duration = last_delivery.get("total_seconds", last_delivery.get("seconds"))
        runtime = last_delivery.get("pytest_runtime")
        if isinstance(duration, (int, float)) and runtime in ("cold", "checked_hash"):
            recalled = last_delivery.get("recalled_diagnostics")
            count = len(recalled) if isinstance(recalled, list) else 0
            title = "Son temiz teslim" if tr else "Last clean delivery"
            replay = "önceki kontrol yinelendi" if tr else "earlier checks replayed"
            verdict = "PASS" if last_delivery.get("verdict") == "PASS" else "FAIL"
            lines.append(f"{title} · {verdict} · {duration:.2f} s · {runtime} · {count} {replay}")
            if last_delivery.get("first_attempt"):
                lines.append("Otomatik tekrar · 2 deneme" if tr else "Automatic retry · 2 attempts")
            elif last_delivery.get("retry_skipped") in ("resources", "deadline", "patch_changed"):
                label = "Tekrar atlandı" if tr else "Retry skipped"
                lines.append(f"{label} · {last_delivery['retry_skipped']}")
    total = f"{snapshot.total_bytes / 2**30:.1f} GiB" if snapshot.total_bytes else "—"
    free = f"{snapshot.free_percent}%" if snapshot.free_percent is not None else "—"
    lines.append(f"RAM {total} · {free} " + ("şu an boş" if tr else "free now"))
    return lines


def _delivered(state, directory):
    """Bind the recorded outcome to this specific run, base and patch bytes."""
    report = state["delivery"]
    path = directory / "changes.patch"
    try:
        if (not state.get("base_commit") or report.get("base_commit") != state["base_commit"]
                or state.get("patch") != str(path) or path.is_symlink()
                or not path.is_file() or not 0 < path.stat().st_size <= 1_000_000):
            return False
        return hashlib.sha256(path.read_bytes()).hexdigest() == report.get("sha256")
    except OSError:
        return False


def _test_verdict(evidence, passed):
    if not isinstance(evidence, dict) or not isinstance(evidence.get("checks"), list):
        return False
    expected = "PASS" if passed else "FAIL"
    if evidence.get("verdict") != expected:
        return False
    found = False
    for check in evidence["checks"]:
        if not isinstance(check, dict) or not isinstance(check.get("name"), str):
            return False
        details = check.get("details") or {}
        verdict = check.get("verdict", expected)
        if (not isinstance(details, dict) or details.get("timed_out") or check.get("timed_out")
                or (verdict == "FAIL" and (passed or check["name"] in {"project_commands", "test_integrity"}
                    or re.search(r"timed?\s*out", str(check.get("errors", [])), re.I)))):
            return False
        if (check["name"] in TESTS or check["name"] == "pytest_replay") and verdict == expected:
            found = True
    return found


def tested_runs(workspace: Path, runs: Path, *, cloud=False, include_transfer=False):
    """Share a single evidence rule between automatic routing and the capability table."""
    seen = set()
    for directory, state in _entries(workspace, runs):
        plan = state.get("model_plan")
        if (not isinstance(plan, dict) or not state.get("write_allowed")
                or (state.get("transfer_from") and not include_transfer)
                or bool(state.get("cloud_allowed")) != cloud or bool(state.get("cloud_coder")) != cloud
                or (cloud and state.get("auto_mode") and state.get("cloud_model_confirmed") is not True)
                or plan.get("review") or plan.get("switched") or plan.get("pressure_switch")
                or state.get("planner_request")  # A two-model result cannot be credited to a solo writer.
                or state.get("advisors") or state.get("opinions") or state.get("inherited_paths")
                or state.get("mode") == "orchestra" or not isinstance(state.get("model"), str)
                or plan.get("primary", state["model"]) != state["model"]):
            continue
        delivery = state.get("delivery") or {}
        if (not isinstance(delivery, dict) or delivery.get("pytest_timed_out")
                or delivery.get("error") or delivery.get("retry_skipped")
                or (verified(state) and state.get("isolated") and delivery.get("verdict") != "PASS")):
            continue
        previous = state.get("rollback")
        evidence = state["verification"]
        if isinstance(previous, dict) and evidence.get("verdict") == "MISSING":
            evidence = previous.get("failed_checks", evidence)
        passed = verified(state)
        if not _test_verdict(evidence, passed):
            continue
        if passed and state.get("isolated") and (state.get("auto_mode") or state.get("patch")
                                                 or delivery.get("sha256")):
            if not _delivered(state, directory):
                continue
            if state.get("auto_mode") and not _test_verdict(delivery, True):
                continue
            key = state["model"], state["base_commit"], delivery["sha256"], bool(state.get("transfer_from"))
            if not isinstance(state["base_commit"], str) or key in seen:
                continue
            seen.add(key)
        paths = evidence.get("changed_paths") or state.get("changed_paths") or []
        yield state, paths if isinstance(paths, list) else []


def outcomes(workspace: Path, runs: Path, category: str, language="unknown") -> dict:
    """Prefer language-specific outcomes when two or more observations exist."""
    from modai.core.work_plan import language as detect_language
    results, specific = {}, {}
    for state, paths in tested_runs(workspace, runs):
        if state["model_plan"].get("category") != category:
            continue
        group = results.setdefault(state["model"], [])
        if len(group) < 12:
            group.append(verified(state))
        if language != "unknown" and detect_language(paths) == language:
            group = specific.setdefault(state["model"], [])
            if len(group) < 12:
                group.append(verified(state))
    results.update({model: rows for model, rows in specific.items() if len(rows) >= 2})
    return results
