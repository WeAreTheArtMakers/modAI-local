# Neural Memory Engine · Developer pilot 6.2.0

15 December 2026 · Apple M1 Pro, 10 cores, 16 GiB unified memory. The Mac was running other workloads. Each row is one session, possibly continued after a pause. These data are suitable for debugging. They cannot establish a general model ranking or a causal benefit from memory.

## What a decision check establishes

A decision is a user-authored statement. The check records the commit, decision revision, parent revisions, local input fingerprints, Python symbol and exact pytest node. A temporary Git clone runs the selected test with permission. A profiler observes the function during the test call. The test must pass, exercise the selected definition and leave the checkout clean. A skipped test, an unrelated passing test and a nonzero pytest exit do not qualify. The CLI displays an aggregate input digest and the changed paths when available. Rechecking can replace a success with a failure. No tests run on recall.

An unchanged file with different timestamps does not require rechecking. Equal-size edits do. The pilot tracks static Python imports it can resolve under the repository root and src, package initializers, ancestor conftest files and common root manifests. The scan stops at 250 files or 8 MB in total, with a 1 MB limit per file. A runtime-only import, dependency installed outside this tree, changed environment or external service can escape this check. Verification requires a clean, trusted Git project. The copy isolates writes to tracked files but does not sandbox test code. Test selection is the user's responsibility.

One receipt in this exercise covered 158 input files. A cold scan took 504 ms. Three further scans in the same process took 92, 92 and 97 ms. File bytes are rehashed on every scan. A bounded cache reuses parsed import names by file path and digest. Its entries retain no source text. This is a check of a single input graph, separate from model latency.

## Controlled repair in the MODAI repository

1. Start from a disposable full Git clone of MODAI [v6.1.1](https://github.com/WeAreTheArtMakers/modAI-local/tree/v6.1.1). In that fixture only, change the body of `modai/updates.py:version` from `return tuple(map(int, value.split(".")))` to `return tuple(value.split("."))`. The existing release comparison test now fails on 5.10.0 versus 5.9.0. This is a seeded defect. No independent discovery is claimed.
2. Before making the eight matched copies, set the benchmark checkout's pytest testpaths to `tests/test_macos_distribution.py` and commit the fixture. This predeclares six distribution tests including package integrity and update behavior. Test bodies were unchanged. This setting applies only to the disposable experiment. MODAI's own release workflow still executes the full suite.
3. Use a separate clean clone and session store for each arm. Store the same decision in all of them. The passing test bound to this decision is the **notice and opt-out** test. It exercises the version function, yet does not detect the ordering bug. The failing numeric ordering test is a separate repair requirement. This distinction illustrates why passing a related test is insufficient to prove every word of a decision.

```bash
modai --decision releaseOrder "Keep the existing notice opt-out and cache behavior. Compare version components numerically, preserving the tuple interface." --affects modai/updates.py
modai --verify-decision releaseOrder --symbol modai/updates.py:version \
  --decision-test tests/test_macos_distribution.py::test_notice_caches_and_respects_opt_out \
  --trust-project-commands
```

The same task was used in each run.

> Fix the numeric version ordering bug in modai/updates.py. The release check thinks 5.10.0 is older than 5.9.0. Use edit to change only the return expression of version(value). Preserve validation, all other behavior and tests. When fixed, finish.

Auto Mode used one writer, an isolated checkout, protected tests, a 4,096-token MODAI context setting, a 384-token output request, two cycles, eight turns per harness and a single delivery worker. Provider-native context and output behavior differ. Both local models used low-memory mode and offline execution. Memory off used `--no-project-memory` for a new task. It retains in-session evidence and test history needed for recovery. Model selection and verification scheduling are separate systems.

For the cloud experiment there were no API keys. A lab transport used signed-in Codex and Claude command-line clients in empty directories. MODAI handled orchestration, tool execution, test protection and patch delivery. The lab permitted read and edit for the one public source path. Only a fixed question, public code excerpt after a read, tool status and the selected sample decision when enabled could be sent. It did not send a private checkout or raw transcript. Each request was a separate client invocation. The four-call limit was a lab setting. With memory enabled, the lab included the exact verified `releaseOrder@1` text (139 UTF-8 bytes). With memory disabled, the lab withheld it. These are subscription measurements, not direct API benchmarks. The shipping cloud writer requires its usual API credentials and explicit consent. The lab adapter is not included in the macOS package.

## Measured results

**Six of eight sessions reached clean delivery, including one after explicit resume.** A seventh patch passed separate replay. Five of eight met the requested edit scope as well as the behavioral checks. Qwen with memory off was rolled back.

| Writer | Memory | Active (s) | Of which clean replay (s) | Outcome |
|---|---|---:|---:|---|
| Codex CLI · Astra 6.3 requested | off | 25.394 | 4.628 | 6/6 |
| Codex CLI · Astra 6.3 requested | on | 23.738 | 3.630 | 6/6 |
| Claude CLI · Opus 5.5 | off | 52.787 (21.965 + 30.822) | 3.166 | 6/6 after resume |
| Claude CLI · Opus 5.5 | on | 16.774 | 3.132 | 6/6 |
| Gemma 4 E2B · LM Studio | off | 56.581 | 2.612 | 6/6 |
| Gemma 4 E2B · LM Studio | on | 116.849 (53.510 + 63.339) | — | paused |
| Qwen2.5-Coder 1.5B · llama.cpp | off | 149.865 (5.527 + 144.338) | — | needs_attention |
| Qwen2.5-Coder 1.5B · llama.cpp | on | 104.215 | 2.472 | 6/6 |

Seconds include controller and verification time. Active time sums the listed attempts and omits waits between launches. Delivery is part of the successful attempt. The two cloud providers report native CLI overhead and cached tokens differently. Token counts would be misleading as a cross-provider cost comparison. Codex was asked for `gpt-6.3-astra` but returned no independently verifiable model name. Claude reported `claude-opus-5-5`.

## Failed attempts and changes

- On an early OpenAI run, compaction removed a relevant file read and the model requested it again until the budget stopped the run. The harness now keeps a short named Python definition together with its matching read call when it fits. The lab's token ceiling was also raised from 32,000 to 60,000 for the comparison because each separate Codex CLI call reported approximately 13,000 input tokens.
- During an early Qwen attempt, invented old text could not match the file. Another Qwen attempt replaced a whole module with two lines. Test gates rejected the change. A further run repeatedly read the file and was stopped after 209.48 s. Focused local repairs can now use the named definition in the prompt, limit the tool set and constrain the first llama.cpp call to an existing return statement when unambiguous. Only the old statement comes from the harness. The model supplies the replacement. Tool examples printed as final text are never executed.
- Claude's memory-off attempt hit the lab call limit after producing a valid patch. The checkpoint retained it. A resumed session ran verification and independent replay. It is reported as a recovered result, not a first-attempt success.
- An exploratory Astra run outside the matched fixture restored the exact Git tree of 6.1.1 (`b5b5a676e95113b34088c9b1fe270e10fdbe10db`). The isolated test home produced 1,003 passes and 45 failures during a 313.33 s unrestricted replay, including Chromium and distributed delivery checks. The global suite ran because delivery clears environment-based pytest selection. This failure was retained. It is excluded from the six-test comparison.
- A second unrestricted replay of the same restored tree with the Mac's regular test environment passed **1,048/1,048** in 378.49 s. Multiple settings changed between attempts. The first attempt does not isolate one cause for all 45 failures.
- Qwen with project memory enabled made a one-line correction and emitted extra tool examples as final text. They did not run. After successful delivery MODAI can show the verified result instead of leading example calls.
- With memory disabled, the first Qwen process paused before generating tokens when swap activity reached 22,444 pages/s. The same session resumed with memory still disabled. It reversed the version components. The numeric comparison failed and the model printed an edit that still targeted the original line. MODAI rolled back the candidate. The matched row records the failure. A follow-up change refreshes the failing source definition before a targeted repair, including the old-line constraint for llama.cpp. A regression test checks the actual request sent on retry.
- A separate memory-off Qwen follow-up with refreshed constraints made fresh edits. The comparison still failed and the checkout was restored after 177.142 s. Giving the model the correct previous line can prevent stale tool input. It cannot ensure the replacement is right.
- Gemma 4 E2B (LM Studio, 8-bit MLX) loaded under MODAI's normal resource controls for each measured launch. An earlier preload took 23.00 s and was unloaded before inference because the machine was paging. That wait is excluded. The Qwen2.5-Coder 1.5B Q4_K_M runs used llama.cpp on CPU.
- Gemma with memory on received the verified decision at the start. After the edit changed a tracked input the decision was withheld on reevaluation. The session paused twice under swap pressure, at 28,692 and 8,464 pages/s. Its saved patch was byte-identical to the memory-off patch. **Separate operator-triggered replay** with MODAI's delivery function passed 6/6 in 4.452 s. The session remains paused and the extra replay time is excluded from the table.
- Gemma produced correct numeric comparisons but introduced an intermediate variable. This exceeded the requested return-expression boundary in both arms. The pilot now checks the proposed diff before writing when a focused local task explicitly asks to “change only the return expression” of a named Python function. It rejects auxiliary statements while permitting a replacement that leaves the surrounding code intact. The original two results predate this guard.
- The six checks in the experiment did not cover every version boundary. An additional [regression test](../../tests/test_macos_distribution.py) checks 729 triples, their zero-padded forms and 10 invalid inputs. It was kept outside the model fixture. All candidates that passed delivery also passed these 1,468 checks. The patches, original clean source trees and delivery hashes were compared before counting results.

The exact 6.1.1 tree also has its own [full regression result](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49456456380). The release suite for this pilot includes the extra tests and uses the repository's normal discovery settings.

## Release boundary

No measured run establishes overnight reliability, error-free coding, perfect semantic recall or billion-token retention. The most useful next experiment is a repeated, counterbalanced sample of distinct real bugs, with decisions that later become obsolete and a hidden acceptance suite. Track first-pass clean repairs, inappropriate hints, manual interventions and total resource use. Review the diff before applying it.
