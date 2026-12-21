"""One new source file in a fresh, isolated, test-protected Auto Mode run."""
import re
import uuid
from pathlib import Path

from modai.models.base import ToolCall
from modai.models.compact import MODEL, LANGUAGES
from modai.quality.project import project_instructions


def validate(args):
    functions = getattr(args, "compact_functions", False)
    solver = getattr(args, "adaptive_solver", None)
    if getattr(args, "compact_sync_reads", False) and not (
            args.compact_ssd and args.compact_candidates and args.compact_checkpoint):
        raise ValueError("--compact-sync-reads requires an SSD candidate run with a checkpoint")
    if getattr(args, "share_repair_strategies", False) and not (
            getattr(args, "repair_repo", False) and args.compact_learn and not args.no_project_memory):
        raise ValueError("--share-repair-strategies requires --repair-repo and --compact-learn")
    if getattr(args, "repair_repo", False):
        if (functions or not solver or getattr(args, "compact_contracts", None) is not None
                or solver != "cpu" and args.compact_quality != "adaptive"):
            raise ValueError("--repair-repo requires --adaptive-solver cpu or an adaptive ranking solver alone")
        functions = True
    if solver and not functions:
        raise ValueError("--adaptive-solver requires --compact-functions")
    contracts = getattr(args, "compact_contracts", None)
    if contracts is not None and (not functions or not contracts):
        raise ValueError("--compact-contracts requires --compact-functions and a protected test path")
    allowance = getattr(args, "inference_budget", None)
    if allowance is not None and (not 0 <= allowance <= 86400 or solver not in ("model", "auto")
                                  or args.compact_quality != "adaptive"):
        raise ValueError("Use --inference-budget 0..86400 with --compact-quality adaptive and model or auto")
    if args.compact_quality == "adaptive" and (
            solver not in ("model", "auto") or args.compact_candidates != 1 or args.compact_restart_after):
        raise ValueError("Adaptive readiness requires one ranked candidate with --adaptive-solver model or auto")
    cpu = solver == "cpu"
    if cpu:
        if (args.strata_lab or args.compact_checkpoint or args.compact_quality or args.compact_restart_after
                or args.compact_ssd or args.compact_candidates not in (None, 1) or args.model):
            raise ValueError("CPU solver does not accept model or lab settings")
        args.model, args.compact_candidates, args.compact_grammar = MODEL, 1, True
    if functions and (args.compact_create is not None or not args.compact_grammar
            or args.compact_candidates not in (1, 2) or args.compact_handoff is not None
            or getattr(args, "compact_orchestra", None) is not None or getattr(args, "compact_repair", False)
            or getattr(args, "compact_synthesize", False)):
        raise ValueError("Use --compact-functions alone with --compact-grammar and --compact-candidates 1 or 2")
    if getattr(args, "compact_refresh", False) and (not args.compact_learn or args.compact_quality != "report"
            or args.compact_handoff is not None or getattr(args, "compact_orchestra", None) is not None):
        raise ValueError("Use --compact-refresh with --compact-learn --compact-quality report and a solo writer")
    if getattr(args, "compact_repair", False) and not args.compact_candidates:
        raise ValueError("Use --compact-repair with --compact-candidates")
    if getattr(args, "compact_synthesize", False) and not (
            args.compact_grammar and (args.compact_create or "").endswith((".applescript", ".py", ".swift"))):
        raise ValueError("Use --compact-synthesize with --compact-grammar and a new .applescript, .py or .swift target")
    if getattr(args, "compact_orchestra", None) is not None:
        if args.compact_handoff is not None or not args.compact_learn or args.compact_quality != "report":
            raise ValueError("Use --compact-orchestra GGUF with --compact-learn and --compact-quality report "
                             "without --compact-handoff")
        args.compact_handoff = args.compact_orchestra
    if args.compact_handoff is not None:
        from modai.models.llamacpp import identifier
        path = Path(args.compact_handoff)
        if not args.compact_candidates or not path.is_absolute() or path.is_symlink():
            raise ValueError("Use --compact-handoff /absolute/model.gguf with --compact-candidates")
        args.compact_handoff = identifier(args.compact_handoff)
    if args.compact_grammar and not args.compact_candidates:
        raise ValueError("Use --compact-grammar with --compact-candidates and --compact-checkpoint")
    if args.compact_candidates is not None and (
            not 1 <= args.compact_candidates <= 3 or not (cpu or args.compact_checkpoint)):
        raise ValueError("Use --compact-candidates 1..3 with --compact-checkpoint DIR")
    if args.compact_learn:
        if args.no_project_memory or not args.compact_candidates:
            raise ValueError("Use --compact-learn with --compact-candidates instead of --no-project-memory")
        # Only typed trial outcomes are shared. No general project memory is loaded.
        args.no_project_memory = True
    if args.compact_checkpoint is not None and not Path(args.compact_checkpoint).is_absolute():
        raise ValueError("Use --compact-checkpoint with an absolute private directory")
    if args.compact_restart_after is not None and (not args.compact_checkpoint or not 1 <= args.compact_restart_after <= 8):
        raise ValueError("Use --compact-restart-after 1..8 with --compact-checkpoint DIR")
    if not ((cpu or args.strata_lab and Path(args.strata_lab).is_absolute()) and (functions or args.compact_create
            and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}\.(applescript|swift|py)", args.compact_create))
            and args.task and args.model == MODEL and args.mode == "solo" and args.auto_mode
            and args.no_project_memory and args.low_memory and args.no_internet
            and args.trust_project_commands and args.allow_write and args.resume is None
            and not (args.internet or args.research or args.background or args.review_model
                     or args.fallback_model or args.cloud_coder or args.allow_cloud or args.auto_model
                     or args.discover or args.staged or args.acceptance or args.probe_inputs
                     or args.planner_gguf or args.independent_review or args.full_orchestra
                     or args.resume_automatically or args.overnight or args.dynamic_load
                     or args.cli_contract or args.review_conflicts or args.cloud_review)):
        raise ValueError("Use --strata-lab /trusted/RUN --compact-create NAME.applescript|NAME.py|NAME.swift "
                         f"--model {MODEL} --mode solo --auto-mode --allow-write --no-project-memory "
                         "--low-memory --no-internet --trust-project-commands with a new task")
    args.review_model = args.fallback_model = ""
    args.context_size = 2048
    args.cycles = 1
    args.no_visual_review = True


def fresh(workspace, name):
    if not name or Path(name).name != name:
        from .function_synthesis import package_module
        if (not name or not name.endswith(".py") or name.count("/") != 1 or name.count(".") != 1
                or not package_module(workspace, name[:-3].replace("/", "."))):
            return False
    if name in (".", ".."):
        return False
    path = workspace / name
    return not (path.exists() or path.is_symlink())


def request(harness, schemas):
    name = harness.compact_create
    targets = getattr(harness, "compact_targets", None) or [name]
    repair = getattr(harness, "repair_repo", False)
    if ((not repair and not all(fresh(harness.workspace, path) for path in targets))
            or project_instructions(harness.workspace)
            or harness.coding_tools.mutated_paths or harness.session.pending() or harness.session.aborted
            or getattr(harness, "current_rules", None)
            or not any(s["function"]["name"] == ("edit" if repair else "write") for s in schemas)):
        return None
    if repair:
        return [{"role": "user", "content": harness.task}]
    return [{"role": "user", "content": f"{harness.task}\nOnly raw source for {name}. No markdown."}]


def project(response, workspace, name):
    if (response.error_code or response.stop_reason != "stop" or response.truncated
            or response.tool_calls or response.thinking or not fresh(workspace, name)):
        return False
    source = response.content.strip()
    fence = re.fullmatch(r"```[\w+-]*[ \t]*\n(.+?)\n```", source, re.S)
    if fence:
        source = fence[1]
    comments = {".applescript": ("--", "//", "#"), ".swift": ("//",), ".py": ("#",)}
    suffix = Path(name).suffix
    body = [line.strip() for line in source.splitlines()
            if line.strip() and not line.lstrip().startswith(comments[suffix])]
    if (not body or (len(body) == 1 and body[0].casefold() == LANGUAGES[suffix])
            or any(x in source for x in ("\0", "```", "<think", "<|", "<tool_call"))):
        return False
    response.content = ""
    response.tool_calls = [ToolCall(uuid.uuid4().hex, "write", {"path": name, "content": source + "\n"})]
    return True
