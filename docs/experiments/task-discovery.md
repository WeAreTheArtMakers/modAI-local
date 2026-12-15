# Autonomous task discovery · MODAI 6.6.0 developer pilot

Can a short description lead to a tested patch without the user naming a file, symbol or test? We used two controlled regressions on snapshots of MODAI and a clean control. No model received a reference patch. The local controller located candidate functions. The models selected constrained edits using the resulting code, test examples and feedback. These results measure the complete workflow. They do not establish general code-generation accuracy or the ability to find unknown defects in arbitrary projects.

[Download per-run measurements, including rejected attempts](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.6.0/task-discovery.json)

## How discovery works

1. Index protected pytest files in a clean Git project. Support ordinary top-level tests with a direct import, a direct call with literal positional inputs and a simple equality or truth assertion. Search in the repository root and `src/`. Rank matches by words in the symptom, giving extra weight to matching test strings. `Fix all failing tests` requests a bounded sample without keywords.
2. Run at most 16 matching test nodes in one disposable Git copy. Match an assertion traceback to an observed call from that assertion, including the project path and the first line of the function. Skips, setup errors and shadowed imports cannot supply this evidence. Insufficient evidence pauses the task before generation.
3. Order up to 12 targets by dependencies. Reproduce the failure before requesting an edit. Where possible, ask for one text method, comparison connector or integer scale. For a scale, the first request can draw on positive integers from the input data. A retry may supply another value. For text operations show their effects on a short example and exclude rejected methods. The model never gets to select a new file.
4. Test each proposal with the earlier checks in a throwaway copy. Replay up to three supported examples per stage in reverse order. When a prerequisite already resolves a dependent failure, retain its passing check without editing that file. Recheck the saved prefix on resume. The final combined patch must pass the configured project checks in a fresh copy.
5. Inspect `discovery`, `staged` and `delivery` with `modai --inspect-run RUN_ID`. The run tracks the original commit and protected inputs, selected and failing counts, matching lines, accepted file hashes and rejection reasons. On resume, keep the flags and model but omit `--discover` and replace the prompt with `--resume RUN_ID`.

Discovery skips oversized files (256,000 bytes), caps the cumulative test index at 12 MB and requires a unique single-line return in a short top-level function. The observation batch has a 90-second ceiling. Cycles, multiple repair targets in one file and complex test idioms need another workflow. The first 16 matches may miss other failures. Tests and proposed code execute with user permissions. Only use trusted repositories.

## Reproduction

Use an independent, newly created clone per run. Keep the MODAI 6.6 command outside the target tree. We used a 16 GB Apple M1 Pro, llama.cpp, a 4,096-token context, one delivery worker and no cloud. Qwen2.5-Coder-1.5B-Instruct Q4_K_M ran with `MODAI_LLAMA_GPU_LAYERS=0`. Gemma 4 E2B Q4_0 used `auto`. The benchmark called the CLI entry point with a separate run directory and fresh settings per trial, eight harness turns and visual review off. Power, memory and thermal guards stayed enabled.

```bash
export MODAI_HARNESS_MAX_TURNS=8 MODAI_DELIVERY_WORKERS=1
# Set PROJECT to a fresh fixture, MODEL to the GGUF file and TASK to a prompt below.
modai --workspace "$PROJECT" --auto-mode --discover --mode solo --gguf "$MODEL" \
  --allow-write --trust-project-commands --no-internet --local-first --low-memory \
  --num-ctx 4096 --cycles 2 --max-hours 0.15 --model-max-output 256 \
  --model-timeout 125 --language en --resume-automatically "$TASK"
```

### A · Two interacting regressions

> Fix two regressions. A completed session with failed checks or an unfinished session with passing checks must never count as a success. Unicode case-insensitive matching must normalize Straße and STRASSE to the same lowercase token.

Run `python scripts/staged_fixture.py "$PROJECT"` from a full MODAI clone. It builds tree `66ce5224a05d1774231dd0d434b3ea82c1beabd2` from revision `fc41bf5`, replacing an AND with OR and Unicode case folding with uppercasing. The fixture adds two direct tests and one integration test, plus seven existing distribution checks. Baseline **3 failed, 7 passed**. The controller found both direct failures. The integration test remained a separate check on the combined result.

### B · One regression using existing MODAI tests

> Fix history aging. The contribution of a change should halve each week and be shared across affected symbols.

In a disposable clone detached at `031f612`, change `-age_days / 7` to `-age_days / 14` in `modai/quality/change_history.py`. In `pytest.ini` replace `testpaths = tests` with `testpaths = tests/test_change_history.py tests/test_macos_distribution.py`. Commit those two changes locally. Tree `4cb9b29d96f3fa91546673f85768fe71f84716f5` has **1 failed, 13 passed**. No test code changed. We also checked the failed assertion separately with the original test configuration, and confirmed it passed on the original source.

### Clean control and failed attempts

The A prompt on unmodified `031f612` selected one eligible test and found no matching failure. The controller paused in 2.196 s with zero inference tokens and no patch. The absence of a witness says nothing about tests outside the sample.

Early A trials stalled after a rejected Boolean expression or repeated use of `lower()`. We narrowed the response format and kept failed choices out of subsequent suggestions. During an intermediate Qwen run the system load guard paused after the first file. A manual resume reused that verified file. The two invocations took 49.707 s combined, excluding the wait between them. In B, both initial full-expression attempts failed. Retaining the weekly requirement and asking for the missing scale let the models keep the rest of the formula intact.

## Final trials

| Task | Model | Discovery batch | CLI wall time | Local tokens | Clean verification | Passed |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| A | Qwen | 1.007 s | 25.480 s | 787 | 2.722 s | 10/10 |
| A | Gemma | 0.926 s | 26.742 s | 530 | 2.486 s | 10/10 |
| B | Qwen | 0.902 s | 30.900 s | 215 | 9.516 s | 14/14 |
| B | Gemma | 0.861 s | 55.300 s | 241 | 10.191 s | 14/14 |

The same patch bytes passed for both models within each task. Qwen retried the text operation in A. Gemma automatically resumed under system pressure in B. Wall times include discovery, model startup, retries and delivery, excluding the external readiness wait before each launch. Each cell represents one measured trial. The very small workloads and different runtime settings preclude ranking the models.

These runs preceded a final fix pinning pytest observation to the checkout root when temporary copies sit under another pytest project. We test that layout separately. The 10 and 14 checks above belong to scoped repair fixtures. The release regression suite runs separately on the complete MODAI source.
