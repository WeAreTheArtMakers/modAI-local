"""Language- and scenario-specific outcomes based on actual project verification."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from statistics import median

from modai.core.project_history import tested_runs, verified
from modai.core.work_plan import language
from modai.models.experience import ProjectExperience

def capabilities(workspace, runs):
    groups = defaultdict(list)
    for state, paths in tested_runs(workspace, runs):
        plan = state["model_plan"]
        key = (state["model"], language(paths), str(plan.get("category", "other")))
        if len(groups[key]) < 12:
            duration = state.get("elapsed_seconds")
            groups[key].append((verified(state), duration if isinstance(duration, (int, float)) else 0))
    result = []
    for (model, lang, category), rows in sorted(groups.items()):
        times = [elapsed for passed, elapsed in rows if elapsed and passed]
        result.append({"model": model, "language": lang, "category": category,
                       "passed": sum(int(ok) for ok, _ in rows), "attempts": len(rows),
                       "median_success_seconds": round(median(times), 2) if times else None})
    return result



def observations(workspace, runs, category, lang, targets, oracle=None, *, cloud=False,
                 experience=None, staged=False):
    """One bounded read. Time and quality must refer to the same scope and writer."""
    paths = {Path(p) for p in targets}
    folders = {p.parent for p in paths if p.parent != Path(".")}
    groups = defaultdict(lambda: defaultdict(list))
    for state, changes in tested_runs(workspace, runs, cloud=cloud):
        if ("staged" in state) != staged:
            continue
        plan = state["model_plan"]
        model = state["model"]
        if (plan.get("category") != category or model.startswith("cloud:") != cloud
                or (cloud and (not state.get("isolated") or state.get("advisors")))):
            continue
        if experience is not None:
            experience.observe(state, changes)
        scopes = ["project"]
        same_language = lang != "unknown" and language(changes) == lang
        if same_language:
            scopes.append("language")
        if lang == "unknown" or same_language:
            touched = {Path(p) for p in changes if isinstance(p, str)}
            if folders & {p.parent for p in touched}:
                scopes.append("directory")
            if touched & paths:
                scopes.append("file")
            probes = state.get("probes")
            if (oracle and isinstance(probes, dict) and probes.get("oracle") == oracle
                    and any(isinstance(c, dict) and c.get("name") == "acceptance"
                            and c.get("verdict") in {"PASS", "FAIL"}
                            for c in state["verification"].get("checks", []))):
                scopes.append("oracle:" + oracle)
        seconds = state.get("elapsed_seconds")
        if type(seconds) not in (int, float) or not 0 < seconds <= 31_536_000:
            seconds = None
        for scope in scopes:
            bucket = groups[model][scope]
            if len(bucket) < 12:
                bucket.append((verified(state), seconds))
    results, provenance, times = {}, {}, {}
    for model, buckets in groups.items():
        for key in ("oracle:" + str(oracle), "file", "directory", "language", "project"):
            if key == "project" or len(buckets[key]) >= 2:
                rows = buckets[key]
                results[model] = [ok for ok, _ in rows]
                provenance[model] = key
                timed = [duration for ok, duration in rows if ok and duration]
                if timed:
                    times[model] = median(timed)
                break
    return results, provenance, times


def project_choices(workspace, runs, category, lang, targets, oracle=None):
    return observations(workspace, runs, category, lang, targets, oracle)[:2]


def cloud_plan(workspace, runs, task, candidates):
    """Rank only cloud identities explicitly named on this invocation. Never contact providers."""
    import re
    from modai.core.work_plan import FILE, task_language
    from modai.models.scores import measured_ranking, task_category

    names = list(dict.fromkeys(candidates))
    if not 1 <= len(names) <= 8 or not all(re.fullmatch(
            r"(openai|anthropic|google|groq):[A-Za-z0-9][A-Za-z0-9._/-]{0,119}", n)
            and ".." not in n for n in names):
        raise ValueError("Specify 1–8 --cloud-candidate provider:model values")
    pool = ["cloud:" + name for name in names]
    category, lang = task_category(task), task_language(task)
    experience = ProjectExperience(task, pool, cloud=True)
    recent, scope, times = observations(workspace, runs, category, lang, FILE.findall(task),
                                        cloud=True, experience=experience)
    decision = experience.decision()
    ranked = measured_ranking(pool, category, recent, durations=times, cloud=True)
    return dict(primary=decision["selected"] or (ranked[0]["model"] if ranked else pool[0]),
                category=category, language=lang, experience=decision,
                review="", fallback="", switched=False, ranking=ranked,
                selection="verified_experience" if decision["selected"] else "measured" if ranked else "first_allowed",
                project_scope={m: scope[m] for m in pool if m in scope},
                project_results={m: [sum(recent[m]), len(recent[m])] for m in pool if m in recent})
