# MODAI 6.27 · Neural Memory Engine and two local CLI projects

[Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.27.0) · [Raw measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.27.0/results.json) · [Test-only projects](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.27.0/cli-replay.zip) · [Metal lab](../../scripts/compact/README.md)

## What is reused

With `--compact-learn --compact-quality report` and a single Compact writer, the Neural Memory Engine remembers the result of one fixed, tool-free, language-specific coding challenge. The engine starts a fresh worker, samples memory pressure and obtains a complete live OK before looking up that measurement. It checks resources again before admitting the task. A failed measurement remains a failure. Advisory mode permits an attempt despite that result. Strict mode always reruns the challenge and blocks a failed probe. Secondary writers and runs without memory use the original path.

A positive result expires after six hours and a negative result after an hour. The key binds the language, Python and OS builds, inference code, model identity, worker, Metal resources, tokenizer, backend configuration and relevant environment options. The lab assumes immutable model files. It checks large weights by file identity, size and timestamps to avoid reading tens of gigabytes for a lookup. A measurement contains only the key, timestamp, language, outcome, token count and checksum. A checksum detects corruption and cannot authenticate an untrusted local account. Only a stopped visible reply qualifies. An expired or unusable record triggers a new probe. Add `--compact-refresh` to force a fresh advisory measurement.

This lookup never grants write permission. It cannot replace model startup, the live response, current project checks, the integrity check or independent delivery. It contains no project code, task prompt or KV data.

## Two separate generation routes

The first run per language requests source directly using the ranked token grammar. The second starts a new worker with an empty KV directory and the same user request, using `--compact-synthesize`. This second route asks for four ranked decisions. The harness offers generic operations and generates the implementation from a closed language. It supports command-line arguments or standard input, words, lines or integers, optional sorting or stable deduplication, and first, last, count, minimum or maximum. That gives 90 compositions per language. No arbitrary model string enters source. Inputs are processed as local CLI data and operations can materialize the entire input in memory.

The first composition is tested as proposed. Subsequent candidates can only use alternatives in the model's shortlists. Explicit English operation words constrain the search. Past verified operations can break ties. Each composition is checked in isolation with a maximum of six candidates. Compile and test results decide delivery. This engineering exercise uses known tasks and a deliberately bounded grammar. It cannot establish general coding quality. Comparing readiness is meaningful because both routes run the same preflight. Total runtime also depends on generation strategy, system pressure and compiler warmup.

## Readiness measurements

| Language | First live OK | First challenge | First readiness | Next live OK | Memory lookup | Next readiness |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Python | 62.994 s | 61.675 s | 129.807 s | 34.416 s | 0.101 s | 39.611 s |
| Swift | 34.829 s | 149.917 s | 189.913 s | 22.459 s | 0.095 s | 27.682 s |

Readiness includes resource settling. Both second runs received an actual OK and retrieved the earlier **failed** advisory verdict with zero new challenge tokens. The observed reductions were 69.48% and 85.42%. Each comparison is a single pair. The live check itself was faster on the second runs, so the total difference cannot be attributed entirely to memory. No task KV or model process was shared.

## What happened on the two projects

The Python repository contained eight acceptance cases. Without the requested source, all eight failed. The Swift repository contained nine cases. All nine initially reported setup errors because the executable could not be built. Neither repository contained a starter application.

**Python.** The source writer repeated itself at ranked decision 32. MODAI rejected the draft after 266.774 seconds. In a separate run Qwen proposed `argument → line → unique → count`. That program failed the contract. MODAI retained the transform and reduction, used the input and unit requirements and tried `stdin → word → unique → count` from Qwen's shortlist. Independent delivery passed all eight tests in 1.810 seconds. The full successful run took 312.788 seconds including 153.410 seconds of reported resource waits. A separate clone passed all eight again in 0.38 seconds, then six additional examples passed. This run illustrates why faster readiness alone cannot guarantee faster completion.

**Swift.** The direct writer started quoting the task under a prose heading. After confirming the invalid prefix, the operator interrupted this run at 669.232 seconds. The checkpoint contained 41 generated tokens and there was no patch. The interrupted usage summary excludes those tokens. A new guard rejected the recorded ranked prefix at decision 19 in offline replay. The live run did not include this fix. The optional existing-defect trace also tried to run before the new file existed. The new-file route now omits this redundant trace. Candidate checks, protected tests and clean delivery still run.

In a separate one-candidate operation run, Qwen proposed `argument → line → unique → minimum`. Five combinations were tested. The fifth, `stdin → integer → unique → maximum`, passed all nine tests. The run lasted 122.487 seconds, including 2.144 seconds of independent delivery. A second clone passed the suite in 1.21 seconds. This implementation built a set even though the largest number does not depend on duplicate counts.

**Final combined Swift run.** We then changed the ranking to prefer a model-ranked identity transform before an extremum when no transform is requested. The same task ran again in a fresh process with two candidates in one session. Readiness took 80.708 seconds, including a 75.396-second live check and a 0.097-second lookup. The new guard rejected the direct writer's echo at decision 19 after 151.543 seconds. Auto Mode continued without manual intervention. It measured the same initial operation proposal, then tried two alternatives. The third program, `stdin → integer → keep → maximum`, passed 9/9 tests. The full session took 306.266 seconds with 81.812 seconds of recorded resource waits. Independent delivery took 2.183 seconds. A separate clone passed 9/9 again in 0.72 seconds. Six additional cases passed on both Swift builds.

| Generated Swift program | Compositions tested | Median peak RSS | Median wall time |
| --- | ---: | ---: | ---: |
| Initial successful program | 5 | 18.00 MiB | 0.19 s |
| Revised ranking | 3 | 7.17 MiB | 0.18 s |

Both programs were compiled with `swiftc -O` and read 250,000 ascending integers, one per line. They returned the same maximum. We used macOS `/usr/bin/time -l`, one warmup each and five measured runs per program in alternating order. The memory figures describe the generated tools, not Qwen's footprint. This input stresses distinct values and does not represent every dataset. Both implementations still materialize input values.

**Cross-language checks.** All 90 combinations compiled per language. Their outputs agreed in 180 comparisons on an empty input and an additional ASCII corpus. Agreement does not independently establish correctness. Python and Swift can differ on Unicode, number parsing and integer limits. The two original project suites and extra cases provide separate evidence.

The sample projects are new and deliberately narrow. The direct writer did not solve either on its own. The harness knows the supported operations and generated code from the selected combinations. Results are unsuitable for claims of general unattended coding reliability.

## Reproduce on Apple Silicon

The machine used an M1 Pro, 16 GiB unified memory, internal SSD and a 64 MiB ceiling on the dense weight cache. Both projects ran on the same Qwen4 35B A3B Strata Compact v3 and PLE Q4, with 2,048 tokens of context. Other workloads remained active. Auto Mode ran offline with one writer, no reference solution or model fallback, and no supplied probe inputs. The separate lab and model weights are required.

Unpack the test-only ZIP. Inspect the two test files before enabling trusted commands. Use each directory as an independent Git repository. The examples assume a working Git author identity. Set `RUN` and `CORE` as described in the [setup guide](../../scripts/compact/README.md). Run from the parent directory containing `python` and `swift`.

```bash
export MODAI_STRATA_CONTROL="$CORE"
for project in python swift; do
  git -C "$project" init
  git -C "$project" add tests
  git -C "$project" commit -m "Protect CLI acceptance tests"
done

run_modai_lab() {
  local project="$1" target="$2" task="$3"
  shift 3
  modai --workspace "$PWD/$project" --model strata:qwen4-35b-a3b-compact \
    --auto-mode --mode solo --low-memory --no-internet --allow-write \
    --trust-project-commands --compact-quality report --compact-learn \
    --compact-candidates 1 --compact-grammar --compact-repair --compact-ssd \
    --no-visual-review --cycles 1 --max-hours 1 --model-timeout 1200 \
    --compact-checkpoint "$(mktemp -d)" --num-ctx 2048 --strata-lab "$RUN" \
    "$@" --compact-create "$target" "$task"
}

python_task='Build a Python CLI. Read stdin until EOF. Print the count of unique case-sensitive whitespace-separated words. Print 0 for empty input. Use the standard library only.'
swift_task='Build a Swift CLI. Read stdin until EOF. Print the maximum signed integer among whitespace-separated tokens. Ignore invalid tokens. Print a blank line if none. Use only Swift standard library without imports.'
run_modai_lab python inventory.py "$python_task" --compact-refresh
run_modai_lab python inventory.py "$python_task" --compact-synthesize
run_modai_lab swift Peak.swift "$swift_task" --compact-refresh
run_modai_lab swift Peak.swift "$swift_task" --compact-synthesize
```

The measured first runs started with no language record, equivalent to a forced measurement. Run each command individually, since a rejected source attempt returns a nonzero exit code. Keep the input repositories clean between attempts. The experiment exports patches from isolated copies. To reproduce the combined Swift run, change the function to use `--compact-candidates 2` and call it with `--compact-synthesize` for Swift. The original five-composition run predates the final ranking change. Only the last candidate is reserved for operation selection.

Review `inference_readiness.live_seconds`, `quality_seconds`, `quality_memory.status` and `code_quality.passed` in the run record. A hit keeps the measured verdict and records zero new challenge tokens. The original token count is in `quality_memory.original_tokens`. For synthesized programs compare `compact_experience.trials[].proposal`, `checks` and `operations`.
