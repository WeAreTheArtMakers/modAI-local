"""Compare Auto Mode deliveries using independent, newly executed tests."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from modai.delivery_lab import check_run, checksum, read, require


def _counter(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def profile(row, require_model):
    require(row["auto_mode"] is True, "Expected an Auto Mode run")
    metrics, usage = row["metrics"], row["usage"]
    calls = metrics["model_calls"]
    generated = usage["output_tokens"]
    require(_counter(calls) and _counter(generated),
            "Invalid usage counters")
    compact = row.get("compact_options", {})
    if not calls:
        require(not require_model and not generated, "Expected measured model work")
        role = "deterministic"
    elif compact.get("repo_repair"):
        small = row.get("project_intelligence", {}).get("router", {}).get("small", {})
        tokens = small.get("tokens", 0)
        if small.get("called"):
            require(_counter(tokens) and tokens <= 12 and tokens <= generated and 1 <= calls <= 2,
                    "Invalid small ranking")
            generated -= tokens
        if small.get("called") and calls == 1:
            require(not require_model and generated == 0, "Expected verified Compact ranking")
            verified = small.get("focused_pass") is True and tokens and small.get("status") == "hint"
            return dict(role="small_hint" if verified else "small_attempt", model_calls=calls,
                        output_tokens=usage["output_tokens"],
                        prompt_sha256=checksum(row["task"].encode("utf-8")))
        ranking = row["inference_readiness"]["ranking_probe"]
        size = len(row["repo_repair"]["failures"])
        require(1 <= size <= 5 and ranking["status"] == "verified"
                and ranking["expected"] == ranking["echoed"] == generated == size
                and len(row["repo_repair"]["proposal"]) == size, "Unverified ranking")
        role = "ranking"
    else:
        require(generated > 0, "No generated output")
        role = "model_assisted"
    return dict(role=role, model_calls=calls, output_tokens=usage["output_tokens"],
                prompt_sha256=checksum(row["task"].encode("utf-8")))


def evaluate(case, require_model, timeout):
    # All executable paths must come from the explicit CLI, never a saved state.
    name, project, state, test, sha256, python = case
    project, state, test = Path(project).resolve(), Path(state), Path(test)
    require(project.is_dir() and Path(python).is_absolute() and Path(python).is_file(),
            "Provide a trusted interpreter and repository")
    require(not test.resolve().is_relative_to(project), "Keep holdout outside project")
    sealed = read(test)
    require(checksum(sealed) == sha256, "Holdout digest mismatch")
    body = read(state)
    row = json.loads(body)
    info = profile(row, require_model)
    # A general Auto Mode run need not use Compact. Verify its entire source change set.
    proof = check_run(project, state, sealed, timeout, row["changed_paths"], python=python)
    require(read(state) == body and read(test) == sealed, "Benchmark input changed")
    require(proof["baseline"]["failed"] > 0 and not proof["baseline"]["errors"]
            and not proof["baseline"]["skipped"], "Expected a complete failing baseline")
    require(proof["project"]["passed"] == proof["baseline"]["passed"] + proof["baseline"]["failed"],
            "Test count changed")
    return dict(name=name, holdout_sha256=sha256, **info, **proof)


def main(argv):
    parser = argparse.ArgumentParser(prog="modai lab benchmark", description=__doc__)
    parser.add_argument("--case", action="append", nargs=6, required=True,
                        metavar=("NAME", "PROJECT", "STATE", "HOLDOUT", "SHA256", "PYTHON"))
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--require-model", action="store_true")
    parser.add_argument("--trust-project-commands", action="store_true", required=True)
    args = parser.parse_args(argv)
    names = [c[0] for c in args.case]
    roots = {Path(c[1]).resolve() for c in args.case}
    if not (1 <= args.timeout <= 3600 and 1 <= len(names) <= 32 and len(set(names)) == len(roots) == len(names)
            and all(re.fullmatch(r"[a-zA-Z0-9][\w.-]{0,63}", n) for n in names)):
        parser.error("Use unique names and repositories, up to 32 cases, with a 1..3600 second timeout")
    results = []
    for case in args.case:
        try:
            results.append(evaluate(case, args.require_model, args.timeout))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ET.ParseError,
                RecursionError, subprocess.TimeoutExpired) as exc:
            results.append(dict(name=case[0], verdict="INCOMPLETE",
                                reason=str(exc) if type(exc) is ValueError else type(exc).__name__))
    passed = sum(item["verdict"] == "PASS" for item in results)
    prompts = {item.get("prompt_sha256") for item in results}
    report = dict(verdict="PASS" if passed == len(names) else "INCOMPLETE" if
                  any(r["verdict"] == "INCOMPLETE" for r in results) else "FAIL",
                  same_prompt=len(prompts) == 1 and None not in prompts,
                  passed=passed, total=len(names), runs=results)
    print(json.dumps(report, indent=2))
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[report["verdict"]]
