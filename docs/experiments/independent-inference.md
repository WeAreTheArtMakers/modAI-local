# MODAI 6.25 · Independent CPU projection and sequential QuickCount runs

[Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.25.0) · [Run data](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.25.0/results.json) · [Tests only](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.25.0/quickcount-replay.zip) · [Lab instructions](../../scripts/compact/README.md)

**No verified QuickCount patch was delivered.** The main gain was recognizing an unsuccessful generation earlier and avoiding a second heavy model load when the user explicitly authorized a smaller writer. This remains a supervised developer experiment.

## Independent inference checks

On an Apple M1 Pro with 16 GiB unified memory and internal SSD we used the same fixed inputs as [6.24](conversion-integrity.md). The three prompts have 26, 37 and 71 IDs. The private Metal probe captured each final activation immediately before the output projection and returned three complete next-token score vectors. Acquisition took 125.846 seconds including admission.

A CPU process decoded the Q8_0 blocks directly from the converted GGUF in 512-row batches and used float64 products and reductions. This path shares the converted weights and the incoming activation with Metal. It uses separate arithmetic and no Metal projection kernels or Metal tile offsets.

| Measurement | Result |
| --- | --- |
| Compared scores | 3 × 248,320 |
| Top token agreement | 3 of 3 |
| Largest absolute difference | 0.00000190735 |
| Largest row RMSE | 0.00000026346 |
| CPU projection and comparison | 8.982 s, then 10.863 s on the same captures after final parser changes |
| Acceptance limits | Identical top token, maximum absolute error ≤ 0.002 and RMSE ≤ 0.0002 per row |

All three Metal rows were also byte-identical to the saved 6.23 paged probe. That probe shares the Metal kernels. The external row reader was checked with those rows and with malformed fixtures. **Independent validation of the entire transformer is still open.** We had no second compatible full-model implementation for these exact Compact v3 weights. The results do not rule out an upstream attention, state, conversion or quantization issue.

## QuickCount protocol

A clean Git tree contained only the original three tests. All failed before generation in 2.39 seconds because no app existed. The test SHA-256 stayed `6d10cf0baf2250f2b6380c614dd3d31c1c959b9610079777633afa1ce5a8633b`. The task was unchanged.

> Create a macOS AppleScript app. Ask for text in a dialog, then show only its word count in a second dialog. Use built-ins. At most four lines.

The primary used Qwen4 35B A3B Compact v3, PLE Q4, a 2,048-token context, a 64 MiB dense cache ceiling and at most 256 generated tokens per attempt. We supplied no implementation or example. The advisory AppleScript challenge failed. We kept `--compact-quality report` to measure recovery. With `strict`, this signal stops the run before writer admission.

### Qwen4 alone

The engine restarted after token one and verified 71 cells. The governor resumed all four holds. Direct, concise and feedback generations each looped. Counting the decision to reject a proposed token, the guard needed **14, 12 and 31 ranked steps**. The last 6.24 run used 33, 89 and 105. These observations amount to 57 versus 227 decisions, about 75% fewer. Logical dense reads were 166.00 GB versus 501.77 GB. These counters include readiness and exclude expert and vocabulary reads. They cannot measure physical SSD traffic or wear.

### Optional second writer

The installed Qwen2.5-Coder 1.5B Instruct Q4_K_M completed its CPU-only llama.cpp calibration in 26.117 seconds. It qualified for guided JSON at 4,096 tokens. It had no direct tool authority. MODAI checks the chosen file, calibration and headroom, accepts at most two bounded drafts and validates each new proposal in a disposable checkout. The alternate writer receives the task and typed evidence. The last two runs also used four short positive text constraints automatically extracted from the previously failing protected tests. No test was rewritten, and no complete source was provided.

| Development run | Seconds | Outcome |
| --- | ---: | --- |
| Qwen4 alone | 284.744 | Three cycles |
| Sequential, fresh Metal admission | 249.287 | First GGUF draft compiled but failed dialog flow and standalone checks. Second failed syntax. |
| Identical task, learned skip | 12.147 | Same two draft digests, same failures, no Metal load |
| Secondary draft history | 11.714 | Syntax error, then duplicate |
| Admission held | 7.454 | No draft admitted after resource and calibration checks |
| Admission recheck | 15.510 | Duplicate, then syntax error |
| Bounded test evidence | 13.966 | Two syntax errors |
| Final compiler location handling | 16.291 | Duplicate, then compiler error on line two |

These are sequential development measurements with shared failure history. They are not independent benchmark repetitions. In the second session, 233.301 seconds went to readiness and the governor resumed 21 holds. In the next session, the same two GGUF draft hashes were observed without another Metal startup. The shorter time represents a faster failed attempt. None of the eight sessions produced a passing delivery. No interactive app was launched. Cloud token use was zero and the original checkout remained clean.

## Operational guidance

Use the primary-only command when comparing models. Use the separate orchestra flag when you accept a second local writer. A failed result always leaves the acceptance checks in force. Stop after repeated failures and change the writer or investigate a full-model reference before increasing the time or SSD budget.
