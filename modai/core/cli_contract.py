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
        common.add("calibrate")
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


def execute(args, runs, session, *, prior=None):
    import hashlib
    import sys
    import tempfile
    from modai.orchestration.durable import isolated_copy, build_patch, export_patch
    from modai.quality import cli_acceptance as cli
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
        state["usage"] = dict(
            local_tokens=sum(c.get("input", 0) + c.get("output", 0) for c in calls), cloud_tokens=0
        )
        secure_atomic_text(run / "state.json", json.dumps(state, indent=2))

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
        if prior is not None:
            failed, saved = recover(runs, prior, state, labels)
            hints = failed or hints
            print(f"CLI · continuing {prior} · {'rechecking program' if saved else 'retrying generation'}", flush=True)
        checkpoint(run, state, "pending", hints)
        save()
        with (session if saved is None else nullcontext()):
            if saved is None:
                session.calibrate()
                print("Metal ·", session.receipt["calibration"]["source"], "·", len(labels),
                      "acceptance cases", flush=True)
            for turn in range(args.cycles):
                state["phase"] = "generation" if saved is None else "recheck"
                save()
                raw = saved if saved is not None else session.ask(
                    "candidate", cli.prompt(spec, hints), min(512, session.context // 2))
                row = dict(turn=turn + 1, hints=hints[:4])
                calls = session.receipt["calls"]
                text = candidate(raw, spec["target"], row, stopped=bool(calls and calls[-1]["complete"]))
                state["attempts"].append(row)
                if text is None:
                    row.update(status="discarded", failed=["complete Python syntax"])
                else:
                    digest = hashlib.sha256(text.encode()).hexdigest()
                    row["sha256"] = digest
                    if digest in known:
                        row.update(status="duplicate", failed=known[digest])
                    else:
                        secure_atomic_text(program, text)
                        result = cli.check(program, spec, session.deadline)
                        row.update(result, status="rejected" if result["failed"] else "accepted")
                        if not result["failed"]:
                            checkpoint(run, state, "accepted", program=program)
                            save()
                            print(f"Acceptance · {result['passed']}/{len(labels)}", flush=True)
                            break
                        known[digest] = result["failed"]
                        if memory:
                            memory.remember_cli(digest, result["failed"])
                        program.unlink()
                hints = row["failed"]
                checkpoint(run, state, "pending", hints)
                if saved is not None:
                    state.update(status="needs_attention", phase="recheck_failed")
                    return 1
                print(f"Trial {turn+1} · {row['status']} · {', '.join(hints[:4])}", flush=True)
                save()
            else:
                state.update(status="needs_attention", phase="rejected")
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
        delivery = replay(source, patch, state, "guarded", trusted=True, deadline=session.deadline)
        state["delivery"] = delivery
        if (
            delivery.get("verdict") != "PASS"
            or delivery.get("cli_acceptance", {}).get("passed") != len(labels)
            or delivery.get("sha256") != hashlib.sha256(patch).hexdigest()
        ):
            state.update(status="needs_attention", phase="delivery_failed")
            print("Delivery failed. See the run receipt.", flush=True)
            return 1
        published = dict(state, status="completed", phase="complete")
        path = export_patch(checkout, run, published, "guarded")
        if not path:
            raise ValueError("Missing verified export")
        state.update(published)
        print("Delivery · PASS ·", path)
        return 0
    except Exception as exc:
        state["reason"] = redact(str(exc))[:400]
        if isinstance(exc, InferencePaused):
            exc.cli_run = run.name
        raise
    finally:
        if state["status"] == "running":
            state["status"] = "paused"
        save()
