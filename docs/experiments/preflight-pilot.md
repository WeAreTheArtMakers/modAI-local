# Pre-task capability checks and Auto Mode pilot

14 December 2026 · Apple M1 Pro · 16 GiB · 4,096 tokens · one local writer at a time

[Machine-readable observations](preflight-pilot.json) · [Calibration guide](../../README.md#calibrate-a-local-writer)

## What worked

Auto Mode repaired the same synthetic Python bug in four clean clones. Qwen and Gemma were pinned separately. A third run used the local calibration profile to select Gemma. A fourth selected guided Qwen after the LM Studio server was stopped. Each run used one model call and one validated edit. The CLI kept the original project untouched.

| Auto Mode run | Elapsed | Model tokens | Clean delivery | Result |
|---|---:|---:|---:|---|
| Earlier Qwen run | 346.318 s | 7,615 | No patch | Three replies, zero usable tool calls |
| Qwen, first scoped attempt | 21.346 s | 311 | No patch | Failed replay, rollback confirmed |
| Qwen2.5-Coder 1.5B Q4_K_M, CPU llama.cpp | 15.655 s | 268 | 2.018 s | Pass |
| Gemma 4 E2B 8-bit, LM Studio | 40.063 s | 273 | 2.041 s | Pass |
| Automatic choice, Gemma | 40.397 s | 273 | 2.036 s | Pass |
| Automatic choice, Qwen with LM Studio offline | 27.382 s | 268 | 2.852 s | Pass |

The earlier Qwen run coincided with heavier system load. These are individual runs. The difference in elapsed time cannot be attributed entirely to the new code.

The original model response described an edit in Markdown and tried to change a protected test. The new path reproduces a trusted pytest failure twice and checks that the requested key occurs in the test name and the actual subscript at the traceback columns. The first bounded attempt chose `None`. The next statement called `.get()`, so replay failed. MODAI rolled back the entire attempt.

The corrected path checks the immediately following operation on the assigned variable and filters incompatible literal defaults. In this example only the empty mapping or abstention remained. The model accepted the proposed replacement. This measures **guided repair** of a specific failure. It does not establish independent bug discovery or unrestricted coding ability.

```diff
-        manifest = entry["manifest"]
+        manifest = entry.get('manifest', {})
```

For each accepted patch a separate replay checked the SHA-256 digest, applied the patch in a fresh clone with `git apply --check` and `git apply`, and verified that only `plugin_index.py` changed. Pytest went from one failing and one passing test to two passing tests. Four extra controls passed for empty input, multiple missing entries, ordered repetitions around disabled entries, and an empty manifest followed by a valid one.

All four patches had digest `7de9ce6784c2ddba0d5fe7f8ab6035ff1e8d76466abc10a987f6af4cbfd60144`.

## Separate calibration

The two explicit pilot runs tested the repair path. A separate calibration then measured both models before the automatic selection run. Times below include startup and are independent of the pilot times above.

| Model | Arithmetic | Read, edit, verify, recover | Calls | Retries | Tokens | Time | System swap growth |
|---|---|---|---:|---:|---:|---:|---:|
| Gemma | 16/16 | 4/4 tool calls | 6 | 0 | 854 | 95.138 s | 3.23 GiB |
| Qwen | 16/16 | 4/4 with structured fallback | 11 | 5 | 2,387 | 50.187 s | 0 |

The calibration file is disposable. Its first change adds one to a signed integer. The next check introduces a lower bound and exposes a negative result. The model must repair the saved expression and preserve the positive cases. A restricted interpreter checks the expressions without executing generated code. The full pytest and clean delivery checks belong to the pilot.

Gemma paused twice under active paging at 16% free memory. One initial wait was insufficient when pressure returned on a later request. The successful measurement spent six additional seconds waiting across calls. Sustained pressure still pauses the job. Swap figures are system-wide samples. They do not measure a model's dedicated memory. Qwen's measurement overlapped some local regression tests. This experiment makes no claim about sustained overnight operation.

## Repeat the test

Use Python 3.11 or newer for traceback column information. Install pytest in the environment used by MODAI. Start with idle local engines. Choose the actual file on your machine.

```bash
MODEL="$HOME/.lmstudio/models/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf"
export MODAI_HARNESS_MAX_TURNS=8 MODAI_LLAMA_GPU_LAYERS=0
modai --calibrate --calibration-model lmstudio:google/gemma-4-e2b \\
  --calibration-model "llamacpp:$MODEL" --calibration-contexts 4096 --calibration-layers 0
```

The following recreates the two tested files in a new temporary directory. The original demo also contained setup notes. A newly created Git commit will have a different ID.

```bash
demo=$(mktemp -d) && cd "$demo" || exit 1
git init -q
cat > plugin_index.py <<'PY'
"""A tiny in-memory demonstration. No plugins are opened or run."""


def enabled_names(entries):
    """Return enabled plugin names in input order, skipping missing manifests."""
    names = []
    for entry in entries:
        manifest = entry["manifest"]
        if manifest.get("enabled") is True:
            names.append(manifest["name"])
    return names
PY
cat > test_plugin_index.py <<'PY'
from plugin_index import enabled_names


def test_enabled_plugins_keep_input_order():
    entries = [
        {"manifest": {"name": "notes", "enabled": True}},
        {"manifest": {"name": "calendar", "enabled": False}},
        {"manifest": {"name": "labels", "enabled": True}},
    ]
    assert enabled_names(entries) == ["notes", "labels"]


def test_missing_manifest_does_not_hide_next_plugin():
    entries = [
        {"directory": "unfinished"},
        {"manifest": {"name": "notes", "enabled": True}},
    ]
    assert enabled_names(entries) == ["notes"]
PY
printf '%s\n' '__pycache__/' '.pytest_cache/' '.venv/' > .gitignore
git add plugin_index.py test_plugin_index.py .gitignore
git -c user.name="MODAI Demo" -c user.email="demo@example.invalid" commit -qm "Synthetic baseline"
python3 -m pytest -q
```

Expect one failing test. Run each command in a fresh clone with the same task. Review the project and commands before granting permission.

```bash
task='Reproduce the failing Python test. Fix the missing manifest case with a minimal edit to the implementation. Preserve ordering. Do not change tests. Verify the result.'
run_pilot() (
  trial=$(mktemp -d) && git clone --quiet --no-hardlinks "$demo" "$trial" && cd "$trial" || exit 1
  modai --auto-mode --local-first --no-internet --allow-write --trust-project-commands \\
    --low-memory --num-ctx 4096 --cycles 2 --max-hours 0.1 --model-timeout 75 \\
    --model-max-output 384 --language en "$@" "$task"
)
run_pilot --gguf "$MODEL"
run_pilot --model lmstudio:google/gemma-4-e2b --dynamic-load
run_pilot --auto-model
```

## API status

The OpenAI and Anthropic checks stopped at credential lookup with `missing_api_key`. Neither produced a provider response, verified a model ID or supplied a latency or quality measurement. No project content was submitted. See [optional API calibration](../../README.md#optional-api-calibration) for the separate opt-in run.
