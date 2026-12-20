# MODAI 6.21 · Adaptive Memory Governor

[Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.21.0/results.json) · [Test-only fixture](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.21.0/quickcount-replay.zip) · [Build instructions](../../scripts/compact/README.md)

## What counts as success

QuickCount is a small macOS app that asks for text in a dialog and displays its word count. The starting Git tree `7b976e3bc852bb28e1ad0d633766d961080eaf42` contains only `tests/test_app.py`. Its SHA-256 is `6d10cf0baf2250f2b6380c614dd3d31c1c959b9610079777633afa1ce5a8633b`. All three tests fail without the application. They check the input and output structure, restrict dependencies and compile the AppleScript with the macOS compiler. They cannot establish that the displayed number is correct.

The writer must pass readiness, receive the task and return complete source. MODAI must create exactly one new file, preserve the frozen checks and verify the patch in a clean copy. The final independent check is to review the generated source, compile it into an application, launch it and check the displayed numbers. Unit tests with a simulated transport only establish harness behavior. No generated answer is supplied in the starting project.

## Reproduce on Apple Silicon

Use a trusted checkout, a clean working directory and an independently built 6.21 Metal lab. The model files on this 16 GiB M1 Pro were on the internal SSD. The lab uses the pinned Qwen4-35B-A3B Compact v3 and PLE Q4 weights, a single greedy slot, a 2,048-token window and a 256-token output ceiling. See the [lab guide](../../scripts/compact/README.md) for the model hashes, build and exact prompt. The private engine does not listen on a network port. The control package supplies the tokenizer. Project commands require explicit trust.

Extract the replay archive and start in the directory containing `tests/`. Before the first run, review the test file and commit it.

```bash
shasum -a 256 tests/test_app.py
git init -q
git add tests/test_app.py
git commit -qm "Freeze QuickCount acceptance checks"
git rev-parse 'HEAD^{tree}'
python3 -B -m pytest -p no:cacheprovider -q
```

The initial failure is expected. Run the [private Auto Mode command](../../scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor) from the same directory. Check the model, fallback, review, offline flag, memory policy, readiness and delivery receipts. No other writer, web research, project history, code template or manual program edit is part of this experiment. If MODAI reports a verified patch, review it before applying or running it.

```bash
git apply --check "$PATCH"
git apply "$PATCH"
git diff --exit-code -- tests/
python3 -B -m pytest -p no:cacheprovider -q
osacompile -o QuickCount.app QuickCount.applescript
open -n QuickCount.app
```

## How the measurements work

The engine communicates by private pipes. The controller reads only the known initialization banners and the negotiated context size. A complete response requires consistent prompt and completion counts, a stop token and a completed native timing record. The end token counts toward the output budget. The app source is restricted to the exact filename the user authorized. MODAI releases the engine before running tests.

The governor checks swap activity, available memory, thermal state and host load. It selects the initial cache allowance and prefill size. The native layer can shrink them. Under pressure the engine can acknowledge a pause between Metal compilation steps or weight reads, wait for two quiet samples and continue with the same window. Cooling time counts against the wall clock. A pause cannot survive a process restart. Timings include waiting, and system-wide paging cannot be attributed to one process. The lab does not claim numerical parity with another engine.

## Findings

Earlier attempts exposed a startup banner before the READY line, a pause request during tokenization and a long first Metal compilation. The integration now handles the banners under a bounded timer, monitors the active native request separately from tokenization and checks for pauses between library builds. The experiment initially encountered an untracked Python cache during the clean-checkout check. The reproduction command avoids creating that cache.

For per-attempt results and the independent application verdict see the [versioned release measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.21.0/results.json). Only an application that also passes the UI checks counts as a successful independent coding demonstration.

## 16 GiB M1 Pro result on the internal SSD

**QuickCount did not reach delivery.** Of five invocations during development, one was blocked by the dirty test checkout. Three paused on startup or readiness. The fifth reached the real writing turn. The host was busy. No other application was paused or closed. The experiment used a development build of 6.21. Subsequent edits tightened validation and added diagnostics. The release package and the native engine are tested separately.

| Measurement in the fifth invocation | Observed value |
| --- | ---: |
| Whole run | 1,568.336 s |
| Readiness, including a verified OK | 358.433 s |
| Readiness pauses and resumes | 53 / 53 |
| Writer prefill, 70 rows | 664.357 s |
| Completed native writer decode steps before timeout | 11 |
| Writer wall time, 1,200 s budget | 1,200.061 s |
| Total memory holds and resumes, including readiness | 164 / 163 |
| Time spent sampling and waiting for admission or recovery | 1,056.266 s |
| Dense block hits across both calls | 8 |
| Avoided logical dense reads | 14,352,384 bytes (0.048%) |
| Files changed, tool writes, exported patches | 0 / 0 / 0 |

The final hold ended at the deadline. The session recorded the unsuccessful call. Both Git trees remained clean, the protected test digest matched and there was no application to compile or launch. The two readiness steps are excluded from the eleven writing steps. They are native counters, not a completed model answer. Ordinary usage accounting only includes committed responses. The dense report counts complete native steps. Its cancellation field counts cooperative STOP records and does not count a terminated process.

The practical limit was the time spent waiting for quiet memory windows. Increasing the cache ceiling cannot guarantee resident pages on this host. On a busy 16 GiB system, use the separate experimental engine only when active paging has settled. For everyday development, use a smaller local writer if pressure persists. No alternative writer was used here.
