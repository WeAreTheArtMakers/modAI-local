# Expert Access Learning and offline recovery in MODAI 6.37

[Run receipts with local paths removed](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/results.json) · [6.36 measurements and model checksum](deepseek-memory.md) · [Source for the predictive worker](../../scripts/predictive)

## Reproduce the task

The test uses a 16 GiB M1 Pro and the 6,430,464,768-byte DeepSeek Coder V2 Lite Instruct Q2_K GGUF from the previous experiment. The task is to make a Python CLI sum byte counts and reject missing, invalid or negative input. The small Git repository contains a [contract with seven examples](../../scripts/lab/deepseek636/contract.json) and [one independent test with four more inputs](../../scripts/lab/deepseek636/holdout.py). The first generation sees the requested behavior. A retry can show up to four failed examples in a shared 240-byte feedback budget. The four independent inputs stay out of the generation prompt.

Use native Apple Silicon macOS, Git, Xcode command line tools, CMake, Ninja, Python 3 with pytest and MODAI. Run the following in the MODAI source checkout. The optional build downloads the pinned llama.cpp b13513 source and checks its SHA-256 before applying the instrumentation. Choose an unused destination. The release also provides the same build files in `predictive-ssd-kit.zip`. Existing engines are left in place.

```bash
ENGINE="$HOME/.local/share/modai/runtimes/llama-b13513-modai637"
bash scripts/predictive/build.sh "$ENGINE"
export MODAI_LLAMA_SERVER="$ENGINE/llama-server"
MODEL="$(modai storage path 'DeepSeek-Coder-V2-Lite-Instruct-Q2_K')"
modai storage inspect "$MODEL"
PROJECT="$(mktemp -d)"
cp scripts/lab/deepseek636/contract.json "$PROJECT/"
cp scripts/lab/deepseek636/holdout.py "$PROJECT/test_diskplan.py"
cd "$PROJECT"
git init -q
git add contract.json test_diskplan.py
git commit -qm "Record the CLI behavior and independent test"
```

Only authorize project commands for tests you have reviewed. Run from the new project. Model inference uses a private local socket.

```bash
modai --auto-mode --cli-contract contract.json --metal --ssd --predictive-cache \
  --expert-cache-mib 128 --gguf "$MODEL" --num-ctx 1024 --allow-write \
  --trust-project-commands --no-internet --low-memory --model-timeout 300 \
  --cycles 3 --max-hours 0.25 --resume-automatically
```

To recover a paused run, append `--resume RUN_ID` to the same invocation with the ID printed by MODAI. Keep the workspace, Git base, model path and contract unchanged. Interrupted generations are discarded. Only an accepted program with the matching recorded digest can skip generation, and that program must pass the checks again. MODAI releases the model before replaying the patch and running project tests in a fresh copy. Inspect the exported patch before applying it to your checkout.

## What the worker learns

Each layer tracks four likely successors and two co-activated peers per expert, with decaying evidence and feedback on wrong guesses. The worker can change retention priority or ask macOS to read ahead at most one 64 KiB range per eligible single-token layer. The model still chooses the experts. The worker forgets the table when it exits. Its aggregate counters are sampled in blocks of 64 lookups. A correct successor prediction, an actual cache hit and an accepted read hint measure different things. None establishes bytes served by the SSD or a speed improvement.

With 26 routed blocks and six selected experts out of 64, a cold prompt can touch many weights. For this predictive Lite profile a two-token microbatch gives an estimated 997 MiB of cold expert data and 2,798 MiB total admission estimate. A separate 2 GiB reserve puts the free-memory threshold at 30% on this machine. Three steady samples, no swap-outs and CPU and thermal checks are required. The ordinary 16-token profile has different admission criteria. Neither estimate caps RAM.

The first 6.37 attempt waited 362.769 s without starting a model. With the bounded profile the worker confirmed direct I/O, demand paging and 28 Metal layers. Startup took 1.605 s. Two calibration probes passed in 12.441 s and 7.704 s. The initial generation reached first content in 51.493 s. After two cooldowns the pressure guard interrupted it at 116.281 s. No program was exported. The worker reported 281 correct guesses out of 774, 88 cache hits over 11,904 routes and 17 accepted read hints.

The final guard can yield the predictive Lite worker after two consecutive high swap readings. A yield requires two quiet samples before resuming, with at most four 12-second windows per worker. Critical heat, overload and low free memory still stop the worker. This does not stop unrelated applications. Host paging includes other workloads. Automated pressure retries share one deadline, with at most two extra launches.

During a later trial four early yields preserved the same request. It produced 90 tokens in 97.423 s, including prefill and pauses. The script passed four of seven examples. The empty, invalid and negative inputs failed. A subsequent interrupted generation left those three labels in the next run's checkpoint. We found that the retry prompt used only the first expected result. The revised feedback can include all three cases without increasing the original example budget. See the release receipts for subsequent outcomes.

## DiskPlan and verified repair

The same rejected script returned three times even with counterexamples and varying temperatures. Reusing it would have wasted tests. Subsequent retries varied the requested program structure. The final feedback also identifies empty argument lists, negative input and the distinction between stdout and stderr from failing examples. A syntax error no longer replaces the previous behavioral failures.

A live DeepSeek call returned a complete 135-token program in 202.332 s. Its entry point called `sys.exit` but `import sys` existed only inside a function. The raw script failed all seven checks. A separate lab replay used that exact completed response, checked against its recorded SHA-256. MODAI's scope check inserted one line, `import sys`, at module level. It did not change the program's logic. Replaying the same reply required no further model inference.

| Check | Result |
| --- | --- |
| Normalized generated script SHA-256 | `aceab375bf12b6018db79a8285fc663aa701543f8870514e77fddaba7999614a` |
| Repaired script SHA-256 | `5b1d075e16c240cc00aa60b62f7321c8c9ae151e82376244c9eb48c8f3f5417e` |
| Initial acceptance and clean delivery | 7/7 each, project pytest passed |
| Separate subprocess checks | 7 contract examples, 4 independent inputs, 10 additional cases, all passed |

The repair is limited to a single missing module binding from a small standard-library allowlist already imported locally by the model. It leaves existing bindings, aliases and unknown modules alone. The ordinary acceptance and delivery requirements still apply. The recorded-response result demonstrates repair and verification. Live run outcomes are reported separately in the [release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.37.0). [Download DiskPlan](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/diskplan.zip).

## Evidence for model selection

The project router compares equally supported local candidates after checking task relevance and verified delivery history. It considers the 90th percentile of measured swap activity, peak resident memory, child reads and elapsed time only when comparable values are available. A missing sample cannot win by looking free. Tests cover this tie-breaker with controlled observations. A run with one explicit GGUF cannot measure whether the router would have picked a better model.
