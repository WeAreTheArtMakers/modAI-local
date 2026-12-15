"""A self-contained, local coding exercise. Never use the caller's project."""
import json
from pathlib import Path
import re
import shlex
import tempfile

from .durable import git
from .studio_evidence import RUN_ID

TASK = "Fix total in prices.py to sum all items including discounts. Keep the tests unchanged. Verify the result."


def demo_directory():
    """Keep model-backed exercises across OS restarts and managed upgrades."""
    parent = Path.home().resolve() / ".modai" / "demos"
    for path in (parent.parent, parent):
        if path.is_symlink():
            raise ValueError("Demo storage must be a private directory, not a symlink")
        path.mkdir(mode=0o700, exist_ok=True)
    return parent


def create_demo(*, parent=None):
    root = Path(tempfile.mkdtemp(dir=parent, prefix="modai-cart-")).resolve()
    (root / "prices.py").write_text("def total(items):\n    return sum(items[:1])\n")
    (root / "test_prices.py").write_text(
        "from prices import total\n\n"
        "def test_discount():\n    assert total([5, -2]) == 3\n\n"
        "def test_empty():\n    assert total([]) == 0\n"
    )
    git(root, "init", "-q")
    git(root, "add", "prices.py", "test_prices.py")
    git(root, "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
        "-c", "user.name=MODAI Demo", "-c", "user.email=demo@example.invalid",
        "commit", "-qm", "Reproduce missing discounts")
    return root


def run_demo(args, run):
    if sum(bool(x) for x in (args.model, args.gguf, args.auto_model)) > 1:
        raise ValueError("Choose only one of --auto-model, --gguf or --model")
    writer = bool(args.model or args.gguf or args.auto_model)
    root = create_demo(parent=demo_directory() if writer else None)
    print(f"Demo project · {root}\nStudio · modai studio --studio-diff --workspace {shlex.quote(str(root))}", flush=True)
    if not writer:
        print('Try modai demo --auto-model or select a local model with modai --list-models, then run modai demo --model MODEL_ID or modai demo --gguf PATH.')
        return 0
    print("After a restart · modai demo --list-runs", flush=True)
    model = ["--gguf", args.gguf] if args.gguf else ["--model", args.model]
    if args.auto_model:
        model = ["--auto-model"]
    return run(["--workspace", str(root), *model, "--num-ctx", "4096", "--mode", "solo",
                "--low-memory", "--auto-mode", "--local-first", "--no-internet",
                "--allow-write", "--trust-project-commands", "--model-timeout", "90",
                "--model-max-output", "384", "--cycles", "2", "--max-hours", "0.1",
                "--acceptance", "prices.py:total", "--oracle", "sum", "--finish-on-pass",
                "--language", args.language or "en", TASK])


def resume_hint(state, run_id):
    """Print a reusable command for the generated project only. Never run it."""
    root = Path(state.get("workspace") or ".")
    model = state.get("model", "")
    if not (state.get("task") == TASK and state.get("auto_mode") and state.get("isolated")
            and state.get("offline") and state.get("low_memory") and state.get("finish_on_pass")
            and not state.get("cloud_allowed") and not state.get("cloud_coder")
            and root.is_absolute() and re.fullmatch(r"modai-cart-[\w-]+", root.name)
            and root.parent in (Path.home().resolve() / ".modai" / "demos",
                                Path(tempfile.gettempdir()).resolve())
            and root.is_dir() and root.resolve() == root
            and isinstance(model, str) and model and not model.startswith(("-", "cloud:")) and model.isprintable()
            and str(root).isprintable() and re.fullmatch(r"[\w-]+", run_id)):
        return ""
    selection = ["--gguf", model.removeprefix("llamacpp:")] if model.startswith("llamacpp:") else ["--model", model]
    return shlex.join(["modai", "--workspace", str(root), *selection, "--num-ctx", "4096",
                       "--mode", "solo", "--low-memory", "--auto-mode", "--local-first",
                       "--no-internet", "--allow-write", "--trust-project-commands",
                       "--model-timeout", "90", "--model-max-output", "384", "--cycles", "2",
                       "--max-hours", "0.1", "--resume", run_id])


def list_demos(runs):
    """A read-only recovery path when the process died before printing a hint."""
    shown = 0
    for folder in sorted(runs.iterdir(), reverse=True) if runs.is_dir() else ():
        if not RUN_ID.fullmatch(folder.name) or folder.is_symlink():
            continue
        path = folder / "state.json"
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
                continue
            state = json.loads(path.read_text(encoding="utf-8"))
            if (not isinstance(state, dict) or state.get("engine") != "coding-harness"
                    or state.get("task") != TASK or not isinstance(state.get("workspace"), str)):
                continue
            command = resume_hint(state, folder.name)
            if not command:
                continue
            root = Path(state["workspace"])
            status = state.get("status")
            if status not in ("paused", "running", "needs_attention", "completed"):
                continue
            print(f"{folder.name} · {status}")
            print(shlex.join(["modai", "studio", "--studio-diff", "--workspace", str(root)]))
            if status != "completed":
                print("Check that the previous run has stopped and the project is still trusted.")
                print(command)
            shown += 1
            if shown >= 10:
                break
        except (OSError, TypeError, ValueError, RuntimeError, RecursionError):
            continue
    if not shown:
        print("No saved local demo projects found. Start with modai demo --auto-model.")
    return 0
