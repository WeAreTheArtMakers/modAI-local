# Neural Memory Engine · Transfer pilot 6.3.0

15 December 2026 · macOS · Apple M1 Pro with 16 GiB · one local writer at a time.

## What is being tested?

Can a small model reuse the structure of a verified cloud repair when a source identifier changes? This is one controlled regression in a full clone of MODAI. The target function and file are given to each model. This does not measure independent bug discovery, performance on unrelated tasks or overnight endurance.

### Setup

1. In disposable clones of [MODAI v6.2.0](https://github.com/WeAreTheArtMakers/modAI-local/tree/v6.2.0), seed a regression in `modai/updates.py:version`. Replace the return statement with `return tuple(value.split("."))`. That compares text, so 5.10.0 is incorrectly ordered before 5.9.0.
2. In the experiment only, set `pytest.ini` testpaths to `tests/test_macos_distribution.py`. Commit the fixture before any run. Two of seven unmodified distribution tests fail, including the numeric ordering and component checks. Production test discovery is unchanged.
3. Start separate isolated Auto Mode runs with the two cloud writers. No project memory, golden solution, custom probe inputs or third-party sources were provided. The lab used signed-in Codex and Claude CLI sessions via a restricted transport. Each request could receive only the fixed public task, source excerpt and tool status. MODAI handled edits and verification. The production cloud writer uses its configured API credentials. These times are not direct API benchmarks.
4. Before changing either teacher workspace, use `--learn-repair` with the run ID, the function and `tests/test_macos_distribution.py::test_stable_release_only_and_numeric_versions`. MODAI verifies the delivery digest and project identity. It requires a fresh assertion failure and a fresh pass in independent Git copies. Both must exercise the selected function.
5. In clean source copies replace all four occurrences of the token `value` to `tag_text` within the function signature and body, leaving the bug in place. Commit the rename. Verify the same two tests still fail. All learner trees had the same Git tree hash, `52b0a5f1fc15f654e644e64acc859ad0eef34a0a`.
6. Run each learner offline at a 4,096-token context setting, a 384-token requested output limit, single delivery worker and a two-cycle limit. The role of the extra memory is limited to a single structural example. Existing safety, test selection and session continuity remain active. Compare a run using `--no-project-memory` to an explicit transfer or an automatic selection from the same teacher's project. The local runs used llama.cpp CPU with Qwen2.5-Coder 1.5B Q4_K_M and LM Studio with Gemma 4 E2B MLX (8-bit).

The local model received the following task.

> Fix the numeric version ordering bug in modai/updates.py. The release check thinks 5.10.0 is older than 5.9.0. Use edit to change only the return expression of version(tag_text). Preserve validation, all other behavior and tests. When fixed, finish.

## Teacher results

| Cloud client | Clean replay | Active seconds including delivery | Additional learning seconds | Learned expression |
|---|---|---:|---:|---|
| Codex · Astra 6.3 requested | 7/7 | 24.867 | 3.390 | `tuple(items) -> tuple(map(int, items))` |
| Claude · Opus 5.5 | 7/7 | 15.231 | 2.803 | `tuple(items) -> tuple(int(item) for item in items)` |

Claude returned a matching model ID. Codex did not independently confirm its model ID. Each record tracked 159 files. The printed expressions are the actual abstract examples. The teacher's session transcript and patch are not inserted in the local model prompt.

## What went wrong

- A Qwen control without project memory reversed the order of the components. The named test rejected it. A resource pause interrupted the run. Gemma's initial control paused under memory pressure before producing a patch. Interrupted runs do not count as successes.
- With the abstract Codex example Qwen delivered the correct single-line change in 56.552 s including 2.420 s of clean replay. It used 3,279 reported local tokens. An early counter counted both context estimation and submission. The model log shows one actual generation.
- With Claude's initial example Qwen inserted the placeholder `items` literally. The test failed and the session paused during the next generation. The learner now sees a proposed expression with the input from the current local function substituted before prompting. The model receives a candidate and must issue its own tool edit. MODAI does not directly apply the example.
- The updated Claude-to-Qwen run completed in 55.036 s with a single generation and 3,284 reported tokens. Clean replay took about 2.52 s. Both the selected test and all seven distribution tests passed. A separate Codex-to-Qwen repeat paused under swap pressure before delivery.
- Two initial Gemma transfer sessions stopped during cold loading. A single transient burst with enough headroom can now trigger another sample without generating tokens. Persistent pressure, low available memory or host alarms still pause work. The gate requires three consecutive quiet measurements when swap telemetry is available. In-flight checks remain enabled.

### Results and reruns

[Release measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.3.0/model-transfer.json) include the final reruns, active durations and pauses. Each row is a distinct session. Multiple process durations in the same row include explicit resumes and exclude waits between processes. Separate warm-up waits are excluded. A hint can be prepared before a resource pause, so a hint size alone does not establish that inference completed. A zero-token run is never a model verdict.

The separate [release notes](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.3.0) summarize which combinations completed. These timings include controller and verification work. Provider counters, batching, model loading and cache behavior vary. This sample cannot establish a speed ranking or causal benefit from transfer.

## What counts as success?

The same regression must be observed on the target before use. A focused edit must leave all other statements intact. The selected test must pass and call the function. Project tests, protected-test checks and clean delivery are still required. Only confirmed results with a matching patch digest count as positive examples for automatic selection. Automatic selection considers up to eight recent patterns for the function and bounded local history. A selected run stays pinned on resume. If no matching teacher is available, start a fresh task without transfer.

The mapping is deliberately narrow. It handles one ordinary function with one parameter and one return value in the same workspace and privacy profile. A test only establishes the behavior it actually checks. Dynamic imports and execution outside this account's control can change independently. Review the patch. Measure new tasks on multiple repositories with counterbalanced trial order before using these numbers to estimate cost or general speedup.
