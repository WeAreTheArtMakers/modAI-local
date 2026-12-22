# MODAI 6.41 · Measuring inference and reuse separately

[Release and results](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.41.0) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/results.json) · [6.40 baseline](io640.md)

## Try the workflow

Use a clean, trusted Git repository with a tracked Python CLI contract and project tests. This path is for offline Metal Auto Mode. Review the repository before granting permission to execute its tests. A separate checkout protects the original files. It does not sandbox arbitrary programs.

Follow the [prerequisites and lab setup](io640.md#reproduce-on-apple-silicon). Use the [6.41 kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/predictive-ssd-kit.zip) for the new native policies. Run these commands from its root after installing MODAI. The build verifies the pinned llama.cpp b13513 source archive, builds the worker, tests the graph and compression routines, and installs alongside older runtimes. An explicit `MODAI_LLAMA_SERVER` continues to take priority.

```bash
bash scripts/predictive/build.sh
modai storage pin "/path/to/your/model.gguf" --as deepseek-agent
modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto
modai --calibrate --metal --ssd --gguf @deepseek-agent --predictive-cache \
  --expert-cache-mib auto --num-ctx 1024 --no-internet --model-timeout 600
```

From each trusted lab project, start a fresh generation and then repeat the same job. Inspect the patch in the printed run directory before applying it. Leave the source checkout unchanged between runs.

```bash
run_cli() {
  modai --auto-mode --cli-contract task.json --gguf @deepseek-agent \
    --low-memory --metal --ssd --predictive-cache --expert-cache-mib auto \
    --expert-trace --io-budget-gib 256 --num-ctx 1024 --no-internet \
    --allow-write --trust-project-commands --cycles 2 --model-timeout 600 \
    --max-hours 0.25 "$@"
}
run_cli --fresh-inference
run_cli
```

Use `modai --replay-experts RUN_ID` on a generation with a recorded trace. A verified repeat without a worker has no new expert trace. On a pressure pause inspect the run and use `run_cli --resume RUN_ID` for a fresh per-process allowance. Avoid combining resume and `--fresh-inference`. Sampling can overshoot the soft read threshold. All runs still require RAM for active experts, staging and attention.

## Predictive Expert Graph

Each expert has at most eight outgoing edges to experts observed on the next single-token routing batch of the same cache group. Groups may skip layers. Each edge carries a 16-bit history of recent transitions. The signal becomes eligible after four observations and at least 50% support. A trusted prediction can reduce an eligible expert’s eviction score by a factor of four. A stretch of poor predictions suppresses the bonus while the graph continues learning. Prefill and slot resets break the sequence. The policy cannot change expert selection, tensor values, or evict a selected expert.

Only fast storage with a cache above 256 MiB permits a file hint. That hint needs 75% edge support and at least 50% accuracy across 16 or more recent predictions. It covers at most 64 KiB. The 128 MiB runs use demand reads only. Prediction matches measure whether the next batch contains the forecast expert. A match need not have been a cache hit.

On seven archived 6.39 and 6.40 traces the 6.41 companion first reproduced each original run's per-batch hits. On the same 191,538 selections, 6.40 recorded 3,303 simulated hits versus 3,330 for 6.41. The change is about 0.014 percentage points. These are development traces, some truncated at the 8,192-row limit. They cannot establish hardware throughput.

## Adaptive Expert Compression

The 6.41 Apple worker samples eight 32 KiB slices of required aligned reads. It tries lossless LZ4 and zlib, capped at the original slice size. LZ4 is preferred if it saves at least 12.5% across the sample. Otherwise zlib must meet the same threshold. The extra cache switches off when neither meets it. No extra weight reads are needed for sampling.

When enabled, the worker considers a byte range on a repeated access. A block must save at least 12.5% and decode byte-for-byte before admission. Lookup checks the original descriptor, offset, length and decoded CRC. A mismatch falls back to a normal read. Resident compressed payload is capped at 4 MiB and 32 blocks per reader object. Scratch buffers, graph metadata and active weights use additional memory. Low reuse or repeated compression failure stops the extra work. The GGUF stays unchanged. The receipt reports sampled counters under `metal.expert_learning.compression`. A bypass has no compressed hits.

## Verified Inference Reuse

For predictive CLI jobs with project memory enabled, a successful independent delivery with a passing pytest suite can publish a seven-day pointer under `~/.modai/verified-cli-v1`. The local pointer contains a run identifier, receipt digest and timestamp. The actual code remains in the original run. Workspace, base commit, tests, contract, target, Python version, model and worker fingerprint must match. MODAI checks the original receipt, program and exported patch before using the program as a candidate. Missing, altered, expired or rejected records lead to a normal generation.

Every eligible repeat rebuilds the patch and runs acceptance, clean delivery, pytest and integrity checks again. A failed recheck invalidates the pointer and blocks export. A successful repeat cannot extend the original expiry. The receipt names the original run and records its recheck outcome. `--fresh-inference` forces a new generation without clearing existing history. `--no-project-memory` disables the lookup and publication, and requires omitting `--expert-trace`. Explicit resume and persistent KV jobs keep their own continuation rules.

## Interpretation

In 6.41, a low-memory DeepSeek argv job with high predicted expert traffic, all exit-zero examples and a budget of 256 GiB or less can begin with four or fewer readers and a request for an expression. This brings the previous pressure recovery prompt forward. MODAI supplies a generic command-line entry point when needed. Complete programs are also checked. The user's task, repository tests and independent cases are unchanged. Generation length, machine load and prompt shape all affect reads.

Compare three separate costs in the release data. The first is calibration. The second covers all sampled model-process reads up to a first verified patch, including any failed attempts. The third covers a new verification of an identical job. Zero additional model reads on reuse still involves filesystem access for Git and tests. Process read counters are distinct from device-level NAND traffic, writes, wear and total system memory.

## Live results on the M1 Pro

The 16 GiB Mac used the internal SSD, Metal, the [same 10.37 GB community DeepSeek Coder V2 Lite Agent Q4_K_M model](https://huggingface.co/XcaliburMoon/deepseek-coder-v2-lite-agent-v1/tree/66f01b26b4cb56d5a7b3168dcba4a44aa0c97efe/gguf), 1,024 context tokens and a 128 MiB expert cache for fresh generation. Both versions used the same source revisions, tasks and checks from the [6.40 project lab](io640.md#reproduce-on-apple-silicon). The 6.40 figures are historical. Host load varied. Each feature added a small Python program to a local Git copy without modifying the upstream project.

| Measured stage | toolz | more-itertools |
| --- | ---: | ---: |
| 6.40 sampled worker reads through first delivery | 199.96 GB | 339.62 GB |
| 6.41 sampled worker reads through first delivery | 131.68 GB | 145.19 GB |
| 6.40 completed candidate call only | 197.53 GB | 142.72 GB |
| 6.41 completed candidate call only | 129.19 GB | 142.71 GB |
| 6.40 task time across attempts | 302.89 s | 504.32 s |
| 6.41 fresh task time | 163.80 s | 185.78 s |
| 6.41 repeat with automatic sizing | 4.23 s | 15.25 s |
| Project checks on both fresh and repeated delivery | 197 passed, one version skip | 785 passed |

Both 6.41 jobs passed on the first model response. Both used four readers. Each repeat passed all checks with zero worker starts and the same patch hash. Two additional clean clones passed 64 output comparisons each against upstream library functions. Fresh 6.41 calibration was measured separately at 56.99 GB.

Total sampled worker reads through delivery fell from 539.58 GB to 276.87 GB. The 6.40 more-itertools total includes a 194.57 GB pressure stop. On completed calls alone, 340.25 GB became 271.90 GB, a 20.1% reduction. Almost all of that difference came from toolz, where generation fell from 149 to 49 output tokens. The more-itertools call read nearly the same amount. The graph, prompt, queue depth and operating conditions cannot be isolated from these runs. There is no evidence of a universal percentage improvement.

During development, a toolz repeat incorrectly treated a switch from 128 to 256 MiB as a different program. We interrupted that extra calibration after 40.61 GB of sampled reads. A fixed 128 MiB repeat passed in 3.66 seconds. We then separated the stable engine fingerprint from the calibration key and reindexed the existing toolz receipt locally. Both automatic repeats selected 256 MiB and started no model. The more-itertools run created its index using the corrected code directly. The release measurements preserve this extra attempt separately from first delivery. Including the interrupted calibration brings the two-project development total to 317.48 GB before standalone calibration and the separate control.
