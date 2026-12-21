# MODAI 6.35 · Finding weights and measuring a repair

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.35.0) · [Recorded outcomes](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.35.0/results.json) · [6.34 reference](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.34.0/results.json)

## Choose a model in a new project

Type `/model` in `modai --shell`. Pick the GGUF by its short name or choose **Model library**. The library shows total size and location and remembers recent selections between projects. If a name is ambiguous, select the exact entry by folder. `/model llamacpp:Qwen4 35B` accepts a unique match. This does not change the default provider. A selected GGUF stays on disk until a request needs it.

- `modai storage scan` lists candidates without launching a server. The picker checks Downloads, Models, conventional model folders and registered roots, then adds visible local macOS Spotlight matches under your home. Disable the last step with `MODAI_SPOTLIGHT=0`. A bounded scan visits at most 4,096 folders per root through nine levels, skips hidden subtrees and avoids directory symlinks. Permissions, indexes and incomplete downloads can limit results.
- `modai storage scan "/Volumes/Archive"` includes one drive for this listing. `modai storage add "/Volumes/Archive/Models"` remembers a folder. `modai storage pin "/absolute/path/first.gguf"` remembers one group. A pin uses file identity, size, timestamp and, on macOS removable media, the mounted volume UUID. These checks catch accidental substitutions. They cannot authenticate untrusted weights. Verify their provenance separately.
- The last 64 file choices live in `~/.modai/model-library.json`. `storage forget FILE` forgets the saved reference. `storage remove DIRECTORY` removes a registered search root. Neither deletes weights. If a saved group changes, inspect it and explicitly pin the intended replacement. After moving files, pin the new path. The disk must be accessible at the saved path. A different mount name requires re-registration.
- The picker groups standard split files and ignores continuation shards and common auxiliary files. GGUF magic and readable siblings qualify a candidate for listing. Selecting a split set additionally checks the tensor indexes. A catalog entry cannot certify model quality, driver compatibility or available memory.

## Two distinct local runtimes

On the test Mac, the two downloaded GGUF shards totaled 23,396,782,368 bytes. The N-gram span was 11,520,258,048 bytes. A native `llama-fit-params` estimate for 2,048 tokens and a 128 MiB expert cache reported 2,048 MiB for Metal including context and compute. The host estimate includes file-backed weights. An additional single live check using MODAI’s local llama.cpp client returned a complete `OK` reply to `Reply only OK` in 47.924 seconds including preflight, 11.671 seconds of server startup and shutdown. The worker reported Metal offload of 42 layers and direct I/O. This short response does not measure sustained generation or code quality. The shell picker was opened and the model selected from two different checkouts.

The repair experiment uses a separately converted Qwen4 35B Strata Compact v3 pack on the internal SSD. The pack was already installed. Its Metal worker has a different format and a constrained ranking interface. It cannot be substituted for a general chat backend. No weights or third-party executable are included in MODAI releases.

## How to repeat the comparison

Use the [same ten case specifications and independent acceptance tests](../../scripts/lab/benchmark634/README.md) and rebuild the [Metal kit](../../scripts/compact/README.md). Use the model route for a live comparison. Keep one worker per lab. Pass the same symptom-only instruction in each checkout.

> Find and fix the failing behavior in this repository. Preserve public APIs and tests.

The harness diagnoses the protected pytest failures. A live Qwen ranking orders edit families. MODAI derives the concrete Python edits, runs focused checks and a combined suite, then verifies the exported patch in a fresh copy. Independent tests are withheld from generation. Count a case only if a fresh baseline reproduced the failures, the project suite and holdout passed and the exported patch digest matched. Distinguish CPU repairs, paused trials and live rankings. Four cases replay historical changes and six use injected defects. Three use full snapshots, seven use selected subsets. These are short repairs, not a measure of arbitrary project generation.

Hardware for the reference run was a 16 GiB M1 Pro, internal SSD, 2,048 tokens, a 64 MiB dense cache ceiling and a 900-second inference limit per case. The [6.34 run](router-benchmark.md) recorded 197.554 GiB of sampled child reads and 1,871.426 seconds across ten live rankings. For a partial run compare **only matching completed cases**. Application-level routed byte counts, OS process read counters, system-wide swap and wall time are separate metrics. System activity, cache warmth and thermal conditions vary across runs.

## Observed results

Both ten-case runs used the same revisions, fixed task, test scopes and independently sealed holdouts. The Qwen4 35B Compact v3 ranking route passed all 1,103 project checks and 228 independent checks across the ten cases. Nine new processes successfully restored the fixed prefill. The initial development timeout is recorded separately. The release data includes one complete run per case per version.

| Metric | 6.34 | 6.35 |
| --- | ---: | ---: |
| Sampled child reads, GiB | 197.55 | 167.90 |
| Total seconds | 1,871.43 | 2,311.69 |
| Median seconds | 210.99 | 197.32 |
| Memory wait, seconds | 535.25 | 852.26 |
| Peak sampled worker RSS, MiB | 738.31 | 710.77 |
| Expert cache hits | 2,966 | 409 |

Under pressure the active slot limit allowed fewer expert hits. The reduction in total reads coincided with nine skipped public prefills. This comparison cannot isolate the effect of either change. Other applications remained active and some local tests overlapped the runs. The RSS figure excludes other processes and is not a measure of whole-device RAM use.

The CPU-only control took 181.56 seconds across ten projects and produced byte-identical patches in all ten. Five of the model’s fifteen family preferences matched the accepted edits. The experiment verifies the complete repair pipeline. It does not establish an advantage for the model on these cases.

## What changed

**Adaptive Expert Residency.** Within the existing 256-slot Metal staging arena, reserve all hits on the actual current route. Rank the other rows by decaying demand times approximate row size. Use only as many extra slots as recent memory samples allow. When the allowance falls to zero, only the current route needs staging. Tags outside the active window expire. An interrupted overwrite invalidates its tag before the first read. Explicit `MODAI_COMPACT_WAYS=0..6` selects the fixed-width control.

**Persistent Inference Session.** With learning enabled, a compatible worker can save the prefill of the fixed public readiness question. Its identity covers the runtime, files and token sequence. A restore round-trips the image and compares its digest. The model still decodes the answer live and must complete the separate task ranking. A development run under heavy swap spent 587.868 seconds waiting, exhausted the 900-second inference window and exported no patch. This triggered the cap on active expert slots. The release measurements separate this run from the revised worker.

**Verified Program Synthesis.** When a protected test directly demonstrates a missing integer helper, MODAI can retain a bounded operation tree from a verified delivery. Reuse requires the behavior fingerprint and compatible solver. Expressions are rebuilt from allowed current atoms. All current examples, linked dependencies, project tests and delivery gates still apply. Exchanging recipes between workspaces needs `--learn --share-repair-strategies` on both runs. Old source and arbitrary instructions are never executed from memory.

## Türkçe kısa not

`/model` ile GGUF seçimi ve `modai lab repair --library` ayrı yollardır. İlkinde indirilen dosyalar yerlerinde kalır. İkincisinde önceden dönüştürülmüş Compact paketi gerekir. Model önerisi, doğrulanmış yama ve işlemci denemesi ölçümlerde ayrı gösterilir. SSD trafiği ile toplam süreyi karşılaştırırken yalnızca iki sürümde de aynı kabul testlerinden geçen depoları kullanın.
