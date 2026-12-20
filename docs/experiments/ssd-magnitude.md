# Qwen4 on a 16 GiB M1 Pro

**MODAI 6.13.0, 20 December 2026.** The planner and local catalog worked on this Mac. Treat generation with these profiles as experimental.

## Why separate the tables?

The [video](https://www.youtube.com/watch?v=jgvzDYoqF7k) motivated three changes. Inspect the hardware and actual model files first, give infrequently read weights a different placement, and time the first visible answer separately from the whole call. The supplied transcript was used for the video. [Magnitude's benchmarks](https://magnitude.dev/benchmarks) describe different hardware. The numbers below come from this Mac and GGUF indexes.

[Qwen4](https://huggingface.co/Qwen/Qwen4-35B-A3B) uses learned bigram and trigram embeddings. [DeepSeek Engram](https://github.com/deepseek-ai/Engram) is another sparse lookup design. Each model needs runtime support for its own architecture. MODAI's Neural Memory Engine stores project facts, failed trials and verification evidence separately. It never writes a user project into model weights.

| [Unsloth GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main) | Total GB | N-grams GB | Expert GB | Other GB | Selected expert MB/token at zero cache hits |
| --- | ---: | ---: | ---: | ---: | ---: |
| UD-IQ2_XXS | 23.397 | 11.520 | 9.764 | 2.101 | 291 |
| UD-Q4_K_M | 35.185 | 11.520 | 20.703 | 2.950 | 630 |
| UD-Q4_K_XL | 36.239 | 11.520 | 21.945 | 2.764 | 668 |

Decimal file sizes include headers. We verified both IQ2 shards locally. For Q4 we read the first-shard index and used the identical published second-shard digest. Both Q4 variants remain untested for generation. The last column sums expert spans in 40 non-draft layers and applies the 8/256 routing ratio. At an assumed 80% byte hit rate, XL would still need roughly 134 MB of missing expert data per generated token. Actual physical reads vary with routing, alignment and OS caching. Cache capacity alone cannot predict hit rate.

## Reproduce locally

Use MODAI 6.13.0 or later. Choose a native arm64 build with matching `llama-server` and `llama-fit-params` binaries in one directory. We used [llama.cpp b13513](https://github.com/ggml-org/llama.cpp/releases/tag/b13513). The older build 10964 installed here did not support this tokenizer or the expert cache flag. The explicit `MODAI_LLAMA_SERVER` override wins. SSD commands otherwise look in `~/.local/share/modai/runtimes/llama-b13513/` and then PATH. Regular GGUF use keeps its existing search path. MODAI does not fetch binaries or models.

```bash
# Optional if your matching build is elsewhere
# export MODAI_LLAMA_SERVER=/absolute/path/to/llama-server
MODEL="$HOME/Downloads/Qwen4-35B-A3B-UD-IQ2_XXS/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"
modai --ssd-plan "$MODEL" --num-ctx 2048 --expert-cache-mib 512
```

Inspect `ssd_profile_available` and `unavailable_reason`. The planner checks GGUF v3 indexes, shards, tensor spans and runtime compatibility. Check downloaded file hashes against the publisher separately. An estimate gives no guarantee of free RAM, Metal offload or usable speed. When ready for an actual model load, run one command at a time.

```bash
modai --metal --ssd --calibrate --gguf "$MODEL" --num-ctx 2048 \
  --expert-cache-mib 512 --no-internet

# In a clean, trusted Git project with tests you have reviewed
modai --metal --ssd --gguf "$MODEL" --num-ctx 2048 --expert-cache-mib 512 \
  --auto-mode --allow-write --trust-project-commands --no-internet \
  "Reproduce the failing test and make the smallest fix."
```

For the bounded [integrity CLI experiment](metal-auto.md), start in a new Git repository containing the committed [fixture](metal-fixture/) and no implementation. The trusted flag lets the project execute commands. Use it only after reviewing the tests.

```bash
modai --metal --ssd --gguf "$MODEL" --num-ctx 2048 --expert-cache-mib 512 \
  --auto-mode --cli-contract contract.json --allow-write --trust-project-commands \
  --no-internet --no-project-memory --low-memory --cycles 2 --max-hours 0.2
```

One slot uses lazy mmap, CPU placement for `per_layer_token_embd`, Q8 KV and two worker threads. [Expert caching](https://github.com/ggml-org/llama.cpp/blob/master/docs/moe-cache.md) requests direct I/O only in the managed child. Check `metal.server.direct_io_confirmed` in a CLI run for runtime evidence. A zero cache disables expert streaming and requires room for the remaining weights. The supported profile is limited to Qwen4 MoE with both tensor groups. A DeepSeek patch or a loose Engram file cannot serve as the main GGUF.

The CLI workflow waits up to six minutes for two consecutive quiet samples including zero swap-outs, sufficient capacity and nominal temperature. A missed window leaves a paused record. Retry in the same clean project once pressure subsides. Calibration and CLI candidate calls record `first_content_s` and total time separately. Only a normal stop qualifies for evaluation. Check the generated patch and the independent tests before applying it.

## Optional Magnitude transport

With [Magnitude](https://github.com/magnitudedev/magnitude) installed separately, register only the intended model directory and start its service. Run the two MODAI commands from another terminal.

```bash
magnitude models folders add "$HOME/Downloads/Qwen4-35B-A3B-UD-IQ2_XXS"
magnitude serve
# In a second terminal
modai --magnitude-models
# Replace the quoted value with an exact returned model identifier
modai --model 'magnitude:MODEL_ID' --no-internet --read-only "Summarize this project"
```

The adapter connects to `127.0.0.1:10100/inference/v1`, ignores proxy settings, sends no provider key and refuses redirects. MODAI leaves service ownership and model placement to Magnitude. Its own network configuration is independent. Magnitude 0.3.41 returned the real local IQ2 identifier and classified the model as streamed. The chat transport was tested with a mock server. No live Magnitude generation speed was measured.

## Initial CLI results

- The 23.397 GB IQ2 pair passed SHA-256 verification. The matching [vocabulary-only tokenizer](https://github.com/ggml-org/llama.cpp/blob/b13513/tools/tokenize/tokenize.cpp) returned 23 IDs for the 72-byte, newline-terminated CLI contract. No answer was generated by that operation.
- At 2,048 tokens with Q8 KV, the Metal estimate was 10,804 MiB without an expert cache, 2,945 MiB with 1,024 MiB of expert cache and 2,433 MiB with 512 MiB. Mapped host weights remain large. These are projections from `llama-fit-params`. Neither peak resident memory nor direct I/O during inference was established.
- The 1,024 and 512 MiB Auto Mode attempts waited 360.205 and 360.439 seconds respectively. Neither found two quiet samples. Both stopped before server launch with `paused` evidence. The project stayed clean, with zero generated patches and no task pass rate to report.
- A separate read-only test requested `F_NOCACHE` and sampled 128 distinct aligned 128 KiB blocks per group with serial `pread` calls. The median and 95th percentile were 0.318 and 0.482 ms for experts and 0.321 and 0.557 ms for N-grams. These 32 MiB of reads exclude routing, compute and prompt evaluation. They cannot establish decoding throughput.

Before recommending a 36 GB variant, first require repeatable IQ2 generation with measured first content, sustained paging, correct offload and fresh-checkout acceptance. Keep the Mac's temperature, swap and free-space limits in place.

## Removable storage and project Auto Mode

A USB exFAT SSD received both real GGUF shards (23,396,782,368 bytes). Copy and read-back verification took 107.50 seconds on this Mac. Both digests matched the published IQ2 pair. The destination registered successfully. The external planner found both shards and projected 2,460 MiB of Metal buffers at 4,096 tokens with a 512 MiB expert cache. No mechanical HDD throughput was measured.

The registry in `~/.modai/model-folders.json` stores only explicitly selected paths and disk identifiers. On macOS, mounted volumes under `/Volumes` must supply a matching volume UUID. Removing an entry leaves the drive intact. Reconnect at the same mount path or register its new folder. For manual copy, use the first GGUF v3 shard. A staged copy stays hidden from discovery and a failed verification prevents publication. Always eject through macOS after closing active model sessions.

Project Auto Mode can suspend its own SSD child briefly on transient swap pressure. A cooldown lasts at most 24 seconds. Loading and generation each have two pauses per process. The wall clock keeps running. Critical heat and low free memory still stop the call. Default admission waits up to six minutes. With `--resume-automatically`, a project can wait for capacity within its original task deadline. The shell reports changing pressure and saves the last capacity reading. Up to eight earlier guard records survive a restart.

### Project trial on MODAI itself

An isolated checkout of `02b4167` reproduced a defect in direct model selection. Selecting a continuation GGUF such as `model-00002-of-00002.gguf` was accepted. A regression test failed before the fix. The release checks the shard number before loading and covers invalid shard counts, mixed case, and non-padded numbers. The release fix was written independently of the Qwen trial.

For the trial, the model received the target function, insertion line and expected behavior. This measures a specified repair, not autonomous discovery. The checkout contained the failing regression test, with no implementation hints in project memory. Use a trusted, clean test checkout at that revision with the regression test added before running this command.

```bash
modai --metal --ssd --gguf "$MODEL" --num-ctx 2048 --expert-cache-mib 512 \
  --auto-mode --mode solo --resume-automatically --max-hours 1 --model-timeout 480 \
  --allow-write --trust-project-commands --no-internet --no-project-memory \
  --no-visual-review --cycles 2 \
  "Edit only modai/models/llamacpp.py. Fix identifier(value). Insert before line 45 a check using re that raises ValueError for a non-first GGUF shard like model-00002-of-00002.gguf. Accept the first shard and unsplit files. Use path.name."
```

With a 512 MiB expert cache and automatic resume the project runner uses a single CPU worker, no busy polling and one token per physical microbatch. Preflight requires three readings with at least 35% available memory, no swap-outs, at least 45% idle CPU, one-minute load at or below 1.6 times the core count, and nominal or fair thermal conditions. It waits for three quiet readings after startup. For a single explicit Python insertion, the offline runner can send only the relevant function and task. The normal edit policy, protected tests and clean delivery checks still apply. Invalid or truncated output is rejected.

An earlier build waited 546 seconds, then admitted a retry at load averages of 22.5 and 28.9 on ten cores. The runtime guard immediately paused that retry. The continuous admission check now respects the same host overload signal. A regression test reproduces those readings.

The USB SSD and internal SSD both reached 42 offloaded layers and reported direct expert I/O. At 2,048 tokens the USB SSD started in 24.591 s. An internal SSD load took 8.932 s. In that internal trial the monitor observed 9,932 swap-out pages/s and paused the session before a usable edit. These individual starts used different system loads. They do not measure sustained inference speed. A subsequent smaller prefill also hit pressure. Treat the profile as experimental on a busy 16 GiB Mac and count a repair only after its patch passes an independent replay.
