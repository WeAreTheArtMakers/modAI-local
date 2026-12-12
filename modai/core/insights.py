"""Small, project-scoped summaries. No model generation or execution of stored fixes."""
import math
from statistics import median

import httpx

from modai.core.project_history import tested_runs, verified
from modai.core.reliability import signature
from modai.core.work_plan import language
from modai.models.lmstudio import LMStudioClient, PREFIX


def patterns(report):
    groups = {}
    for item in report["repairs"]:
        if item["valid"] is not True:
            continue
        symptom = signature(item["failure"])
        lang = language(item["paths"])
        row = groups.setdefault((symptom, lang), dict(symptom=symptom, language=lang, observations=0, fixes=[]))
        row["observations"] += item["observed"]
        row["fixes"].append({k: item[k] for k in ("day", "paths", "remedy", "score", "observed")})
    result = [row for row in groups.values() if row["observations"] >= 2]
    return sorted(result, key=lambda r: -r["observations"])


def model_size(host, model):
    if not model.startswith(PREFIX):
        return None
    client = LMStudioClient(host, 3)
    try:
        response = client.http.get("/api/v1/models")
        response.raise_for_status()
        for row in response.json()["models"]:
            names = [row["key"]] + [i["id"] for i in row.get("loaded_instances") or []]
            if model.removeprefix(PREFIX) in names and int(row["size_bytes"]) > 0:
                return int(row["size_bytes"])
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return None
    finally:
        client.http.close()


def estimate(workspace, runs, plan, snapshot, weight_bytes, context):
    samples = []
    for state, paths in tested_runs(workspace, runs):
        if state["model"] != plan["primary"] or state["model_plan"].get("category") != plan["category"]:
            continue
        try:
            seconds = float(state.get("elapsed_seconds", state.get("metrics", {}).get("wall_seconds", 0)))
            tokens = int(state["usage"]["local_tokens"])
            if math.isfinite(seconds) and seconds > 0 and tokens > 0:
                samples.append((language(paths), seconds, tokens, verified(state)))
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            continue
    specific = [r for r in samples if r[0] == plan["language"] and r[0] != "unknown"]
    rows = (specific if len(specific) >= 2 else samples)[:12]
    # Planning envelope only. Cache format and backend allocations vary by model.
    weights = weight_bytes / 2**30 if weight_bytes else None
    return dict(model=plan["primary"], category=plan["category"], context=context,
                scope=plan["language"] if len(specific) >= 2 else "category",
                samples=len(rows), successful=sum(r[3] for r in rows),
                median_seconds=round(median(r[1] for r in rows), 2) if rows else None,
                median_tokens=round(median(r[2] for r in rows)) if rows else None,
                weights_gib=round(weights, 2) if weights else None,
                planning_ram_gib=round(weights + 1 + context/4096, 2) if weights else None,
                system_gib=round(snapshot.total_bytes / 2**30, 2) if snapshot.total_bytes else None,
                free_percent=snapshot.free_percent, heuristic=True)
