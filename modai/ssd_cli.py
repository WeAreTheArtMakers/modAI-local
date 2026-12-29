"""Short commands for the offline SSD workflow. They only expand to the documented options."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys

WORKER = "646"
LABEL = "6." + WORKER[1:]
MIN_FREE = 512 << 20


def options(contract, model, *, resume=None):
    """The same options as the measured command. Trust is confirmed before this point."""
    base = ["--auto-mode", "--cli-contract", contract, "--gguf", model, "--metal", "--ssd",
            "--predictive-cache", "--expert-cache-mib", "auto", "--expert-trace", "--io-budget-gib", "256",
            "--num-ctx", "1024", "--low-memory", "--allow-write", "--trust-project-commands",
            "--no-internet", "--model-timeout", "600", "--cycles", "2"]
    return [*base, *(["--resume", resume] if resume else [])]


def receipts(runs, workspace=None):
    """Recent CLI contract runs, newest first. Damaged receipts are skipped."""
    from modai.models.expert_trace import read
    for folder in sorted(runs.glob("*"), reverse=True)[:250]:
        if folder.is_symlink():
            continue
        try:
            state = json.loads(read(folder / "state.json", 2_000_000))
            if (state["engine"] == "cli-contract" and state["model"].startswith("llamacpp:")
                    and state["offline"] is True and isinstance(state["status"], str)
                    and (workspace is None or state["workspace"] == str(workspace))):
                yield folder.name, state
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue


def paused(runs, workspace):
    """The latest run of this project, if it can continue."""
    for name, state in receipts(runs, workspace):
        if state["status"] == "running":
            continue
        ready = state["status"] == "paused" and state.get("checkpoint") and state.get("cli_spec_name")
        return (name, state) if ready else None
    return None


def worker():
    """Installed predictive worker: current, older or missing."""
    from modai.models.expert_trace import runtime
    from modai.models.llamacpp import server_binary
    binary = server_binary(ssd=True)
    for version in (WORKER, "645", "644", "642", "641", "640", "639"):
        if binary == str(runtime(version) / "llama-server"):
            return version
    return None


def choose_model(name, runs):
    """An explicit name wins, then the last delivered model, then a single eligible alias."""
    from modai.models import library
    from modai.models.storage import model_path
    if name:
        path = Path(name).expanduser()
        return str(path.resolve()) if path.is_file() else model_path(name)
    for _, state in receipts(runs):
        path = Path(state["model"].removeprefix("llamacpp:"))
        if state["status"] == "completed" and path.is_file():
            return str(path)
    aliases = library.read().get("aliases", {})
    usable = {k: v for k, v in aliases.items() if Path(v).is_file() and library.ssd_candidate(Path(v))}
    if len(set(usable.values())) == 1:
        return next(iter(usable.values()))
    if usable:
        raise ValueError("Choose a model: " + ", ".join(f"--model @{k}" for k in sorted(usable)))
    raise ValueError("No SSD model found. Run: modai storage pin /path/to/model.gguf --as deepseek-agent")


def project(workspace, contract):
    """Return the parsed contract. Explain the first problem in plain words."""
    from modai.quality.cli_acceptance import load_contract
    if not (workspace / ".git").exists():
        raise ValueError("Open the root folder of a Git project")

    def git(*args):
        return subprocess.run(["git", "-C", str(workspace), *args], capture_output=True, text=True, timeout=30)
    if not (workspace / contract).is_file():
        raise ValueError(f"{contract} is missing. Create it with: modai ssd new"
                         + ("" if contract == "task.json" else " " + contract))
    if git("ls-files", "--error-unmatch", "--", contract).returncode:
        raise ValueError(f"Commit {contract} first")
    if git("status", "--porcelain").stdout.strip():
        raise ValueError("Commit or set aside your pending edits first")
    return load_contract(workspace, contract)


def baseline_failures(workspace, target, seconds=90):
    """Run the project tests once in a clean copy, before any weights are read.

    Returns unrelated failing tests, or None if there is no quick answer. A test
    file that names the requested program is expected to fail until it exists.
    A slow or unusual suite never blocks a task. The delivery check is unchanged.
    """
    from contextvars import copy_context
    import tempfile
    from modai.orchestration.durable import isolated_copy
    from modai.quality.delivery import CodingTools, discover_commands
    from modai.tools.policy import Capabilities, ToolPolicy
    from runtime_context import set_workspace

    def check():
        with tempfile.TemporaryDirectory(prefix="modai-baseline-") as tmp:
            folder = Path(tmp).resolve()
            root = isolated_copy(workspace, folder, {})
            set_workspace(root)
            command = [sys.executable, "-m", "pytest", "-q"]
            if command not in [args for _, args in discover_commands(root, full=True)]:
                return None
            runner = CodingTools(root, ToolPolicy(Capabilities()), folder / "checks", privacy_profile="guarded")
            try:
                result = runner.bash(command, seconds, clean_env=True)
            except subprocess.TimeoutExpired:
                return None
            if result.get("exit_code") != 1:
                return [] if result.get("exit_code") == 0 else None
            nodes = dict.fromkeys(re.findall(r"^(?:FAILED|ERROR) ([\w./-]+\.py(?:::\w+)*)",
                                             result.get("output", ""), re.M))
            unrelated = []
            for node in nodes:
                path = (root / node.split("::")[0]).resolve()
                if not path.is_relative_to(root) or not path.is_file():
                    return None
                if not re.search(rf"\b{re.escape(Path(target).stem)}\b", path.read_text(errors="replace")):
                    unrelated.append(node)
            return unrelated if nodes else None
    return copy_context().run(check)


def status(runs, workspace, contract, model, tx):
    rows = []

    def add(ok, name, detail, step=None):
        rows.append((ok, name, detail, step))
    mac = (platform.system(), platform.machine()) == ("Darwin", "arm64")
    add(mac, "Mac", "Apple Silicon" if mac else tx("Apple Silicon Mac gerekir", "Needs an Apple Silicon Mac"))
    found = worker()
    if found == WORKER:
        add(True, "Worker", LABEL)
    elif found:
        add(None, "Worker", tx(f"6.{found[1:]} çalışır, {LABEL} daha hızlı",
                               f"6.{found[1:]} works, {LABEL} is faster"), "modai ssd setup")
    else:
        add(False, "Worker", tx("kurulu değil", "not installed"), "modai ssd setup")
    try:
        path = Path(choose_model(model, runs))
        add(True, "Model", f"{path.name} · {path.stat().st_size / 1e9:.1f} GB")
    except (OSError, ValueError, RuntimeError) as exc:
        add(False, "Model", str(exc))
    from modai.core.web_app import browser_ready
    if browser_ready():
        add(True, "Browser", tx("Chromium hazır", "Chromium is ready"))
    else:
        add(None, "Browser", tx("sayfa denetimleri için gerekli · modai ssd setup", "needed for page checks · modai ssd setup"))
    free = shutil.disk_usage(Path.home()).free
    add(free >= MIN_FREE, "Disk", tx(f"{free / 1e9:.0f} GB boş", f"{free / 1e9:.0f} GB free"))
    if mac:
        from modai.orchestration.scheduler import mac_resource_snapshot, memory_pressure
        snap = mac_resource_snapshot(sample_swap=True)
        busy = memory_pressure(snap)
        note = tx(" · yoğun, MODAI sakin bir an bekler", " · busy, MODAI waits for a quiet moment") if busy else ""
        share = "?" if snap.free_percent is None else snap.free_percent
        add(None if busy else True, "Memory", tx(f"%{share} kullanılabilir", f"{share}% available") + note)
        from modai.models import memory_room
        if room := memory_room.measure():
            # macOS counts the memory of running programs as available. Say how much is left without them.
            gb = f"{room['room'] / 1024:.1f}"
            add(True, "Room", tx(f"programlara dokunmadan en fazla {gb.replace('.', ',')} GB",
                                 f"at most {gb} GB without touching other programs"))
        from modai.orchestration.telemetry import memory_advice
        if advice := memory_advice(snap.total_bytes, turkish=tx("tr", "en") == "tr"):
            add(None, "Tip", advice)
    page = contract == "task.json" and not (workspace / contract).exists()
    try:
        if page:
            if (workspace / "web.json").is_file():
                from modai.core.web_app import load
                spec = load(workspace, "web.json")
                add(True, "Project", f"web.json → {spec['target']}")
            else:
                add(None, "Project", tx("henüz görev yok", "no task yet"))
            raise LookupError
        spec = project(workspace, contract)
        add(True, "Project", f"{contract} → {spec['target']}")
    except LookupError:
        pass
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        missing = (workspace / ".git").exists() and not (workspace / contract).exists()
        add(False, "Project", str(exc), "modai ssd new" + (
            "" if contract == "task.json" else " " + shlex.quote(contract)) if missing else None)
    waiting = paused(runs, workspace)
    if waiting:
        add(None, "Paused", waiting[0], "modai ssd resume")
    for ok, name, detail, _ in rows:
        print(f"{'✓' if ok else '•' if ok is None else '✗'} {name:<8} {detail}")
    ready = all(ok is not False for ok, *_ in rows)
    step = next((s for ok, _, _, s in rows if s and ok is False), None)
    if ready:
        step = "modai ssd resume" if waiting else "modai ssd web" if page and (workspace / "web.json").is_file() else tx(
            "modai ssd web (sayfa veya uygulama) · modai ssd new (komut satırı programı)",
            "modai ssd web (page or app) · modai ssd new (command line program)") if page else "modai ssd run" + (
            "" if contract == "task.json" else " " + shlex.quote(contract))
    if step:
        print(tx("\nSıradaki adım · ", "\nNext · ") + step)
    return 0 if ready else 1


def confirm(question, trusted, tx):
    """Running project tests executes project code. Never assume consent."""
    if trusted:
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("Add --trust-project-commands after reviewing the project tests")
    if input(question + tx(" [e/H] ", " [y/N] ")).strip().lower() not in ("y", "yes", "e", "evet"):
        raise ValueError(tx("Başlatılmadı", "Not started"))


def new(workspace, name, tx):
    """Write a checked contract from a few answers. Never overwrite or commit anything."""
    import tempfile
    from modai.quality.cli_acceptance import load_contract
    from modai.security import secure_atomic_text
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("modai ssd new asks questions. Run it in a terminal")
    if not (workspace / ".git").exists():
        raise ValueError("Open the root folder of a Git project")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*\.json", name):
        raise ValueError("Use a simple file name such as task.json")
    path = workspace / name
    if path.exists() or path.is_symlink():
        raise ValueError(f"{name} already exists. Choose another name: modai ssd new other.json")

    def validated(spec):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / name).write_text(json.dumps(spec), encoding="utf-8")
            return load_contract(Path(folder), name)
    print(tx("Tek dosyalık bir komut satırı programı tarif et. Vazgeçmek için Ctrl-C.\n",
             "Describe a single-file command line program. Press Ctrl-C to cancel.\n"))
    target = input(tx("Dosya adı (örnek: histogram.py) · ", "File name (example: histogram.py) · ")).strip()
    if not target.endswith(".py"):
        target += ".py"
    if (workspace / target).exists():
        raise ValueError(f"{target} already exists. MODAI only writes a new file here")
    task = input(tx("Ne yapsın? · ", "What should it do? · ")).strip()
    print(tx("\nEn az iki örnek ver. Boşluklu argümanı tırnağa al. Çok satırlı çıktıda \\n yaz.\n"
             "Bitirmek için argüman satırına . yaz.",
             "\nGive at least two examples. Quote an argument that contains spaces. Write \\n for a new line.\n"
             "Enter . as the arguments to finish."))
    rows = []
    while len(rows) < 32:
        line = input(tx(f"\nÖrnek {len(rows) + 1} · argümanlar · ", f"\nExample {len(rows) + 1} · arguments · "))
        if line.strip() == ".":
            if len(rows) >= 2:
                break
            print(tx("En az iki örnek gerekli.", "At least two examples are needed."))
            continue
        try:
            row = dict(args=shlex.split(line))
        except ValueError:
            print(tx("Tırnaklar kapanmamış. Yeniden yaz.", "Unclosed quote. Try again."))
            continue
        if any(row["args"] == r["args"] for r in rows):
            print(tx("Bu örnek zaten var.", "This example already exists."))
            continue
        row["output"] = input(tx("  beklenen çıktı · ", "  expected output · ")).replace("\\n", "\n")
        code = input(tx("  çıkış kodu [0] · ", "  exit code [0] · ")).strip() or "0"
        if not code.isdecimal() or int(code) > 125:
            print(tx("0 ile 125 arasında bir sayı yaz. Örneği yeniden gir.",
                     "Use a number from 0 to 125. Enter the example again."))
            continue
        rows.append(dict(row, exit=int(code)))
    spec = validated(dict(kind="argv", target=target, task=task, examples=rows))
    secure_atomic_text(path, json.dumps(spec, ensure_ascii=False, indent=2) + "\n")
    path.chmod(0o644)
    extra = "" if name == "task.json" else " " + name
    print(tx(f"\nKaydedildi · {name}\nSıradaki adım · git add {name} && git commit -m \"Add {target} task\""
             f" && modai ssd run{extra}",
             f"\nSaved · {name}\nNext · git add {name} && git commit -m \"Add {target} task\""
             f" && modai ssd run{extra}"))
    return 0


def apply(runs, workspace, yes, tx):
    """Show the last verified patch of this project and apply it after confirmation."""
    import hashlib
    from modai.models.expert_trace import read
    found = next(((n, s) for n, s in receipts(runs, workspace) if s["status"] == "completed"), None)
    if found is None:
        raise ValueError(tx("Bu projede doğrulanmış yama yok. Başlat: modai ssd run",
                            "No verified patch in this project. Start with: modai ssd run"))
    name, state = found
    delivery, path = state.get("delivery") or {}, runs / name / "changes.patch"
    if path.is_symlink() or not path.is_file():
        raise ValueError("The verified patch file is missing")
    body = path.read_bytes()
    if delivery.get("verdict") != "PASS" or hashlib.sha256(body).hexdigest() != delivery.get("sha256"):
        raise ValueError("The patch changed after verification. Nothing was applied")

    def git(*args):
        return subprocess.run(["git", "-C", str(workspace), *args], input=body, capture_output=True, timeout=60)
    if git("apply", "--check", "-").returncode:
        if git("apply", "--check", "--reverse", "-").returncode == 0:
            print(tx("Bu yama zaten uygulanmış.", "This patch is already applied."))
            return 0
        raise ValueError("The patch no longer fits the project files. Nothing was applied")
    # The program text comes from a model. Do not let it control the terminal.
    print("".join(c if c.isprintable() or c in "\n\t" else "?" for c in body.decode("utf-8", "replace")))
    counts = (delivery.get("pytest_counts") or {}).get("passed")
    print(f"{name} · " + tx("doğrulandı", "verified") + (f" · {counts} " + tx("test geçti", "tests passed") if counts else ""))
    head = git("rev-parse", "HEAD").stdout.decode().strip()
    if head != state.get("base_commit"):
        print(tx("Dikkat: Yama daha eski bir commit üzerinde doğrulandı. Uyguladıktan sonra testleri çalıştır.",
                 "Note: The patch was verified on an earlier commit. Run your tests after applying it."))
    if not yes:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise ValueError("Add --yes to apply the patch")
        confirm(tx("Projeye uygulansın mı?", "Apply it to the project?"), False, tx)
    if git("apply", "-").returncode:
        raise ValueError("Git could not apply the patch")
    print(tx("Uygulandı. Commit sana kaldı.", "Applied. The commit is up to you."))
    return 0


def install(tx, target, info, opener=None):
    """Unpack the pinned worker archive after its checksum matches. Never replace an existing folder."""
    import hashlib
    import tarfile
    import tempfile
    import urllib.request
    if not re.fullmatch(r"https://github\.com/WeAreTheArtMakers/modAI-local/releases/download/[\w./-]+", info["url"]):
        raise ValueError("Unexpected worker address")
    if target.exists() or target.is_symlink():
        raise ValueError(f"{target} already exists. Move it first")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".modai-worker-", dir=target.parent) as tmp:
        archive, folder = Path(tmp) / "worker.tar.gz", Path(tmp) / "worker"
        digest, size = hashlib.sha256(), 0
        with (opener or urllib.request.urlopen)(info["url"], timeout=60) as reply, archive.open("wb") as out:
            while block := reply.read(1 << 20):
                size += len(block)
                if size > info["size"]:
                    break
                digest.update(block)
                out.write(block)
        if size != info["size"] or digest.hexdigest() != info["sha256"]:
            raise ValueError("The worker download does not match its checksum. Nothing was installed")
        folder.mkdir()
        with tarfile.open(archive) as package:
            package.extractall(folder, filter="data")
        try:
            check = subprocess.run([str(folder / "llama-server"), "--version"], capture_output=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            check = None
        if check is None or check.returncode:
            raise ValueError(tx(
                "macOS hazır worker'ı başlatmadı. Paket Apple imzası taşımaz. README'deki Apple ve Sentinel "
                "açıklamasına bak ya da bu Mac'te derle: modai ssd setup --build",
                "macOS did not start the prebuilt worker. It has no Apple signature. See the Apple and Sentinel "
                "notes in the README, or build it on this Mac: modai ssd setup --build"))
        folder.rename(target)
    print(tx("Worker kuruldu · ", "Worker installed · ") + LABEL + " · SHA-256 " + info["sha256"][:12])


def prebuilt():
    """The pinned archive for this MODAI version, if this macOS can run it."""
    path = Path(__file__).resolve().parents[1] / "scripts/predictive/worker.json"
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
        have = tuple(int(n) for n in platform.mac_ver()[0].split(".")[:1])
        return info if info["version"] == WORKER and have >= (info["macos"],) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def setup(tx, yes, build=False):
    """The worker first, then the browser that tries the pages."""
    code = setup_worker(tx, yes, build) or setup_browser(tx, yes)
    if not code:
        print(tx("\nSıradaki adım · modai ssd", "\nNext · modai ssd"))
    return code


def setup_browser(tx, yes):
    from modai.core.web_app import browser_ready, install_browser
    if browser_ready():
        print("Browser · Chromium · " + tx("hazır", "ready"))
        return 0
    if not yes:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print(tx("Tarayıcı eksik. Kurmak için: modai ssd setup --yes", "The browser is missing. Install it with: modai ssd setup --yes"))
            return 0
        print(tx("MODAI, ürettiği sayfaları ayrı bir Chromium’da dener. Kendi tarayıcına dokunmaz.",
                 "MODAI tries the pages it builds in a separate Chromium. It does not touch your own browser."))
        if input(tx("Şimdi indirilsin mi? [e/H] ", "Download it now? [y/N] ")).strip().lower() not in ("y", "yes", "e", "evet"):
            print(tx("Atlandı. Sayfa denetimleri için sonra: modai ssd setup", "Skipped. For page checks later: modai ssd setup"))
            return 0
    if install_browser():
        return 0
    print(tx("Tarayıcı kurulamadı. İnternet bağlantını denetleyip yeniden dene: modai ssd setup",
             "The browser could not be installed. Check your connection and try again: modai ssd setup"))
    return 1


def setup_worker(tx, yes, build=False):
    from modai.models.expert_trace import runtime
    if worker() == WORKER:
        print(f"Worker · {LABEL} · " + tx("hazır", "ready"))
        return 0
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("The worker needs an Apple Silicon Mac")
    info = None if build else prebuilt()
    if info:
        if not yes:
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                raise ValueError("Add --yes to download the prebuilt worker")
            confirm(tx(f"Hazır worker GitHub'dan indirilip SHA-256 ile doğrulanacak ({info['size'] / 1e6:.0f} MB). "
                       "Apple imzası yok. Bu Mac'te derlemek için --build kullan. Devam?",
                       f"This downloads the prebuilt worker from GitHub and checks its SHA-256 ({info['size'] / 1e6:.0f} MB). "
                       "It has no Apple signature. Use --build to compile it on this Mac. Continue?"), False, tx)
        install(tx, runtime(WORKER), info)
        return 0
    missing = [t for t in ("cmake", "ninja", "xcrun") if shutil.which(t) is None]
    if missing:
        raise ValueError("Install the build tools first: xcode-select --install, then brew install cmake ninja"
                         f" (missing: {', '.join(missing)})")
    script = Path(__file__).resolve().parents[1] / "scripts/predictive/build.sh"
    if not script.is_file():
        raise ValueError("Build files are missing. Run modai --update")
    if not yes:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise ValueError("Add --yes to download the pinned llama.cpp source and build it")
        confirm(tx("Sabitlenmiş llama.cpp kaynağı GitHub’dan indirilip bu Mac’te derlenecek. "
                   "Birkaç dakika sürer. Devam?",
                   "This downloads the pinned llama.cpp source from GitHub and builds it on this Mac. "
                   "It takes several minutes. Continue?"), False, tx)
    code = subprocess.run(["/bin/bash", str(script), str(runtime(WORKER))]).returncode
    return 1 if code else 0


def stats(rows, tx):
    """Plain counts. A percentage of a few repairs would look more certain than it is."""
    if not any(row["count"] for row in rows.values()):
        print(tx("Kayıtlı web onarımı yok. MODAI 6.47 ve sonrası kaydeder.", "No web repairs recorded yet. MODAI records them from 6.47 on."))
        return 0
    for kind, name in (("repair", tx("Onarım, eski kod görünür", "Repair, old code shown")),
                       ("renewal", tx("Başka yöntem, eski kod gizli", "Another method, old code hidden"))):
        row = rows[kind]
        print(tx(f"{name} · {row['count']} kez, {row['pages']} sayfa", f"{name} · {row['count']} times, {row['pages']} pages"))
        if row["count"]:
            print(tx(f"  denetim geçti {row['solved']} · daha ileri gitti {row['further']}",
                     f"  check passed {row['solved']} · got further {row['further']}"))
            print(tx(f"  yöntem: yeni {row['new']} · aynı {row['same']} · belirsiz {row['unclear']} · yeni yöntemle geçti {row['switched']}",
                     f"  method: new {row['new']} · same {row['same']} · unclear {row['unclear']} · passed with a new method {row['switched']}"))
    print(tx("Yöntem, kodun yapısından tahmin edilir. Az sayıda onarım bir oran göstermez.",
             "The method is estimated from the structure of the code. A few repairs do not give a rate."))
    return 0


def main(argv, *, workspace, runs, run_main, language="en"):
    def tx(turkish, english):
        return turkish if language == "tr" else english
    parser = argparse.ArgumentParser(prog="modai ssd", description=tx(
        "RAM’e sığmayan yerel modeli SSD’den çalıştır", "Run a local model that does not fit in RAM from the SSD"))
    actions = parser.add_subparsers(dest="action")
    check = actions.add_parser("status", help=tx("Hazırlığı denetle, model yükleme",
                                                 "Check readiness without loading a model"))
    start = actions.add_parser("run", help=tx("Görevi başlat", "Start a task"))
    again = actions.add_parser("resume", help=tx("Duraklayan son görevi sürdür", "Continue the last paused task"))
    build = actions.add_parser("setup", help=tx("SSD çalıştırıcısını kur", "Build the SSD worker"))
    create = actions.add_parser("new", help=tx("Sorularla yeni görev dosyası hazırla",
                                               "Prepare a task file by answering questions"))
    create.add_argument("contract", nargs="?", default="task.json")
    page = actions.add_parser("web", help=tx("Tek dosyalık web uygulaması üret ve tarayıcıda dene",
                                             "Build a single-file web app and try it in a browser"))
    page.add_argument("contract", nargs="?", default="web.json")
    page.add_argument("--model", help="@alias, name or GGUF path")
    page.add_argument("--minutes", type=int, choices=range(5, 181), default=45, metavar="5-180",
                      help=tx("Süre sınırı", "Time limit"))
    page.add_argument("--fresh", action="store_true", help=tx("Kayıtlı aşamaları kullanma", "Ignore saved stages"))
    page.add_argument("--change", metavar="TEXT", action="append",
                      help=tx("Bitmiş sayfada bir şeyi düzelt. Birkaç kez yazılabilir",
                              "Correct something in the finished page. Can be repeated"))
    page.add_argument("--undo", action="store_true", help=tx("Son düzeltmeyi geri al", "Undo the last change"))
    use = actions.add_parser("apply", help=tx("Doğrulanmış son yamayı göster ve uygula",
                                              "Show and apply the last verified patch"))
    use.add_argument("--yes", action="store_true", help=tx("Sormadan uygula", "Apply without asking"))
    build.add_argument("--yes", action="store_true", help=tx("Sormadan kur", "Build without asking"))
    build.add_argument("--build", action="store_true",
                       help=tx("Hazır paketi indirme, bu Mac'te derle", "Compile on this Mac instead of downloading"))
    actions.add_parser("stats", help=tx("Web onarımları ne kadar işe yaradı", "How often web repairs helped"))
    fits = actions.add_parser("check", help=tx("Modeli indirmeden değerlendir", "Judge a model before you download it"))
    fits.add_argument("source", help=tx("Hugging Face deposu (sahip/ad) ya da GGUF dosyası", "Hugging Face repository (owner/name) or a GGUF file"))
    fits.add_argument("--only", metavar="TEXT", default="", help=tx("Yalnızca adında bu geçen dosyalar", "Only files with this in the name"))
    for command in (check, start):
        command.add_argument("contract", nargs="?", default="task.json")
        command.add_argument("--model", help="@alias, name or GGUF path")
    for command in (start, again):
        command.add_argument("--trust-project-commands", action="store_true",
                             help=tx("Proje testlerini çalıştırmaya izin ver", "Allow running the project tests"))
    start.add_argument("--skip-test-check", action="store_true",
                       help=tx("Proje testlerini önceden deneme", "Do not try the project tests first"))
    start.add_argument("--fresh", action="store_true", help=tx("Kayıtlı sonucu kullanma",
                                                               "Do not reuse a verified program"))
    args = parser.parse_args(argv)
    workspace = Path(workspace).expanduser().resolve()
    try:
        if args.action in (None, "status"):
            return status(runs, workspace, getattr(args, "contract", "task.json"), getattr(args, "model", None), tx)
        if args.action == "setup":
            return setup(tx, args.yes, args.build)
        if args.action == "new":
            return new(workspace, args.contract, tx)
        if args.action == "web":
            from modai.core.web_app import build as build_page, change, undo
            chosen = choose_model(args.model, runs)
            if args.undo:
                return undo(workspace, args.contract, chosen, runs.parent / "web", tx)
            if args.change:
                return change(workspace, args.contract, chosen, runs.parent / "web", args.change,
                              minutes=args.minutes, tx=tx)
            return build_page(workspace, args.contract, chosen, runs.parent / "web",
                              minutes=args.minutes, fresh=args.fresh, tx=tx)
        if args.action == "stats":
            from modai.core.method import summary
            return stats(summary(runs.parent / "web"), tx)
        if args.action == "check":
            from modai.models.preflight import report
            return report(args.source, args.only, tx)
        if args.action == "apply":
            return apply(runs, workspace, args.yes, tx)
        prior = None
        if args.action == "resume":
            found = paused(runs, workspace)
            if found is None:
                raise ValueError(tx("Bu projede sürdürülecek görev yok. Başlat: modai ssd run",
                                    "Nothing to continue in this project. Start with: modai ssd run"))
            prior, state = found
            contract, model = state["cli_spec_name"], state["model"].removeprefix("llamacpp:")
        else:
            contract, model = args.contract, choose_model(args.model, runs)
        spec = project(workspace, contract)
        current = worker()
        if current is None:
            raise ValueError(tx("SSD çalıştırıcısı kurulu değil. Kur: modai ssd setup",
                                "The SSD worker is not installed. Run: modai ssd setup"))
        print(f"MODAI SSD · {Path(model).name} · {contract} → {spec['target']}"
              + (f" · {prior}" if prior else ""), flush=True)
        if current != WORKER:
            print(tx(f"Daha hızlı {LABEL} çalıştırıcısı var · modai ssd setup",
                     f"A faster {LABEL} worker is available · modai ssd setup"), flush=True)
        confirm(tx("MODAI bu projenin testlerini yalıtılmış bir kopyada çalıştıracak. Projeye güveniyor musun?",
                   "MODAI will run this project's tests in an isolated copy. Do you trust this project?"),
                args.trust_project_commands, tx)
        if prior is None and not args.skip_test_check:
            failing = baseline_failures(workspace, spec["target"])
            if failing:
                raise ValueError(tx(
                    "Proje testleri değişiklikten önce de başarısız. Model başlatılmadı.\n{}\n"
                    "Önce testi düzelt. Eksik bir paket varsa testlerin kullandığı ortama kur: {}\n"
                    "Yine de başlatmak için --skip-test-check ekle.",
                    "The project tests already fail without any change. The model was not started.\n{}\n"
                    "Fix the test first. If a package is missing, install it for the Python that runs the tests: {}\n"
                    "Add --skip-test-check to start anyway.",
                ).format("\n".join(failing[:5]), sys.executable))
        full = options(contract, model, resume=prior)
        if getattr(args, "fresh", False):
            full.append("--fresh-inference")
        before = next((name for name, _ in receipts(runs, workspace)), "")
        code = run_main(["--workspace", str(workspace), *full])
        latest = next(receipts(runs, workspace), None)
        if code and latest and latest[0] > before and paused(runs, workspace):
            print(tx("İlerleme kaydedildi. Mac sakinleşince sürdür · modai ssd resume",
                     "Progress is saved. Continue when the Mac is quieter · modai ssd resume"), flush=True)
        if not code:
            print(tx("Yamayı gör ve uygula · modai ssd apply", "See and apply the patch · modai ssd apply"), flush=True)
        return code
    except KeyboardInterrupt:
        print(tx("\nVazgeçildi.", "\nCancelled."))
        return 130
    except EOFError:
        print(tx("\nVazgeçildi.", "\nCancelled."))
        return 1
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"MODAI SSD · {exc}", file=sys.stderr)
        return 1
