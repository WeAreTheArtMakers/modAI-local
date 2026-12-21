# MODAI 6.39 · Measuring expert reads on a 16 GiB Mac

[Results and limitations](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.39.0) · [Machine-readable measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/results.json)

## Model selection

The experiment uses [DeepSeek Coder V2 Lite Agent Q4_K_M](https://huggingface.co/XcaliburMoon/deepseek-coder-v2-lite-agent-v1/tree/66f01b26b4cb56d5a7b3168dcba4a44aa0c97efe/gguf). This community derivative has a [training record](https://huggingface.co/XcaliburMoon/deepseek-coder-v2-lite-agent-v1/blob/66f01b26b4cb56d5a7b3168dcba4a44aa0c97efe/training_record.json) dated November 2026. The author reports 1,000 training examples and a QLoRA run. We could not independently verify the training data or find a newer official [DeepSeek Coder](https://huggingface.co/deepseek-ai/DeepSeek-Coder-V2-Lite-Instruct) successor compatible with the tested offload path below 30 GB. No improvement in coding accuracy is assumed.

| Field | Value |
| --- | --- |
| GGUF size | 10,367,958,048 bytes |
| SHA-256 | `d9599e08457344bc4ae800ba72fcc94863c6f2ae61cb72e5ad55a53e61d5f21e` |
| Expert tensor spans | 9,527,361,536 bytes in 78 tensors |
| Architecture | deepseek2, 26 routed layers, 6 of 64 experts |
| Index including alignment | 3,998,752 bytes |
| Projected expert bytes per token before reuse | 893,190,144 |

The last line is a weight layout estimate. Actual storage reads depend on microbatch overlap, caching, prefetch, background load and the operating system. A single task can read several times the model size. Expert routing and SSD transfers are separate from the KV cache for past tokens. The Mac still needs RAM for active weights, attention state, staging buffers and the operating system.

## Why the batch matters

The first Q4 trace exposed two independent banks with 9 and 11 slots at 128 MiB. Each token requests six experts. The pinned llama.cpp host cache can bypass a bank when its capacity cannot cover the worst-case distinct expert count of a microbatch. With two tokens that bound is 12. Changing the eviction score alone cannot address a bypassed bank.

MODAI examines distinct per-layer expert byte widths during index parsing. This gives a conservative lower bound for the bytes required across incompatible banks. Here that bound is 132 MiB for a pair. When it exceeds the chosen budget, predictive DeepSeek prefill uses one token per microbatch. The expert budget, context size and routing decisions stay unchanged. Equal-size but incompatible layouts may still need additional space. The trace is the runtime check.

## What we observed

On an M1 Pro with 16 GiB of unified memory and the internal SSD, offline Auto Mode built a distinct-argument counter from a specification. Both releases used the same clean Git base, model, 1,024-token context, 128 MiB expert budget and live calibration. Both generated 19 tokens from 81 input tokens. Both needed MODAI's execution check to repair a missing `import sys`. The resulting programs were byte-identical and passed four public and four withheld cases each.

| Measurement | 6.38 | 6.39 |
| --- | ---: | ---: |
| Start to verified delivery | 536.99 s | 230.30 s |
| First content in coding call | 371.00 s | 83.51 s |
| Coding call | 388.64 s | 102.80 s |
| Coding call process reads | 65.10 GB | 83.01 GB |
| Worker RSS at end of coding call | 1,308 MB | 146 MB |
| Warm GGUF index inspection, median of eight | 294.90 ms | 80.70 ms |

The coding call read **27.5% more** bytes even though elapsed time to delivery fell by 57.1%. RSS is one sample, not peak or total memory. Host pressure varied. This is one live run per condition, with no removable card benchmark. An intermediate two-token build hit the task deadline after 575.51 seconds. It produced no patch. The timeout prompted the bank check above.

On the successful 6.39 trace, replay matched all 4,132 recorded batches. On those same 24,792 requests, the simulated 6.38 policy hit 382 times and 6.39 hit 524 times. This small absolute difference cannot explain the full live speedup. On a second task, summing argument lengths, MODAI reused calibration and held the automatic budget at 128 MiB after earlier pressure. It passed all eight checks in 116.17 seconds without a repair. [Download both programs and run the independent checks](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/deepseek-examples.zip) with `python3 verify.py` in the extracted folder.

## Setup

Install the macOS release and obtain the model separately. Check the publisher, license, file size and digest. Only use trusted model files and project commands. The worker build needs an Apple Silicon Mac, Python 3.12 with pytest, Xcode command line tools, CMake and Ninja. Use a fresh destination. The builder downloads pinned llama.cpp b13513 source, verifies its digest, instruments the host cache and builds a separate replay executable. It runs 19 small native checks before installing the worker.

```bash
bash scripts/predictive/build.sh
modai storage pin "/path/to/deepseek-coder-v2-lite-agent-Q4_K_M.gguf" --as deepseek-agent
modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib 128
PROJECT="$(mktemp -d)/pair"
python3 scripts/lab/deepseek639/projects.py "$PROJECT"
cd "$PROJECT"
```

The lab creates a Git repository with two contracts and independent tests. Each invocation starts from the same clean base. Review the tests before allowing execution. Each target receives four visible examples. Four other inputs are checked by pytest. Do not apply an output patch to this reference checkout between trials.

```bash
modai --auto-mode --cli-contract distinct.json --gguf @deepseek-agent \
  --metal --ssd --predictive-cache --expert-trace --expert-cache-mib 128 \
  --num-ctx 1024 --low-memory --allow-write --trust-project-commands \
  --no-internet --model-timeout 360 --cycles 2 --max-hours 0.16
modai --replay-experts RUN_ID
modai --expert-history argv
```

Replace RUN_ID with the printed identifier. Use `lengths.json` and `--expert-cache-mib auto` for a follow-up task. Reuse the same model, workspace and context for a comparable profile. Model and context choices remain under user control.

## How to interpret the measurements

- **Expert Trace Replay** stores at most 8,192 records inside the local run. Each record contains group geometry, the layer, batch size, selected expert indices, observed hits and a cumulative count of successful direct expert read bytes. A batch records the distinct experts in first-use order. No prompts, token IDs or generated text are included. Routing can still carry sensitive information. Keep traces private. Omit `--expert-trace` to disable capture. The switch requires project memory.
- The replay tool runs the exact host slot planner used by the worker. It requires the same hit count on every captured 6.39 batch. It can compare the 6.38 policy, the current policy, and half or double the slots. A smaller configuration that cannot hold a batch is reported as unavailable. Replay uses the recorded prefix and cannot predict wall time or changes in generated text. The trace digest is checked on subsequent runs. Incomplete or mismatching evidence cannot justify increasing the cache.
- **Adaptive Cache Budget** uses measured free memory, swap activity, drive sampling and recent project observations before creating the next process. A recent pressure stop limits the next automatic choice. An increase needs a verified, pressure-free run and at least two percentage points of simulated gain over 1,024 or more routes, or evidence of a successful larger budget. It can recover at most one step of the fast-drive discount inside the current host ceiling. Explicit settings remain fixed. Active Metal allocations are never resized during a generation.
- **Neural Memory Engine** looks at recent local CLI runs in the same workspace and task family. A successful example must have passing delivery checks, complete generation and a matching patch hash. Rejections and pressure stops count against the profile. A recommendation requires at least two deliveries and a majority of successful observations. The short history is advisory. `--no-project-memory` disables learning and trace capture.
- macOS per-process read counts are obtained from `proc_pid_rusage` around each call. These counters have different boundaries from the traced expert reads and the estimate in the table. Neither measures device wear. Direct reads may be combined or served by other cache layers. The small DeepSeek predictive worker uses 16 two-MiB read slots per device at budgets up to 256 MiB. The earlier worker used 32 slots. This difference concerns staging allocations, not total RAM.
- GGUF table-of-contents parsing uses a 64 KiB window and skips unused arrays. `scripts/lab/deepseek639/index_bench.py OLD_TREE NEW_TREE MODEL.gguf` runs eight alternating warm metadata inspections per version after checking that both report the same geometry. This comparison excludes model inference.

For the comparison, start in each trusted release source tree with its corresponding native worker. Pass the absolute path of the same GGUF and workspace to both. Use the 6.39 lab's `measure.py OUT.jsonl --auto-mode ...` to collect process counters under either version. Disable trace capture for 6.38. Avoid simultaneous generations. Startup, calibration, candidate generation and delivery have different costs. A timed-out candidate or pressure pause is never a verified delivery.
