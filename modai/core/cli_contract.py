"""Opt-in single-file CLI delivery for local GGUF Auto Mode."""

from __future__ import annotations

from datetime import datetime
from contextlib import nullcontext
import json
from pathlib import Path
import time

from modai.models.metal import ResidentGGUF
from modai.orchestration.scheduler import InferencePaused
from modai.core.cli_continuity import checkpoint, recover
from modai.security import redact, secure_atomic_text


def dispatch(args, defaults, runs):
    common = {
        "gguf",
        "workspace",
        "metal",
        "ssd",
        "expert_cache_mib",
        "context_size",
        "no_color",
        "language",
        "no_internet",
        "max_hours",
        "model_timeout_seconds",
    }
    if not args.metal or not args.gguf:
        raise ValueError("Use --metal and --gguf FILE with --calibrate or --auto-mode --cli-contract")
    if args.calibrate:
        common.update({"calibrate", "predictive_cache"})
    else:
        if not (
            args.cli_contract
            and args.auto_mode
            and args.allow_write
            and args.trust_project_commands
            and args.no_internet
        ):
            raise ValueError(
                "Require --cli-contract FILE --auto-mode --allow-write --trust-project-commands --no-internet"
            )
        common.update(
            {
                "cli_contract",
                "auto_mode",
                "allow_write",
                "trust_project_commands",
                "cycles",
                "no_project_memory",
                "low_memory",
                "predictive_cache",
                "expert_trace",
                "fresh_inference",
                "io_budget_gib",
                "persist_kv",
                "resume",
                "resume_automatically",
            }
        )
    if any(v != getattr(defaults, k) for k, v in vars(args).items() if k not in common):
        raise ValueError("Run this local GGUF workflow separately without additional tasks or providers")
    hours = args.max_hours if args.max_hours is not None else 0.25
    timeout = args.model_timeout_seconds if args.model_timeout_seconds is not None else 120
    if not (0.1 <= hours <= 168 and 60 <= timeout <= 3600 and 1 <= args.cycles <= 12):
        raise ValueError("Check --max-hours, --model-timeout and --cycles")
    ctx = args.context_size if args.context_size is not None else 1024
    deadline = time.monotonic() + hours * 3600
    def make_session():
        session = ResidentGGUF(args.gguf, ctx, deadline, timeout=timeout, ssd=args.ssd, cache_mib=args.expert_cache_mib)
        session.wait_until_deadline = args.resume_automatically
        if args.predictive_cache:
            session.enable_learning()
        return session
    session = make_session()
    if args.calibrate:
        print(f"Metal · {Path(args.gguf).name} · ctx {ctx} · checking capacity", flush=True)
        try:
            with session:
                session.calibrate(force=True)
        finally:
            print(json.dumps(session.receipt, indent=2))
        return 0
    prior = args.resume
    for retry in range(3):
        try:
            return execute(args, runs, session, prior=prior)
        except InferencePaused as exc:
            previous = getattr(exc, "cli_run", None)
            if (not args.resume_automatically or not previous or retry == 2
                    or "pressure" not in str(exc) or deadline - time.monotonic() < 90):
                raise
            prior = previous
            print(f"CLI · pressure pause · {prior} · rechecking capacity", flush=True)
            time.sleep(8 * (retry + 1))
            session = make_session()


def candidate(raw, target, diagnostics=None, *, stopped=False):
    """Accept exactly one complete script. Never evaluate a response as shell syntax."""
    import ast
    import re

    if not raw or len(raw.encode()) > 24000:
        return None
    text = raw.strip().removeprefix(target + ":").strip()
    if "```" in text:
        match = re.search(r"^```(?:python|py)?[ \t]*\n(.+?)\n```[ \t]*$", text, re.DOTALL | re.MULTILINE)
        if text.count("```") == 1 and stopped:
            # Some local templates stop at EOS after the last statement,
            # omitting only the Markdown terminator. No code is completed here.
            match = re.fullmatch(r"```(?:python|py)?[ \t]*\n(.+)", text, re.DOTALL)
            if match and diagnostics is not None:
                diagnostics["wrapper"] = "opening fence at normal stop"
        elif text.count("```") != 2:
            match = None
        if not match:
            if diagnostics is not None:
                diagnostics["format_error"] = "missing or ambiguous code fence"
            return None
        text = match[1]
    try:
        tree = ast.parse(text)
        compile(tree, target, "exec")
    except (ValueError, SyntaxError, RecursionError) as exc:
        if diagnostics is not None:
            diagnostics["format_error"] = type(exc).__name__
            diagnostics["line"] = getattr(exc, "lineno", None)
        return None
    return text.strip() + "\n" if tree.body else None


def restore_cli_import(text, row):
    """A function-local import does not bind a module-level CLI entry point."""
    import ast
    import hashlib
    import symtable

    tree = ast.parse(text)
    if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names)
           for n in tree.body):
        return text
    symbols = symtable.symtable(text, "<candidate>", "exec")
    local = {
        alias.name for fn in tree.body if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        for stmt in fn.body if isinstance(stmt, ast.Import)
        for alias in stmt.names if alias.asname is None
    }
    missing = sorted(s.get_name() for s in symbols.get_symbols()
                     if s.get_name() in local & {"sys", "argparse", "json", "math", "re"}
                     and s.is_referenced() and not (s.is_imported() or s.is_assigned() or s.is_declared_global()))
    if len(missing) != 1:
        return text
    # Preserve the docstring and any required future imports. Never promote
    # project modules, aliases or code from an incomplete response.
    after = 0
    for i, stmt in enumerate(tree.body):
        if ((i == 0 and isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
             and isinstance(stmt.value.value, str))
                or (isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__")):
            after = stmt.end_lineno
        else:
            break
    lines = text.split("\n")
    lines.insert(after, "import " + missing[0])
    repaired = "\n".join(lines)
    compile(repaired, "<candidate>", "exec")
    row["repair"] = dict(kind="module_scope_import", module=missing[0],
                         source_sha256=hashlib.sha256(text.encode()).hexdigest())
    return repaired


def execute(args, runs, session, *, prior=None):
    import hashlib
    import sys
    import tempfile
    from modai.orchestration.durable import isolated_copy, build_patch, export_patch
    from modai.quality import cli_acceptance as cli
    from modai.core import verified_cli
    from modai.models import inference_economy
    from modai.quality.delivery import replay
    from modai.quality.failure_memory import FailureMemory
    from modai.quality.independent import snapshot

    source = Path(args.workspace or Path.cwd()).expanduser().resolve(strict=True)
    run = runs / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    if run.resolve().is_relative_to(source) and not (source / ".git").exists():
        raise ValueError("Start in a clean Git project")
    run.mkdir(mode=0o700, parents=True)
    state = dict(
        engine="cli-contract",
        workspace=str(source),
        model=session.model,
        offline=True,
        auto_mode=True,
        isolated=True,
        write_allowed=True,
        cloud_allowed=False,
        status="running",
        phase="prepare",
        task="Create a Python CLI",
        changed_paths=[],
        attempts=[],
        cli_spec_name=args.cli_contract,
        no_project_memory=args.no_project_memory,
        effective_context=session.context,
        metal=session.receipt,
    )
    start = time.monotonic()

    def save():
        state["elapsed_seconds"] = round(time.monotonic() - start, 3)
        calls = session.receipt["calls"]
        state["metrics"] = dict(model_calls=len(calls))
        slot = session.receipt.get("prompt_slot", {})
        state["usage"] = dict(
            local_tokens=sum(c.get("input", 0) + c.get("output", 0) for c in [*calls, slot]), cloud_tokens=0
        )
        inference_economy.measure(state)
        secure_atomic_text(run / "state.json", json.dumps(state, indent=2))

    reuse_enabled = False
    print("Auto Mode · CLI ·", run.name, flush=True)
    try:
        checkout = isolated_copy(source, run, state)
        spec = cli.load_contract(checkout, args.cli_contract)
        state.update(
            cli_contract=spec,
            test_baseline=snapshot(checkout, "guarded"),
            phase="calibration",
            task="Create Python CLI " + spec["target"],
        )
        if getattr(args, "predictive_cache", False) and not args.no_project_memory:
            from modai.models.expert_memory import prepare
            prepare(session, runs, source, spec["kind"], args.expert_cache_mib)
        if getattr(args, "predictive_cache", False):
            from modai.models.io_governor import setup
            setup(session, spec, low_memory=args.low_memory, persistent=args.persist_kv, limit=args.io_budget_gib)
        program = checkout / spec["target"]
        save()
        with tempfile.TemporaryDirectory() as scratch:
            labels = [row.name for row in cli.generate(spec, Path(scratch))]
        memory = None
        known = {}
        if not args.no_project_memory:
            memory = FailureMemory(
                runs,
                "cli-v1",
                str(source),
                state["base_commit"],
                spec,
                session.key,
                sys.implementation.cache_tag,
            )
            known = memory.cli_rejections([*labels, "complete Python syntax"])
        hints = next(iter(known.values()), [])
        state["remembered_failures"] = len(known)
        saved = None
        reuse_enabled = (getattr(args, "predictive_cache", False) and not args.no_project_memory
                         and not args.persist_kv)
        if reuse_enabled and prior is None and not getattr(args, "fresh_inference", False):
            saved = verified_cli.lookup(runs, state, labels, known)
            if saved is not None:
                print("CLI · verified program · rechecking acceptance and project tests", flush=True)
        if prior is not None:
            failed, saved = recover(runs, prior, state, labels)
            hints = failed or hints
            if not saved and getattr(args, "predictive_cache", False):
                from modai.models.io_governor import recovery_plan
                recovery_plan(session, spec, state.get("resumed_after_pressure"))
            print(f"CLI · continuing {prior} · {'rechecking program' if saved else 'retrying generation'}", flush=True)
        if getattr(args, "predictive_cache", False):
            inference_economy.choose(state, runs, session, hints, saved,
                                     fresh=getattr(args, "fresh_inference", False))
        checkpoint(run, state, "pending", hints)
        if saved is None and getattr(args, "expert_trace", False):
            from modai.models.expert_trace import companion
            from modai.models.llamacpp import server_binary
            from modai.models.expert_trace import runtime
            binary = server_binary(ssd=True)
            if not companion().is_file() or binary not in {
                str(runtime(v) / "llama-server") for v in ("639", "640", "641", "642", "644", "645", "646", "648")
                if (runtime(v) / "modai-expert-replay").is_file()
            }:
                raise ValueError("Build the 6.46 predictive worker before using --expert-trace")
            session.client.trace_run = run
        if saved is None and getattr(args, "persist_kv", False):
            from modai.models.slot_checkpoint import PromptSlot
            session.client.persist_kv = True
            session.prompt_slot = PromptSlot(session, state, run.name)
        elif (saved is None and getattr(args, "predictive_cache", False) and not args.no_project_memory
              and session.receipt.get("ssd", {}).get("prefill_policy", {}).get("policy") == "layer_pass"):
            # Other architectures keep their earlier transport until measured.
            from modai.models.cost_forecast import predict
            from modai.models.inference_journal import InferenceJournal
            session.client.journal = True
            session.journal = InferenceJournal(
                session, state, fresh=getattr(args, "fresh_inference", False),
                forecast=lambda tokens: predict(session, tokens, runs))
            if state.get("resumed_expression") and not hints and session.receipt["io_governor"].get("compact_first"):
                # A journal only matches the exact request of the paused run.
                session.receipt["io_governor"]["expression"] = state["resumed_expression"] == "yes"
        save()
        with (session if saved is None else nullcontext()):
            if saved is None:
                session.calibrate()
                print("Metal ·", session.receipt["calibration"]["source"], "·", len(labels),
                      "acceptance cases", flush=True)
            for turn in range(args.cycles):
                state["phase"] = "generation" if saved is None else "recheck"
                save()
                if saved is not None:
                    raw = saved
                else:
                    from modai.models.io_governor import instruction
                    brief = instruction(session.receipt, spec, hints)
                    session.compact_instruction = brief is not None
                    session.expression_request = bool(brief and session.receipt["io_governor"].get("expression"))
                    prompt = brief or cli.prompt(
                        spec, hints, retry=turn + int(bool(state["remembered_failures"])),
                        compact=getattr(args, "low_memory", False) and not getattr(args, "persist_kv", False))
                    raw = session.ask("candidate", prompt, min(512, session.context // 2))
                row = dict(turn=turn + 1, hints=hints[:4])
                calls = session.receipt["calls"]
                text = candidate(raw, spec["target"], row, stopped=bool(calls and calls[-1]["complete"]))
                if text and saved is None and getattr(session, "expression_request", False):
                    from modai.models.io_governor import render_expression
                    if calls and calls[-1]["complete"]:
                        text = render_expression(text, row)
                    else:
                        text = None
                state["attempts"].append(row)
                if text is None:
                    row.update(status="discarded", failed=["complete Python syntax"])
                else:
                    if saved is None and spec["kind"] == "argv":
                        text = restore_cli_import(text, row)
                        from modai.quality.execution_repair import serialize_mapping
                        replacement = serialize_mapping(text, spec)
                        if replacement:
                            text, row["serialization_repair"] = replacement
                    elif state.get("checkpoint_repair"):
                        row["serialization_repair"] = state["checkpoint_repair"]
                    digest = hashlib.sha256(text.encode()).hexdigest()
                    row["sha256"] = digest
                    if digest in known:
                        row.update(status="duplicate", failed=known[digest])
                    else:
                        secure_atomic_text(program, text)
                        result = cli.check(program, spec, session.deadline)
                        original = None
                        if result["failed"] and spec["kind"] == "argv" and saved is None:
                            from modai.quality.execution_repair import propose
                            repair = propose(text, spec, result)
                            if repair:
                                replacement, evidence = repair
                                new_digest = hashlib.sha256(replacement.encode()).hexdigest()
                                if new_digest not in known and new_digest != digest:
                                    original = (digest, result["failed"])
                                    secure_atomic_text(program, replacement)
                                    row.update(execution_repair=evidence, sha256=new_digest)
                                    digest = new_digest
                                    result = cli.check(program, spec, session.deadline)
                        row.update(result, status="rejected" if result["failed"] else "accepted")
                        if not result["failed"]:
                            if reuse_enabled and "verified_reuse" not in state:
                                from .cli_dependencies import snapshot as dependency_snapshot
                                state["cli_dependencies"] = dependency_snapshot(checkout, spec, program.read_text())
                            checkpoint(run, state, "accepted", program=program)
                            save()
                            print(f"Acceptance · {result['passed']}/{len(labels)}", flush=True)
                            break
                        # A model answer counts as rejected only if its local repair
                        # fails too. A repaired success must not steer later prompts.
                        for rejected, failed in filter(None, (original, (digest, result["failed"]))):
                            known[rejected] = failed
                            if memory:
                                memory.remember_cli(rejected, failed)
                        program.unlink()
                # A truncated response has no new behavioral evidence. Keep
                # the last observed failures for the next valid program.
                if text is None:
                    hints = list(dict.fromkeys([*row["failed"], *hints]))[:32]
                else:
                    hints = row["failed"]
                checkpoint(run, state, "pending", hints)
                if saved is not None:
                    state.update(status="needs_attention", phase="recheck_failed")
                    return 1
                print(f"Trial {turn+1} · {row['status']} · {', '.join(hints[:4])}", flush=True)
                save()
            else:
                state.update(status="needs_attention", phase="rejected")
                print(f"No verified program · your project is unchanged · clarify {args.cli_contract}"
                      " or try another model", flush=True)
                return 1
        # Release model memory before the full project suite and independent replay.
        state.update(
            phase="delivery",
            changed_paths=[spec["target"]],
            verification=dict(verdict="PASS", checks=[dict(name="cli_acceptance", verdict="PASS")]),
        )
        save()
        patch = build_patch(checkout, dict(state, status="completed"), "guarded")
        if not patch:
            raise ValueError("Missing candidate patch")
        if "verified_reuse" in state and hashlib.sha256(patch).hexdigest() != state["verified_reuse"]["patch_sha256"]:
            state.update(status="needs_attention", phase="recheck_failed")
            raise ValueError("Rebuilt patch differs from the verified program")
        delivery = replay(source, patch, state, "guarded", trusted=True, deadline=session.deadline)
        state["delivery"] = delivery
        if (
            delivery.get("verdict") != "PASS"
            or delivery.get("cli_acceptance", {}).get("passed") != len(labels)
            or delivery.get("sha256") != hashlib.sha256(patch).hexdigest()
        ):
            state.update(status="needs_attention", phase="delivery_failed")
            print("Delivery failed · your project is unchanged", flush=True)
            for check in delivery.get("checks", []):
                if check.get("verdict") != "PASS":
                    for line in (check.get("errors") or ["no details"])[:2]:
                        print(f"  {check.get('name')} · {line}", flush=True)
            return 1
        published = dict(state, status="completed", phase="complete")
        path = export_patch(checkout, run, published, "guarded")
        if not path:
            raise ValueError("Missing verified export")
        state.update(published)
        if "verified_reuse" in state:
            state["verified_reuse"]["status"] = "reverified"
        print("Delivery · PASS ·", path)
        import shlex
        print("Next · review the patch, then run: git apply " + shlex.quote(str(path)), flush=True)
        return 0
    except Exception as exc:
        state["reason"] = redact(str(exc))[:400]
        if isinstance(exc, InferencePaused):
            exc.cli_run = run.name
            if state.get("checkpoint"):
                print(f"CLI · paused · repeat the same command with --resume {run.name}", flush=True)
        raise
    finally:
        if state["status"] == "running":
            state["status"] = "paused"
        if getattr(session, "prompt_slot", None) is not None:
            session.prompt_slot.finish(state["status"] == "paused")
        if getattr(session, "journal", None) is not None:
            session.journal.finish(state["status"] == "paused")
        if "verified_reuse" in state and state["status"] != "completed":
            state["verified_reuse"]["status"] = "invalidated"
            verified_cli.invalidate(state)
        save()
        if state["status"] == "completed" and reuse_enabled and "verified_reuse" not in state:
            verified_cli.publish(run, state, labels)
