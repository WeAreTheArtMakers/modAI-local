# Models we measured on a 16 GB Mac

[Türkçe](MODELLER.md)

One M1 Pro with 16 GB, December 2026. The Mac also ran other services. We add every model that we try, also the ones that failed. Last change: 28 December 2026, MODAI 6.47. [Measurements for the next version](experiments/ssd648.md)

## Which one to use

- **⭐ Best for code: Qwen4 35B A3B, 4-bit.** It solved all small tasks, and 4 of 7 harder ones when MODAI returned the real error up to three times.
- **⚡ Fastest that is larger than memory: Qwen4 35B A3B, 2-bit.** The same small tasks at up to twice the speed. Builds small web apps, not always at the first try.

The 4-bit model refused none of ten ordinary security questions. We have not found a build without refusals that is better at code here.

## Larger than memory, streamed from the SSD

| Model | File | Tokens/s | Small code tasks | Harder tasks, first try | Load on the Mac | Verdict |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| **⭐ Qwen4 35B A3B, 4-bit** | 35.2 GB | 5 to 8, up to 11.5 | 9 of 9 | 1 of 6 | about 2 GB | **recommended** |
| **⚡ Qwen4 35B A3B, 2-bit** | 23.4 GB | 8 to 15, up to 19 | 9 of 9 | 0 of 7 | about 2 GB | **recommended for speed** |
| Qwen4 27B A3B Coder, 3-bit | 24.9 GB | 6 to 11 | 8 of 9 | not run | normal | no advantage |
| Qwen3-Coder-Next 80B, 4-bit | 48.4 GB | 3.6 to 4.8 | 8 of 9 | not run | normal | slow |
| [Qwen3-Coder-Next 80B Heretic](https://huggingface.co/llmfan46/Qwen3-Coder-Next-Uncensored-Heretic-GGUF), 4-bit, no refusals | 49.8 GB | 3.9, with a [draft model](https://huggingface.co/AtomicChat/Qwen3-Coder-Next-DFlash-GGUF) 5.0 | 3 of 9³ | see below | swap grew, stopped 5 times | not better, dropped |
| Qwen4 35B "Swift Max v3", 4-bit, no refusals | 35.5 GB | 4.7 | 5 of 9 (plain: 5 of 9)¹ | 1 of 10 (plain: 1 of 10)¹ | normal | slower, not better |
| [Qwen4 35B abliterated by SC117](https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF), 4-bit, no refusals | 35.2 GB⁴ | 5 to 6 | 6 of 9 | see below | our guard stopped it four times | weaker at small tasks, not offered |
| [Qwen4 35B Uncensored by AtomicChat](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF), 4-bit, no refusals | 38.6 GB | 1.3 from an external SSD, 2.4 with a 12 GB copy inside⁵ | not run | see "Larger tasks" | our guard stopped it once | weaker in our larger tasks |
| The same, 6-bit | 54.1 GB | 0.9, 1.4 with the copy⁵ | not run | not run | normal | too slow |
| The same, 8-bit | 60 GB | 0.7, 1.1 with the copy⁵ | not run | not finished | stopped twice, once after 74 minutes | not usable for code here |
| [Qwen4 35B EQ3 with the Magnitude engine](https://huggingface.co/magnitudedev/Qwen4-35B-A3B-Magnitude), 3-bit | 27.2 GB | 5.1 in one answer | not run | not run | ran short of memory in all three starts | not usable here |
| Mistral 5 Nano 95B A7B, 2-bit | 38.3 GB | 2.1 to 2.7 | not finished | not run | 4 GB, swaps | not usable |
| DeepSeek V4.1 Flash 1214 K128-A, 1 to 2 bits, no refusals | 108.8 GB² | 0.74 | not run | not run | 6.3 GB, 3 of 5 starts stopped | not usable |
| Qwen4 35B MLX 4-bit with oMLX, no refusals | 35.6 GB | none | not run | not run | stopped in the first prompt | not usable |

¹ Measured with temperature 0.7 against the plain 4-bit model under the same conditions. Do not compare with the other rows.
² We downloaded 44.3 GB and replaced the 64.5 GB n-gram table with an empty file, so we know the speed and not the quality.
³ 5 of 9 if we forgive code that declares the same variable twice.
⁴ Only 5.1 GB differ from the plain 4-bit file. We downloaded just that part, and the result has the published SHA-256.
⁵ The plain 4-bit model wrote 3.6 tokens/s from the internal disk with the same prompt and without draft tokens. Compare these rows only with that number.

## Harder tasks with corrections

Seven tasks such as a calculator, a spreadsheet and a planner. MODAI returns the real error, up to three times.

| Model | Solved | Time |
| --- | ---: | --- |
| **⭐ Qwen4 35B A3B, 4-bit** | **4 of 7** | 54 minutes |
| Qwen4 35B abliterated by SC117, 4-bit | 4 of 7, not the same four | 61 minutes |
| Qwen3-Coder-Next 80B Heretic, 4-bit | 0 of 4 finished | stopped before the other three |

Of 12 security tasks, the plain 35B solved 8, the SC117 build 7 and the 80B 5.

## Larger tasks

Closing the holes of an invoice service, a warehouse puzzle and an appointment board, 31 hidden checks, at most 60 minutes each. We improved MODAI with these same tasks, so the numbers compare models and are no independent test of MODAI.

| Model | Invoices (11) | Puzzle (10) | Board (10) | Total |
| --- | ---: | ---: | ---: | ---: |
| **⭐ Qwen4 35B A3B, 4-bit** | 9 | 5 | 5 | **19 of 31** |
| Qwen4 35B Uncensored by AtomicChat, 4-bit | 8 | 1 | 5 | 14 of 31, two time limits |
| Qwen4 35B Uncensored by AtomicChat, 8-bit | stopped | not run | not run | no result |

No model finished one of the three tasks completely.

## Fits in memory

| Model | File | Tokens/s | Small code tasks | Verdict |
| --- | ---: | ---: | ---: | --- |
| Muse Glimmer 1.5 30B, 2-bit, no refusals | 8.0 GB | 5 to 6 | 9 of 9 with low reasoning effort | works, needs a lot of free memory |
| Qwen2.5-Coder 7B, MLX 4-bit | 4.3 GB | 33 to 37 | 3 of 18 | fast, too weak for projects |

## Patches

| Patch for Qwen4 35B | Size | Result | Verdict |
| --- | ---: | --- | --- |
| Cyber | 74 MB | 8 of 12 security tasks, the same as without it. Followed more orders hidden in files | not offered |
| [Heretic v3](https://huggingface.co/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF), fewer refusals | 0.2 GB | 9 of 9 small tasks, 7 of 12 security tasks (8 without it), 7% slower. The plain model refused nothing in our ten questions. Harder tasks: no result, our guard stopped all ten attempts for swap before the first task was done | not offered |
| [omp-v3](https://huggingface.co/wolfiesch/Qwen4-35B-A3B-omp-v3-lora), for coding | 50 MB | 1 of 5 harder tasks with corrections, then stopped. The plain model solved 4 of 7 | not offered |
| [Pi step 070 by AtomicChat](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Pi-LoRA), for coding | 0.2 MB | 4 of 7 harder tasks, the same four as without it, in 66 instead of 54 minutes | not offered |

## Looked at, not tested

- [Kolibri-1](https://huggingface.co/bartowski/Kolibri-1-GGUF), 4-bit, 49.8 GB. It reads less per token than the 80B, but it cannot stop reasoning and writes [about 10,000 tokens per answer](https://aleph-alpha.com/en/blog/bienenelfe-1-1/). At an expected 5 tokens/s that is over 30 minutes. An [independent coding test](https://github.com/ccarokh/AI-Model-Benchmark-Runs/blob/main/use-cases/coding.md) gave it 20%, Qwen4 35B 59%.
- [Bienenelfe 1.1](https://huggingface.co/Aleph-Alpha/Bienenelfe-1.1), 5-bit, 53.4 GB. Shorter answers, but llama.cpp [cannot load it yet](https://github.com/ggml-org/llama.cpp/pull/32891).

## Why file size does not decide the speed

Every token reads only the experts it needs. What counts is how many bytes that is, and how much must stay in memory. Qwen4 35B needs 0.3 GB per token at 2 bits and 0.64 GB at 4 bits without a cache. DeepSeek V4.1 Flash needs 1.8 GB, also after removing two thirds of its experts, because each token still uses six large ones in 40 layers.

Check a model before you download it:

```bash
modai ssd check owner/name
```

## How to read this

- Speeds are mostly single runs on a busy Mac. They change with free memory and temperature.
- The small set has nine tasks and one try each. Differences of one task mean nothing.
- "Stopped" means that our guard ended the run because swap grew by more than 1.5 GB, free memory fell below 8%, or the disk was nearly full.

[All details and tests](experiments/ssd647.md)
