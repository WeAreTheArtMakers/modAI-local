# MODAI 6.43 · Resumable inference and one-pass prompts

[Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.43.0) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.43.0/results.json) · [6.42 experiment](dependencies642.md)

Both DeepSeek Auto Mode tasks that [6.42 left paused](dependencies642.md) were resumed and delivered. The hardware, GGUF, worker build, 1,024-token context, 128 MiB expert cache, commits and contracts are the same as before. Nothing was pushed to the upstream projects.

| Run | Input / output tokens | Worker reads | Elapsed | Result |
| --- | ---: | ---: | ---: | --- |
| 6.41 toolz | 102 / 49 | 131.68 GB | 163.8 s | PASS |
| 6.43 toolz, stopped by pressure | 102 / 33 saved | 41.77 GB after calibration | 549.6 s | Paused, progress kept |
| 6.43 toolz, resumed | 13 new tokens | 12.47 GB | 354.6 s | PASS, 197 tests, 1 skipped |
| 6.41 more-itertools | 93 / 73 | 145.19 GB | 185.8 s | PASS |
| 6.43 more-itertools | 93 / 59 | 60.03 GB | 365.9 s | PASS, 785 tests |

Reads after calibration fell from 276.87 GB to 114.27 GB, or 58.7%. The two calibration prompts, which 6.41 had cached before its runs, read another 20.24 GB. They read 54.46 GB in 6.42. The figure for the interrupted worker is its last sample before the stop and may miss a small remainder. An earlier attempt found no quiet window in 361 seconds and started no model. The stopped worker saved every eight tokens. We shortened the interval to four before the resumed run.

Prompt evaluation read 8.79 GB for 102 tokens and 7.97 GB for 93 tokens. Generated tokens still read about 0.87 GB each, so long answers save proportionally less. The answers in 6.43 were 17 tokens shorter in total. That accounts for roughly 15 GB of the difference.

**The new runs took longer.** Other applications kept the load average between 12 and 25 and caused swap-outs even when no model was running. The time includes waiting for capacity. To check whether the wide prompt pass slows generation, we alternated both widths on an 18-token prompt with twelve greedy output tokens.

| Prompt width | Runs | Prompt reads | Prompt time | Time per generated token |
| ---: | ---: | ---: | ---: | --- |
| 1 (6.42 profile) | 4 | 14.2 to 15.4 GB | 16.7 to 53.4 s | 4.36, 1.68, 1.24, 0.83 s |
| 128 (6.43 profile) | 3 | 6.3 to 6.4 GB | 12.7 to 19.5 s | 4.91, 3.93, 0.88 s |

All seven outputs were identical. The wide pass read less than half as much even for this short prompt. Generation time varied five-fold with the background load at both widths. At the quietest moments both profiles needed about 0.85 s per token. The sample is too small to exclude a slowdown under pressure. Six more planned runs did not produce a measurement. Five found no quiet window, and one had no saved state to restore.

**Resume check on real weights.** A 312-token prompt spanning three blocks was evaluated, and the worker was killed after nine output tokens. A new worker restored 320 cached tokens and finished. The text, token count and stop reason matched an uninterrupted run exactly. This is one prompt, not a proof for every input.

## Why a prompt was so expensive

DeepSeek Coder V2 Lite routes every token to 6 of 64 experts in 26 blocks. That is about 0.89 GB of quantized weights per token without a cache. Until 6.42 the predictive profile evaluated the prompt one token at a time, because a two-token batch did not fit the small device banks. Each token evicted experts that a later token needed again. A prompt of 102 tokens could therefore request far more than the 9.53 GB of all experts together.

A 128-token block takes another route that the pinned llama.cpp worker already has. The block visits one layer at a time. A layer whose distinct experts exceed the device bank is computed on the CPU from the memory-mapped file. Each routed expert is needed once per layer, so one block cannot need more than the full set of experts once. The pages belong to the model file and are clean, so macOS can drop them without writing swap. Token generation still uses the device banks and direct reads. The model, quantization, routing rules and number of experts per token do not change. A different batch width can change floating-point rounding, so an answer may differ from that of 6.42.

## What the journal stores

`~/.modai/journal-v1` holds one state file and one small record for a paused task.

1. Each completed 128-token prompt block is saved. The last block is saved together with the first answer token.
2. The answer is generated in windows of four tokens. Each window is saved. A stopped worker loses at most the current block or window.
3. `--resume RUN_ID` restores the attention state and the saved tokens. Sampling uses a seed derived from the position, so a resumed run draws from the same sequence.
4. A new run without `--resume` can reuse an evaluated prompt but samples a new answer. `--fresh-inference` reads no record.

A record matches only the same model file, worker, context, workspace, commit, contract and exact prompt tokens. SHA-256 is checked before and after the copy. Damaged, foreign or expired records are discarded and the prompt is evaluated again. A failed save keeps the previous record and does not stop generation. Files are private to the user and share a 128 MiB limit. Records older than 24 hours are never restored and are deleted at the next use. They are removed when a task completes or is rejected. They contain the prompt and partial code in recoverable form. Use `--no-project-memory` without `--expert-trace` to disable the journal.

This replaces the earlier rule that partial answers are always discarded, for this workflow only. A resumed program must still pass syntax, acceptance, project tests and clean delivery.

## Swap-aware windows and read forecasts

Between windows MODAI checks the last memory sample. If the Mac is writing 512 or more pages per second to swap, no new weight read is requested until the rate falls below 128. After 45 seconds MODAI saves nothing further, stops the worker and pauses the task. Critical heat, load and low memory still stop the worker at once. The limits for starting a model are unchanged. With a journal, a worker may recover from up to 24 pauses instead of four short and two long ones. A pause that does not recover still ends the run.

Before generation MODAI prints a read forecast. The prompt part is an upper bound from the weight layout. The rate per generated token is the median of earlier windows with the same model and worker. Without history it uses the layout. If the measured rate shows that even a 16-token answer exceeds the remaining `--io-budget-gib`, the model call is not started.

## Reproduce

The 6.42 worker is still current. No new native build is required. Use the [6.42 setup](dependencies642.md#reproduce-on-an-apple-silicon-mac) and run the same command. After an interruption repeat it with `--resume RUN_ID`. Inspect `metal.journal`, `metal.forecast` and `metal.calls` in `state.json`.

Counters are samples of `proc_pid_rusage` for the worker process. They are not device totals or a measure of SSD wear.
