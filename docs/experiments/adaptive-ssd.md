# MODAI 6.14 · Adaptive Expert Cache, local routing and verified step memory

## Where the bytes go

The test model is Qwen4-35B-A3B UD-IQ2_XXS. The verified two-file set occupies 23,396,782,368 bytes. The [6.13 experiment](ssd-magnitude.md) covers the GGUF tensor layout. The model is a mixture of experts. Its total parameter count, active parameters per token, file size and resident memory describe different quantities.

| Data | Owner and placement in this build |
| --- | --- |
| N-gram embeddings | llama.cpp maps the model and reads embedding rows on demand. |
| Routed expert weights | Host-side expert weights with a bounded Metal cache. MODAI requests direct expert I/O and records whether llama.cpp confirms it. |
| Attention KV | llama.cpp manages Q8 K and V caches. No raw-device KV offload is performed. |
| Draft tokens | Optional pattern matching in the existing model context. No auxiliary weights are loaded. |
| Project evidence | SQLite in the local MODAI memory store, separate from model weights and attention state. |

### MFlashKV

MiniMax's [MFlashKV design](https://github.com/MiniMax-AI/MFlashKV/blob/839b4521682330b5d88a4cdbbef593831fce250f/DESIGN.md) groups requests per link, submits work and checks completion per item. Its [local NVMe path](https://github.com/MiniMax-AI/MFlashKV/tree/839b4521682330b5d88a4cdbbef593831fce250f) uses a Linux controller target and CUDA. Apple Metal and a mounted USB filesystem need a different path. MODAI borrows the bounded submission and completion pattern. It opens existing GGUF files read-only, samples aligned 4 KiB ranges inside expert tensors and rejects short reads. At most two reads are outstanding and 16 samples are requested. No kernel driver, disk takeover, raw write or external service is needed.

The probe is a short file test. It requests an uncached hint on macOS when available. It cannot establish hardware queue latency, cache hit rate or sustained tokens per second. The p95 value with 16 samples is the slowest sampled request.

### Strata and Qwen4

The supplied transcript reports an RTX 4060 result. Its GPU, host RAM, quantization and workload differ from this Mac. We have not independently replicated its speed or quality claims. [Strata's Qwen4 guide](https://github.com/Niko1221/Strata/blob/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2/docs/QWEN4_35B.md) describes separate embedding placement, expert caching and speculative lookup. The [Mac guide](https://github.com/Niko1221/Strata/blob/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2/docs/MAC.md) describes a dedicated Metal backend and streamed experts. The published measurements include other machines. No conversion is implied for an existing GGUF pair.

- Choose the separate Strata route with `modai --strata-models` and `--model strata:ID`. The [local server contract](https://github.com/Niko1221/Strata/blob/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2/terminal/serve/server.py) exposes loaded text models, context limits and output limits. MODAI checks the selection before sending prompts, disables redirects and environment proxies and sends no cloud token. Use only a trusted service on 127.0.0.1:8080. The adapter was tested with mocked HTTP responses. Strata was not installed on the test Mac.
- With llama.cpp, `--ssd-lookup` opts into [ngram-simple](https://github.com/ggml-org/llama.cpp/blob/master/docs/speculative.md) and at most two draft tokens on compatible servers. This may help when generating repeated code. Extra verification work may also slow generation. The option remains off by default. It is independent of Qwen's learned N-gram table and MTP. The backend controls attention implementation.
- If llama.cpp returns timings for a completed answer, MODAI retains numerical prompt, decode and draft counters under `llamacpp.last_completed_timings`. Missing counters stay absent. A launch or an interrupted prefill cannot establish a decode rate.

## Cache policy

Use `--expert-cache-mib auto` with `--ssd-plan` or `--metal --ssd`. A numerical override stays pinned. The existing default when neither is specified is unchanged. Zero means the lazy embedding path without an expert cache, which can raise the working set considerably.

1. Check the split model, CLI capabilities and expert offsets. Sample a maximum of 64 KiB and observe system memory and recent swap-outs.
2. Cap the cache at 512, 1,024 or 2,048 MiB based on host memory. Apply smaller limits for a 16 GiB host, tight headroom, active paging or missing telemetry. A fast sample can reduce the size one step. The adaptive floor is 128 MiB. These are conservative policy values, not a learned optimum.
3. Estimate the proposed allocation with the matching llama-fit-params. Explicit automatic resume waits for the host before checkout and for memory headroom before launch. The deadline continues to run. Pressure pauses only the owned process. On an eligible same-writer retry, cap the new allocation at half the preceding choice, subject to the floor. Never resize an active Metal allocation.
4. On the M1 Pro with the external USB SSD, the 2,048-token planner estimated 2,433 MiB for Metal at 512 MiB and 2,048 MiB at 128 MiB. The 385 MiB difference is an estimate, not a reduction in measured whole-system RAM. The first auto plan sampled 16 ranges in pairs with p95 0.442 ms.

## Reproduce the project task

Use an isolated clone of v6.13.0. Copy `tests/test_empty_delivery.py` from the release fixture into the clone, commit the test there and run `python3 -m pytest -q tests/test_empty_delivery.py`. The original function indexed the empty sample list. The red baseline had one failure and one pass. Use a separate MODAI 6.14 installation as runner. The model gets the target and expected behavior, without a proposed code block. No problem discovery score is implied.

```bash
MODEL="$(modai storage path IQ2_XXS)"
modai --metal --ssd --expert-cache-mib auto --num-ctx 2048 --gguf "$MODEL" \
  --auto-mode --mode solo --allow-write --trust-project-commands \
  --no-internet --no-visual-review --no-project-memory --cycles 2 \
  --resume-automatically --max-hours 1 --model-timeout 480 \
  "Edit only modai/models/experience.py. In per_delivery(costs, wins) insert before line 49 a guard returning {} for empty costs."
```

The release implements a separate reference fix. Compare any model candidate with a fresh replay. The trial uses the full repository and a clean starting point. See the release assets for the run status and test results.

## Neural Memory Engine v2 and task routing

The dependency-ordered stage planner still limits edits to requested targets. After offline staged repair and clean delivery, the memory index stores at most 512 step references. Each lookup inspects at most eight candidate receipts and returns up to two whole reminders. Rechecking the test, source and import closure against the current checkout catches changes since delivery. A missing run, demoted transcript, changed patch or stale input disqualifies a step. The stored step cannot supply executable text or authorize changes. Existing transcript search remains separate.

Hardware routing works on eligible calibrated local writers. Safety and role constraints come first. Existing project evidence can preserve the successful writer. Small repairs and test tasks can use a smaller qualified writer when quality and retry history allow. Multi-file, compatibility and refactoring tasks keep the quality order. Pinning a model never delegates it to a cloud provider. Use `--explain-model` to inspect the decision.
