# MODAI 6.31 · What does a model call cost?

[Exercise and commands](../../scripts/lab/ndjson/README.md) · [Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.31.0) · [Machine-readable measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.31.0/results.json)

## A feature on a pinned open-source library

We checked out [rhgrant10/ndjson at c498033](https://github.com/rhgrant10/ndjson/tree/c498033dc98076abf0291e25b427bbb895506c83). Its eight original tests passed. We added three public tests containing 15 examples for new package modules. The baseline then failed collection on the missing `ndjson.distinct` module. No upstream source was edited. The feature is a local experiment and has not been submitted upstream.

> Add stable NDJSON cleanup and first-occurrence deduplication. Preserve data and record order.

That was the entire user task. The Compact harness discovered signatures from the protected tests and asked Qwen4 35B A3B to prioritize operations. The model saw the request, signatures and operation menu. The local solver used the public examples. Neither received a solution patch or the acceptance suite. We recorded the separate file's [SHA-256](../../scripts/lab/ndjson/README.md) before generation. New blind evaluations should use new private cases.

## Eight offline Auto Mode deliveries

One Apple M1 Pro, 16 GiB unified memory, internal SSD, Strata Compact v3 Metal, 2,048-token context, 64 MiB dense cache ceiling. Only the two explicit model runs started inference. Each used a 900-second model allowance, a complete live reply and three confirmed operations. Cloud tokens were zero. Other applications stayed open.

| Phase and route | Total | Readiness | Search steps | Reused skills | Project tests | Separate tests |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Initial model | 265.751 s | 90.673 s | 60 | 0 | 11 | 99 |
| Initial auto, memory | 5.587 s | skipped | 0 | 3 | 11 | 99 |
| Initial CPU | 5.070 s | skipped | 64 | 0 | 11 | 99 |
| Initial auto, memory off | 5.832 s | skipped | 64 | 0 | 11 | 99 |
| Final model | 249.390 s | 105.907 s | 35 | 0 | 11 | 99 |
| Final auto, memory | 5.435 s | skipped | 0 | 3 | 11 | 99 |
| Final CPU | 5.161 s | skipped | 29 | 0 | 11 | 99 |
| Final auto, memory off | 5.838 s | skipped | 29 | 0 | 11 | 99 |

Each phase produced byte-identical patches across all four routes. Separate replays happened after delivery and are timed in the JSON file. The same 99 cases were used across runs. Two additional one-second preflight checks paused before starting a model. Neither exported a patch.

### Adaptive Inference Budget

Use `--inference-budget SECONDS` with a single ranked Compact candidate, `--compact-quality adaptive` and `--adaptive-solver auto` or `model`. Auto first tries the verified graph and bounded CPU search. A successful local result never opens a worker. If inference is necessary, admission compares the forecast with the remaining allowance. Mandatory model mode pauses on insufficient budget. The live check and generation share the deadline. Late rankings are discarded. This is a scheduling limit, with normal process shutdown and cleanup overhead. The outer task deadline and resource guard still apply. The tests run under their own limits.

The first estimate of 191 seconds was low. Measured startup through ranking cost 260.563 seconds. The revised cold allowance was 265 seconds for the same prompt size. The second measurement was 243.760 seconds. With learning enabled, the next estimate was 269 seconds from the measured run and a margin. The budget uses recent matching verified deliveries of the same workspace, runtime, contract family, hardware size and prompt size range. It checks patch digests. A memory-disabled run ignores these records. Cold estimates are heuristics. Pressure raises the margin.

The final worker guard recorded 23.36 GiB of child read activity and sampled peak worker RSS of 499 MiB. Read counters do not measure physical NAND traffic and RSS excludes other processes and unified GPU allocations. The dense cache cap applies only to one cache. The governor paused 23 times for 83.912 seconds during the first model run and 21 times for 72.097 seconds during the second. These waits are included in the totals. The timing difference cannot be attributed solely to a code change.

### Neural Memory Engine · Skill Graph

Both model runs prioritized JSON, cleanup and JSON in declaration order. Each used 113 tokens including readiness. MODAI synthesized the Python, compiled it and checked the resulting package. This is evidence of assisted synthesis on a bounded contract. The CPU was faster and matched the final model patch.

The initial solution repeated a per-line expression in two functions. The final graph handles prerequisites before consumers, maps an earlier transform over nonblank rows and can replace an identical operation prefix with a checked call. The order became `canonical → normalize → distinct`. The graph stores parent identities, depth, validation results and reuse in run state. Learned recipes bind the exact implementations of dependencies. Reuse rechecks current examples and full tests. A missing or changed dependency triggers new search. Unresolved graphs stop without a partial delivery.

Public imports may select new modules directly inside one existing Python package with a real `__init__.py`. This requires an explicit protected contract file. The solver retains its two-to-five module and bounded text limits. This exercise covers feature addition. Arbitrary code repair and autonomous issue discovery were not measured.

### Autonomous Project Laboratory

`modai lab verify` checks the claimed base, workspace, delivery, exported patch and change list. Three independent Git clones reproduce the failing baseline, run the project suite after applying the patch and run the externally supplied acceptance file. The 96 generated interoperability cases cover order, repeated records, mixed JSON values, Unicode, whitespace and idempotence. Three more cases exercise malformed input. Skips and incomplete receipts cannot pass. A negative control in the regression suite confirms that a public green result can still fail independent acceptance.

Run this only on trusted code. The disposable clones protect your working files from ordinary edits. They do not prevent arbitrary project tests from accessing your computer. The digest checks that the holdout matches the supplied value. It does not prove when it was recorded or enforce secrecy outside the lab.
