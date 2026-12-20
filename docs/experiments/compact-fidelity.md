# MODAI 6.23 · How far can a Qwen4 checkpoint be trusted?

[Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.23.0/results.json) · [Test-only project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.23.0/quickcount-replay.zip) · [Reproduction steps](../../scripts/compact/README.md#numerical-parity-and-cold-replay)

## Numerical Parity Test

One M1 Pro, 16 GiB unified memory, internal SSD, Qwen4-35B-A3B Compact v3 and Q4 PLE. The private writer has 2,048 context positions. The 64 MiB limit applies to its reclaimable dense cache. Other caches, model pages, Metal and macOS also consume memory. Applications kept running during the tests.

The unmodified [Strata Metal probe](https://github.com/Niko1221/Strata/tree/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2) initialized in 53.345 seconds. The resource guard stopped this attempt under swap pressure during the first prefill. It produced zero complete rows. We built a separate [reference adapter](../../scripts/compact/reference.patch) from that revision. It stages the selected experts by ID and uses upstream arithmetic and dense projection. It shares the model conversion and kernels with the measured engine. Neither the original binary nor an independent full-precision model has a passing comparison.

Each probe processed the same three token sequences in the same order. We compared the entire next-token distribution before sampling. Every row must contain 248,320 finite float32 logits. Missing and surplus values, mismatched sequences and changed bits fail the check.

| Input | Tokens | Top token ID on both paths | Maximum absolute difference | RMSE |
| --- | ---: | ---: | ---: | ---: |
| Readiness | 26 | 3793 | 0 | 0 |
| One AppleScript statement | 37 | 71093 | 0 | 0 |
| QuickCount first prompt | 71 | 760 | 0 | 0 |

All 744,960 scores matched bit for bit. Wall times including admission were 71.670 s for the adapted reference and 172.745 s for the SSD writer. These are sequential observations under variable load. The SSD path was slower in this comparison. Three next-token samples do not certify other prompts, complete sequences or the quantization.

## Cold restart

For the AppleScript language question, we compared a continuous decode with a separate initial process stopped after one token and a fresh process restored from the SSD image. The controller checked the image digest after re-export and verified 37 positions. The 66,910,844-byte image restored successfully. All eight token IDs matched and the resumed segment reported 0 ms prefill. The run took 90.286 s, including startup, load waits and teardown between processes. Both paths hit the eight-token boundary before an end token. This checks a prefix, not a completed program.

## QuickCount in Auto Mode

We started from the [6.22 fixture](compact-checkpoint.md) at Git tree `7b976e3bc852bb28e1ad0d633766d961080eaf42`. Its only file was `tests/test_app.py` with SHA-256 `6d10cf0baf2250f2b6380c614dd3d31c1c959b9610079777633afa1ce5a8633b`. All three tests failed before generation in 2.07 s. They check two dialogs, restricted dependencies and compilation. Correct displayed counts still require a launch test after source review.

The task asked for text in one dialog and only its word count in another, using built-ins in at most four lines. No implementation, reference solution, other model, network, cloud or prior source was supplied. One offline writer had a 1,200 s model timeout and a one-hour session budget. Each proposal had a 256-token cap. A separate language check ran in advisory mode. The feedback strategy can open a Markdown fence with the requested language. It supplies no source statements. The exact command is in the [lab guide](../../scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor).

1. A 16-token challenge hit its limit. The runtime discarded the partial reply, classified it as empty and incorrectly paused advisory mode. A regression test reproduced the problem. The final probe allows 24 tokens. The controller treats a well-formed empty outcome as a failed quality check and blocks malformed transport in either mode.
2. After that change the language check finished in 20 tokens but failed the exact-statement criterion. Direct generation restored 71 positions after the first token. It began with prose, so the writer rejected it at nine tokens in 39.569 s. The shorter prompt generated another prose opening. We manually interrupted that attempt with 57 tokens saved, preserved the paused receipt and added early inspection of this prefix on resume.
3. Reusing the same job and checkpoint directory, the controller demoted the first unsuccessful strategy. It restored the shorter prompt's 57-token prefix and verified 126 positions. That proposal was rejected in 5.615 s with 0 ms prefill and 0 ms decode. The feedback candidate restarted at one token and restored 77 positions. Its complete response failed format validation. The direct attempt restored 71 positions and repeated the earlier error. The 146.775 s session ended with no patch and no changes to the tests.
4. We tried a new checkpoint directory, no forced restart and the shorter task “Write a standalone AppleScript word counter. Two macOS dialogs: text input, then only the word count.” Five memory holds resumed. The first two responses failed osacompile in isolated copies, in 102.270 s and 25.728 s including generation. The third failed format checking in 25.517 s. The complete session took 289.057 s, including 131.036 s for readiness. It used zero cloud tokens.

**Outcome.** The two sessions that evaluated all three strategies each delivered zero patches. The first reused saved work, so the sessions do not represent six independent samples. No candidate reached application pytest or UI verification. We verified that the original checkout and all four isolated checkouts remained unchanged. The two earlier development sessions paused after 65.676 s and 257.112 s. Do not rely on this model and build for unattended application delivery.

## Changes after the observations

The final controller checks common prose openings at the first suitable checkpoint. We replayed the first eight saved token IDs of two observed prose replies through the final classifier. Both were recognized. We also added exact prompt fingerprint suppression for repeated malformed, looping or exhausted greedy responses. A regression test caught the loss of the original reason when a prompt was skipped. The fixed version preserves that reason and makes zero additional writer calls in the repeated three-rejection fixture. Changing the output budget permits another attempt. These last checks used saved IDs and controlled test responses. They are separate from the live Qwen measurements above.

The project history matches the Git commit, workspace, protected tests, task, target and model assets. A passing delivery can promote a strategy. Failure records can change the order or prevent duplicate trials. They cannot supply source, grant permission or satisfy a test. The transport-controlled Python regression fixture goes through a syntax error, a real failing pytest, a passing candidate and clean delivery. It exercises the harness with scripted replies and gives no evidence of Qwen's application success.
