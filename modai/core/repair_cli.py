"""One offline repair preset. It never grants permission to execute project commands."""
import argparse
from pathlib import Path

from modai.models.compact import MODEL

DEFAULT_TASK = "Find and fix the failing behavior in this repository. Preserve public APIs and tests."


def arguments(argv):
    parser = argparse.ArgumentParser(prog="modai lab repair", description=__doc__)
    parser.add_argument("--allow-write", required=True, action="store_true", help="Allow an isolated patch")
    parser.add_argument("--trust-project-commands", required=True, action="store_true",
                        help="Trust this repository's test code with your user privileges")
    parser.add_argument("--strata-lab", type=Path, help="Trusted Compact Metal lab for local ranking")
    parser.add_argument("--library", action="store_true", help="Use the explicitly registered Compact lab")
    parser.add_argument("--small-gguf", type=Path, help="Try one local GGUF up to 3 GiB before Compact")
    parser.add_argument("--checkpoint", type=Path, help="Private worker checkpoint directory outside the project")
    parser.add_argument("--ssd-read-budget-gib", type=int, help="CPU if predicted worker reads exceed this many GiB")
    parser.add_argument("--inference-budget", type=int, help="Maximum seconds for ranking, zero for CPU")
    parser.add_argument("--require-model", action="store_true", help="Request measured model ranking every time")
    parser.add_argument("--learn", action="store_true", help="Reuse verified local evidence")
    parser.add_argument("--share-repair-strategies", action="store_true")
    parser.add_argument("task", nargs="?", default=DEFAULT_TASK)
    args = parser.parse_args(argv)
    if args.small_gguf and (not (args.strata_lab or args.library) or args.require_model):
        parser.error("--small-gguf needs automatic routing and a trusted Compact lab")
    if args.library:
        from modai.models.library import compact_path
        if args.strata_lab:
            parser.error("Choose --library or --strata-lab")
        try:
            args.strata_lab = compact_path()
        except (OSError, ValueError, RuntimeError) as exc:
            parser.error(str(exc))
        if not args.checkpoint:
            import uuid
            args.checkpoint = Path.home() / ".modai" / "checkpoints" / uuid.uuid4().hex
    result = ["--mode", "solo", "--auto-mode", "--repair-repo", "--low-memory", "--no-internet",
              "--no-visual-review", "--allow-write", "--trust-project-commands", "--cycles", "1"]
    if args.share_repair_strategies:
        if not args.learn:
            parser.error("Enable --learn for cross-project preferences")
        result.append("--share-repair-strategies")
    result.append("--compact-learn" if args.learn else "--no-project-memory")
    if args.small_gguf:
        result += ["--small-gguf", str(args.small_gguf.expanduser().resolve())]
    if args.ssd_read_budget_gib is not None:
        if not args.strata_lab or args.require_model or not 0 <= args.ssd_read_budget_gib <= 65536:
            parser.error("--ssd-read-budget-gib 0..65536 requires automatic routing with a local lab")
        result += ["--ssd-read-budget-gib", str(args.ssd_read_budget_gib)]
    if args.strata_lab:
        if not args.checkpoint or not args.checkpoint.is_absolute() or not args.strata_lab.is_absolute():
            parser.error("Supply absolute paths for --strata-lab and --checkpoint")
        limit = args.inference_budget if args.inference_budget is not None else 900
        if not 0 <= limit <= 86400 or args.require_model and not limit:
            parser.error("Use a positive budget for --require-model, up to 86400 seconds")
        result += ["--adaptive-solver", "model" if args.require_model else "auto",
                   "--model", MODEL, "--strata-lab", str(args.strata_lab), "--num-ctx", "2048",
                   "--compact-quality", "adaptive", "--compact-candidates", "1", "--compact-grammar",
                   "--compact-ssd", "--compact-checkpoint", str(args.checkpoint),
                   "--model-timeout", "1200", "--inference-budget", str(limit)]
    else:
        if args.checkpoint or args.require_model or args.inference_budget is not None:
            parser.error("These settings require --strata-lab")
        result += ["--adaptive-solver", "cpu"]
    return [*result, "--", args.task]


def batch(argv, run):
    """One foreground group. Each repair still receives a new independent workspace."""
    from modai.models.compact_session import Batch
    parser = argparse.ArgumentParser(prog="modai lab batch", description=batch.__doc__)
    parser.add_argument("--project", type=Path, required=True, action="append")
    for name in ("allow-write", "trust-project-commands", "library"):
        parser.add_argument("--" + name, action="store_true", required=True)
    parser.add_argument("--learn", action="store_true")
    parser.add_argument("--require-model", action="store_true")
    parser.add_argument("--inference-budget", type=int, default=900)
    args = parser.parse_args(argv)
    projects = [p.expanduser().resolve() for p in args.project]
    if (len(projects) > 10 or len(set(projects)) != len(projects)
            or not all((p / ".git").is_dir() for p in projects)):
        parser.error("Choose 1–10 distinct, trusted Git checkout roots")
    flags = ["lab", "repair", "--library", "--allow-write", "--trust-project-commands",
             "--inference-budget", str(args.inference_budget)]
    if args.learn:
        flags.append("--learn")
    if args.require_model:
        flags.append("--require-model")
    with Batch():
        for project in projects:
            result = run(["--workspace", str(project), *flags])
            if result:
                return result
    return 0
