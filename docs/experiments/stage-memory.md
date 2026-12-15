# MODAI 6.4.0 · Stages, rehearsal and resource recovery

15 December 2026 · Developer pilot · macOS on a 16 GB M1 Pro

## What ran

The 6.4 controller ran the [controlled MODAI regression](model-transfer.md) from the 6.3 experiment. The disposable fixture comes from MODAI 6.2.0. Its version parser compares strings instead of integers, the input parameter has been renamed and pytest discovery is limited to the seven unchanged macOS distribution tests in that fixture. The unmodified product test suite is run separately in GitHub Actions.

Both Auto Mode runs used the same fixture tree, an explicit local writer, a 4,096-token context, a 384-token output cap, one delivery worker, two continuation cycles and automatic resumption. No cloud writer, internet research or custom probe inputs were used. Both used automatic retrieval from the same previously verified Codex example. The task identified the function and file. No independent bug discovery, model training or unattended overnight reliability was measured.

| Writer | Elapsed seconds | Reported local tokens | Result |
|---|---:|---:|---|
| Qwen2.5-Coder 1.5B Q4_K_M, llama.cpp CPU | 75.105 | 3,279 | One edit. Seven tests passed in a clean copy. Replay took 2.622 s. |
| Gemma 4 E2B MLX 8-bit, LM Studio | 100.136 | 0 | Paused after two load attempts. No patch. |

The fixture started with two failures and five passes. Before requesting an edit, MODAI reproduced the selected failure and tried the adapted pattern in another disposable tree. Both the ordering test and a second test for malformed input and component preservation passed. The prompt contained one 181-byte example. Qwen submitted its own change to the return expression.

```diff
-    return tuple(tag_text.split("."))
+    return tuple(map(int, tag_text.split(".")))
```

For Gemma the controller released the model, observed three quiet samples in 9.401 s and resumed the same session. After the second load it could not establish a stable window. The resource guard paused before a response. This is an observed limit on this machine. The experiment gives no verdict on Gemma's coding quality. Switching to a smaller writer was exercised with controlled telemetry in tests, not in this explicitly pinned run.

## Long history experiment

Run from a checkout with the optional Python `tokenizers` package and a local tokenizer file.

```bash
python scripts/benchmark_stage_window.py --tokenizer /path/to/tokenizer.json
```

The seeded dataset included 300 sessions with 100 module names, shuffled verified revisions, drafts and unrelated messages. The Gemma 4 E2B tokenizer counted 1,000,108 tokens. The database was reopened before querying. Each query named the relevant file and had a 512-byte allowance. This tests retrieval by known identifier. It does not measure free-form reasoning over a million tokens.

| Retrieval strategy | Correct first result | Old or draft records retrieved | Median | p95 |
|---|---:|---:|---:|---:|
| Initial combined query | 100/100 | 0 | 110.081 ms | 118.590 ms |
| Active module first | 100/100 | 0 | 1.095 ms | 1.669 ms |

The focused strategy returned fewer excerpts in this corpus, at most 46 bytes. The two timings come from separate development runs. The script reproduces the final strategy. No generation speedup can be inferred from retrieval latency alone.

## Boundaries

- The planner schedules up to twelve explicit work items. Static imports can miss dynamically loaded modules. It records up to four related test files and follows up to 48 supporting files for a step receipt. Larger sets do not receive a receipt. A fingerprint only establishes continuity of tracked bytes.
- The transfer rehearsal supports the same narrow expressions as 6.3. It checks up to two directly related, undecorated pytest functions in the selected test file. A failed rehearsal prevents the candidate from reaching the model. Normal checks still apply after editing.
- Pressure recovery is bounded by the original deadline and cycle budget. A smaller writer must be revalidated, at least 10% smaller and compatible with the current context. No automatic change of writer occurs after a partial edit, with pinned transfer evidence or with an explicit writer.
- Cost comparisons use eligible tested attempts, including verified failures, divided by verified deliveries. They exclude pauses and missing data. This is not an invoice. Assisted results do not promote an unassisted writer.

[Sanitized measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.4.0/stage-memory.json) · [Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.4.0)
