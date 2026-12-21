# DeepSeek and MODAI 6.36 on a 16 GiB Mac

[Machine-readable measurements, model identity, trial outcomes and patch digests](deepseek-memory.json)

This development benchmark separates four questions. How much of a large file must be available for a token? Can this particular Mac start a complete model? Can that model deliver a verified Python program? When is it cheaper to run a test first?

## What the video gets right and where hardware matters

[DeepSeek’s technical report](https://arxiv.org/abs/2609.19969) describes a 552B backbone with a 20-layer causal encoder and 20-layer decoder. It activates 8B parameters per input token and 16B during decoding. The [actual configuration](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214/blob/main/inference/config.json) has six routed experts out of 384 plus a shared expert. Expert selection depends on the hidden state at that layer. Speculative expert reads can waste bandwidth.

The [Engram paper, sections 2.5 and 6.4](https://arxiv.org/html/2601.07372v1) describes a different access pattern. A known sequence of token IDs determines the lookup indices early. The [reference implementation](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214/blob/main/inference/model.py) still gates the retrieved embeddings using the current hidden state. A runtime can prefetch the rows. It cannot learn those embeddings by caching chat messages. The reported 2.8% throughput penalty used a 100B table in host DRAM, an H800 and a dense 8B backbone. NVMe is discussed as a possible cold tier. That result supplies no SSD latency estimate for a Mac.

The 890 bytes per token in the [KV study](https://arxiv.org/html/2609.19969v1) describe the global device KV component. Other attention state, model weights, running processes and buffers also require memory. The trained DSpark drafter needs matching weights and verification support. A smaller independent code model cannot be used as DSpark by changing a command-line option.

[Magnitude](https://github.com/magnitudedev/magnitude/blob/main/docs/faq.mdx) can place different parts of a model in GPU memory, main memory and files. On [Apple Silicon](https://developer.apple.com/videos/play/wwdc2020/10686/) CPU and GPU share physical memory. A discrete 12 GB GPU in a PC does not imply that a Mac with 16 GiB total memory can run the same workload. Reading immutable weight files also says nothing about swap writes and checkpoint writes. No SSD endurance claim was tested here.

## The measured file layout

The video mentions 275 GB. The [pinned Magnitude IQ2_XXS release](https://huggingface.co/magnitudedev/DeepSeek-V4.1-Flash-1214-GGUF/tree/4af51a45a574c17eff8f0565aa6d512eb5e05334/IQ2_XXS) has six base shards totaling 248,780,427,264 bytes. The drafter and vision projector are separate. Only 84 GiB of storage was available initially. The installed [1017 patch](https://huggingface.co/huihui-ai/Huihui-DeepSeek-V4.1-Flash-1017-abliterated-GGUF) and image projector do not form a working base model.

The stand-alone reproduction below downloads six HTTP ranges totaling 10.5 MiB, validates the server response and parses the indexes. Temporary captures are discarded. It never launches inference. Normal library scans do not use the network.

```bash
python -m scripts.lab.deepseek636.headers
```

| Tensor spans, decimal GB | V4.1 Flash IQ2_XXS | Qwen4 35B UD-IQ2_XXS | DeepSeek Coder V2 Lite Q2_K |
| --- | ---: | ---: | ---: |
| Whole model | 248.78 | 23.40 | 6.43 |
| Routed tensors | 131.65 | 9.76 | 5.85 |
| Token table | 110.60 | 11.52 | 0 |
| Other tensors | 6.53 | 2.10 | 0.58 |
| Selected expert fraction | 6/384 | 8/256 | 6/64 |
| Approximate routed bytes per decode token without reuse | 2.06 GB | 291 MB | 548 MB |

The Flash table has 768,022,850 rows. Version 6.35 classified 88.47 GB of routed tensors from later shards as shared because geometry was only stored in shard zero. The updated parser inherits that geometry, rejects conflicts, aggregates all layers and excludes draft layers from the per-token estimate. It found 120 Flash expert tensors. The estimate assumes equally sized experts within each tensor. It excludes shared weights, actual caching, alignment of reads, OS paging and batch reuse. These are logical spans, not measured SSD throughput. Qwen4's table and Flash Engram have similar placement opportunities but their token indexing differs.

## Running the smaller model

The [DeepSeek Coder V2 Lite model](https://huggingface.co/deepseek-ai/DeepSeek-Coder-V2-Lite-Instruct) is a 16B MoE with 2.4B active parameters. It has no Flash Engram or DSpark. This trial used [the Q2_K conversion](https://huggingface.co/bartowski/DeepSeek-Coder-V2-Lite-Instruct-GGUF/blob/8f248fa2072348f77a8bc37754e470de1f61866e/DeepSeek-Coder-V2-Lite-Instruct-Q2_K.gguf) with SHA-256 `5e2ac4b3477aa11ff460739ec326040ad07a3fc1c42da8e15b0465054879b5d3`. The measured layout is 27 blocks, 26 routed blocks and 78 expert tensors. MODAI only enables this SSD profile on that supported geometry. A matching [llama.cpp b13513 installation](ssd-magnitude.md#reproduce-locally) with Metal and an expert cache is required. No new architecture support is implied for V4.1.

In a clean disposable Git repository, copy the [JSON task](../../scripts/lab/deepseek636/contract.json) and [independent test](../../scripts/lab/deepseek636/holdout.py) as `contract.json` and `test_diskplan.py`. Review and commit both files. The prompt specifies behavior and contains no solution. Only run trusted tests. The second command below checks the index without loading the model.

```bash
MODEL="$(modai storage path 'DeepSeek-Coder-V2-Lite-Instruct-Q2_K')"
modai storage inspect "$MODEL"
modai --ssd-plan "$MODEL" --num-ctx 1024 --expert-cache-mib 128
modai --auto-mode --cli-contract contract.json --metal --ssd --expert-cache-mib 128 \
  --gguf "$MODEL" --num-ctx 1024 --allow-write --trust-project-commands \
  --no-internet --low-memory --cycles 2 --model-timeout 170 --max-hours 0.12
```

### Observed outcome

On this M1 Pro with 16 GiB of unified memory all three launches confirmed Metal, 28 offloaded layers and direct I/O. They used a 1,024-token context and a 128 MiB expert cache. The foreground task was to generate a byte-counting program from a behavior contract. Each calibration check asks the model to echo a specified Python assignment and compares the syntax tree. It tests the runtime and formatting only.

| Trial | Metal plan | Admission wait | Startup | Completed calibration calls | Paused during | Total |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Initial | 997 MiB | 7.51 s | 9.28 s | 5.32 s, 15.46 s | Generation | 57.50 s |
| Smaller microbatch | 894 MiB | 84.41 s | 7.52 s | None | Calibration | 126.44 s |
| Q8 KV, microbatch 16 | 777 MiB | 52.46 s | 7.42 s | 39.16 s, 22.57 s | Generation | 170.05 s |

All three paused under sustained system paging. No complete candidate reached the seven contract cases or four holdout inputs. No patch was exported. The original checkout remained clean. This is **zero verified programs in three trials**. The system-wide samples do not isolate which process caused paging. Changing background load and the different settings preclude a throughput comparison.

The last plan shows 777 MiB on Metal plus 5,642 MiB of host weight mappings. A mapping does not measure resident RAM. The revised admission check adds a cold prefill allowance to the Metal plan and 1,024 MiB of headroom. With 16 independent draws of six experts out of 64, the estimated fraction touched is `1 - (1 - 6/64)^16`. Real prompts can route differently. This policy adds 4,423 MiB, giving 6,224 MiB plus the existing percentage margin. That requires a 40% free reading on this machine. In a live 20-second admission-only check, free readings spanned 33–37% and the new guard started no server. The test of the 39% and 40% boundary uses simulated samples. A completed delivery under the new policy remains unverified.

Seven alternating samples per local model each read 16 aligned 4 KiB expert blocks at depth two. The median of the seven batch p95 times was 0.146 ms for Coder and 0.143 ms for Qwen4. With only 16 requests each p95 is that batch's slowest read. Such short samples cannot establish sustained throughput. Coder's logical active expert footprint per token was 1.88 times Qwen4's despite the smaller model file. MODAI should account for the active set and live memory pressure before considering file size alone.

## Automatic repair comparison

Using the same [ten frozen repositories and sealed acceptance tests](../../scripts/lab/benchmark634/README.md) as [6.35](model-library.md), Auto Mode received a single generic repair instruction with no file or function name. Each project started with a reproducible failing baseline. Four cases use historical failures and six use injected faults. Three cover full snapshots and seven cover selected subsets. Each exported patch was tested independently in a fresh checkout.

| Route | Total task time | Matched patches | Model calls |
| --- | ---: | ---: | ---: |
| 6.35 forced Compact Qwen4 family ranking | 2,311.69 s | 10/10 | 10 |
| 6.35 CPU control | 181.56 s | 10/10 | 0 |
| 6.36 automatic routing | 210.29 s | 10/10 | 0 |

All 15 failures were repaired. All 1,103 project checks and 228 independent checks passed. All ten patch digests matched. The new automatic route avoided the cost of forced ranking. CPU-only repair was already possible in 6.35. The runs have different background loads, one sample per project and no isolated before/after throughput proof. Times exclude the separate acceptance experiment. These results cannot be attributed to DeepSeek.

The router keeps a candidate that passed its own focused test and does not try it again for the same failure. It still requires the combined suite and delivery verification. The optional small GGUF can suggest only one family after bounded probes fail. It receives failure categories, no source files. The small process closes before Compact starts. A zero inference budget, resource limits and an explicit request for the primary model retain precedence. The optional small stage was not needed on these ten tasks.

In a separate check of the optional ranking stage, Qwen2.5 Coder 1.5B received a failure category and three family names. The guard interrupted the call after observing 6,988 swap-out pages/s. A second check selected CPU before starting another model. These runs exercise pressure fallback. They establish no live ranking accuracy.

## Predictive governor

The Python governor reduces the initial allocation on a falling headroom trend. The native Compact controller limits extra cache growth and prefill before paging becomes critical. It preserves the zero-budget stop. On 953 recorded observations the 6.35 controller returned zero 499 times. A first forecast returned zero 526 times and was rejected. A narrower policy returned zero 499 times, signaled 57 early warnings and changed mean dynamic allowance from 78.55 to 71.49 MiB before user caps. These are policy replays on the development trace, not live performance results. Rebuild the [Metal kit](../../scripts/compact/README.md) to change the native controller.

## Portable references

`modai storage scan` and the library picker can suggest a moved GGUF group. A saved volume UUID lets the library look up the old relative path on a renamed mount. After confirmation MODAI checks all part identities again, then updates the reference under a lock. It does not move or delete model files. A volume without an identifiable UUID, different disk, changed files, or a different relative path can require an explicit new pin. The remount test used simulated volume identifiers. File renames were also exercised on local storage.

## Development checks

The two regression groups passed 1,178 and 1,242 tests in 673.29 seconds of wall time. After the admission and renamed-file checks were added, 140 focused tests passed in 22.38 seconds, including the two new tests. The final collection contains 2,422 distinct tests. The macOS package installed under a separate home directory. The installed command reported 6.36.0, inspected the local Coder weights and exposed the optional ranking flag. This preview was tested locally.
