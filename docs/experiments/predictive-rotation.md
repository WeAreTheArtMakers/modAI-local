# MODAI 6.15 · SSD planning and single-writer handoff

## Try the optional native retention policy on Apple Silicon

The application works with stock llama.cpp. The experimental cache policy needs a separate build. Use an arm64 Mac with Apple Command Line Tools, Python 3, CMake and Ninja. From the MODAI source checkout run the following commands. The build script downloads the pinned [llama.cpp b13513](https://github.com/ggml-org/llama.cpp/tree/b13513) source, checks the archive and both upstream files, and builds an offline server and matching fit tool in a new directory. It leaves existing servers and model weights alone. A different source revision or occupied destination stops the build.

```bash
bash scripts/predictive/build.sh
export MODAI_LLAMA_SERVER="$HOME/.local/share/modai/runtimes/llama-b13513-predictive/llama-server"
```

Use this export in a dedicated shell. Unset it with `unset MODAI_LLAMA_SERVER`. The macOS application zip contains the Python client. The optional build inputs also ship separately as `predictive-source.zip`.

### What is being predicted

For single-token host lookups the predictor tracks at most four followers for each first selected expert per layer. It decays their scores and predicts the next set from the current route. The existing [cache replacement code](https://github.com/ggml-org/llama.cpp/blob/b13513/src/llama-moe-cache.cpp) still allocates every slot and protects the current selection. A predicted candidate gets a quarter of its normal eviction score. A miss still reads the original tensor. Multiple-token batches reset the pending guess. Host lookup adds overhead. Enable this only for a measured comparison.

With direct expert I/O the patch suppresses the [model loader's bulk mmap advice](https://github.com/ggml-org/llama.cpp/blob/b13513/src/llama-model.cpp). On macOS, for a stronger prediction missing from the cache, it can advise at most one 64 KiB range of the first tensor per single-token layer. An accepted filesystem hint does not establish a physical read, a cache hit or a speed gain. No raw device, extra expert slots, changed routing weights or attention KV offload are involved.

With `--predictive-cache`, inspect `prediction` for a single writer or `rotation.prediction` for a separate planner. The server reports aggregate counters after its first lookup and every 64 lookups. No raw route traces are stored. `active=false` or a missing receipt means native operation was not confirmed. A stock server continues with its normal policy. Count matches only when predictions are nonzero. Counts may include setup and exclude the last partial interval.

## Reproduce the coding experiment

Use a disposable clone of MODAI v6.14.0 and apply the regression in the release fixture. The task is specified by file, function, line and intended behavior. This is a directed repair. Use a trusted repository and ensure its Python dependencies and Playwright Chromium are installed. If using a temporary home directory, point PLAYWRIGHT_BROWSERS_PATH at the installed browser cache first.

```bash
PLANNER="$(modai storage path IQ2_XXS)"
WRITER="$(modai storage path qwen2.5-coder-1.5b)"
modai --auto-mode --mode solo --metal --ssd --no-internet --allow-write \
  --trust-project-commands --no-visual-review --no-project-memory --cycles 2 \
  --resume-automatically --max-hours 1 --num-ctx 2048 --expert-cache-mib auto \
  --predictive-cache --planner-gguf "$PLANNER" --planner-seconds 360 --gguf "$WRITER" \
  "Edit only modai/models/experience.py. In per_delivery(costs, wins) insert before line 49 a guard returning {} for negative wins."
```

Use full GGUF paths if the model directory is not registered. The first model gets a single bounded read-only strategy question without tools. The writer receives only a fixed hint mapped from a valid complete choice. An interruption, tool call or invalid answer supplies no hint. The planner process closes before the writer can load. An interrupted planner triggers a new three-sample eco admission check for the writer (up to 90 seconds). If that check pauses, resuming repeats admission without asking the planner again. The model defaults to a 180 second planning slice, adjustable between 30 and 900 seconds within the task deadline. The planner uses 2,048 context tokens. The writer uses the selected context. Existing heat and paging stops remain in effect. There is no cloud fallback. A paired session cannot earn a solo capability score.

### Time budgets

In the first run, the initial whole-repository pytest check reached 77% before timing out after 600 seconds. That run rolled back. In Auto Mode, the first full pytest verification for a protected suite with at least 40 Python files now gets up to 900 seconds. A targeted test or impact preflight keeps the existing budget. The task deadline and an explicit `MODAI_PYTEST_TIMEOUT` take priority. A longer allowance guarantees no particular completion time. Clean delivery still uses its separate history-based budget.

### Interpreting evidence

A model edit, a passing targeted test and an independently verified delivery are different milestones. Include a missing counter in the regression. An unconditional comparison of None against zero is a TypeError. The release uses a validated integer count. See the [release measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.15.0) for actual run scope and limitations.

Neural Memory Engine v3 retains 512 verified staged receipts, a reverse index of input fingerprints and up to 1,024 file-level delivery references. Reverse lookup checks the original delivery and current code, tests, static import closure and config again. Ordinary delivery history checks the co-edited files and reports only whitelisted interruption categories. It makes no dependency guarantee. The existing transcript archive remains separate. At most two evidence reminders enter a retrieval window. The four-hit total and byte budget still apply.

For tied local writers with at least two successful deliveries, routing can use recorded steering, retries, host swap-out rate, sampled child RSS, child disk reads, time and tokens when comparable. The hardware key includes OS, architecture, CPU count and physical memory. Child counters are per-process observations. System paging includes other applications. Missing measurements never become zero-cost scores.

## Strata compatibility

The [Strata project](https://github.com/Niko1221/Strata/tree/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2) publishes a Metal backend and describes Qwen4 packs for 16 GiB Macs. Its [Qwen4 catalog](https://github.com/Niko1221/Strata/blob/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2/terminal/strata_control/qwen4_family.py#L1631) lists UD-IQ3_XXS. The UD-IQ2_XXS pair used here is outside that list. Check the [Qwen4 conversion guide](https://github.com/Niko1221/Strata/blob/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2/docs/QWEN4_35B.md) before preparing a separate compatible pack. MODAI can address loaded models via `--strata-models` and `--model strata:ID`. The native retention patch above targets llama.cpp only. This experiment measures no Strata throughput.
