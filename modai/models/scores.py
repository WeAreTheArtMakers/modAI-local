"""Local, per-model summaries of the last benchmark batch for each task."""
import hashlib
import json
import math
import re
from pathlib import Path

from modai.security import secure_atomic_text

TASKS = {
    "repair": ("Hata onarımı", "Bug repair"),
    "multi": ("Çok dosyalı", "Multiple files"),
    "compat": ("Geriye uyumluluk", "Compatibility"),
}


def score_path(model: str, task: str) -> Path:
    key = hashlib.sha256(model.encode()).hexdigest()
    return Path.home() / ".modai" / "benchmarks" / f"{key}-{task}.json"


def save_score(task: str, result: dict) -> None:
    path = score_path(result["model"], task)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fields = ("passed", "attempts", "median_wall_seconds", "median_local_tokens")
    secure_atomic_text(path, json.dumps({key: result[key] for key in fields}))


def score_lines(model: str, language: str) -> list[str]:
    lines = []
    for task, labels in TASKS.items():
        try:
            data = json.loads(score_path(model, task).read_text(encoding="utf-8"))
            passed, attempts = int(data["passed"]), int(data["attempts"])
            if not 0 <= passed <= attempts or attempts < 1:
                continue
            line = f"{labels[language == 'en']}  {passed}/{attempts}"
            if passed:
                line += f" · {data['median_wall_seconds']:.1f} s"
                if data.get("median_local_tokens") is not None:
                    line += f" · {data['median_local_tokens']:,.0f} token"
            lines.append(line)
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            continue
    return lines


def task_category(task: str) -> str:
    text = task.casefold()
    if any(term in text for term in ("compatib", "geriye uyum", "eski api", "backward", "legacy api")):
        return "compat"
    files = set(re.findall(r"[\w/-]+\.(?:py|js|ts|tsx|jsx|go|rs|html|css|java)\b", text))
    if len(files) > 1 or any(term in text for term in (
            "multi-file", "multiple files", "across files", "çok dosya", "birden fazla dosya", "iki dosya")):
        return "multi"
    if re.search(r"\b(?:bug|fix|repair|fail|hata|düzelt|onar)\w*", text):
        return "repair"
    if re.search(r"\b(?:refactor|yeniden düzenle|yeniden yapılandır|sadeleştir)\w*", text):
        return "refactor"
    if re.search(r"\b(?:optimi[sz]|speed up|performan|hızlandır|iyileştir.*bellek|reduce latency)\w*", text):
        return "performance"
    if re.search(r"\b(?:tests?|testler\w*|unit test|pytest|coverage|specs?)\b", text):
        return "tests"
    if re.search(r"\b(?:implement|create|feature|add|geliştir|oluştur|ekle|uygula)\w*", text):
        return "feature"
    return "other"


def measured_ranking(models, category, recent=None, *, durations=None, cloud=False):
    """Smooth small samples. Only break quality/evidence ties with successful latency."""
    if category not in {*TASKS, "other", "refactor", "performance", "tests", "feature"}:
        return []
    ranked = []
    for model in set(models):
        try:
            if cloud or category not in TASKS:
                raise ValueError("Project history only")
            data = json.loads(score_path(model, category).read_text(encoding="utf-8"))
            passed, attempts = int(data["passed"]), int(data["attempts"])
            seconds = float(data["median_wall_seconds"])
            if not (0 <= passed <= attempts and math.isfinite(seconds) and seconds >= 0):
                raise ValueError("Invalid score")
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            passed, attempts, seconds = 0, 0, math.inf
        results = (recent or {}).get(model, [])
        if not passed and (len(results) < 2 or not any(results)):
            continue
        # Cap the influence of an old benchmark batch. Project outcomes count twice.
        weight = min(attempts, 6)
        wins = (weight * passed / attempts if attempts else 0) + 2 * sum(results)
        total = weight + 2 * len(results)
        seconds = (durations or {}).get(model, seconds)
        ranked.append(dict(model=model, score=(wins + 1) / (total + 2), weight=total,
                           project_passed=sum(results), project_attempts=len(results),
                           benchmark_attempts=attempts, median_seconds=seconds if math.isfinite(seconds) else None))
    return sorted(ranked, key=lambda r: (-r["score"], -r["weight"],
                                         r["median_seconds"] if r["median_seconds"] is not None else math.inf,
                                         r["model"]))


def ranked_models(models: list[str], category: str, recent=None) -> list[str]:
    return [row["model"] for row in measured_ranking(models, category, recent)]
