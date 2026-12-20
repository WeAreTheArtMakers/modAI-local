# MODAI 6.20 · Adaptive dense weights on a 16 GiB M1 Pro

[Measured results](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.20.0/results.json) · [Metal build and probe](../../scripts/compact/README.md) · [Reproduction fixture](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.20.0/patch-memory-replay.zip)

## What changed

In the [6.19 run](adaptive-prefill.md) dense segments requested 110.41 GB across 55 completed chunks, more than the expert and projection reads combined. The new cache handles dense weights from a single immutable window. It can reuse the tail of the existing staging buffer, then request macOS purgeable pages. A stale or adverse sample resets the allowance. The original expert cache, full vocabulary and local resource guards remain in place.

The first prototype kept all slots in purgeable memory. On this busy host macOS discarded all eight attempted reuses in the small comparison. All bytes were recovered from the file. The revised implementation borrows up to one quarter of the existing 128 MiB Metal staging buffer first. A wider segment revokes every alias before an overwrite. A purged page now triggers a four-pass backoff for the purgeable tier.

## Isolated byte comparison

We used the Qwen4-35B-A3B Compact v3 conversion on the internal SSD, starting at offset 25,559,040 in the 17 MiB `blk.0.attn_qkv.weight` tensor. The test selects four 4 MiB blocks. Each pass checks all four blocks byte for byte against independent direct reads. The control disallows reuse. The second condition allows 16 MiB during passes 1–4, then forces the budget to zero. Both use the same data and a separate 64 MiB scratch allocation. The real sampling policy is tested separately.

| Pass | Control read | Adaptive implementation under a fixed test budget | Explanation |
| --- | ---: | ---: | --- |
| 1 | 16 MiB | 16 MiB | First observation |
| 2 | 16 MiB | 16 MiB | Repeated blocks admitted |
| 3 | 16 MiB | 0 MiB | Four cache hits |
| 4 | 16 MiB | 0 MiB | Four cache hits |
| 5 | 16 MiB | 16 MiB | Four slots released |
| Total | 80 MiB | 48 MiB | 32 MiB of logical reads avoided |

All 40 comparisons matched. The totals exclude the reference reads. The 40% reduction applies to this repeated byte range only. The probe cannot establish a reduction in physical SSD traffic, generation latency or swap writes.

## Auto Mode protocol

We used the [6.19 Python exercise](adaptive-prefill.md) with Git tree `a45fd99f598e3b6cfbd242bca6e7b80f7a6f1332`. This is a directed repair with a known file, function and insertion line. It starts at 8 of 14 passing tests. The sole writer is Qwen4 35B Compact v3 with Q4 PLE. We disabled earlier project hints, fallback models and network research. The server binds only to the local loopback interface. Start the separate lab in a disposable directory. Only trust project commands in a repository you have reviewed.

```bash
export MODAI_STRATA_PORT=18089
modai --workspace "$PWD" --auto-mode --mode solo --no-internet --allow-write \
  --trust-project-commands --no-visual-review --no-project-memory --cycles 2 \
  --max-hours 0.25 --model-timeout 420 --num-ctx 2048 --low-memory \
  --model strata:qwen4-35b-a3b-compact \
  "Edit only modai/models/experience.py. In per_delivery(costs, wins) insert before line 49 a guard returning {} unless wins is a strictly positive integer. Reject booleans, floats, strings and None."
modai --strata-cache-report "$RUN/native.log"
```

A separate supervisor checks the machine before launch and can stop only the test server. MODAI independently checks actual generation before sending the task. A memory pause, incomplete response or passing readiness check cannot establish that the writer delivered a repair. The [release measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.20.0/results.json) distinguish machine observations, completed native steps and verified deliveries. The CLI report summarizes complete dense and timing records only, with no inference, prompts or model paths in its output.
