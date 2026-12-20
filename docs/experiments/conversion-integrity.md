# MODAI 6.24 · Qwen4 conversion and QuickCount

[Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.24.0) · [Machine-readable results](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.24.0/results.json) · [Protected tests](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.24.0/quickcount-replay.zip) · [Reproduction instructions](../../scripts/compact/README.md)

**The conversion passed. The model delivered no QuickCount patch.** Four supervised offline Auto Mode runs on an Apple M1 Pro with 16 GiB unified memory and internal SSD produced 12 rejected candidates. Each development run used a different version of the prefix checks. Only the last row below represents the released rules. Keep this configuration experimental.

## What matched

| Check | Measurement | Coverage |
| --- | --- | --- |
| Second conversion | 73.88 s, 3,586,473,984 bytes | Same absolute source paths and converter. Byte comparison and SHA-256 matched the installed GGUF. |
| Read-only audit | 36.17 s | Pinned Compact v3 and PLE Q4 hashes, 10,240 expert extents, 1,021 tensor names and selected data from 164 tensors |
| Tokenizer | 248,320 IDs, 247,587 merges, 33 added tokens | Vocabulary mapping, merge order, special IDs and chat template after line-ending normalization |
| Routers | 320/320 matching top-eight rankings | All 40 router matrices checked directly, eight deterministic synthetic inputs per layer |
| Quantization | Relative L2 error 0.006985 for Q8_0 and 0.001621 for BF16, zero for F32 | Error on checked values relative to the already quantized Strata source after conversion transforms |
| Logits | 744,960/744,960 float32 values bit-identical | Three complete next-token rows for prompts of 26, 37 and 71 IDs before applying the grammar |

The second conversion used the same converter and inputs. A shared defect could reproduce exactly. The row checks cover selected embeddings, output, attention, PLE and normalization data. The logged errors describe the additional conversion step. This experiment has no full-precision baseline.

The reference rows came from the [6.23 paged reference](compact-fidelity.md) at Strata revision `1503ce9`. The input token IDs and full row digests matched. Both paths share conversion and Metal kernels. The stock unmodified engine was not rerun. Repeating only the three-row candidate diagnostic took 112.38 s with adaptive reads versus 172.75 s previously. This is one observation under different memory pressure. It cannot establish a causal speed gain or a coding throughput estimate.

## QuickCount

We started with a clean Git tree `7b976e3bc852bb28e1ad0d633766d961080eaf42` that contained only `tests/test_app.py`. The three tests failed in 2.45 s without an application. The tests check two dialogs, standalone source and compilation with osacompile. They cannot establish interactive behavior by themselves. The task was identical in all runs.

> Create a macOS AppleScript app. Ask for text in a dialog, then show only its word count in a second dialog. Use built-ins. At most four lines.

One Qwen4 35B Compact v3 writer, no supplied source, no alternate writer, zero cloud tokens. The writer had a 2,048-token context and a 256-token generation limit per proposal. Each session used a new checkpoint directory and scoped trial metadata. Only the feedback strategy prefills a Markdown language fence. Candidate text must come from the model. A separate short AppleScript check failed in all four runs. We selected `--compact-quality report` to observe generation. Choose `strict` to stop on this warning before spending time on a project.

| Prefix checks | Session seconds | Direct | Concise | Feedback |
| --- | ---: | --- | --- | --- |
| Initial | 182.38 | grammar | grammar | grammar |
| Whole keywords preferred | 312.87 | syntax | repetition | repetition |
| Whole keywords and operand restrictions | 382.32 | repetition | repetition | repetition |
| Comment boundaries and a restricted concise alternative | 644.59 | repetition | repetition | repetition |

In the last run a forced restart after the first output token restored and verified 71 cells. The memory governor resumed all nine holds and recorded 127.21 s of waits in the 644.59 s session. The loop detector rejected all three drafts after 33, 89 and 105 ranked steps. Even the restricted alternative echoed instructions. Rejection protected the tree, but the model still spent time on unusable output. They can also reject valid language constructs. The concise strategy avoids starting lines with common external commands. The grammar checks a subset of the language and cannot enforce all program semantics. Every session ended in `needs_attention`. No candidate reached delivery. No interactive application was tested. The original project and protected test digest were unchanged.

## SSD observations and limits

The last run used a dense cache ceiling of 64 MiB. Across completed dense measurements, including readiness, the engine served 8,153,726,976 bytes from cache and requested 501,771,459,584 bytes through reads. That avoided **1.599%** of logical dense demand. macOS accepted 6,385 of 6,385 advisory read requests. These counters exclude expert reads, vocabulary projection, physical SSD traffic and swap. Cache savings remain small relative to demand.

The separate optional local GGUF handoff was covered with controlled tests for model eligibility, pressure and delivery checks. It was disabled throughout the Qwen experiment. The standard installer does not include model weights or a compiled lab. Build the matching [6.24 lab kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.24.0/compact-metal-lab.zip) separately and use only trusted projects. Checkpoints are private and unencrypted.
