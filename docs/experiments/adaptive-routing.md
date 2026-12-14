# Adaptive routing on MODAI's own repository

14 December 2026 · Apple M1 Pro · 16 GiB · Python 3.12 · 4,096-token context · offline

[Run records and patch digests](adaptive-routing.json) · [Usage](../../README.md#adaptive-routing-during-auto-mode) · [Earlier preflight pilot](preflight-pilot.md)

## Repair task

An incomplete entry in a calibration report could prevent MODAI from selecting the next valid writer. Each run started from a separate clone of [8640077](https://github.com/WeAreTheArtMakers/modAI-local/commit/864007773632df7eb7b3ded792bc24d203bac694) plus one regression test. The implementation was unchanged. The new test failed with `KeyError` at `modai/models/calibration.py:173`. One neighboring test passed, with 930 deselected in 1.82 seconds.

The prompt described the expected behavior. A pytest filter narrowed discovery to those two tests. There was no `--probe-inputs`, file path, line number or suggested edit in the task. This measures repair of a known failure. It does not measure open-ended bug discovery.

| Writer | Result | Local tokens | Total | Clean delivery | Share |
|---|---|---:|---:|---:|---:|
| Qwen2.5-Coder 1.5B, first attempt | Same exception, rolled back | 271 | 17.241 s | — | — |
| Qwen2.5-Coder 1.5B, fresh run | 932 passed | 268 | 250.265 s | 232.615 s | 92.95% |
| Gemma 4 E2B, pinned | 932 passed | 256 | 263.065 s | 223.883 s | 85.11% |
| Auto selection → Gemma 4 E2B | 932 passed | 256 | 285.686 s | 224.674 s | 78.64% |

Qwen ran on llama.cpp with Q4_K_M weights and GPU offload disabled. Gemma ran on LM Studio with 8-bit weights. Each successful run needed one model request and one edit. Each clean delivery ran the full suite on three workers, including the new test. Each patch digest matched the exported file. `git apply --check` passed against the corresponding untouched source. Only `modai/models/calibration.py` changed in the isolated checkouts.

The first Qwen condition read `result['model']` before checking whether the key existed. The failed replay restored the original file. The new check rejects this particular repetition before writing and requests a fresh proposal. A scripted regression test exercises the bad response and its recovery. In the next live run Qwen independently proposed a valid membership test on its first try. Both Gemma runs produced the same patch using `result.get("model")`. The integrated fix also validates malformed rows, task data and timing fields before ranking.

The harness evolved between runs. The final run released the MODAI-owned Gemma instance before replay. LM Studio showed no loaded models during delivery. Delivery remained about 224 seconds for both Gemma runs and the final run took longer overall. The smaller percentage does **not** establish a speedup. No tests were omitted to reduce the duration. The 932-test count belongs to the benchmark revision, separate from regression testing the updated harness.

## Controlled transfer between two live models

The repository repairs succeeded without a transfer. To test recovery separately, we used the [two-test manifest pilot](preflight-pilot.md#repeat-the-test) with the same measured profiles. A process-local test hook put guided Qwen first in the ranking. After inference it cut each of Qwen's first two responses in half and marked it truncated. No model weights, stored calibration results or test expectations were altered. Gemma's response was used as received.

| Trial | Observation | Local tokens | Time |
|---|---|---:|---:|
| Before memory rechecks | Both replies discarded, no edit or transfer | 562 | 10.053 s |
| Instrumented retry | The host reported 50% free at selection and 37% at refresh. No writer fit. | 561 | 9.469 s |
| Bounded memory rechecks | Seven rechecks, Gemma admitted at 46% free, 2 tests passed | 835 | 68.555 s |

The first two trials kept clean checkouts and exported no patch. In the third, MODAI waited seven two-second intervals, rechecked the inventory, spent one cycle and reproduced the same traceback. The harness verified that the checkout was still clean before accepting Gemma's response. Gemma made one edit, `entry.get('manifest', {})`. The two discarded requests used 268 and 294 tokens, and the successful request used 273. The same run retained all 835 tokens. Clean delivery took 2.45 seconds. The test file stayed intact.

The percentages are macOS system readings. Other processes, including tests, affect these readings. Only the response cuts and initial ranking were forced. The memory samples were real. This small experiment cannot establish an overnight success rate or a comparative model ranking.

## Repeat the repository repair

Use the updated MODAI executable outside the test checkout. Install the project's test dependencies and inspect its commands before trusting them. Create a fresh local clone and add the regression test to the old revision.

```bash
baseline=$(mktemp -d)
git clone --quiet https://github.com/WeAreTheArtMakers/modAI-local.git "$baseline"
cd "$baseline" || exit 1
git checkout --quiet --detach 864007773632df7eb7b3ded792bc24d203bac694
cat >> tests/test_local_calibration.py <<'PY'


def test_anonymous_profile_does_not_discard_healthy_writer():
    bad = good()
    del bad["model"]
    report = dict(
        version=2, hardware=cal.hardware(HOST), time=time.time(), results=[bad, good()]
    )
    rows = {MODEL: (cal.GIB, "digest", False)}
    selected = cal.candidates(report, rows, HOST, 4096, [MODEL])
    assert [r["model"] for r in selected] == [MODEL]
PY
git add tests/test_local_calibration.py
git -c user.name=Demo -c user.email=demo@example.invalid commit -qm 'Reproduce incomplete profile'
export PYTEST_ADDOPTS="-k 'test_anonymous_profile_does_not_discard_healthy_writer or test_non_matching_results_are_never_recommended'"
export MODAI_HARNESS_MAX_TURNS=8 MODAI_LLAMA_GPU_LAYERS=0
python3 -m pytest -q --tb=short
```

Expect one failure. Use an installed local GGUF path for `MODEL` and start LM Studio for Gemma. Run [calibration](preflight-pilot.md#repeat-the-test) ahead of automatic selection. Current versions include all the fixes, so an exact replay of earlier failures is not expected.

```bash
MODEL="$HOME/.lmstudio/models/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf"
task='Find and fix a bug in MODAI. Ignore calibration records without a model identifier while retaining valid writer profiles. Preserve existing behavior. Do not modify tests. Verify the fix.'
run_repair() (
  trial=$(mktemp -d) && git clone --quiet --no-hardlinks "$baseline" "$trial" && cd "$trial" || exit 1
  git remote remove origin
  modai --auto-mode --local-first --no-internet --allow-write --trust-project-commands \
    --low-memory --num-ctx 4096 --cycles 2 --max-hours 0.2 --model-timeout 120 \
    --model-max-output 384 --language en "$@" "$task"
)
run_repair --gguf "$MODEL"
run_repair --model lmstudio:google/gemma-4-e2b --dynamic-load
run_repair --auto-model
```

From the updated MODAI source tree, unset `PYTEST_ADDOPTS` and run `python3 -m pytest -q tests/test_adaptive_routing.py tests/test_local_calibration.py` to test the routing policy without model access.

## Regression checks on the updated harness

On the same Mac, 71 focused tests passed in 5.57 seconds. The full local run with `python3 -m pytest -q --tb=short -n 3 --dist=loadfile` passed all 965 tests in 209.04 seconds. These checks cover guided retries, clean handoff, exhausted deadlines, missing profiles, persistent pressure, pinned choices, borrowed models, test integrity and isolation. The focused tests are included in the full count.

## Cloud scope

The requested identifiers `gpt-6.3-astra` and `claude-opus-5-5` were passed separately to API calibration with a 6,000-token cap. Both stopped at `missing_api_key` before a provider call. No provider confirmed either identifier. No latency, quality or price was measured for either model. Separate simulated HTTP responses exercised request formatting, token accounting and cost arithmetic. [API setup and command](../../README.md#optional-api-calibration).
