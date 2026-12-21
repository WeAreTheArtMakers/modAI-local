"""One library for the dashboard and the /model picker."""
from __future__ import annotations

import os
from pathlib import Path
import shlex

from .models import library, storage
from .models.llamacpp import PREFIX


def label(model):
    if not model.startswith(PREFIX):
        return model
    path = Path(model[len(PREFIX):])
    match = library.SHARD.fullmatch(path.name)
    name = match[1] if match else path.stem
    return f"{name} · GGUF"


def description(model, lang):
    path = Path(model[len(PREFIX):])
    stamps = library.group(path)
    recent = any(r["path"] == str(path) for r in library.read()["recent"])
    return library.detail((model, sum(s[1] for s in stamps), len(stamps), recent), lang)


def pick(ui, screen):
    """Return a local identifier, or None on Escape. Never load a model here."""
    tx = ui.t
    extra, query = [], ""
    while True:
        skipped = {}
        rows = library.inventory(extra=extra, skipped=skipped)
        search = storage._normalize(query)
        matches = [r for r in rows if search in storage._normalize(label(r[0]))
                   or (r[3] and search in storage._normalize(library.detail(r, ui.language)))]
        options = [(label(r[0]), library.detail(r, ui.language)) for r in matches]
        actions = [
            (tx("Model ara", "Filter models"), query or "Qwen4 35B"),
            (tx("Dosya veya klasör ekle", "Add file or folder"), tx("Yalnızca konumu kaydet", "Save location only")),
            (tx("Ev klasöründe ara", "Search home folder"), tx("Sınırlı tarama", "Bounded scan")),
            (tx("Yeniden tara", "Refresh"), tx("Bağlı diskleri kontrol et", "Check mounted drives")),
        ]
        data = library.read()
        moves = library.relocations(rows, data["recent"])
        for old, new in moves:
            actions.append((tx("Yeni yolu onayla", "Confirm new path") + " · " + Path(new).name,
                            f"{old} → {new}"))
        if data.get("compact"):
            actions.append(("Qwen4 35B · Strata Compact v3", tx("SSD · proje onarımı", "SSD · repository repair")))
        unavailable = [f"{status} · {p}" for p, status, _ in storage.libraries() if status != "ready"]
        available = {r[0] for r in rows}
        unavailable += [tx("Yok veya değişti", "Missing or changed") + " · " + r["path"]
                        for r in data["recent"] if PREFIX + r["path"] not in available]
        unavailable += [tx("Ana model eksik", "Check base weights") + " · " + folder.name
                        for folder in skipped if not any(Path(m[len(PREFIX):]).parent == folder for m in available)]
        pos = screen.choose(tx("MODEL KİTAPLIĞI", "MODEL LIBRARY"), options + actions,
                            show_logo=False, footer=unavailable[:2] or [tx(
                                "Enter seç · Esc geri · ağırlıklar kopyalanmaz",
                                "Enter select · Esc back · no weight copies")])
        if pos is None:
            return None
        action = pos - len(options)
        if action < 0:
            return matches[pos][0]
        if action in (0, 1):
            text = screen.edit_task(prompt=tx("Ad › ", "Name › ") if not action else tx("Yol › ", "Path › "))
            if text is None:
                continue
            if not action:
                query = text.strip()
            elif text.strip():
                raw = text.strip()
                path = Path(raw).expanduser()
                if not path.exists() and len(tokens := shlex.split(raw)) == 1:
                    path = Path(tokens[0]).expanduser()
                path = path.resolve()
                if path.is_file():
                    return PREFIX + str(library.pin(path))
                if not path.is_dir() or path == Path(path.anchor):
                    raise ValueError(tx("Klasör bulunamadı", "Folder not found"))
                if os.path.ismount(path) or path == Path.home():
                    extra = [path]
                else:
                    storage._change(path)
                query = ""
        elif action == 2:
            extra, query = [Path.home()], ""
        elif action == 3:
            query = ""
        elif 4 <= action < 4 + len(moves):
            old, new = moves[action-4]
            if screen.choose(tx("KONUMU GÜNCELLE", "UPDATE LOCATION"), [
                (tx("Geri", "Back"), old), (tx("Konumu onayla", "Confirm path"), new)
            ], show_logo=False) == 1:
                return PREFIX + str(library.reconnect(old, new))
        elif action == 4 + len(moves):
            lab = library.compact_path()
            screen.message("Qwen4 35B · Strata Compact v3", [
                str(lab), tx("Güvendiğiniz bir Python deposunda terminalden çalıştırın.",
                             "Run in a trusted Python checkout."),
                "modai lab repair --library --require-model --learn --allow-write --trust-project-commands",
                tx("Sohbet için GGUF modelini seçin.", "Choose the GGUF entry for chat.")])
