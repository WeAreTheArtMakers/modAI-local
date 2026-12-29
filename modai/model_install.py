"""Install a model that is already on this computer: find it, pick a place, copy or move it, give it a short name.

Menus only. Nothing here loads a model, and no file is changed before the user has confirmed the place.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import time
from urllib.parse import unquote, urlparse

from .models import library, storage
from .models.llamacpp import PREFIX, identifier

OTHER_APPS = (".lmstudio", ".cache", ".ollama")  # moving a file out of these would break the other program
_QUANT = re.compile(r"[-_.](?:(?:ud|ad|i1)-)?(?:i?q\d\w*|f16|f32|bf16|fp16)$", re.I)


def gb(size, lang):
    text = f"{size / 1e9:.1f} GB"
    return text.replace(".", ",") if lang == "tr" else text


def model_home():
    return Path.home() / ".local/share/modai/models"


def title(path):
    match = library.SHARD.fullmatch(path.name)
    name = match[1] if match else path.stem
    # "model.gguf" says nothing, its folder usually does
    return f"{path.parent.name}-{name}" if re.fullmatch(r"(?:ggml-)?(?:model|weights)(?:-\d+)?", name, re.I) else name


def short_name(path):
    """gemma-4-e4b-it-Q8_0.gguf -> gemma-4-e4b-it, made unique among the saved names."""
    name = title(path)
    while (cut := _QUANT.sub("", name)) != name:
        name = cut
    name = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "model"
    if len(name) > 24:
        name = name[:25].rsplit("-", 1)[0][:24] if "-" in name[:25] else name[:24]
    taken = library.read().get("aliases", {})
    free, number = name, 2
    while taken.get(free, str(path)) != str(path):
        free, number = f"{name}-{number}", number + 1
    return free


def typed_path(raw):
    """A path that was typed, pasted or dragged into the terminal (quotes, backslashes, file://)."""
    raw = raw.strip()
    if raw.startswith("file://"):
        raw = unquote(urlparse(raw).path)
    path = Path(raw).expanduser()
    if not path.exists():
        try:
            words = shlex.split(raw)
        except ValueError:
            words = []
        if len(words) == 1:
            path = Path(words[0]).expanduser()
    return path.resolve()


def explain(error, tx):
    """The reasons that users meet, in their language. Everything else keeps its own text."""
    text = str(error)
    for part, tr, en in (
        ("Insufficient space", "Bu yerde yeterli boş alan yok", "Not enough free space in this place"),
        ("Destination already exists", "Bu yerde aynı adlı bir model klasörü zaten var", "This place already has a folder for this model"),
        ("Incomplete GGUF", "Modelin parçaları eksik. Bütün parçalar aynı klasörde olmalı", "Parts of the model are missing. All parts must be in one folder"),
        ("Select the main language model", "Bu yardımcı bir dosya. Ana model dosyasını seçin", "This is a helper file. Select the main model file"),
        ("Expected a local .gguf", "MODAI .gguf dosyalarını yükler", "MODAI installs .gguf files"),
        ("Alias already in use", "Bu kısa ad başka bir modelde kullanılıyor", "Another model already has this short name"),
        ("Choose a short name", "Kısa adda yalnızca küçük harf (a-z), rakam, tire ve alt çizgi kullanın", "Use only a-z, digits, dashes and underscores"),
        ("Copy verification failed", "Kopya kaynakla aynı çıkmadı, silindi", "The copy differed from the source and was removed"),
    ):
        if part in text:
            return tx(tr, en)
    if isinstance(error, PermissionError):
        return tx("Bu klasöre yazma izni yok", "No permission to write to this folder")
    return text


def look(path, tx):
    """Header facts of one model. Raises when it is not a model that can be installed."""
    from .models.gguf_info import index, inspect_model
    path = library.parts(path)[0]
    identifier(str(path), check_library=False)
    kind = index(path)["kind"]
    if kind not in (None, "model"):
        raise ValueError(tx(f"Bu dosya tek başına çalışan bir model değil ({kind}). Yama ve yardımcı dosyalar kendi ana modeliyle kullanılır",
                            f"This file is not a model of its own ({kind}). Patches and helper files need their base model"))
    info, files = inspect_model(path)
    return dict(path=path, files=files, size=sum(f.stat().st_size for f in files), arch=info["architecture"],
                ssd=bool(info["supports_ssd"]))


def installable(path):
    """A quick look for the list: no vocabulary, patch or projector. look() checks the whole header after the choice."""
    try:
        with path.open("rb") as file:
            head = file.read(65536)  # the type is one of the first fields, long before the vocabulary
    except OSError:
        return False
    if head[:4] != b"GGUF" or not (int.from_bytes(head[8:16], "little") or library.SHARD.fullmatch(path.name)):
        return False
    kind = head.partition(b"general.type\x08\0\0\0")[2]
    return not kind or kind[8:8 + int.from_bytes(kind[:8], "little")] == b"model"


def where(row, lang):
    """8,1 GB · 2 parça · ~/Downloads"""
    path, size, count, _ = Path(row[0][len(PREFIX):]), *row[1:]
    folder = "~/" + str(path.parent.relative_to(Path.home())) if path.is_relative_to(Path.home()) else str(path.parent)
    return " · ".join(filter(None, [gb(size, lang), f"{count} " + ("parça" if lang == "tr" else "parts") if count > 1 else "", folder]))


def total_memory():
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (OSError, ValueError):
        return 0


def memory_line(facts, tx, lang):
    """Said before the installation, so that nobody copies 60 GB for nothing. An estimate, never a refusal."""
    from .models import memory_room
    if facts["ssd"] and facts["size"] >= 1 << 30:
        return tx("Bellek · SSD'den çalışabilir, belleğe sığması gerekmez", "Memory · can run from the SSD, it need not fit")
    need, total, row = facts["size"] + 1e9, total_memory(), memory_room.measure()
    text = tx(f"Bellek · yaklaşık {gb(need, lang)} ister", f"Memory · needs about {gb(need, lang)}")
    if total and need > total * .75:
        return text + tx(f" · bu Mac için büyük ({gb(total, lang)})", f" · large for this computer ({gb(total, lang)})")
    if row and row["room"] * 1048576 < need:
        room = gb(row["room"] * 1048576, lang)
        return text + tx(f" · şu an {room} yer var, diğer programlar yavaşlayabilir",
                         f" · {room} is available now, other programs may slow down")
    return text


def places(facts, tx, lang):
    """[(label, detail, folder)]: the MODAI folder and every mounted disk that can be written to."""
    rows, home = [], model_home()
    base = home
    while not base.exists():
        base = base.parent
    rows.append((tx("MODAI klasörü · bu bilgisayar", "MODAI folder · this computer"),
                 f"~/.local/share/modai/models · {gb(shutil.disk_usage(base).free, lang)} " + tx("boş", "free"), home))
    if sys.platform == "darwin":
        for mount in sorted(Path("/Volumes").iterdir()):
            try:
                if mount.is_symlink() or not mount.is_dir() or not os.access(mount, os.W_OK) or os.path.samefile(mount, "/"):
                    continue
                disk = storage._volume(mount)
                rows.append((f"{mount.name} · " + tx("bağlı disk", "attached disk"),
                             f"{disk['medium']} · {mount}/MODAI/Models · {gb(shutil.disk_usage(mount).free, lang)} " + tx("boş", "free"),
                             mount / "MODAI/Models"))
            except (OSError, ValueError):
                continue
    return rows


def browse(ui, screen, start):
    """Walk through folders to a .gguf file. Esc goes back to the list."""
    tx, folder = ui.t, Path(start)
    while not folder.is_dir():
        folder = folder.parent
    while True:
        try:
            entries = sorted((e for e in folder.iterdir() if not e.name.startswith(".") and e.name.isprintable()),
                             key=lambda e: e.name.lower())
        except OSError:
            entries = []
        files = []
        for entry in entries:
            match = library.SHARD.fullmatch(entry.name)
            if entry.suffix.lower() == ".gguf" and entry.is_file() and not (match and int(match[2]) > 1):
                files.append(entry)
        folders = [e for e in entries if e.is_dir()][:300]
        rows = [("● " + title(f), gb(sum(p.stat().st_size for p in library.parts(f) if p.exists()), ui.language)) for f in files]
        rows += [("▸ " + f.name, "") for f in folders]
        up = [(tx("↑ Üst klasör", "↑ Parent folder"), str(folder.parent)),
              (tx("Bağlı diskler", "Attached disks"), "/Volumes")]
        pos = screen.choose(tx("MODEL DOSYASINI SEÇ", "CHOOSE THE MODEL FILE"), rows + up, show_logo=False, subtitle=str(folder),
                            footer=[tx("● model dosyası · ▸ klasör · Enter aç/seç · Esc geri", "● model file · ▸ folder · Enter open/select · Esc back")])
        if pos is None:
            return None
        if pos < len(files):
            return files[pos]
        pos -= len(files)
        folder = folders[pos] if pos < len(folders) else folder.parent if pos == len(folders) else Path("/Volumes")


def progress(ui, size, out=None):
    """A line with share, speed and remaining time. Writing and reading back count alike."""
    out = out or sys.stdout
    state = dict(done=0, start=time.monotonic(), shown=0.0)

    def step(count, checking):
        state["done"] += count
        now = time.monotonic()
        if now - state["shown"] < .2 and state["done"] < 2 * size:
            return
        state["shown"] = now
        share, spent = min(1, state["done"] / max(1, 2 * size)), max(.001, now - state["start"])
        left = int(spent * (1 - share) / share) if share else 0
        what = ui.t("doğrulanıyor", "checking") if checking else ui.t("kopyalanıyor", "copying")
        bar = "█" * int(share * 24)
        out.write(f"\r\033[K  {bar:░<24} {share:4.0%} · {what} · {state['done'] / spent / 1e6:.0f} MB/s · "
                  + ui.t(f"kalan {left // 60}:{left % 60:02d}", f"{left // 60}:{left % 60:02d} left"))
        out.flush()
    return step


def saved():
    """Models that were installed or used before and are still there."""
    known = {r["path"] for r in library.read()["recent"]}
    return [r for r in library.inventory() if r[0][len(PREFIX):] in known]


def choose_source(ui, screen):
    """A model file, ("manage",) or None."""
    tx, lang, extra, error = ui.t, ui.language, [], ""
    rows = None
    while True:
        if rows is None:
            screen.clear()
            print("\n  " + tx("Modeller aranıyor…", "Looking for models…"), flush=True)
            rows = [r for r in library.inventory(extra=extra) if r[3] or installable(Path(r[0][len(PREFIX):]))]
        known = [r for r in rows if r[3]]
        fresh = [r for r in rows if not r[3]]

        def changed(row):
            try:
                return -Path(row[0][len(PREFIX):]).stat().st_mtime
            except OSError:
                return 0
        fresh.sort(key=changed)
        options = [(title(Path(r[0][len(PREFIX):])), where(r, lang)) for r in fresh]
        options += [
            (tx("▸ Klasörlerde gez…", "▸ Browse folders…"), tx("Downloads'tan başlar · harici diskler dahil", "Starts in Downloads · attached disks too")),
            (tx("▸ Yolu yaz ya da dosyayı sürükle…", "▸ Type a path or drag a file…"), tx("Finder'dan bu pencereye bırakabilirsin", "You can drop it here from Finder")),
            (tx("▸ Bütün ev klasöründe ara", "▸ Search the whole home folder"), tx("Biraz sürebilir", "This can take a moment")),
        ]
        if known:
            options.append((tx(f"▸ Yüklü modeller ({len(known)})", f"▸ Installed models ({len(known)})"),
                            tx("Kullan · kısa adını değiştir · listeden çıkar", "Use · change the short name · remove from the list")))
        found = tx(f"Bilgisayarda bulunan, henüz yüklenmemiş modeller: {len(fresh)}", f"Models on this computer that are not installed yet: {len(fresh)}")
        pos = screen.choose(tx("MODEL YÜKLE", "INSTALL A MODEL"), options, show_logo=False,
                            footer=[error or found, tx("Enter seç · Esc geri", "Enter select · Esc back")])
        error = ""
        if pos is None:
            return None
        if pos < len(fresh):
            return Path(fresh[pos][0][len(PREFIX):])
        action = pos - len(fresh)
        if action == 0:
            if picked := browse(ui, screen, Path.home() / "Downloads"):
                return picked.resolve()
        elif action == 1:
            raw = screen.edit_task(prompt=tx("Dosya › ", "File › "))
            if raw and raw.strip():
                path = typed_path(raw)
                if path.is_file():
                    return path
                if path.is_dir():
                    if picked := browse(ui, screen, path):
                        return picked.resolve()
                else:
                    error = tx("Dosya bulunamadı: ", "File not found: ") + str(path)
        elif action == 2:
            extra, rows = [Path.home()], None
        else:
            return ("manage",)


def choose_place(ui, screen, facts):
    """(folder or None for "leave it where it is", move) or None."""
    tx, lang = ui.t, ui.language
    path, size = facts["path"], facts["size"]
    parts = f" · {len(facts['files'])} " + tx("parça", "parts") if len(facts["files"]) > 1 else ""
    card = [f"{title(path)} · {facts['arch']} · {gb(size, lang)}{parts}", memory_line(facts, tx, lang)]
    while True:
        rows = [r for r in places(facts, tx, lang) if r[2] not in path.parents]
        options = [(tx("Olduğu yerde kalsın", "Leave it where it is"),
                    tx("önerilen · hemen hazır, yer kaplamaz · ", "recommended · ready at once, no extra space · ") + str(path.parent))]
        options += [(label, detail) for label, detail, _ in rows]
        options.append((tx("Başka bir klasör seç…", "Choose another folder…"), tx("İstediğin disk ve klasör", "Any disk and folder")))
        pos = screen.choose(tx("MODEL NEREDE DURSUN?", "WHERE SHOULD THE MODEL LIVE?"), options, show_logo=False, footer=card)
        if pos is None:
            return None
        if pos == 0:
            return None, False
        if pos <= len(rows):
            folder = rows[pos - 1][2]
        else:
            folder = screen.select_directory(Path.home())
            if folder is None:
                continue
            folder = Path(folder)
        base = folder
        while not base.exists():
            base = base.parent
        same = all(f.stat().st_dev == base.stat().st_dev for f in facts["files"])
        copy = (tx("Kopyala", "Copy"), tx(f"Asıl dosya kalır · {gb(size, lang)} yer kaplar · doğrulanır", f"The original stays · takes {gb(size, lang)} · verified"))
        move = (tx("Taşı", "Move"), tx("Aynı disk · hemen biter, ek yer istemez", "Same disk · done at once, no extra space") if same else
                tx("Kopya doğrulandıktan sonra asıl dosya silinir", "The original is deleted after the copy was verified"))
        foreign = path.is_relative_to(Path.home()) and path.relative_to(Path.home()).parts[0] in OTHER_APPS
        choices = [copy] if foreign else [move, copy] if same else [copy, move]
        note = [tx("Dosya başka bir programın klasöründe, bu yüzden yalnızca kopyalanabilir.",
                   "The file belongs to another program, so it can only be copied.")] if foreign else []
        how = screen.choose(tx("KOPYALA MI, TAŞI MI?", "COPY OR MOVE?"), choices, show_logo=False, subtitle=str(folder), footer=[*card, *note])
        if how is not None:
            return folder, choices[how] is move


def put(ui, screen, facts, folder, move):
    """Copy or move, then save the model with a short name. Returns its new path."""
    old = facts["path"]
    name = library.alias_of(old)
    if folder is None:
        return library.pin(old, confirm=True, alias=name or short_name(old))
    base = folder
    while not base.exists():
        base = base.parent
    screen.clear()
    print("\n  " + ui.t("Model yükleniyor", "Installing") + f" · {title(old)}\n  {folder}\n  "
          + ui.t("Vazgeçmek için Ctrl+C · asıl dosya korunur", "Ctrl+C cancels · the original is kept") + "\n", flush=True)
    target = storage.copy_model(old, base, root=folder, step=progress(ui, facts["size"]), move=move)
    print()
    if move and any(r["path"] == str(old) for r in library.read()["recent"]) and not old.exists():
        library.forget(old)
    elif name:
        name = ""  # the original keeps its name, the copy gets one of its own
    return library.pin(target, confirm=True, alias=name or short_name(target))


def finish(ui, screen, path, moved_from=""):
    """{"action": "use" | "default" | "later", "model": ID, "moved_from": path}"""
    tx, error = ui.t, ""
    while True:
        name = library.alias_of(path)
        pos = screen.choose(tx("MODEL HAZIR", "THE MODEL IS READY"), [
            (tx("Şimdi kullan", "Use it now"), tx("Bu oturum için · ilk soruda belleğe yüklenir", "For this session · loads with the first question")),
            (tx("Kullan ve varsayılan yap", "Use it and make it the default"), tx("MODAI her açılışta bununla başlar", "MODAI starts with it every time")),
            (tx("Kısa adı değiştir", "Change the short name"), "@" + name if name else tx("ad yok", "no name")),
            (tx("Listeden çıkar", "Remove from the list"), tx("Dosya silinmez", "The file is not deleted")),
            (tx("Daha sonra", "Later"), f"/model @{name}" if name else "/model"),
        ], show_logo=False, subtitle=title(path) + (f" · @{name}" if name else ""), footer=[error or str(path.parent)])
        error = ""
        if pos in (None, 4):
            return dict(action="later", model=PREFIX + str(path), name=name, moved_from=moved_from)
        if pos == 3:
            library.forget(path)
            return dict(action="removed", model="", name="", moved_from=moved_from)
        if pos == 2:
            text = screen.edit_task(prompt=tx("Kısa ad › ", "Short name › "))
            if text and text.strip():
                try:
                    library.rename(path, text)
                except ValueError as exc:
                    error = explain(exc, tx)
            continue
        return dict(action="use" if pos == 0 else "default", model=PREFIX + str(path), name=name, moved_from=moved_from)


def manage(ui, screen):
    while rows := saved():
        paths = [Path(r[0][len(PREFIX):]) for r in rows]
        pos = screen.choose(ui.t("YÜKLÜ MODELLER", "INSTALLED MODELS"),
                            [(title(p), (f"@{name} · " if (name := library.alias_of(p)) else "") + where(r, ui.language)) for p, r in zip(paths, rows, strict=True)],
                            show_logo=False)
        if pos is None:
            return None
        result = finish(ui, screen, paths[pos])
        if result["action"] in ("use", "default"):
            return result
    return None


def run(ui, screen, source=""):
    """The whole dialog. None when the user leaves it."""
    tx, given = ui.t, source.strip()
    while True:
        if given:
            path, given = typed_path(given), ""
            if path.is_dir():
                path = browse(ui, screen, path)
        else:
            path = choose_source(ui, screen)
        if path is None:
            return None
        if path == ("manage",):
            if result := manage(ui, screen):
                return result
            continue
        try:
            facts = look(path, tx)
            place = choose_place(ui, screen, facts)
            if place is None:
                continue
            try:
                new = put(ui, screen, facts, *place)
            except KeyboardInterrupt:
                screen.message(tx("VAZGEÇİLDİ", "CANCELLED"), [
                    tx("Yarım kopya silindi, asıl dosya yerinde.", "The partial copy was removed, the original is in place.")])
                continue
        except (OSError, RuntimeError, ValueError) as exc:
            screen.message(tx("MODEL YÜKLENEMEDİ", "THE MODEL WAS NOT INSTALLED"), [title(path), explain(exc, tx)])
            continue
        old = facts["path"]
        return finish(ui, screen, new, str(old) if new != old and not old.exists() else "")
