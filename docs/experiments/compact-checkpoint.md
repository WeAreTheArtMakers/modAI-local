# MODAI 6.22 · Can a new Metal process finish QuickCount?

[Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.22.0/results.json) · [Test-only project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.22.0/quickcount-replay.zip) · [Build and run](../../scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor)

## Scope

In [6.21](adaptive-governor.md) the writer timed out after 11 steps. That version kept neither an inference image nor usable partial tokens. We restarted from the original Git tree `7b976e3bc852bb28e1ad0d633766d961080eaf42` with just the three original checks. The SHA-256 of `tests/test_app.py` was `6d10cf0baf2250f2b6380c614dd3d31c1c959b9610079777633afa1ce5a8633b`. All three failed before generation. Recovery is measured within 6.22.

The task is to ask for text in a macOS dialog and show only its word count in another. The three checks cover dialog structure, restricted dependencies and compilation. Passing them still requires an independent review and a launch test to establish that the displayed count is correct.

One M1 Pro, 16 GiB unified memory, internal SSD, Qwen4 35B Compact v3 with Q4 PLE, one private Metal process at a time. The dense cache ceiling was 64 MiB. Total memory also includes model pages, expert staging, KV, runtime buffers and macOS. The writer had 2,048 context positions, up to 256 output tokens, a 2,400 s model deadline and a one-hour run budget. The machine remained in normal use. Auto Mode ran offline with one writer, no fallback, no cloud, no project memory and no solution in the fixture.

## What the restart checks

1. Save the active QSA keys and values, their scales and completed pooled rows, the recurrent and convolution state, attention tails and PLE history. Pair the image with the generated token IDs. The newest token is pending input to the next decode step.
2. Sync and atomically replace one local file. Reap the private engine, truncate the scratch file and start a different process under the memory governor.
3. Match the project, commit, test hashes, task, target, prompt, output budget and engine assets. Check the digest before native import. Export the live state again and compare the image SHA-256 and position before requesting another token. The second process must do no writer prefill.
4. Require a final end token and an exact stop receipt before offering any write. A save receipt cannot publish a partial response. Keep the workspace clean and run protected tests on an isolated patch.

This is a full-state restart checkpoint. It does not move active attention computations to disk or expand the model context. Byte equality covers the serialized fields. Numerical equivalence with an uninterrupted run would need a separate comparison of output tokens. The controller stays alive during the real restart. A separate test uses two Python controllers and a deliberately crashing subprocess with a simulated model.

## Observations

| Development run | First save at output token | Restored positions | Elapsed | Outcome |
| --- | ---: | ---: | ---: | --- |
| Original 6.21 request | 1 | 71 | 490.535 s | Repeated prose. Stopped with 49 tokens saved. |
| Shorter request | 8 | 64 | 262.587 s | Off-topic text began before the restart. Stopped with 32 tokens saved. |
| Same short request, eight-row prefill | 8 | 64 | 299.434 s | Restated the request. Stopped with 40 tokens saved. |
| Language marker | No checkpoint | — | 128.162 s | Ended after 7 tokens including stop. Two checks failed. MODAI rolled back a filename placeholder. |
| Removed filename, specified two dialogs | 4 | 72 | 187.238 s | Only a comment and a language label. Compilation failed and MODAI rolled it back. |
| Added the brief as a comment in the prompt | 4 | 84 | 199.647 s | Completed with comments alone. The new check rejected the write. |
| First-word selection from 11 AppleScript starters | 4 | 84 | 170.481 s | Immediate return, then invalid syntax. Operator stopped the private worker. |
| First-word selection from 10 starters, shorter format | 4 | 66 | 167.146 s | Automatic repetition stop at token 36. Kept the previous checkpoint at 28. |
| Code infill with a task comment | 4 | 38 | 185.982 s | Incoherent output. Operator stopped the private worker with 44 tokens saved. |

**Eight of eight attempted process restarts restored matching images. Zero of nine runs delivered QuickCount.** The fourth run stopped before reaching the restart boundary. Across nine development runs we measured 2,091.212 s of total run time, 32 committed saves, 101 pressure holds and 101 resumes. The first saved image ranged from 66,921,404 to 67,468,604 bytes before metadata. Per-attempt observations are in the release JSON. The source project and its test file stayed unchanged. There was no accepted patch, executable app or UI result.

The first three and the seventh and ninth attempts were manually stopped after inspecting their checkpoints. These were operator decisions based on unusable output. The eighth stopped automatically. In the second and third runs the saved text already diverged from a source-only reply **before** the restart. This rules out restart as the sole explanation. The comparison cannot isolate quantization, inference implementation or prompting as a cause. Timing reflects a changing workload and different inputs.

## Reproduction and limits

Unpack the test-only ZIP into a new directory, inspect the tests, then create a Git baseline.

```bash
git init
git add tests/test_app.py
git commit -m "Freeze QuickCount tests"
python3 -B -m pytest -p no:cacheprovider -q
```

The initial failures are expected. Follow the [Metal guide](../../scripts/compact/README.md) in this project. Its command uses the original request and a forced restart after one output token as in run 1. Run 2 used “AppleScript: ask for text in a dialog, then display only its word count in another dialog.” with a restart after eight tokens. Runs 3–7 used Strata's window prefill path. The later format, keyword and infill trials were development probes. We removed these interventions from the release because they failed to produce a verified improvement. The release retains the normal chat prompt, the SSD protocol, input and integrity checks, repetition detection and rejection of simple comment-only or language-label replies.

**Deployment decision.** Keep this specific 35B workflow supervised and opt-in. The package regression tests and real SSD transfers are different checks from autonomous software delivery. A successful pressure hold or a matching image gives no assurance of valid code. Before promoting this configuration, compare greedy token sequences with and without restart on identical prompts, check the converted model against a known-good reference and demonstrate clean application delivery and correct dialog results over multiple trials.

## Türkçe sonuç

16 GiB M1 Pro ve dahili SSD üzerinde dokuz denemenin sekizinde süreç yeniden başlatıldı. Sekizinde de yeni motor aynı durum özetini üretti. Bir yanıt kayıt sınırından önce bitti. QuickCount için doğrulanmış yama elde edilemedi. İki aday testlerde geri alındı. Yarım yanıtlar teslim edilmedi. Önceki sürümde 11. adımda kalan üretimin kaydı yoktu. Deney aynı test projesiyle yeniden başladı. Bu yapılandırmayı gözetimsiz kullanım için önermiyoruz.
