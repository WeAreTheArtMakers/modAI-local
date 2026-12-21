# MODAI 6.38 · Expert residency and restart recovery

[Release and measured outcomes](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.38.0) · [Run records](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.38.0/results.json) · [Two project fixtures](../../scripts/lab/deepseek638/projects.py)

## What changed

The experimental llama.cpp worker tracks 16 recent decode steps per expert. Under sustained misses it compares up to eight eviction candidates from each eligible frequency list. It favors recent recurring routes, resets the extra history on multi-token batches and reduces the search when misses subside. Selected slots stay protected. Slot count and model routing stay under llama.cpp control. Only the predictor and eviction priority change. The worker reports sampled counts in blocks of 64 lookups. Different prompts, batching, temperatures and host load can change the hit rate. An accepted read hint does not measure physical I/O.

The default Mac model directory is `~/.local/share/modai/models`. A saved alias stores file identities and the original location in `~/.modai/model-library.json`. No weights are moved or duplicated. To use another directory, select it in the model library or run `modai storage add FOLDER`. A changed file or drive needs explicit confirmation. External drive scan roots are limited to conventional model directories and user-selected locations. The full user folder is never recursively searched by default on systems without an index. Use `modai storage scan --home` for an extra bounded scan.

## Reproduce the experiment

Use an Apple Silicon Mac, native Python 3.12 with pytest, Git, Xcode command line tools, CMake and Ninja. Install MODAI first. From the repository root or extracted predictive kit, build a separate worker. The build downloads pinned llama.cpp b13513 source, verifies its SHA-256 and checks the upstream source layout. It never downloads model weights. Skip the build if this worker is already installed.

```bash
ENGINE="$HOME/.local/share/modai/runtimes/llama-b13513-modai638"
bash scripts/predictive/build.sh "$ENGINE"
export MODAI_LLAMA_SERVER="$ENGINE/llama-server"
modai storage scan
modai storage pin "/path/to/DeepSeek-Coder-V2-Lite-Instruct-Q2_K.gguf" --as deepseek
modai --ssd-plan @deepseek --num-ctx 1024 --expert-cache-mib 128
PROJECTS="$(mktemp -d)"
python3 scripts/lab/deepseek638/projects.py "$PROJECTS"
```

The tests use the same [DeepSeek Coder V2 Lite model and checksum as in 6.36](deepseek-memory.md). Review the two new repositories before authorizing execution. Each includes a behavior contract with five visible cases and a separate pytest file with four inputs withheld from the writer. No implementation is provided. The first project generates a lowercase release slug. The second builds a package manifest while preserving the order of first occurrence.

```bash
cd "$PROJECTS/slug"
modai --auto-mode --cli-contract contract.json --gguf @deepseek --metal --ssd \
  --predictive-cache --expert-cache-mib 128 --num-ctx 1024 --persist-kv \
  --allow-write --trust-project-commands --no-internet --low-memory \
  --model-timeout 360 --cycles 3 --max-hours 0.18
```

For a controlled interruption, wait for `KV · saved`, press Ctrl+C once, then repeat the same command with `--resume RUN_ID` using the printed ID. A fresh worker may reuse the matching prompt. To try the second task, change to `"$PROJECTS/manifest"`, omit `--persist-kv` and start without a prior run. Add `--resume-automatically` to allow bounded pressure retries. A paused or rejected run does not export a patch. Inspect the reported `changes.patch` and use `git apply --check` before applying it.

## Recovery boundaries

Saving prompt state is optional. The first request evaluates the prompt and one token, discards that token and asks the private llama.cpp server to save its slot. The extra request costs time. MODAI binds the snapshot to the engine and model fingerprint, context, workspace, base, contract, prompt and prior run. It checks the digest, local ownership, size, age and the server response. This is a prompt restart. It never stitches an incomplete generation into source code.

Treat the unencrypted, owner-only files in `~/.modai/kv-v1` as sensitive local data. Only enable this feature in trusted workspaces. A snapshot is limited to 128 MiB. A completed or rejected invocation clears its active snapshot. Unused snapshots expire after 24 hours and are pruned at the next opt-in preparation. A changed prompt, missing file or mismatched identity cannot silently load stale context. Use the default without `--persist-kv` for short tasks or sensitive prompts. Recovery is specific to offline Metal CLI contracts with project memory enabled.

## Observations on the 16 GiB M1 Pro

The first process saved 102 prompt tokens (14,984,092 bytes) and was interrupted before a complete candidate. The next process restored 102 tokens in 0.042 s. The worker reported 101 cached tokens, with first content in 0.574 s. The first answer failed both cases with whitespace inside an argument. A later attempt hit system memory pressure. Reusing a prompt does not guarantee correct code or enough memory for decoding.

The execution repair stage recognizes a missing standard module or a literal printed to the wrong stream. It records failed examples and the original digest, changes at most one class of error and reruns the complete contract. Tests include a repair that still produces wrong answers and must be rejected. Unsupported errors continue through normal feedback. The live task reports distinguish this tested capability from repairs actually observed during inference.

The [release records](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.38.0/results.json) separate pressure pauses, cached input, completed generations and independently verified delivery. This is a small local test on a busy machine. It does not establish an SSD speedup across models or remove RAM requirements.
