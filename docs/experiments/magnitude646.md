# How Magnitude runs models from the SSD, and what MODAI took from it

We read the source of [Magnitude](https://github.com/magnitudedev/magnitude) at commit `0db32981` (21 December 2026, Apache-2.0). We did not run its engine for this comparison and copied no code.

## How it works

1. **Loading reads almost no experts.** The shared layers go to memory. The expert bank starts empty, and a decode step fills it from the model file when it needs an expert.
2. **The bank is made of small blocks.** One block holds one expert. The engine can return blocks to macOS or claim more while the model is loaded.
3. **The size follows the Mac.** Occasional compression by macOS does not count as pressure. The bank shrinks when other programs page heavily for more than a second while free memory is scarce, or when macOS sends a pressure event. After a calm time it grows by one step. Each setback doubles the calm time, up to 16 times.
4. **Experts are read before they are needed.** Draft tokens and a look-ahead router name the likely experts. The nearest step is read first, and wrong guesses are cancelled if their read has not begun.
5. **Reads avoid the file cache** (`F_NOCACHE`), so they do not push out other programs. They only read, so they do not wear out the SSD.
6. **The GPU converts each expert as it lands**, while later reads still run.

Points 2, 4 and 6 depend on Magnitude's own GPU kernels.

## Comparison

| | Magnitude | MODAI 6.46 |
| --- | --- | --- |
| Reads past the file cache | yes | yes |
| Drafts from the model (MTP) | yes | yes, new in 6.46 |
| Cache changes while the model runs | block by block, contents stay | whole cache in 80 to 230 ms, contents are read again |
| Read-ahead | drafts and look-ahead router | one small hint per layer, turned off on some drives |
| Expert conversion | on the GPU | not needed, llama.cpp uses the stored form |
| When memory is critical | smaller bank, smaller KV cache | smaller cache, then freeze, then stop and continue from the saved text |
| Checks the finished page in a browser | not part of the engine | yes |

## New: the cache of a running model changes size

A Metal buffer cannot give back a part of its memory. The 6.46 worker therefore frees the whole expert cache between two decode steps and makes a new one of another size. The weights, the KV cache and the prompt stay.

One answer of 240 tokens on a 16 GiB M1 Pro with Qwen4 35B:

| Change | Time | Worker memory after it |
| --- | ---: | ---: |
| start with 1024 MiB | | 1,845 MB |
| 1024 to 512 MiB | 230 ms | 1,291 MB |
| 512 to 256 MiB | 97 ms | 1,008 MB |
| 256 to 128 MiB | 85 ms | 884 MB |
| 128 to 512 MiB | 191 ms | 1,293 MB |
| 512 to 1024 MiB | 215 ms | 1,827 MB |

An answer of 180 tokens was identical with two size changes and without any. These are single runs.

MODAI halves the cache at 512 swapped pages per second or below 20% free memory. After 20 calm seconds it doubles it, but only if 6 GiB stay free for other programs, or a quarter of the memory if that is more. Every setback doubles the calm time. A size that you set yourself does not change. The start gate, the freeze and the stop limits are the same as before.

## What we did not take

- **Read-ahead from a look-ahead router.** It needs changes in the model graph. We have not measured it.
- **Its kernels and cost model.** They replace llama.cpp. That would be another engine.
- **Its pressure rule for the start gate.** MODAI has its own rule for a busy Mac. [How we measured it](ssd646.md#when-other-programs-fill-the-memory).
