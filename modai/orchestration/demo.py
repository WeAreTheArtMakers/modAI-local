"""A self-contained, local coding exercise. Never use the caller's project."""
from pathlib import Path
import shlex
import tempfile

from .durable import git

TASK = "Fix total in prices.py to sum all items including discounts. Keep the tests unchanged. Verify the result."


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
    root = create_demo()
    print(f"Demo project · {root}\nStudio · modai studio --studio-diff --workspace {shlex.quote(str(root))}", flush=True)
    if not (args.model or args.gguf or args.auto_model):
        print('Try modai demo --auto-model or select a local model with modai --list-models, then run modai demo --model MODEL_ID or modai demo --gguf PATH.')
        return 0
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
    import re

    root = Path(state.get("workspace") or ".")
    model = state.get("model", "")
    if not (state.get("task") == TASK and state.get("auto_mode") and state.get("isolated")
            and state.get("offline") and state.get("low_memory") and state.get("finish_on_pass")
            and not state.get("cloud_allowed") and not state.get("cloud_coder")
            and root.is_absolute() and re.fullmatch(r"modai-cart-[\w-]+", root.name)
            and root.parent == Path(tempfile.gettempdir()).resolve()
            and model and not model.startswith(("-", "cloud:")) and model.isprintable()
            and str(root).isprintable() and re.fullmatch(r"[\w-]+", run_id)):
        return ""
    selection = ["--gguf", model[9:]] if model.startswith("llamacpp:") else ["--model", model]
    return shlex.join(["modai", "--workspace", str(root), *selection, "--num-ctx", "4096",
                       "--mode", "solo", "--low-memory", "--auto-mode", "--local-first",
                       "--no-internet", "--allow-write", "--trust-project-commands",
                       "--model-timeout", "90", "--model-max-output", "384", "--cycles", "2",
                       "--max-hours", "0.1", "--resume", run_id])
