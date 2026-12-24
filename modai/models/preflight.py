"""Judge a model before the download. Only the headers of its GGUF files are read."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .gguf_info import STREAMED, inspect_indexes, inspect_model

GB = 10**9
# Expert MB per token. Measured on a 16 GB M1 Pro: 310 gave 8-15 tokens per second, 640 gave 5-8, 670 gave 2-3.
FAST, SLOW = 400, 700
KEEP_FREE = 20 * GB  # room that macOS and its swap need after the download
FIRST, MOST = 4 << 20, 64 << 20
SHARD = re.compile(r"(.+)-(\d{5})-of-(\d{5})\.gguf", re.I)
EXTRA = re.compile(r"mmproj|imatrix|dspark|dflash|vision|(^|[-_/])(mtp|draft|engram)[-_.]|[-_]engram[-_][^/]*\.gguf$", re.I)


def fetch(url, first=None, opener=None):
    """A small answer, or the first bytes of a file. A server that ignores the range is refused."""
    if not url.startswith("https://huggingface.co/"):
        raise ValueError("Unexpected address")
    request = urllib.request.Request(url, headers={"Range": f"bytes=0-{first - 1}"} if first else {})
    with (opener or urllib.request.urlopen)(request, timeout=60) as reply:
        if first and reply.status != 206:
            raise ValueError("The server does not send parts of a file")
        return reply.read(first or 16 << 20)


def builds(files, only=""):
    """GGUF builds of a repository: complete ones, separate files and names of incomplete ones."""
    sets, extra = {}, []
    for path, size in files:
        if not path.lower().endswith(".gguf"):
            continue
        part = SHARD.fullmatch(path)
        name = part[1] if part else path
        if EXTRA.search(path) and not part:
            extra.append((path, size))
        elif only.lower() in path.lower():
            sets.setdefault((name, int(part[3]) if part else 1), []).append((path, size))
    return ([(name, sorted(rows)) for (name, count), rows in sets.items() if len(rows) == count], extra,
            [f"{name} ({len(rows)}/{count})" for (name, count), rows in sets.items() if len(rows) != count])


def header(repo, rows, opener=None):
    """Read the header of every shard, a little at a time."""
    with tempfile.TemporaryDirectory(prefix="modai-check-") as folder:
        paths = [Path(folder) / f"{i}.gguf" for i in range(len(rows))]
        asked = [min(FIRST if i == 0 else 1 << 20, size) for i, (_, size) in enumerate(rows)]
        for i, (path, size) in enumerate(rows):
            url = f"https://huggingface.co/{repo}/resolve/main/{urllib.parse.quote(path)}"
            while True:
                paths[i].write_bytes(fetch(url, asked[i], opener))
                try:
                    inspect_indexes_part(paths[i], size)
                    break
                except ValueError as exc:
                    if "Incomplete" not in str(exc) or asked[i] >= min(MOST, size):
                        raise
                    asked[i] = min(asked[i] * 4, MOST, size)
        return inspect_indexes(paths, full_sizes=[size for _, size in rows])


def inspect_indexes_part(path, size):
    from .gguf_info import index
    return index(path, size)


def judge(info, ram, free=None):
    """(verdict, reasons). Verdict: yes, slow or no. free is None for a file that is already here."""
    size, routed = info["model_bytes"], info["routed_bytes"]
    stays = size - routed - info["tensor_bytes"]["ngram"]
    per_token = info["routed_bytes_per_token"] / 1e6
    no, slow = [], []
    if free is not None and free - size < KEEP_FREE:
        no.append(("disk", size, free))
    if size < ram * .55:
        return ("no" if no else "yes"), no or [("fits", size, ram)]
    if not routed:
        no.append(("dense", size, ram))
    else:
        if info["architecture"] not in STREAMED:
            no.append(("engine", info["architecture"], None))
        if stays > ram * .5:
            no.append(("resident", stays, ram))
        elif stays > ram * .375:
            slow.append(("resident", stays, ram))
        if per_token > SLOW:
            no.append(("reads", per_token, None))
        elif per_token > FAST:
            slow.append(("reads", per_token, None))
    return ("no", no + slow) if no else ("slow", slow) if slow else ("yes", [("reads", per_token, None)])


def words(reason, tx):
    kind, a, b = reason
    gb = lambda x: f"{x / GB:.1f}"
    return {
        "disk": lambda: tx(f"Disk yetmez: {gb(a)} GB indirilir, {gb(b)} GB boş, sonrasında en az {KEEP_FREE // GB} GB kalmalı",
                           f"Not enough disk: {gb(a)} GB to download, {gb(b)} GB free, at least {KEEP_FREE // GB} GB should remain"),
        "fits": lambda: tx("RAM'e sığar, SSD modu gerekmez", "Fits in memory, no SSD mode needed"),
        "dense": lambda: tx("Uzmanlara bölünmemiş. Her token'da dosyanın tamamı okunur", "Not split into experts. Every token reads the whole file"),
        "engine": lambda: tx(f"MODAI'nin SSD modu bu mimariyi desteklemiyor: {a}", f"MODAI's SSD mode does not support this architecture: {a}"),
        "resident": lambda: tx(f"{gb(a)} GB hep RAM'de kalır, Mac'te {gb(b)} GB var", f"{gb(a)} GB always stay in memory, this Mac has {gb(b)} GB"),
        "reads": lambda: tx(f"Token başına en çok {a:.0f} MB uzman okunur", f"Up to {a:.0f} MB of experts are read per token"),
    }[kind]()


def report(source, only, tx, *, opener=None, ram=None, free=None):
    ram = ram or os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    local = Path(source).expanduser()
    name = source.removeprefix("https://huggingface.co/").strip("/")
    if local.is_file():
        rows = [(local.name, inspect_model(local)[0], None)]
        extra = []
    elif re.fullmatch(r"[\w.-]+/[\w.-]+", name):
        free = shutil.disk_usage(Path.home()).free if free is None else free
        try:
            tree = json.loads(fetch(f"https://huggingface.co/api/models/{name}/tree/main?recursive=true", None, opener))
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise ValueError(tx("Hugging Face çok fazla istek aldı. Birkaç dakika sonra yeniden dene",
                                    "Hugging Face received too many requests. Try again in a few minutes")) from None
            raise ValueError(tx(f"Depo okunamadı (HTTP {exc.code})", f"Could not read the repository (HTTP {exc.code})")) from None
        found, extra, broken = builds([(f["path"], f["size"]) for f in tree if f.get("type") == "file"], only)
        if not found and broken:
            raise ValueError(tx("Parçaları eksik, değerlendirilemez: ", "Parts are missing, cannot be judged: ") + ", ".join(broken[:3])
                             + tx(". Ayrı dosyalar: ", ". Separate files: ") + ", ".join(f"{p} ({s / GB:.1f} GB)" for p, s in extra[:3]))
        if not found:
            raise ValueError(tx("Bu depoda uygun GGUF dosyası yok", "No matching GGUF file in this repository"))
        found.sort(key=lambda row: sum(size for _, size in row[1]))
        rows = []
        for title, parts in found[:4]:
            try:
                rows.append((title, header(name, parts, opener), free))
            except (ValueError, OSError) as exc:
                rows.append((title, str(exc)[:160], free))
        if len(found) > 4:
            print(tx(f"En küçük 4 sürüm, toplam {len(found)}. Başkası için: --only METİN",
                     f"The 4 smallest of {len(found)} builds. For another one: --only TEXT"))
    else:
        raise ValueError(tx("sahip/ad biçiminde bir Hugging Face deposu ya da bir GGUF dosyası ver",
                            "Give a Hugging Face repository as owner/name, or a GGUF file"))
    label = {"yes": tx("UYGUN", "SUITABLE"), "slow": tx("YAVAŞ OLUR", "WILL BE SLOW"), "no": tx("UYGUN DEĞİL", "NOT SUITABLE")}
    best = 1
    for title, info, room in rows:
        if isinstance(info, str):
            print(f"\n{title}\n  {tx('Değerlendirilemedi', 'Could not be judged')}: {info}")
            continue
        verdict, reasons = judge(info, ram, room)
        best = 0 if verdict != "no" else best
        print(f"\n{title} · {info['model_bytes'] / GB:.1f} GB\n  {label[verdict]}")
        for reason in reasons:
            print("  - " + words(reason, tx))
    if extra:
        print(tx("\nAyrı dosyalar hesaba katılmadı: ", "\nSeparate files are not included: ") + ", ".join(f"{p} ({s / GB:.1f} GB)" for p, s in extra[:4]))
    print(tx(f"\n16 GB M1 Pro'da ölçülen: 310 MB okuma 8–15 token/s, 640 MB 5–8, 670 MB 2–3. Kod kalitesini bu denetim ölçmez.",
             f"\nMeasured on a 16 GB M1 Pro: 310 MB gave 8–15 tokens/s, 640 MB 5–8, 670 MB 2–3. This does not measure the quality of the code."))
    return best
