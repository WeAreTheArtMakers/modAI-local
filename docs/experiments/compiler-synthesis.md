# MODAI 6.26 · What the model selected and what the harness verified

[Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.26.0) · [Machine-readable measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.26.0/results.json) · [Test-only fixture](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.26.0/quickcount-replay.zip) · [Metal setup](../../scripts/compact/README.md)

## Reproduce the comparison

The Mac had an M1 Pro, 16 GiB of unified memory and an internal SSD. The only model was Qwen4 35B A3B, Strata Compact v3 with PLE Q4. Both runs used the same offline Metal worker build, a 64 MiB dense cache ceiling, an isolated checkout, protected pytest files and separate KV directories. Other workloads stayed running. Model weights and the Strata control package are separate downloads.

Unzip the test fixture into an empty directory, inspect it, initialize Git and commit the tests. No application source is included. The SHA-256 of `tests/test_app.py` is `6d10cf0baf2250f2b6380c614dd3d31c1c959b9610079777633afa1ce5a8633b`. The initial run without an implementation failed all three checks in 2.62 seconds. Project commands execute with local privileges. Only grant trust after reviewing the project.

Set `CORE` and `RUN` using the lab instructions. From the fixture root on macOS, run the following after installing MODAI 6.26.

```bash
export MODAI_STRATA_CONTROL="$CORE"
kv="$(mktemp -d)"
modai --workspace "$PWD" --model strata:qwen4-35b-a3b-compact \
  --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-quality report --compact-learn \
  --compact-candidates 1 --compact-synthesize --compact-repair \
  --compact-grammar --compact-ssd --no-visual-review --cycles 1 \
  --max-hours 1 --model-timeout 1200 --compact-checkpoint "$kv" \
  --compact-restart-after 1 --num-ctx 2048 --strata-lab "$RUN" \
  --compact-create QuickCount.applescript \
  "Create a macOS AppleScript app. Ask for text in a dialog, then show only its word count in a second dialog. Use built-ins. At most four lines."
```

For the 6.25 baseline use the same arguments with three candidates, remove `--compact-synthesize` and `--compact-repair`, and use a fresh checkpoint directory. Each trial forced a Metal worker restart after its first generated token. Quality mode `report` records the short coding probe without using it to veto the experiment. Protected checks and independent delivery remain mandatory. No external model, prewritten application, sample output, test source or patch was supplied to Qwen.

## How the three features work

1. **Compiler-guided repair.** With `--compact-repair`, a syntax error located by Python's parser, Swift's parse frontend or macOS `osacompile` can trigger one extra request per rejected source draft. The prompt contains the task, language, diagnostic category, line number and up to three lines. MODAI rejects truncated, multiline, oversized or unchanged edits. It parses the full file again and runs the project checks on a fresh copy. A timeout pauses the run. The automated Python delivery test uses controlled model replies with real parsing, Git and pytest. The one-candidate synthesis run does not exercise this extra request.
2. **Test-driven synthesis.** `--compact-synthesize` reserves the last attempt for a small, built-in AppleScript text language. With two or three candidates the earlier attempts still generate source directly. The selection prompt lists input, text unit, reduction and output options. The Metal worker returns a ranked vocabulary at each of four steps. Each choice must match a permitted label or operation name and the worker must echo the selected token. Four choices are a complete classification. Ordinary source still requires an explicit stop. The harness lowers those choices into code using built-in primitives. This is a domain-specific compiler with 54 possible compositions. It was developed with knowledge of this task, so this is an engineering regression test, not a blind evaluation.
3. **Verified Skill Library.** With `--compact-learn`, up to 64 recent local states can contribute operation counts. A matching project, Git base, protected tests, language, writer, OS, compiler and lowering code are required. The reader checks for a completed run, independent PASS, matching patch SHA-256 and exact added lines reconstructed from known operations. The ranking uses counts only to break ties between changes of equal size. Past code is never executed. Choose `--no-project-memory` in place of `--compact-learn` to disable this history.

The search evaluates the model's proposal first. It can check up to five additional combinations from the observed shortlists. A small English keyword check rejects recognizable mismatches even when structural tests are weak. The search prefers fewer changes, then verified experience, then rank. Alternative ranks were observed under the original prefix, so they are heuristic. The keyword check cannot interpret arbitrary language or prove correctness. This mode only supports simple text transformations. It has no general application planner.

## Measured QuickCount result

| Observation | 6.25 source search | 6.26 operation search |
| --- | ---: | ---: |
| Elapsed | 689.874 s | 302.828 s |
| Memory holds | 52 | 17 |
| Recorded memory wait | 203.006 s | 68.818 s |
| Cold restart and restore | 71 cells | 112 cells |
| Advisory coding probe | Failed | Failed |
| Local task tokens, excluding probes | 266 | 116 |
| Cloud tokens | 0 | 0 |
| Verified patch | None | 3 tests passed |

The source strategies stopped at ranked decisions 14, 12 and 31 after repeated output. No write occurred. In 6.26 the model chose **argument → word → count → return**. This compiled but failed `test_dialog_flow`. The harness kept the two middle operations, used the task's dialog requirement to select the next compatible ranked combination and checked **dialog → word → count → dialog**. This second program passed. There were zero prior verified examples. Qwen supplied four choices, and MODAI supplied the program structure and the correction. No second model was involved.

The 6.26 search took 63.319 seconds, including 38.810 seconds of writer prefill and 9.937 seconds of decode. Independent delivery took 1.642 seconds. Startup, the readiness checks and memory pressure dominated elapsed time. Runs had different resource pressure and adaptive chunk sizes. One run per strategy is insufficient for a general speed claim.

A fresh clone accepted the exported patch and passed all three unchanged tests in 0.14 seconds. The source SHA-256 was `8a16f22fd129aa97630b1a71e05ee88bc3d9e34b644b3fff1e6bdcb17dc0286f`. The project tests inspect the dialog structure, restrict external commands and compile the code. We also compiled the app locally and executed its two unchanged middle lines in a separate `osascript` wrapper with argument input and return output. Eight examples passed, covering empty input, whitespace, multiple separators, punctuation and Turkish text. The window automation timed out, leaving the interactive flow unverified.

A follow-up history read found the four operations in the matching environment and none under a different key. This checks evidence ingestion. It does not measure how often experience improves later tasks. All 54 compositions compiled on this Mac. Only the reported cases were behaviorally tested. The advisory failure, variable SSD load and task-specific scope keep this route experimental.
