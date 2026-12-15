"""A self-contained, local coding exercise. Never use the caller's project."""
from pathlib import Path
import shlex
import tempfile

from .durable import git

TASK = "Fix total in prices.py to sum all items including discounts. Keep the tests unchanged. Verify the result."


def create_demo():
    root = Path(tempfile.mkdtemp(prefix="modai-cart-")).resolve()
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
    if args.model and args.gguf:
        raise ValueError("Select one local model with --gguf or --model")
    root = create_demo()
    print(f"Demo project · {root}\nStudio · modai studio --studio-diff --workspace {shlex.quote(str(root))}", flush=True)
    if not (args.model or args.gguf):
        print('Select a local model with modai --list-models, then run modai demo --model MODEL_ID or modai demo --gguf PATH.')
        return 0
    model = ["--gguf", args.gguf] if args.gguf else ["--model", args.model]
    return run(["--workspace", str(root), *model, "--num-ctx", "4096", "--mode", "solo",
                "--low-memory", "--auto-mode", "--local-first", "--no-internet",
                "--allow-write", "--trust-project-commands", "--model-timeout", "90",
                "--model-max-output", "384", "--cycles", "2", "--max-hours", "0.1",
                "--acceptance", "prices.py:total", "--oracle", "sum", "--finish-on-pass",
                "--language", args.language or "en", TASK])
