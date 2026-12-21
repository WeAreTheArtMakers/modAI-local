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
    parser.add_argument("--checkpoint", type=Path, help="Private worker checkpoint directory outside the project")
    parser.add_argument("--ssd-read-budget-gib", type=int, help="CPU if predicted worker reads exceed this many GiB")
    parser.add_argument("--inference-budget", type=int, help="Maximum seconds for ranking, zero for CPU")
    parser.add_argument("--require-model", action="store_true", help="Request measured model ranking every time")
    parser.add_argument("--learn", action="store_true", help="Reuse verified local evidence")
    parser.add_argument("--share-repair-strategies", action="store_true")
    parser.add_argument("task", nargs="?", default=DEFAULT_TASK)
    args = parser.parse_args(argv)
    result = ["--mode", "solo", "--auto-mode", "--repair-repo", "--low-memory", "--no-internet",
              "--no-visual-review", "--allow-write", "--trust-project-commands", "--cycles", "1"]
    if args.share_repair_strategies:
        if not args.learn:
            parser.error("Enable --learn for cross-project preferences")
        result.append("--share-repair-strategies")
    result.append("--compact-learn" if args.learn else "--no-project-memory")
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
