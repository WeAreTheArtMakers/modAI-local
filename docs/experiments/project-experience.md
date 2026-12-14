# Choosing a writer from verified project outcomes

15 December 2026 · Apple M1 Pro · 16 GiB · Python 3.12.11 · 4,096-token local context

[Run measurements](project-experience.json) · [Usage and selection rules](../../README.md#choose-a-writer-using-verified-results)

## What changed

MODAI now checks recurring project outcomes before using the general model ranking. A saved success must match the isolated run's own patch path, SHA-256 and base revision. Both the recorded test result and the clean delivery must pass. Duplicate patches from the same writer and base do not add success votes. A failed pytest replay followed by rollback can still inform the next decision. Missing credentials, timeouts, unverified cloud identities and mixed-writer runs cannot earn a verified win.

The selector compares the task family and, when available, language, reported exception, acceptance rule, context size and low-memory setting. It considers only eligible local profiles or explicitly supplied cloud candidates. It ranks matching results by smoothed test success, sample count, then median time excluding delivery. The time includes setup and focused checks, so it is not raw inference latency. A short history is provisional evidence. The selector never trains weights, relaxes test requirements or starts an API call to explain its choice.

## Real repository experiment

The test project was a local clone of [3ab6008](https://github.com/WeAreTheArtMakers/modAI-local/commit/3ab6008dcd41003d4e9d32714bdf40d9801a42fd). We added one regression test with a partial failure record. Production code in the starting checkout stayed intact. The new test failed at `modai/core/handoff.py:86` with `KeyError: 'reason'`. A neighboring test passed. A pytest selection narrowed discovery to these two cases, with 964 deselected. Independent delivery cleared that selection and ran the suite on a clean copy.

The prompt specified the missing field and desired default. This experiment measures a known repair and writer selection. No `--probe-inputs`, model-supplied tests, path or line number were used in the prompt. Each task used the same untouched project directory, with a new isolated checkout. This let later decisions see genuine earlier runs. The harness was updated between trials.

## Local observations

| Trial | Result | Tokens | Total | Clean delivery |
|---|---|---:|---:|---:|
| Qwen2.5-Coder 1.5B, original validator | Both proposals rejected, no edit | 614 | 31.668 s | — |
| Qwen2.5-Coder 1.5B, updated validator | 966 passed | 339 | 311.315 s | 287.645 s |
| Gemma 4 E2B | 963 passed, 3 failed | 342 | 365.546 s | 283.542 s |
| Automatic selection, guided Qwen | Focused checks passed, clean suite timed out | 339 | 631.697 s | 604.901 s |

The last three trials produced identical patch bytes. The full suite result controls publication independently on every run. Only the first successful Qwen run in this table qualified. Gemma's failed delivery and the timeout did not add any writer votes. The next automatic selection at that point used calibration. A single eligible observation is insufficient for a verified promotion. Controlled tests separately cover the actual change of winner when enough matching evidence exists. The small sample and varying host load preclude a model speed comparison.

Qwen used llama.cpp with CPU execution and Q4_K_M weights. Gemma used LM Studio. The timed-out trial reached the 600-second pytest limit under high system load. The remaining task budget could not cover another full run, so MODAI preserved the candidate without exporting it. A later implementation change bounds the **optional** low-memory trace on large suites to 45 seconds or one quarter of the remaining budget, whichever is shorter. Full verification still runs with its own budget.

### Reading previous outcomes

With 191 state files present, seven paired reads of the same project returned identical observations. The median was 86.50 ms after clearing the in-process workspace index and 11.43 ms on the immediately following read. The index retains only file metadata and a workspace hash. It never caches a successful verdict. This measurement concerns history lookup, not total task duration or end-to-end speed.

## What the failures showed

1. The first Qwen attempt submitted two proposals. Both were discarded. The validator parsed an `if` header without its body, so even a valid replacement inside it could not pass. A separate regression test reproduced the rejection. The repair now allows only a narrow mapping lookup on the right of a string membership check, retains the condition and key, and compiles the whole source file. The next live proposal used `last.get('reason', '')`. The integrated fix also handles incomplete failure notes and missing test lists.
2. The initial Gemma patch matched Qwen's SHA-256. Three delivery recovery tests failed together despite passing separately. Running the two parametrized export checks before those three tests reproduced all three failures. The recovery module retained a temporary test hook imported during checkpoint creation. It now resolves the replay function from the delivery module at recovery time. The failed trial was never promoted and its original record is preserved.
3. The selection logic previously accepted repeated and stale records and missed replay failures after rollback. Tests now cover deleted and changed patches, multiple observations, mismatched languages and contexts, elapsed time outside delivery, competing model pools, failure records and explicit model choices. An in-process index skips rereading unrelated workspaces while checking fresh patch bytes on matching runs.

## Cloud scope

We attempted Auto Mode separately with the requested IDs `openai:gpt-6.3-astra` and `anthropic:claude-opus-5-5` and a 6,000-token limit. Neither credential was available. Both attempts stopped before the first provider request and used zero cloud tokens. Previously these failures reported a local server error after preparing a checkout. A new task now checks the selected credential before cloning. The CLI identifies the provider and points to `/cloud setup`. A missing credential never triggers a provider switch.

Separate automated tests supplied simulated OpenAI and Anthropic responses to the two transports. They exercised real Git isolation, edits, pytest, clean delivery and provider identity accounting in a small Python project. The tests do not establish that the requested models are available to an account or measure their coding quality, cost or speed.

## Reproduction

From a clean checkout of this update, use a separate benchmark directory. Keep the updated MODAI executable on PATH. Install the repository test dependencies and review the project commands before granting trust. This creates a local fixture commit, leaving the source repository unchanged.

```bash
source_repo=$(git rev-parse --show-toplevel)
benchmark=$(mktemp -d)
git clone --quiet --no-hardlinks "$source_repo" "$benchmark"
cd "$benchmark" || exit 1
git remote remove origin
git checkout --quiet --detach 3ab6008dcd41003d4e9d32714bdf40d9801a42fd
cat >> tests/test_direct_delivery.py <<'PY'


def test_handoff_missing_reason_preserves_failed_node(tmp_path):
    from modai.core.handoff import summarize

    state = dict(
        workspace=str(tmp_path),
        status="needs_attention",
        verification={"verdict": "FAIL"},
        attempt_failures=[{"check": "pytest", "tests": ["test_cart.py::test_sum"]}],
    )
    result = summarize(state, "trial", "guarded")
    assert result["next"] == "Reproduce and resolve test_cart.py::test_sum"
    assert result["last_verified"] is None
PY
git add tests/test_direct_delivery.py
git -c user.name=Demo -c user.email=demo@example.invalid commit -qm 'Regression for a partial failure record'
export PYTEST_ADDOPTS="-k 'test_handoff_missing_reason_preserves_failed_node or test_handoff_keeps_previous_hash_and_failed_tests_separate'"
python3 -m pytest -q --tb=short
```

The focused run should have one failure. Choose the actual installed GGUF path. Use the [calibration procedure](preflight-pilot.md#repeat-the-test) for both profiles and keep LM Studio running for Gemma. Review changes in the run directory. Leave the benchmark checkout unchanged between attempts.

```bash
export MODAI_HARNESS_MAX_TURNS=8 MODAI_LLAMA_GPU_LAYERS=0
model="$HOME/.lmstudio/models/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf"
task="Find and fix a Python bug in MODAI. In the failing test for a missing reason, treat the absent failure reason as an empty string and keep the failed test name for resuming. Do not edit tests. Verify the result."
run_trial() {
  modai --auto-mode --allow-write --trust-project-commands --cycles 2 \
    --max-hours 0.2 --model-timeout 120 --language en --local-first \
    --no-internet --low-memory --num-ctx 4096 --model-max-output 384 "$@" "$task"
}
run_trial --gguf "$model"
run_trial --model lmstudio:google/gemma-4-e2b --dynamic-load
run_trial --explain-model
run_trial --auto-model
unset PYTEST_ADDOPTS
```

To check the order dependency on the updated harness, run the following from the source repository in a fresh Python process.

```bash
cd "$source_repo" || exit 1
python3 -m pytest -q --tb=short \
  tests/test_direct_delivery.py::test_real_export_requires_clean_replay \
  tests/test_auto_delivery_retry.py::test_restart_without_model_replays_frozen_candidate \
  tests/test_auto_delivery_retry.py::test_resuming_delivery_does_not_start_any_model \
  tests/test_auto_delivery_retry.py::test_timeout_from_prior_version_recovers_from_clean_source
```
