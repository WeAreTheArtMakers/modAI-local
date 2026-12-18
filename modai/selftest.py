"""`modai --selftest` · MODAI checks itself on this computer, with the selected model, before you rely on it.

Every step goes through the same code a real request uses, in a throwaway folder: no project file is
read or changed. The result is a report card with timings and what to do about anything that failed,
because a 1.5B model on a busy laptop and a 9B model on a quiet one are different tools.
"""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

SAMPLE = {
    "README.md": "# Bean & Byte\n\nA one-page website for a small coffee shop: menu, filters and opening hours.\n",
    "index.html": ("<!doctype html>\n<html lang=\"en\">\n<head>\n  <meta charset=\"utf-8\">\n"
                   "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
                   "  <title>Bean &amp; Byte</title>\n</head>\n<body>\n  <main>\n    <h1>Bean &amp; Byte</h1>\n"
                   "    <p>Open Monday to Saturday.</p>\n  </main>\n</body>\n</html>\n"),
    "app.js": "// Shows whether the shop is open now.\nconst open = new Date().getDay() !== 0;\nconsole.log(open);\n",
}
GUARD_PAGE = "<!doctype html>\n" + "".join(f"<p>Section {n}</p>\n" for n in range(40))
TASK = "Create hello.txt containing the line: Hello from MODAI"


def _step(rows, ui, name, function, key=""):
    ui.event("activity_start", ui.t("Öz sınama · ", "Self-test · ") + name)
    started = time.monotonic()
    try:
        verdict, detail = function()
    except Exception as exc:  # a failed step is a result, not a crash
        verdict, detail = "FAIL", str(exc)[:240]
    finally:
        ui.event("activity_stop", "")
    rows.append({"step": name, "key": key, "verdict": verdict, "seconds": round(time.monotonic() - started, 1),
                 "detail": detail})
    return verdict


def run(agent, ui, *, report_dir=None):
    """Run the checks and return the report dict. Restores the workspace and the conversation."""
    from modai import interactive
    from modai.core.checkpoints import UndoJournal
    from modai.tools.coding import CodingTools
    from modai.tools.policy import Capabilities, ToolPolicy
    from runtime_context import get_workspace, internet_enabled, set_workspace

    import runtime_context
    tx, settings = ui.t, agent.settings
    previous_talk = getattr(agent, "conversation", None)
    workspace_token = runtime_context._workspace_context.set(get_workspace())  # restored even if it is gone
    rows: list[dict] = []
    try:
        interactive.catalog(agent)  # learns which LM Studio models can turn reasoning off
    except Exception:
        pass
    folder = tempfile.TemporaryDirectory(prefix="modai-selftest-")
    root = Path(folder.name) / "coffee-shop"
    root.mkdir()
    for name, text in SAMPLE.items():
        (root / name).write_text(text, encoding="utf-8")
    try:
        set_workspace(root)

        def about():
            intent = interactive.request_intent("who are you?")
            text = interactive.about_text(agent, ui)
            ok = intent == "about" and "MODAI" in text
            return ("PASS" if ok else "FAIL",
                    tx("MODAI kendisi yanıtladı · model kullanılmadı", "Answered by MODAI itself · no model used")
                    if ok else f"intent {intent}")

        def chat():
            reply = interactive.ask_local(agent, ui, "What is a list in Python? Answer in one sentence.")
            answer = " ".join(reply.content.split())
            return ("WARN" if getattr(reply, "truncated", False) else "PASS"), answer[:160]

        def project():
            reply, used = interactive.ask_project(agent, ui, "What does this project do? One sentence.")
            if not used:
                return "FAIL", tx("Hiç dosya okunmadı", "No file was read")
            return "PASS", " ".join(reply.content.split())[:120] + " · " + ", ".join(used[:4])

        undo_run = {}

        def task():
            before = {row["id"] for row in agent.list_runs(limit=50, workspace=root)}
            agent.run_task(TASK, write_allowed=True)
            runs = [row for row in agent.list_runs(limit=50, workspace=root) if row["id"] not in before]
            path = root / "hello.txt"
            if not runs or not path.is_file() or "Hello from MODAI" not in path.read_text(encoding="utf-8"):
                status = getattr(agent, "_last_harness_status", "") or "?"
                return "FAIL", tx(f"Dosya oluşmadı (durum: {status})", f"File not created (status: {status})")
            undo_run.update(runs[0])
            session = Path(runs[0]["path"]) / "session.jsonl"
            retries = session.read_text(encoding="utf-8").count('"invalid_tool_regenerated"') if session.is_file() else 0
            detail = tx("hello.txt yazıldı ve denetlendi", "hello.txt written and checked")
            if retries:
                detail += tx(f" · model çağrıyı {retries} kez Markdown olarak yazdı, şemayla yeniden soruldu",
                             f" · the model printed the call as Markdown {retries}×; asked again under a schema")
            return ("PASS" if getattr(agent, "_last_harness_status", "") == "completed" else "WARN"), detail

        def undo():
            if not undo_run:
                return "SKIP", tx("Geri alınacak görev yok", "No task to undo")
            done = UndoJournal(root, Path(undo_run["path"]), settings.privacy_profile).undo()
            gone = not (root / "hello.txt").exists()
            return ("PASS" if gone else "FAIL"), ", ".join(
                f"{name} · " + (tx("silindi (görev oluşturmuştu)", "removed (the task created it)") if kind == "created"
                                else tx("eski hâline döndü", "restored")) for name, kind in done) or "—"

        def guard():
            sandbox = Path(folder.name) / "guard"
            sandbox.mkdir()
            (sandbox / "index.html").write_text(GUARD_PAGE, encoding="utf-8")
            tools = CodingTools(sandbox, ToolPolicy(Capabilities(read=True, write=True)), sandbox / ".logs")
            try:
                tools.write("index.html", "<h1>Hi</h1>")
            except PermissionError:
                kept = (sandbox / "index.html").read_text(encoding="utf-8") == GUARD_PAGE
                return ("PASS" if kept else "FAIL"), tx("Sayfayı silecek yazma reddedildi", "A write that would wipe the page was refused")
            return "FAIL", tx("Yazma reddedilmedi", "The write was not refused")

        def live():
            if not (settings.internet_enabled and internet_enabled()):
                return "SKIP", tx("İnternet kapalı · hava durumu ve kur sınanmadı", "Internet off · weather and rates not tested")
            from modai import live as live_module
            place, _unresolved = live_module.locate("Istanbul")
            return ("PASS" if place else "FAIL"), (place.name if place else "—")

        _step(rows, ui, tx("Kimlik sorusu (modelsiz)", "Who are you (no model)"), about, "about")
        _step(rows, ui, tx("İçerik silme koruması", "Write guard"), guard, "guard")
        model_ok = _step(rows, ui, tx("Genel soru", "General question"), chat, "chat") != "FAIL"
        if model_ok:
            _step(rows, ui, tx("Proje sorusu", "Project question"), project, "project")
            _step(rows, ui, tx("Dosya görevi", "File task"), task, "task")
            _step(rows, ui, tx("Geri alma", "Undo"), undo, "undo")
        _step(rows, ui, tx("Güncel bilgi", "Live facts"), live, "live")
    finally:
        runtime_context._workspace_context.reset(workspace_token)
        if previous_talk is not None:
            agent.conversation = previous_talk
        folder.cleanup()

    report = {"model": settings.model, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "steps": rows,
              "advice": advice(rows, ui)}
    if report_dir is not None:
        from modai.security import secure_atomic_text
        report_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        secure_atomic_text(report_dir / f"selftest-{time.strftime('%Y%m%d-%H%M%S')}.json",
                           json.dumps(report, ensure_ascii=False, indent=1))
    return report


def advice(rows, ui):
    tx = ui.t
    failed = [row["step"] for row in rows if row["verdict"] == "FAIL"]
    lines = []
    if not failed:
        lines.append(tx("Bu model bu bilgisayarda sorular, proje soruları ve dosya görevleri için hazır.",
                        "This model is ready on this computer for questions, project questions and file tasks."))
    for row in rows:
        if row["verdict"] != "FAIL":
            continue
        if row.get("key") == "chat":
            lines.append(tx("Model yanıt vermedi: /connect ile LM Studio'yu, /models ile yüklü modeli kontrol edin.",
                            "The model did not answer: check LM Studio with /connect and the loaded model with /models."))
        elif row.get("key") == "task":
            lines.append(tx("Bu model dosya görevlerinde güvenilir değil: /model ile araç çağrısı eğitimli veya daha "
                            "büyük bir model deneyin.",
                            "This model is not reliable for file tasks: try a tool-trained or larger model with /model."))
        else:
            lines.append(tx(f"Başarısız: {row['step']} · {row['detail']}", f"Failed: {row['step']} · {row['detail']}"))
    return lines


def render(report, ui):
    tx = ui.t
    marks = {"PASS": "✓", "WARN": "!", "FAIL": "×", "SKIP": "–"}
    width = max(len(row["step"]) for row in report["steps"])
    lines = [tx("MODAI ÖZ SINAMA", "MODAI SELF-TEST") + f" · {report['model']} · {report['at']}", ""]
    for row in report["steps"]:
        lines.append(f"  {marks.get(row['verdict'], '?')} {row['step'].ljust(width)}  {row['seconds']:>5.1f}s  {row['detail']}")
    passed = sum(row["verdict"] == "PASS" for row in report["steps"])
    lines += ["", tx(f"{passed}/{len(report['steps'])} adım geçti", f"{passed}/{len(report['steps'])} steps passed")]
    lines += [f"  › {line}" for line in report["advice"]]
    return "\n".join(lines)


# ------------------------------------------------------------------ every installed model
MODEL_WEIGHTS = {"chat": 1, "project": 2, "task": 4, "undo": 1}


def _installed(agent):
    """[(model, size_bytes)] for LM Studio and Ollama chat models on this computer."""
    import httpx
    from modai import interactive
    rows = []
    try:
        rows += [(row["model"], row.get("size_bytes") or 0) for row in interactive.catalog(agent)]
    except Exception:
        pass
    try:
        response = httpx.get(agent.settings.host.rstrip("/") + "/api/tags", timeout=3, trust_env=False)
        rows += [(row["name"], int(row.get("size") or 0)) for row in response.json().get("models", [])]
    except Exception:
        pass
    return list(dict.fromkeys(rows))


def _score(report):
    """(points, seconds): a file task counts most; among equals the faster model ranks first."""
    passed = {row.get("key"): row["verdict"] in ("PASS", "WARN") for row in report["steps"]}
    points = sum(weight for key, weight in MODEL_WEIGHTS.items() if passed.get(key))
    return points, round(sum(row["seconds"] for row in report["steps"]), 1)


def run_all(agent, ui, *, report_dir=None, step_timeout=240):
    """Self-test every installed chat model that fits in memory, one at a time, and rank them.

    Models are loaded one by one (the others are unloaded first) and the models that were in memory
    are loaded again afterwards with their context, so the machine ends as it started."""
    from modai import interactive
    from modai.model_fit import chat_model, modified
    from modai.models.residency import lms_binary
    import subprocess
    tx, settings = ui.t, agent.settings
    lang = ui.language
    original, explicit = settings.model, getattr(agent, "explicit_model", False)
    timeout = settings.model_timeout_seconds
    loaded = []
    try:
        loaded = [(row["model"], row.get("context")) for row in interactive.catalog(agent) if row.get("loaded")]
    except Exception:
        pass
    probe = getattr(agent, "resource_probe", None)
    snapshot = probe() if callable(probe) else None
    room = None
    if snapshot is not None and snapshot.total_bytes and snapshot.free_percent is not None:
        room = snapshot.total_bytes * snapshot.free_percent // 100 + sum(size for _name, size in interactive.memory_models(agent))
    results = []
    for name, size in _installed(agent):
        entry = {"model": name, "size": size}
        if name.startswith("llamacpp:") or not chat_model(name):
            continue
        if modified(name):
            entry["skipped"] = tx("adı güvenlik eğitiminin kaldırıldığını belirtiyor; tek başına sınamak için "
                                  f"modai --model {name} --selftest", "its name marks safety training as removed; "
                                  f"test it alone with modai --model {name} --selftest")
        elif room is not None and size and size > room:
            entry["skipped"] = tx(f"belleğe sığmıyor (≈{interactive.gigabytes(size, lang)} gerekli, "
                                  f"≈{interactive.gigabytes(room, lang)} kullanılabilir)",
                                  f"does not fit in memory (needs ≈{interactive.gigabytes(size, lang)}, "
                                  f"≈{interactive.gigabytes(room, lang)} usable)")
        if "skipped" in entry:
            results.append(entry)
            continue
        ui.event("ok", tx("Model sınanıyor · ", "Testing model · ") + name)
        try:
            interactive.unload_models(agent, ui, None)
        except Exception:
            pass
        try:
            agent.select_model(name)
            settings.model_timeout_seconds = min(timeout, step_timeout)
            report = run(agent, ui, report_dir=None)
            entry.update(report=report, score=_score(report))
        except Exception as exc:
            entry["error"] = str(exc)[:200]
        finally:
            settings.model_timeout_seconds = timeout
        results.append(entry)
    # Leave the computer as it was: the models that were loaded, with their context, and the chosen model.
    try:
        interactive.unload_models(agent, ui, None)
    except Exception:
        pass
    binary = lms_binary()
    for name, context in loaded:
        if binary and name.startswith("lmstudio:"):
            command = [binary, "load", name.removeprefix("lmstudio:"), "-y"] + (["-c", str(context)] if context else [])
            subprocess.run(command, timeout=300, check=False, stdin=subprocess.DEVNULL, capture_output=True)
    agent.select_model(original)
    agent.explicit_model = explicit
    tested = [entry for entry in results if "score" in entry]
    tested.sort(key=lambda entry: (-entry["score"][0], entry["score"][1]))
    summary = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "ranking": [
        {key: value for key, value in entry.items() if key != "report"} | (
            {"steps": entry["report"]["steps"]} if "report" in entry else {}) for entry in tested + [
            entry for entry in results if "score" not in entry]]}
    if report_dir is not None:
        from modai.security import secure_atomic_text
        report_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        secure_atomic_text(report_dir / f"selftest-all-{time.strftime('%Y%m%d-%H%M%S')}.json",
                           json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


def render_all(summary, ui):
    from modai.interactive import gigabytes
    tx, lang = ui.t, ui.language
    lines = [tx("MODAI ÖZ SINAMA · TÜM MODELLER", "MODAI SELF-TEST · ALL MODELS") + f" · {summary['at']}", ""]
    tested = [entry for entry in summary["ranking"] if "score" in entry]
    width = max([len(entry["model"]) for entry in summary["ranking"]] + [10])
    for rank, entry in enumerate(tested, 1):
        verdicts = {row.get("key"): row["verdict"] for row in entry["steps"]}
        task = verdicts.get("task", "–")
        lines.append(f"  {rank}. {entry['model'].ljust(width)}  {entry['score'][0]}/{sum(MODEL_WEIGHTS.values())} "
                     + tx("puan", "points") + f"  {entry['score'][1]:>6.1f}s  "
                     + tx("dosya görevi: ", "file task: ") + task
                     + (f"  ≈{gigabytes(entry['size'], lang)}" if entry.get("size") else ""))
    for entry in summary["ranking"]:
        if "score" in entry:
            continue
        reason = entry.get("skipped") or tx("sınanamadı: ", "could not be tested: ") + entry.get("error", "")
        lines.append(f"  – {entry['model'].ljust(width)}  {reason}")
    if tested:
        best = tested[0]["model"]
        lines += ["", tx(f"Bu bilgisayarda MODAI ile en iyi sonuç: {best} · geçmek için /model {best}",
                         f"Best with MODAI on this computer: {best} · switch with /model {best}")]
    else:
        lines += ["", tx("Sınanabilecek model bulunamadı.", "No model could be tested.")]
    return "\n".join(lines)
