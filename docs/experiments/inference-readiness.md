# MODAI 6.17 · Can the local writer actually start?

We tested a directed Python repair on a 16 GiB Apple M1 Pro. The test project contains MODAI code extracted from v6.14.0 plus a stricter delivery-count contract. The file, function and insertion line were supplied. This test measures one repair and its replay. It does not measure autonomous bug discovery, overnight stability or general coding quality.

[Raw measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.17.0/results.json) · [Replay kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.17.0/patch-memory-replay.zip) · [Metal lab](../../scripts/compact/README.md)

## Inference Readiness Gate

Strata Auto Mode now checks the loaded model ID on loopback and sends a fixed, tool-free request for `OK` before sending the project prompt. It allows six output tokens. A complete answer, a normal stop, no tool calls and quiet samples on both sides are required. On macOS the gate checks recent swap activity, free memory, thermal state and CPU overload. On other systems the generation check runs without macOS telemetry. The standalone inspection prints JSON and exits with status 1 if the service cannot proceed. The default standalone timeout is 120 seconds. The task uses its configured call budget and remaining deadline.

```bash
modai --strata-models
modai --readiness --model strata:qwen4-35b-a3b-compact --model-timeout 120
```

Each Auto Mode attempt runs its own check. A pause saves the reason and run ID. Readiness usage is recorded separately from task usage. A ready result proves that the service completed this short request. A longer prompt can still trigger paging. The local watchdog remains active during coding.

## Qwen4 35B · internal SSD

We used the [Compact v3 and PLE-Q4 weights](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata/tree/7075570aadec5c33168c9295521d032bc2b83c48), a separate experimental build of Strata's Metal window, its Python control server on 127.0.0.1 and a single 2,048-token slot. No other application was closed for this test. The normal MODAI installer leaves third-party servers untouched.

The first three Auto Mode attempts paused in the short generation check. Two of those requests used the same server, so these are diagnostic observations, not independent throughput trials. A fourth produced one token with a length stop. We fixed the lab adapter to pass the actual end token through to the detokenizer. It also handles the server's STOP signal at expert read boundaries. The final run gave these results.

| Stage | Measured result |
| --- | --- |
| Generation probe | 26 input and 2 reported output tokens including the stop token. Visible OK. Generation took 37.964 s and the full check took 43.210 s. |
| Coding request | 170 prompt tokens. Three completed prefill groups of 64, 64 and 41 rows read 15,951,839,232 bytes of routed expert data. The final prompt token enters the first decode step. |
| Cancellation | The task guard sampled 16,680 swap-out pages/s and stopped the call at 64.105 s. The engine acknowledged cancellation. |
| Auto Mode result | Paused after 110.372 s including setup. Zero completed coding tokens and zero changed files. No 35B patch or test pass. |

Adaptive Expert Streaming moved its pacing ceiling between 96 and 608 MiB/s in this run. The ceiling is a software limit. Router decisions were preserved. The system still paged heavily. The server observer sampled up to 19,328 pages/s. It used a separate one-second vm_stat interval roughly every two seconds, starting before launch. It waited for seven quiet samples after startup, could suspend its own engine during a cold-start burst and stopped the test group on repeated alarms, severe heat or critically low free memory. The request guard samples on a different schedule. In particular, its zero peak on the short probe did not capture every burst seen by the observer. Never treat a sampled zero as proof of zero paging.

The lab supports a single greedy text stream. No precision parity study or comparison against a stock server under matched conditions was completed. The engine, model files and Apple headers are separate from MODAI. For work on a busy 16 GiB Mac use a smaller writer until a full 35B task passes.

## Neural Memory Engine v4

In the same isolated project, v4 associates a protected pytest failure with a later, independently delivered repair. The association is restricted to the same task, source tree, file set, protected tests and configuration, privacy profile, Python version and machine architecture. The negative check still uses the exact failed candidate without requiring the same task. Both records expire together after 24 hours. There are up to 512 active failure records per project and profile.

The new table stores fingerprints, a diagnostic class and a strategy label. It stores no executable edit, command, file path or prompt text. Normal session transcripts are stored separately. A hint can only use built-in labels. If a live guard uses a negated isinstance call, MODAI can try an exact-type condition on the current proposal. The entire candidate must match the previously delivered digest before the normal edit path can use that reconstruction. All normal tests and clean delivery checks still run.

A failed prototype added a longer hint. The small writer repeated its incorrect condition, and the second proposal was blocked. We then implemented the digest check and ran the following sequence with fresh project memory. The writer was Qwen2.5 Coder 1.5B Instruct Q4_K_M through llama.cpp. We kept the same original checkout and never applied the delivered patch there.

| Run | Model calls | Local tokens | Seconds | Result |
| --- | ---: | ---: | ---: | --- |
| First | 1 | 167 | 6.165 | 13/14. True was accepted as an integer. Rolled back. |
| Retry | 2 | 330 | 8.332 | Repeated proposal blocked. Corrected guard passed 14/14, including 1.566 s clean delivery. |
| Verified reconstruction | 1 | 167 | 7.859 | Matched the previous patch byte for byte. 14/14, including 1.599 s clean delivery. |

This saved one model call on the repeated task. The timing difference is a single observation. The two successful patches share SHA-256 `3c3b8d31f8740d834184c695291be96f01cc6e21d07cf71a7759cfe9fe570519`.

## Installed-package check

A separate macOS installation exposed sampling variability at temperature 0.25. With the earlier retry prompt, five runs produced no delivered patch. One failed an assertion, three ended in repeated proposals and one produced an incomplete or invalid edit. We changed the hint to separate the other predicates from the requested type check and omit the rejected condition. Two extra tests cover preservation of conjunctions and disjunctions.

We installed the revised package over that disposable installation and retained its project history. The first new run produced a different incorrect guard and rolled back in 6.019 s. The next delivered the patch in 9.581 s with two calls and 320 tokens. A repeat reconstructed the same digest with one call and 167 tokens in 8.984 s. Both clean copies passed 14/14. These were sequential trials with changing memory and model samples. They do not establish a success probability or guarantee that the second attempt will work.

## Resume a paused run

With an explicitly selected smaller GGUF we also tested the paused Strata project. The first attempt exhausted the context with earlier session messages. The fix reuses a short insertion prompt only after an unanswered first attempt, with no earlier tools, assistant answer, steering or edits. Existing project instructions and policy checks still apply. Use this in a trusted project after stopping the large test server.

```bash
modai --resume "$RUN_ID" --auto-mode --mode solo --low-memory --num-ctx 2048 \
  --gguf "$WRITER" --allow-write --trust-project-commands --no-internet --long-memory
```

The resumed writer reached the edit and rolled back the same boolean error. A new Auto Mode run on that project used the failure and delivered 14/14 in 9.080 s. A user explicitly selected the smaller writer. No silent cloud fallback occurred.

Use `modai --memory-trace "modai/models/experience.py"` to inspect the current profile's failure and verified association counts. If dependencies changed outside Git, use `MODAI_TEST_LEARNING=0` or start a new task with `--no-project-memory` to bypass this learning. The replay kit includes the exact task, expected Git tree and the patches for an offline test replay.
