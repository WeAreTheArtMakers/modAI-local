"""Run the same two small MODAI coding tasks with the selected cloud writers.

Only fixed prompts leave MODAI. Never send the checkout, sessions or local user input.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from modai.models.cloud_coder import CodingTransport
from modai.models.logins import native_session
from providers import CloudRequestError, MissingAPIKey

MODELS = {"openai": "gpt-6.3-astra", "anthropic": "claude-opus-5-5"}
TASK = """Return only Python source, no markdown. Do not call tools. Write two pure functions.
physical_rows(text, keepends): split a string already normalized to LF into a list of
physical file lines. Only LF separates lines. Keep all other characters intact.
An empty input has no lines. Do not add a phantom line after a final newline.
If keepends is true, retain exactly the original line endings.
retry_workers(previous, capacity, timed_out, seconds_left): return 0 unless a test
actually timed out, at least 60 seconds remain, and capacity and previous are positive
integers. Treat bool, strings and fractions as invalid worker counts.
If eligible, return the smaller of capacity and 2. No imports, decorators, classes,
global state or I/O. Available builtins are len, list, min, max, range, bool, int,
isinstance, type and enumerate. Use simple string operations and loops."""
SAMPLES = ("", "\n", "a", "a\n", "\na", "\n\n", "a\n\nb", "α\fβ\u2028ç\v", "a\x85\x1cb\n",
           "A\t B \n", "İ\n東京\n", "x\n" * 80)
WORKERS = ((1, 1, True, 60, 1), (1, 3, True, 60, 2), (4, 2, True, 80, 2), (1, 0, True, 70, 0),
           (1, -1, True, 70, 0), (0, 1, True, 61, 0), (1, True, True, 99, 0), (False, 1, True, 70, 0),
           (1, 1, False, 61, 0), (1, 4, True, 59, 0), (1.2, 2, True, 60, 0), ("1", 4, True, 61, 0),
           (2, "3", True, 100, 0), (1, 2.2, True, 60, 0))
TOTAL = 2 * len(SAMPLES) + len(WORKERS)
# Exploratory inputs outside the original numeric time contract. Report
# separately so that adding them cannot change the paired score or timing.
INVALID_TIMES = (None, "60", [])


def cli(provider, model, directory, *, prompt=TASK):
    client, expected = {"openai": ("codex", "chatgpt"), "anthropic": ("claude", "claude.ai")}[provider]
    status, binary, env = native_session(client, Path.cwd())
    if status != expected or not binary:
        raise CloudRequestError(provider, f"cli_{status}")
    if provider == "openai":
        cmd = [binary, "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
               "--sandbox", "read-only", "--json", "--model", model, "-"]
    else:
        cmd = [binary, "-p", "--model", model, "--output-format", "json", "--tools", "",
               "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
               "--setting-sources", ""]
    proc = subprocess.run(cmd, input=prompt, text=True, capture_output=True, cwd=directory, env=env, timeout=150)
    if proc.returncode:
        raw = (proc.stdout + proc.stderr).lower()
        code = next((label for key, label in (("not supported when using codex with a chatgpt account", "account_model_unsupported"),
                     ("rate limit", "rate_limit"), ("not supported", "unsupported"),
                     ("not available", "unavailable"), ("not found", "unavailable"), ("unknown model", "unavailable"),
                     ("authentication", "authentication"), ("not logged in", "authentication"),
                     ("quota", "quota"), ("invalid configuration", "configuration")) if key in raw), "cli_error")
        raise CloudRequestError(provider, code)
    if provider == "anthropic":
        result = json.loads(proc.stdout)
        if result.get("is_error") or result.get("subtype") != "success":
            raise CloudRequestError(provider, "incomplete_response")
        used = result.get("modelUsage", {})
        if used and not any(name == model or name.startswith(model + "-") for name in used):
            raise CloudRequestError(provider, "model_mismatch")
        return result["result"], result.get("usage", {}), bool(used)
    events = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    answers = [e["item"]["text"] for e in events if e.get("type") == "item.completed"
               and e.get("item", {}).get("type") == "agent_message"]
    ends = [e for e in events if e.get("type") == "turn.completed"]
    if not answers or len(ends) != 1 or any(e["type"] in {"turn.failed", "error"} for e in events):
        raise CloudRequestError(provider, "incomplete_response")
    return answers[-1], ends[0].get("usage", {}), False


def source(text):
    code = text.strip()
    if code.startswith(("```python\n", "```\n")) and code.endswith("\n```"):
        code = code.partition("\n")[2][:-4].strip()
    if len(code) > 5000:
        raise ValueError("oversize")
    tree = ast.parse(code)
    if (len(tree.body) != 2 or not all(isinstance(f, ast.FunctionDef) for f in tree.body)
            or {f.name for f in tree.body} != {"physical_rows", "retry_workers"}):
        raise ValueError("expected both functions")
    allowed = {"len", "list", "min", "max", "range", "bool", "int", "isinstance", "type", "enumerate"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.ClassDef, ast.AsyncFunctionDef, ast.Lambda,
                             ast.Global, ast.Nonlocal, ast.Try, ast.With, ast.Delete, ast.Pow)):
            raise ValueError("unsupported construct")
        if isinstance(node, ast.FunctionDef) and node.decorator_list:
            raise ValueError("decorator")
        if isinstance(node, ast.Name) and node.id.startswith("_"):
            raise ValueError("private name")
        if isinstance(node, ast.Attribute) and node.attr not in {
                "append", "pop", "extend", "split", "endswith", "removesuffix", "splitlines", "join", "find", "count"}:
            raise ValueError("unsupported attribute")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Attribute) or
                                               isinstance(node.func, ast.Name) and node.func.id in allowed):
            raise ValueError("unsupported call")
    return code


def evaluate(code, directory):
    # The fixed driver keeps reference values and prompts outside the submitted functions.
    code = source(code)
    rows = []
    for text in SAMPLES:
        for keep in (False, True):
            import io
            expected = list(io.StringIO(text))
            if not keep:
                expected = [s.removesuffix("\n") for s in expected]
            rows.append(("physical_rows", [text, keep], expected))
    cases = rows + [("retry_workers", row[:-1], row[-1]) for row in WORKERS]
    driver = """
import json, sys, builtins, time
if sys.platform in ('darwin','linux'):
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    if sys.platform == 'linux':
        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2, 256 * 1024**2))
code, cases, invalid_times = json.load(sys.stdin)
names = 'len list min max range bool int isinstance type enumerate'.split()
compiled = compile(code, '<submission>', 'exec')
def check(available):
    scope = {'__builtins__': {key: getattr(builtins, key) for key in available}}
    exec(compiled, scope)
    bits = []
    for name, args, expected in cases:
        try:
            value = scope[name](*args)
            bits.append(type(value) is type(expected) and value == expected)
        except Exception:
            bits.append(False)
    return scope, bits

# Measure ordinary functionality separately from following the exact prompt.
scope, bits = check(names + ['str', 'float'])
start = time.perf_counter()
if all(bits):
    for _ in range(250):
        for name, args, expected in cases:
            if scope[name](*args) != expected:
                raise ValueError("unstable result")
elapsed = (time.perf_counter() - start) * 1000
safe = 0
for seconds in invalid_times:
    try:
        value = scope['retry_workers'](1, 2, True, seconds)
        safe += int(type(value) is int and value == 0)
    except Exception:
        pass
try:
    strict = sum(check(names)[1])
except Exception:
    strict = 0
print(json.dumps([bits, round(elapsed, 3) if all(bits) else None, safe, strict]))
"""
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", driver], input=json.dumps([code, cases, INVALID_TIMES]),
                            cwd=directory, env={}, capture_output=True, text=True, timeout=5, check=True)
    bits, elapsed, safe, strict = json.loads(result.stdout)
    if len(bits) != TOTAL:
        raise ValueError("missing tests")
    return {"physical_rows": sum(bits[:len(rows)]), "retry_workers": sum(bits[len(rows):]),
            "passed": sum(bits), "strict_passed": strict, "total": TOTAL, "lines": len(code.splitlines()),
            "invalid_times_handled": safe, "invalid_times_total": len(INVALID_TIMES),
            "repeat_250_ms": elapsed}


def measure(provider, transport):
    model = MODELS[provider]
    report = dict(provider=provider, requested=model, transport=transport,
                  prompt_sha256=hashlib.sha256(TASK.encode()).hexdigest())
    with tempfile.TemporaryDirectory(prefix="modai-compare-") as tmp:
        start = time.monotonic()
        try:
            if transport == "cli":
                text, usage, confirmed = cli(provider, model, tmp)
            else:
                response = CodingTransport(provider, model, 150).chat(
                    messages=[{"role": "user", "content": TASK}], options={"num_predict": 4096})
                if response.get("model_verified") is False:
                    raise CloudRequestError(provider, "model_mismatch")
                text = response["message"]["content"]
                usage = dict(input_tokens=response["prompt_eval_count"], output_tokens=response["eval_count"])
                confirmed = response.get("model_verified", False)
            report.update(request_seconds=round(time.monotonic() - start, 3), model_confirmed=confirmed,
                          input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))
            for key in ("cache_creation_input_tokens", "cache_read_input_tokens", "cached_input_tokens"):
                if isinstance(usage.get(key), int):
                    report[key] = usage[key]
            code = source(text)
            report.update(code_sha256=hashlib.sha256(code.encode()).hexdigest(), **evaluate(code, tmp))
            report["status"] = "pass" if report["passed"] == report["strict_passed"] == TOTAL else "failed_cases"
        except MissingAPIKey:
            report["status"] = "missing_api_key"
        except CloudRequestError as exc:
            report["status"] = exc.code
        except (KeyError, TypeError, ValueError, SyntaxError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
            report["status"] = type(exc).__name__
        report["seconds"] = round(time.monotonic() - start, 3)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-cloud", required=True, action="store_true")
    parser.add_argument("--transport", choices=["api", "cli"], default="api")
    parser.add_argument("--provider", choices=list(MODELS))
    args = parser.parse_args()
    results = [measure(p, args.transport) for p in ([args.provider] if args.provider else MODELS)]
    print(json.dumps(results, indent=2))
    return int(any(r["status"] != "pass" for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
