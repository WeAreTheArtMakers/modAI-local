# Adaptive Expert Residency · MODAI 6.36 Metal lab

Build the pinned sources below with the 6.36 headers, patch and solo protocol together. Keep your previous installation separate. The worker needs a trusted, user-owned lab, its own private checkpoint area, and an immutable Compact v3 model. The default is adaptive. To reproduce fixed two-way placement export `MODAI_COMPACT_WAYS=2` before registering and running the worker.

The governor monitors reclaimable memory between chunks. A low, non-rising margin can shorten the next prefill and trim spare capacity before a paging burst. The existing hard stops remain active. This kit targets Qwen4 Compact only. DeepSeek Coder V2 Lite uses the separate llama.cpp route.

```bash
modai storage compact "$RUN"
modai storage scan
modai lab repair --library --learn --require-model --allow-write --trust-project-commands
```

`--library` checks the registered worker and assigns a private checkpoint directory. Alternatively pass explicit `--strata-lab` and `--checkpoint` paths for a controlled run. Re-register after reviewing changes to the worker, model or resource files. The trust flag authorizes execution of project tests with the privileges of the current user.

For up to ten trusted checkouts compatible with the same Python environment, start one foreground batch.

```bash
modai lab batch --library --learn --require-model --allow-write --trust-project-commands \
  --project "/path/to/first" --project "/path/to/second"
```

Each checkout gets a new task and checkpoint. An uninterrupted ranking in normal conditions may park the worker after a confirmed reset. Its anonymous transfer file is truncated. A changed configuration, pressure, a 60-second idle timeout or batch exit releases the slot. There is no background listener. The process may restart between tasks. `memory_governor.worker_reused` reports live process reuse. `memory_governor.session.mode` separately reports public prefix reuse across cold starts. Only the fixed readiness prefix can be cached in `readiness-v1.bin`. The model must still answer and rank live. Remove that file while the lab is idle to force a fresh prefill.

See [the 6.35 protocol](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.35.0/docs/experiments/model-library.md) for the reference test, scope and limits.


# Self-Optimizing Weight Streaming · MODAI 6.34 Metal lab

Rebuild the worker from this version of the kit. Use the new `modai lab repair` preset or the full Compact command with `--compact-ssd`. The setting `MODAI_DENSE_CACHE_MIB` limits dense cache space, not the total process footprint. The 16 GiB pilot uses 64 MiB. Keep the worker and model storage available throughout the run.

At most one request is in flight. Its validated address and full length must match the next foreground read. An unused request, failed read or at least 2 ms waiting at consumption halves the speculative prefix down to 1 MiB. Two consecutive misses or stalls skip the next three eligible opportunities. Four successful low-wait uses double the prefix up to 4 MiB. The original 4 MiB reservation stays in force. A smaller prefix changes how many bytes are speculative. Foreground reads complete the remaining bytes before dispatch. A healthy rate increase no longer clears a pending read merely because a pacing counter reset.

Inspect `ssd_residency.window` for staged bytes, partial reads, foreground waits in microseconds, growth, shrinkage, skipped opportunities and final limit. These counters are local to one worker. `wait_us` measures waiting on a matched read, not total SSD latency. The Metal worker does not write a replacement copy of the weights. RAM and system swap are still required as determined by the active working set.

## Predictive Weight Streaming

Rebuild the native worker with all headers below, including `predictive.hpp`. A Compact candidate run with `--compact-ssd` may overlap one validated 1–4 MiB read with Metal work if the governor detects spare capacity. Both resident pages and the speculative read count toward the dense allowance. An unmatched read expires at the next group. Short reads fall back to the checked foreground path. The router, precision and KV contents are unchanged.

Use `--compact-sync-reads` with `--compact-ssd` to retain cache and OS hints without the asynchronous read. Inspect `ssd_residency.predictive` in the state for issued, used, discarded and failed reads and bytes served. Missing counters can indicate an older worker or a synchronous run. See the [two-repository experiment](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.33.0/scripts/lab/repair633/README.md).

## Adaptive SSD Residency

The optional 6.32 worker adds priority hints to the existing SSD path for Qwen4 35B Compact v3. Rebuild the worker from the kit below. Combine `--compact-ssd` with `--compact-learn` on an eligible Compact run. A matching verified project and model can supply up to 64 offset and length pairs, bounded again by the configured ceiling. At 64 MiB the worker accepts up to 16 priorities. These are hints for 1 to 4 MiB dense blocks. Only a checked request from the current graph can load data. A stale hint cannot supply bytes. Expert route caching and dense block hits are separate counters. Memory pressure can revoke the entire dense allowance.

For a trusted Python project with existing failures, see [repair without file names](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.32.0/scripts/lab/boltons632/README.md). Inspect `ssd_residency` in the state or use `modai lab insights --state "$STATE"` on a repository repair. `seeded` counts priorities read by the new worker. `hits` and `saved_bytes` count actual cache reuse at the respective layer. They do not measure physical SSD traffic. Keep one worker per lab directory. Older workers can report unavailable telemetry.

## Adaptive Inference Budget

See the [NDJSON exercise](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.31.0/scripts/lab/ndjson/README.md) for a full command. Add `--inference-budget SECONDS` to a single-candidate adaptive ranking run to control worker admission. The estimate uses matching verified project runs when available. Zero permits CPU search in auto mode. Mandatory model mode pauses if it cannot fit. Project tests have their own timeouts.

This source-only lab targets one Qwen4-35B-A3B Compact v3 configuration. A normal MODAI installation uses the existing Strata HTTP service. Only a separately built lab engine changes how expert data is read. Keep it separate from working installations. This build accepts one text-only slot with optional constrained greedy decoding and up to 2,048 tokens. It has no speculative decoding, tool grammar, batching, or numerical parity certification. Do not expose it to a network or use it unattended.

## Read a run summary

From this toolkit directory, run `python3 run_report.py /path/to/state.json`. Give multiple paths to emit one JSON line per valid file. Each record contains only the lowercased model and status with whitespace collapsed. The tool accepts regular UTF-8 files up to 2 MiB with both labels present and up to 256 characters each. A bad file yields an indexed diagnostic on stderr and a nonzero exit status. Model names can include paths. Review output before sharing.

[Repeat the 6.30 experiment](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.30.0/docs/experiments/verified-skills.md) from the incomplete starter archive. The solver handles bounded single-string transforms in separate new modules, including JSON field extraction. Select a protected discovery file with `--compact-contracts tests/test_report.py`. The complete suite still runs. With one ranked candidate, `--compact-quality adaptive` checks live transport and the model's operation choices. It records no coding qualification.

## Plan checkpoint space

Run `python3 space_plan.py /path/to/volume` in this kit to see whole MiB per image, simultaneous storage, and signed remaining space. The default assumes three copies of one maximum-size image plus a header allowance per copy. Use `--image-bytes 67915964 --copies 3` for the example in the video. The command reads available space and never reserves it. Leave room for the OS, swap, model files and other saved checkpoints. A positive estimate cannot guarantee a safe run.

## Adaptive Solver

The [disk planner exercise](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.29.0/docs/experiments/adaptive-solver.md) starts from an earlier toolkit snapshot without the three modules. Use that fixture, since this kit already includes the delivered code. CPU mode needs only MODAI, Git and a trusted project. The model and auto routes require the optional native setup below. All modes require intact protected examples and a fresh target set.

## Integer function projects

Use `--compact-functions --compact-grammar --compact-candidates 2` instead of `--compact-create FILE` for two to five new Python modules. This requires a private checkpoint directory, explicit permission to run trusted project tests and an isolated solo task. Only protected, named integer examples supply function contracts. A single candidate requests operation rankings directly. Two candidates enable the raw function attempt first. With `--compact-learn`, an identical rejected header can avoid another prefill. Resource and verification checks always run.

See [commands, limits and the parcel quote experiment](../../docs/experiments/dynamic-functions.md). The native worker is unchanged from 6.27. Compact tasks now allow up to five minutes for initial host load to drop within the original time budget. If that expires, rerun the same command.

## Neural Memory Engine readiness

The optional 6.27 harness can reuse the language-specific **advisory** coding probe between new Metal processes. Use `--compact-learn --compact-quality report` with one writer. Every request still needs current resource samples and a live OK from the model. A successful measurement lasts up to six hours. An unsuccessful measurement lasts up to one hour and stays marked as failed. Only completed visible probes qualify. The engine checks the language, model and runtime identity. The private record stores typed measurements, with no prompts or project source.

Use `--compact-refresh` for a fresh advisory measurement, `--compact-quality strict` for a mandatory live challenge, or `--no-project-memory` in place of `--compact-learn` to disable history. No quality record replaces project tests or authorizes writes.

The `--compact-synthesize` option now includes Python and Swift CLI operations. The four ranked decisions select the input, tokenization, transformation and reduction. Only observed alternatives can enter the bounded search. The built-in language covers 90 combinations per CLI backend. See the [two new project experiments](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.27.0/docs/experiments/readiness-memory.md) for setup, commands and limitations.

## Compiler repair and operation search

These are opt-in Python harness features in 6.26. The private Metal protocol and model files from the 6.25 lab remain compatible. Choose a new target in a clean, trusted repository with committed pytest tests. Project commands run with your local permissions. Inspect the tests before granting trust.

- Add `--compact-repair` to a candidate search to ask for one replacement line after a located parser or compiler error. Unlocated errors, partial replies, multiline replacements and unchanged results cannot yield a repair. A diagnostic contains a line number and a bounded category. The prompt includes the task and up to three lines of the draft.
- For small AppleScript text pipelines, add `--compact-synthesize --compact-grammar`. The last candidate uses four ranked choices for input, unit, reduction and output. With one candidate the whole run uses that route. With two, the first attempt still asks the model for source. This is a constrained search over 54 compositions, with at most six fresh checks. It does not cover general applications.
- With `--compact-learn`, previously delivered operations can break ties between equally small changes. A matching export and a complete test run are required. Use `--no-project-memory` instead to disable history. No prior success can skip current checks.
- Review `compact_experience.trials` in the run state. `proposal` is the model choice. `checks` shows each attempted combination. `operations` describes a passing composition, if any. The four classifications are never accepted as source code.

See the [6.26 experiment and exact command](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.26.0/docs/experiments/compiler-synthesis.md).

## Inputs

- [Strata source at 1503ce9](https://github.com/Niko1221/Strata/tree/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2), the [macOS control package and q4_lite resources](https://github.com/Niko1221/Strata/releases/tag/v0.2.35), Metal C++ headers, CMake, Ninja, Xcode command line tools.
- [Pinned Compact v3 and PLE Q4 files](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata/tree/7075570aadec5c33168c9295521d032bc2b83c48). The prepared model folder was about 30 GiB on the test Mac. Leave additional space for conversion and OS swap. The model weights, Apple headers and binaries are separate downloads. Check the original files against these SHA-256 values.

```text
8719b8a8062958b26345759020c6f72317ef1a1acd83df2387ca032cf226cbf7  Qwen4-35B-A3B-Compact.strata
2d98fe1c307fa80497dfc5e10ac47afddee0154a210f420431fe51831cda2c60  Qwen4-35B-A3B-PLE-Q4.gguf
```

Use absolute paths. Set LAB to this directory, SRC to a fresh pinned Strata checkout, CORE to its separately distributed control directory, METAL_CPP to the headers, RESOURCES to the q4_lite metal directory, MODEL to the verified model folder, and RUN to a new directory outside the checkout. For an existing installation keep the model path and place the pinned tokenizer assets at MODEL/hf. The converted GGUF refers to the expert file by absolute path.

Only for a fresh conversion, set HF to the upstream tokenizer directory with generation_config.json and tokenizer-compat. Run these commands from a trusted control directory. The helper checks the original converter hash and uses disk spooling and 512-row groups for two large vocabulary matrices. It checks the boundary rows. The audit below can compare a second full conversion.

```bash
set -e
cd "$CORE"
OUT="$MODEL/metal/compact"
mkdir -p "$MODEL/metal"
mkdir "$OUT"
PY="$CORE/python/bin/python3"
"$PY" -B "$LAB/metal-compact.py" --strata "$MODEL/Qwen4-35B-A3B-Compact.strata" \
  --ple-gguf "$MODEL/Qwen4-35B-A3B-PLE-Q4.gguf" --hf-dir "$HF" --out "$OUT/Compact.gguf"
"$PY" -B tools/iq_pack.py --gguf "$OUT/Compact.gguf" --out "$OUT/pack" --compat-bf16
"$PY" -B tools/qwen4_strata_pack_fix.py "$OUT/pack"
```

## Build and stage one disposable engine

```bash
set -e
cd "$SRC"
test "$(git rev-parse HEAD)" = 1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2
git apply --check "$LAB/adaptive.patch"
git apply "$LAB/adaptive.patch"
cp "$LAB/"*.hpp engine/metal/src/engine/
cp "$LAB/solo.inc" engine/metal/probe/
FLAGS="-isystem $(xcrun --show-sdk-path)/usr/include/c++/v1"
cmake -S engine/metal -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DMETAL_CPP_DIR="$METAL_CPP" -DCMAKE_CXX_FLAGS="$FLAGS" -DCMAKE_OBJCXX_FLAGS="$FLAGS" \
  -DSTRATA_BUILD_ID=1503ce9 -DSTRATA_METAL_VERSION=modai-636-q4 -DSTRATA_GEOMETRY=q4_lite
ninja -j 2 -C build window_probe
export MODAI_STRATA_PORT=18089
python3 "$LAB/prepare.py" "$RUN" "$MODEL" "$SRC/build/window_probe" "$RESOURCES" --port "$MODAI_STRATA_PORT" --dense-cache-mib 64
```

## Model Conversion Integrity

Use a trusted conversion and control installation. Keep the input files unchanged. This offline check reads the source, PLE, GGUF and tokenizer assets. Allow time for a full sequential read. It does not start generation.

```bash
export MODAI_STRATA_CONTROL="$CORE"
modai --strata-lab "$RUN" --compact-integrity --no-internet
```

For a full comparison, repeat the conversion in a new directory with exactly the same absolute input paths. Never overwrite the active model. The GGUF embeds the source path. Use a new destination on a volume with at least 4 GiB of additional free space plus room for scratch files.

```bash
cd "$CORE"
COPY_DIR=$(mktemp -d)
"$CORE/python/bin/python3" -B "$LAB/metal-compact.py" \
  --strata "$MODEL/Qwen4-35B-A3B-Compact.strata" \
  --ple-gguf "$MODEL/Qwen4-35B-A3B-PLE-Q4.gguf" --hf-dir "$MODEL/hf" \
  --out "$COPY_DIR/rebuild.gguf"
modai --strata-lab "$RUN" --compact-integrity \
  --compact-rebuilt-gguf "$COPY_DIR/rebuild.gguf" --no-internet
```

Check `passed` and `rebuild_compared` separately. The default audit checks pinned inputs and selected conversion operations across all 40 layers. Only the additional comparison checks both full GGUF digests. Neither establishes the quality of the original weights. See the [measurement record](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.24.0/docs/experiments/conversion-integrity.md).

## Independent inference checks

Use the fresh 6.29 build, its matching control Python with NumPy and GGUF, and immutable model files. Run the conversion audit first. Keep the Mac idle. The CPU comparison can read another 540 MB of output weights after the Metal probe exits. The temporary activation file is restricted to this diagnostic. Normal Auto Mode does not create it.

```bash
export MODAI_STRATA_CONTROL="$CORE"
modai --strata-lab "$RUN" --compact-independent --compact-ssd --no-internet
```

A pass with `full_forward` set to `null` covers the output projection only. CPU arithmetic reuses Metal's incoming hidden states. To compare against a separate engine, export three public synthetic prompts as comma-separated token IDs, one sequence per line. The output path must be new and absolute.

```bash
modai --strata-lab "$RUN" --compact-export-inputs "$HOME/modai-625-inputs.txt" --no-internet
```

Use your trusted reference runtime to compute next-token logits for those exact IDs with the same vocabulary and compatible weights. Create a directory at an absolute path `ROWS` containing `logits.f32` (three consecutive rows of 248,320 little-endian float32 scores, with no header) and a `record.json` object. Set `model` to `Qwen4-35B-A3B`, `input_sha256` to the exported file digest, `logits_sha256` to the score file digest and `engine_sha256` to the reference executable digest. Use lowercase hexadecimal. MODAI reads files only. The operator must verify their provenance and the reference's independence. A different build digest alone cannot establish independence.

```bash
modai --strata-lab "$RUN" --compact-independent --compact-reference-rows "$ROWS" --compact-ssd --no-internet
```

Both comparisons require finite values, matching top tokens, maximum absolute error of 0.002 or less and RMSE of 0.0002 or less on every row. Keep the older bit-exact parity diagnostic for matching implementations. A materially different quantization may also cause disagreement.

## Numerical parity and cold replay

Use two separate, trusted builds. Keep the same verified model folder, tokenizer and Metal resources throughout both runs. Build the 6.25 writer with all the headers and solo.inc from this kit. The CPU check requires head_trace.hpp. An older engine cannot negotiate ranked tokens. The reference uses the upstream window probe with a stand-alone paging adapter. Its expert slots are indexed by expert ID. It keeps upstream dense projection and arithmetic and has no MODAI adaptive expert cache. It still shares the underlying conversion, kernels and quantization with the writer. Never apply both patches to the same checkout.

Set REF to a second clean checkout at the same pinned revision. Make sure its build/metal directory contains exactly the same resources as RUN/staged/metal. Run each diagnostic separately when the Mac is idle. A probe is a local executable, so use only a trusted build.

```bash
set -e
cd "$REF"
test "$(git rev-parse HEAD)" = 1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2
git apply --check "$LAB/reference.patch"
git apply "$LAB/reference.patch"
FLAGS="-isystem $(xcrun --show-sdk-path)/usr/include/c++/v1"
cmake -S engine/metal -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DMETAL_CPP_DIR="$METAL_CPP" -DCMAKE_CXX_FLAGS="$FLAGS" -DCMAKE_OBJCXX_FLAGS="$FLAGS" \
  -DSTRATA_BUILD_ID=1503ce9 -DSTRATA_METAL_VERSION=modai-reference -DSTRATA_GEOMETRY=q4_lite
ninja -j 2 -C build window_probe
test ! -e build/metal
cp -R "$RESOURCES" build/metal
export MODAI_STRATA_CONTROL="$CORE"
modai --strata-lab "$RUN" --compact-parity "$REF/build/window_probe" --compact-ssd --no-internet
modai --strata-lab "$RUN" --compact-replay --no-internet
```

Parity measures the next-token logits of three fixed prompts. It requires identical input IDs and exactly 248,320 finite float32 values per row. Any different bit fails the check. The two processes run in sequence. A probe without cooperative pause stops on sustained paging, excessive swap growth or a hard resource limit. A stopped comparison has no passing result.

Replay uses a fresh temporary image for an unrelated one-line language question. It compares one continuous response of up to eight tokens against a new process restored after the first token, including the stop condition and resumed prefill. Both diagnostics use synthetic inputs and do not edit a project. Neither establishes program correctness.

## Candidate checks in Auto Mode

The example below enables an advisory language check, bounded search and optional trial history. For an admission gate use `--compact-quality strict`. This requires one precise response in the target language before the writer sees the task. A valid but unhelpful answer in `report` mode is recorded. Missing protocol receipts always stop execution.

With `--compact-candidates 1` through `3`, each completed proposal must pass a separate project copy with unchanged protected inputs and a full pytest suite. Python receives a syntax check, Swift requires swiftc with frontend parsing and AppleScript requires macOS osacompile. The normal write policy, verification and clean delivery remain mandatory. Repeated output, incomplete generations and malformed answers cannot become files. The feedback strategy can prefill an opening Markdown language fence, never an implementation. A Git copy does not sandbox test commands. Only run trusted projects.

`--compact-learn` uses up to 64 recent run records, matching the project, commit, test fingerprints, task, destination and writer identity. It ranks strategies and skips previously rejected source digests. For malformed, looping or exhausted generations it can skip the same greedy prompt before inference. Changing the prompt or its output budget permits a new attempt. Only a completed patch with passing delivery counts as a win. Candidate feedback uses fixed failure categories. General project memory stays off. For isolated runs without reading previous trials replace `--compact-learn` with `--no-project-memory`. Each strategy and prompt uses its own private checkpoint. Up to three images can persist per run. Reruns with different feedback may add files. Use a fresh directory for a different experiment and remove private checkpoints after testing.

### Optional controls in 6.24

- `--compact-grammar` requires candidate checks and a checkpoint. Metal ranks 1,024 next tokens. The controller chooses among those IDs using a restricted AppleScript, Swift or Python prefix grammar and checks the echo. No admissible ID means rejection. A partial grammar can reject valid programs or allow invalid ones. Parsing, compilation where applicable and the protected tests still decide. Changing the grammar invalidates matching trial history and checkpoints.
- `--compact-ssd` prioritizes recurring dense blocks by observed bytes per slot in the preceding pass. When the pacer permits it, the engine can ask macOS to read ahead one familiar block in the next group. Checked reads remain mandatory on a miss. Use `modai --strata-cache-report "$RUN/native.log"` to inspect logical reads and advice counts. An accepted hint cannot prove a physical read or a speedup.
- The example uses Qwen alone. For a separate multi-model experiment, add `--compact-handoff /absolute/path/to/writer.gguf` only if you want a second local model. It needs a current passing `--calibrate` writer profile on this machine, the same GGUF, sufficient headroom and llama-server. After the bounded candidate plan fails in a clean isolated project, MODAI releases Metal before allowing one draft. It cannot override a readiness failure. The same tests and delivery checks apply.

## Sequential local writers

First run the primary-only example below. To opt into a smaller second model, set `SMALL` to one absolute local GGUF path and calibrate it with llama.cpp installed. A CPU-only example follows.

```bash
modai --calibrate --calibration-model "llamacpp:$SMALL" --calibration-contexts 4096 --calibration-layers 0 --no-internet
```

Add `--compact-orchestra "$SMALL"` to the primary-only example with `--compact-quality report`, `--compact-learn`, a candidate count and a new checkpoint directory. Do not combine it with `--compact-handoff`. Calibration must qualify for structured drafts or native writing on this machine and model within 30 days. A missing profile, active pressure or changes to project inputs can stop the attempt.

The controller can release Metal after a failed advisory language check and one rejected primary attempt. If an identical project, task, writer, grammar and test set already produced three recorded dead ends and failed the advisory check, the controller can skip Metal startup entirely. This requires explicit permission for the second writer. It records the skip separately from a successful readiness check. The local GGUF must independently pass resource and calibration checks. It produces at most two JSON drafts, with no direct tool authority. Every new draft must pass normal project and delivery checks.

With `--compact-learn --compact-grammar`, the primary detects short cycles, task echoes and recent rejected token fingerprints. Same-project verified successes can break ties between strategies. For a secondary retry MODAI can use failure categories, test names, a compiler line number, up to six short positive text constraints from unchanged failing tests and the writer's own recent draft. Project memory stores fingerprints and outcomes instead of source text for this feature. The offline model can still generate invalid code. See the [6.25 measurements](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.25.0/docs/experiments/independent-inference.md).

## Private Auto Mode with Adaptive Memory Governor

Use the **6.29** build above for the new flags. Choose a trusted absolute RUN directory outside the project and set CORE to the trusted Strata control directory. Both contain executable code. The engine talks to MODAI over private pipes. It requires neither a listening server nor an API key. Leave the HTTP server stopped for this experiment.

Start in a clean Git project with committed pytest checks, no project instructions and no existing target. Review the tests before giving permission to run them. For the QuickCount experiment, use the test-only fixture in the release. Start with only the committed tests.

```bash
export MODAI_STRATA_CONTROL="$CORE"
# Choose a new, private path outside the project. Keep it unchanged on retry.
CHECKPOINT="$HOME/.modai-quickcount-625"
modai --workspace "$PWD" --model strata:qwen4-35b-a3b-compact \
  --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-learn --no-visual-review \
  --compact-candidates 3 --compact-grammar --compact-ssd --compact-quality report \
  --cycles 1 --max-hours 1 --model-timeout 1200 --num-ctx 2048 \
  --compact-checkpoint "$CHECKPOINT" --compact-restart-after 1 \
  --strata-lab "$RUN" --compact-create QuickCount.applescript \
  "Create a macOS AppleScript app. Ask for text in a dialog, then show only its word count in a second dialog. Use built-ins. At most four lines."
```

MODAI uses the pack's tokenizer and chat template with reasoning disabled. It requires a complete OK response before sending the task. The text-only writer gets one user message and a ceiling of 256 output tokens. It can create a single new top-level `.applescript`, `.swift` or `.py` file. The model cannot pick the destination, edit an existing file, run tools from its response or request another writer. MODAI checks the native token count and end token, removes an optional complete code fence and normalizes surrounding whitespace. The normal write, protected test and delivery checks still apply. The original checkout stays clean. Review the resulting patch before applying it. MODAI never restores executable paths from project memory.

Before startup, two consecutive samples must show at least 22% free memory and fewer than 64 swap-out pages/s with nominal or fair thermal state. A fair thermal state, nonzero swap traffic or less than 30% free selects a 64 MiB ceiling and 64-row prompt setting. Otherwise the ceilings are 512 MiB and 128 rows. A lower user ceiling always wins. The engine can choose smaller working sets. During generation a burst triggers a PAUSE request. The engine acknowledges at an I/O boundary, keeps its current window and waits for RESUME. A hold is bounded by 90 seconds and the call deadline. Missing telemetry, severe thermal pressure, a failed acknowledgement or a timeout stops the attempt. Only the private child is managed. Check `memory_governor`, `inference_readiness` and `inference_guard` in the run state for measurements.

## Recover an interrupted generation

For normal use, omit `--compact-restart-after` and keep `--compact-checkpoint`. MODAI saves the first output token, then a checkpoint every eight more tokens. The optional restart test changes the first boundary to N (1–8), reaps the private Metal child, clears the transfer file and starts a new child. A response ending before that boundary cannot demonstrate a restart. Both options apply only to the offline solo workflow above. For the volatile single response path, also omit candidate search and replace learning with the no-project-memory flag.

If the process exits after a save, rerun the **same command from the same clean project** with the same checkpoint directory. The new run repeats the readiness check, verifies the file, imports it, exports the live state again and compares its digest before continuing. The last output token is the next input. The writer skips prefill of the saved prefix. A matching file suppresses the forced restart on retry. Work after the last committed boundary can be lost. Use the run's `memory_governor.checkpoint` to check saves, restores, verified cells and actual restarts. A restored image alone cannot pass delivery.

MODAI rejects simple line-comment placeholders and bare language labels. A suffix of 8–32 tokens repeated three times at a save boundary pauses the attempt. Deliberately repetitive files can trip this check.

Keep the lab, control code, tokenizer, model files, Metal settings, project, task and tests unchanged. MODAI checks large files by local file identity and metadata to avoid reading the full model. Verify the published hashes before use. If a checkpoint is rejected, keep it for diagnosis and start with an empty private directory. A repeated token sequence can pause greedy generation. Review the prompt before starting over. An earlier checkpoint may still be present after success.

Treat this directory like private source code. Use a trusted local POSIX filesystem with space for a transfer file, the previous save, the replacement and OS swap. Each image is capped at 256 MiB. The owner-only snapshot contains generated token IDs and model state in **unencrypted** form. The checksum detects accidental damage. It does not authenticate an untrusted file. Never download, share, commit or sync these files. Remove the dedicated directory after checking your result. These checkpoints are separate from project memory, expert weights and the HTTP server.

## Optional HTTP service with manual supervision

Save other work first. Check that the chosen port is free. Use the same value for preparation, server and client. Keep Activity Monitor visible. Stop the test server on sustained swap activity or thermal pressure. The MODAI call guard can cancel a request but cannot stop a server you started. Our lab also used a separate observer of the test process group. Its stop conditions and the sample intervals are in the experiment report.

```bash
cd "$CORE"
mkdir "$RUN/home"
HOME="$RUN/home" OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=2 \
  nice -n 10 ./python/bin/python3 -B -u serve/server.py --engine strata \
  --config "$RUN/compact.json" --host 127.0.0.1 --port "$MODAI_STRATA_PORT" --parallel 1 --offline --strict-model
```

Once loading and paging have settled, use `MODAI_STRATA_PORT=18089 modai --readiness --model strata:qwen4-35b-a3b-compact` from another terminal. Auto Mode repeats this check on its own. End the server with Ctrl+C after the test.

## Adaptive dense weights

The cache belongs to a single immutable model window. It operates on dense weight bytes before uploading each synchronous segment. Only blocks of at least 1 MiB that were read during an earlier pass qualify. Slots hold up to 4 MiB. The file offset and exact byte count must both match. Expert weights, the vocabulary projection, PLE, model responses and KV state use separate paths.

Set `--dense-cache-mib` during staging. This is a ceiling in multiples of 4 MiB between 0 and 2048. Start at 512 or lower. Use 0 as the streaming control. Restart the disposable server after changing the configuration. The setting requires both dense streaming and head tiling. It never changes the model precision or context window.

- The allowance starts at zero. Three quiet samples can add 64 MiB. A reclaimable-page estimate based on free and inactive pages further limits the allowance to half the headroom above 12% and at most one sixteenth of managed memory. This estimate differs from the system pressure percentage.
- A small paging burst or headroom below 14% halves the allowance. A reading below 13%, 64 or more swap-out pages/s, missing data or stale samples reset it. Each decision applies at a synchronous boundary. The external readiness and cancellation guards remain active.
- The first 32 MiB can borrow the last quarter of the existing 128 MiB staging allocation. If a segment needs that space, the cache invalidates the aliases before writing and stops borrowing for that window. Additional slots use volatile Mach pages. When a page is missing, MODAI drops the volatile tier, reads from the file and holds off new volatile admissions for four passes.
- `reserved` includes the borrowed slots. It measures logical capacity in use. The OS decides physical residency. A hit always copies into the same staging range before Metal dispatch. A reset releases the volatile allocations and makes borrowed space reusable.

Inspect a lab log locally after a run with `modai --strata-cache-report "$RUN/native.log"`. Keep one log per comparison. The reader accepts a regular file up to 64 MiB and counts complete dense and timing pairs, including readiness. A cancellation can leave completed steps in the log. Check Auto Mode’s delivery status separately. For an uncached control set `MODAI_DENSE_CACHE_MIB` to `"0"` in the staged configuration.

### Reproduce the small byte comparison

On macOS, use the exact conversion described above. The fixed range begins at byte 25,559,040 in that file, at the start of `blk.0.attn_qkv.weight`. A different conversion can put unrelated bytes there. The program reads the same 16 MiB in five passes with a 0 MiB and a 16 MiB allowance. It verifies every block against a separate direct read. The final pass forces the allowance to zero.

```bash
c++ -isystem "$(xcrun --show-sdk-path)/usr/include/c++/v1" -O2 -std=c++17 \
  "$LAB/dense_probe.cpp" -o "$RUN/dense-probe"
"$RUN/dense-probe" "$MODEL/metal/compact/Compact.gguf"
```

Expected logical reads are 80 MiB and 48 MiB respectively, excluding reference reads. This exercises admission, reuse and eviction under controlled budgets. It does not load the model or predict generation speed.

## Adaptive Prefill

The lab starts at 64 rows. The Metal window samples uncached expert reads, reclaimable pages and host swap activity between layers. After three quiet samples it can request 128 or 192 rows for the next prompt. Each request caps its scratch allocation at the initial target and prompt length, with a 64-row floor. Under pressure, subsequent chunks can shrink to 96 or 64. Ten seconds without fresh samples resets the requested capacity to 64. Chunking balances the tail and retains every prompt position. For a fixed baseline set `STRATA_METAL_PROMPT_CHUNK` to `"64"` in the staged JSON. Compare `MODAI prefill` and `MODAI timing` lines with the same input, model and load. A higher target in a log is only a suggestion for future work.

## Persistent expert slots

The router runs before each layer. A single Metal window keeps immutable expert rows between tokens and requests for the same model. Two slots per layer are reserved in the tail of the existing 256-row staging buffer. Each route halves that layer’s past scores and adds weight for current selections. A hot miss can displace a colder row that the current route does not need. Every unretained miss uses a temporary slot. A wide route can reclaim the tail. The code invalidates a slot before overwriting it, commits a cache entry only after a complete positional read and waits for synchronous dispatch before reusing buffers.

The tested model uses a 457,179,136-byte staging allocation plus small CPU bookkeeping tables. Dense weights, Metal resources and OS memory are separate. The cache ends when the engine unloads the window. It never saves weights or prompts to MODAI project memory.

To change the per-layer limit, set `MODAI_COMPACT_WAYS` as a string inside the staged `compact.json` object's `env` before starting the server. Use `"0"` for a read-through control, `"2"` for the tested setting or another integer up to six. The native log gives `reads`, `bytes`, `hits` and `saved` for each completed chunk. Compare `saved / (bytes + saved)` on identical routes. This counts avoided expert read calls at the application layer. It cannot establish physical SSD traffic, swap writes or end-to-end speedup.

The reader starts with a 192 MiB/s ceiling. It observes read throughput, a Mach reclaimable-page estimate and active swap at layer boundaries. It lowers the ceiling as low as 96 MiB/s under pressure and increases it by 32 MiB/s after three healthy intervals up to 768 MiB/s. A paging burst also triggers a brief wait. No experts are pruned. These numbers describe software pacing, not measured disk speed or token throughput. Client cancellation can interrupt at read boundaries. See STRATA-LICENSE for upstream attribution.

## Experimental streaming of dense weights

For the pinned Q8_0 output matrix the lab processes 4,096 vocabulary rows at a time in 8.5 MiB, then runs the original global argmax over all 248,320 logits. A separate 128 MiB buffer stages the dense weights used in each synchronous segment. The original GGUF remains mapped. These numbers bound two scratch areas only. Streaming trades additional reads per token for a smaller active weight set and may be slower on your machine. Keep the model files immutable during a run.

In the generated configuration, set `MODAI_DENSE_STREAM` to `"0"` for mapped dense weights, or `MODAI_HEAD_TILES` to `"0"` to disable both experiments. Count dense and head reads separately from expert reads when assessing total I/O. The lab can still put a 16 GB machine under severe swap pressure. See the [trial report](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.20.0/docs/experiments/dense-weights.md) before running it.
