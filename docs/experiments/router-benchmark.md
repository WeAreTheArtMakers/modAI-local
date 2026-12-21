# MODAI 6.34 · When should a 16 GiB Mac open a 35B model?

[Run the ten cases](../../scripts/lab/benchmark634/README.md) · [Pinned inputs](../../scripts/lab/benchmark634/manifest.json) · [Download the run receipts](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.34.0/results.json)

## Recommendation

For small, reproducible Python failures, try `modai lab repair --allow-write --trust-project-commands` in a clean, trusted Git checkout. The CPU can search a bounded set of edits without any weights. To let the router decide when to ask Qwen, add a trusted [Metal lab and private checkpoint](../../scripts/compact/README.md). A model cannot help this particular solver if none of the generated edit families can express the fix.

## What is measured

> Find and fix the failing behavior in this repository. Preserve public APIs and tests.

The same user request goes into Auto Mode for ten independent projects. It names no file, function or example input. Four cases replay historical bugs, six use operator or method mutations in real code. Three include a complete upstream snapshot, seven contain package and test slices. See the [case table](../../scripts/lab/benchmark634/README.md) for exact scope. The experiment was selected for supported, deterministic Python errors. It cannot establish a success rate on arbitrary projects.

Each target has one local commit, without upstream history, reference implementation, mutation recipe or acceptance files. We fixed acceptance digests before the runs. Each delivery was checked on three additional copies. The first reproduced the failing baseline. The second applied the delivered patch and ran project tests. The third applied the same patch and received the external tests. The separate replay time is excluded from the delivery time. Git isolation is not an OS sandbox.

- **Model route.** Explicit model ranking invokes Qwen4 35B through Strata Compact v3. The model receives the task, abstract diagnostics and allowed repair families. It returns one constrained token per failure. Python locates suspicious lines, constructs the edits and runs the tests. The current 35B experiment measures this collaboration, not free-form generation.
- **Budget control.** The automatic router gets a one-second inference allowance, shorter than its forecast. Tests have their own deadlines. This deliberately exercises the no-inference path. It does not measure a default routing frequency.
- **General deliveries.** `modai lab benchmark` can recheck Python changes from other Auto Mode writers. The report distinguishes a deterministic edit, a verified ranking and other model-assisted work. `--require-model` rejects a CPU-only receipt. The command requires a trusted interpreter per case.

## Measured comparisons

Times cover diagnosis through clean delivery. Runs took place on a live machine with changing swap activity. Some host-side tests ran concurrently. The numbers are observations, not a controlled speed ratio. The release JSON records the whole series including unsuccessful attempts and the later reruns.

| Case | Qwen route | Governor wait | Budget control | Project tests | External checks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Toolz | 109.188 s | 26.154 s | 12.080 s | 193 | 20 |
| Funcy | 213.187 s | 73.949 s | 9.248 s | 216 | 33 |
| Boltons | 217.919 s | 56.992 s | 22.482 s | 446 | 33 |
| Humanize | 208.793 s | 68.711 s | 6.449 s | 8 | 7 |
| More Itertools | 296.692 s | 56.499 s | 93.193 s | 147 | 28 |
| python-semver | 72.619 s | 15.311 s | 8.435 s | 56 | 15 |
| JMESPath | 125.692 s | 37.438 s | 7.498 s | 7 | 29 |
| Schedule | 111.216 s | 25.792 s | 6.386 s | 2 | 8 |
| Colorama | 254.693 s | 80.317 s | 7.098 s | 26 | 25 |
| Sorted Containers | 261.427 s | 94.085 s | 7.773 s | 2 | 30 |

The first model attempt delivered nine of the ten cases. After the Semver correction, all ten passed independent replay on both routes. The two routes produced byte-identical patches per project. Each series passed 1,103 project tests and 228 external tests. Qwen's preferred family matched the accepted family on 5 of the 15 failing test cases. The solver's bounded fallback search was essential. These examples do not demonstrate a quality advantage for the large model.

The median delivery time was 210.990 seconds with Qwen and 8.104 seconds with the budget control. Across the ten successful Qwen runs the governor held the worker 133 times. Its recorded waits totaled 535.248 seconds of the 1,871.426 seconds through delivery. The process read counters summed to 197.554 GiB. This is not a measurement of physical device traffic. Sampled peak worker RSS ranged from 508.6 to 738.3 MiB. Toolz and Funcy were early development runs before the later localization and ranking fixes. The same native 6.34 worker and independent checks were used throughout.

**SSD admission experiment.** With `--ssd-read-budget-gib 8` and the default time allowance, the two-defect JMESPath cold start forecast 24 GiB and stayed on the CPU. A second run reused verified project evidence. Both passed 7 project and 29 independent tests without model calls. This forecast is based on matching verified history or a planning allowance. It is advisory and cannot cap disk traffic after startup.

## Where the weights live

The three files used in the lab were 15,262,613,504 bytes of Compact storage, 11,520,226,288 bytes of PLE data and a 3,586,473,984-byte Metal GGUF. Their combined logical file length is 30.37 GB. Files may contain overlapping representations. This figure does not measure the minimum memory of an equivalent dense runtime.

The worker uses a file mapping and fetches the experts selected by the live router. The log reported 10,240 expert entries, a 457,179,136-byte staging buffer and a 64 MiB dense cache ceiling. A 128 MiB staging tile is separate from this ceiling. The CPU and Metal still need memory for active tensors, the context, intermediate results and runtime state. The lab used a 2,048-token context. Sampled worker RSS excludes other processes and cannot be used as a total for unified memory. System-wide swap measurements include unrelated applications. No applications were closed to make room.

A speculative prefix starts only from a validated upcoming extent. If it is not used, or if consuming it waits at least 2 ms, the window can shrink from 4 to 2 to 1 MiB. Consecutive stalls cause a short cooldown. Four timely matches permit growth. A smaller read means less exposure to unused I/O, at the cost of completing more bytes on the foreground path. A stale or wrong-sized block cannot be consumed. The pacing counter now distinguishes a healthy rate increase from a loss of headroom. No weights are dropped or re-quantized.

Across ten completed model runs, the worker consumed 789 of 843 speculative reads (93.6%). It discarded 54 and recorded zero read failures. It staged 1,815,740,416 bytes and used 1,714,159,616 bytes. The adaptive prefix shrank 39 times, grew 30 times and completed 140 partial reads on the foreground path. These are logical bytes staged before use. They would otherwise need to be read on demand.

In Toolz, 99 of 104 predictions were used. In Funcy, 36 of 39 were used. The [6.33 experiment](predictive-streaming.md) counted 131 of 169 across the same two tasks. These different runs do not isolate a causal effect. In particular the Funcy wall time increased even with a higher use rate. Counts represent logical requests, not physical SSD writes or proof of reduced wear.

## Failure analysis

- The Humanize failure occurred inside a nested conditional. Candidate generation now visits ordinary conditional branches and still ignores nested function bodies.
- Schedule exposed a package entry point excluded by the source path filter. Both diagnosis and independent replay now accept `__init__.py` with the existing tracked-source and test protections.
- In JMESPath, the lexer occupied the candidate shortlist before the line near the failed assertion. A bounded tail of recently executed locations breaks coverage ties without copying argument values.
- In the first Semver model run a boundary preference displaced an arithmetic edit already verified on a related failing test. The eight-attempt cap stopped delivery. A ranking can now promote at most two candidates. A locally successful identical candidate is tried early on the next failure and must pass again.

## Reproduce the byte check

From the MODAI checkout on macOS, run the following standalone test. It uses a generated temporary file and simulated pressure. It reads 96 blocks, compares each assembled block with its expected bytes and checks the foreground and speculative totals. The measured run compared 384 MiB with no differences. This is a correctness check, separate from live inference.

```bash
tmp=$(mktemp -d)
c++ -std=c++17 -O2 -isystem "$(xcrun --show-sdk-path)/usr/include/c++/v1" \
  -I scripts/compact scripts/compact/tests/window_stress.cpp -o "$tmp/check"
"$tmp/check"
```
