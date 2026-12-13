# Autonomous repair on a 16 GiB M1 Pro

13 December 2026 · [Repair attempts](autonomous.json) · [History queries](git-history.json) · [Earlier controls](replay.md)

## What was tested

We used LM Studio, one local Google Gemma 4 E2B instance, a 4,096-token window and no cloud calls. Historical tests ran in network-disabled Docker containers limited to one CPU and 1 GiB each. These limits apply to the test container. The model and Docker VM share the host's 16 GiB. The host also ran regression tests during parts of this experiment, so the times include contention.

The ten cases match the earlier location-supplied experiment. We already knew the dataset, making this an exploratory development set. The runner reverses the upstream fix to construct a broken checkout. The search reads the selected test commands, failing output and executed production statements. It never uses the reference patch to pick a location or replacement. A traceback can reveal a line directly. The model ranks a bounded list of syntax-tree edits. The runner tries its first choice, then the remaining choices in heuristic order, up to four attempts per case. No arbitrary model output is executed. A pass requires the selected tests to pass twice in separate clean containers. These are candidate repairs for review. Other upstream tests and equivalence to the maintainers' fixes were outside scope.

## Failure analysis

The initial trace reader assumed test output preceded the trace. Four unittest runs emitted the reverse order. Keeping text on both sides of the trace recovered those results. A unit test covers both orders. The figures below use fresh output after that correction.

The initial Git archive lacked repository metadata. The two regression tests that read committed files with Git failed with exit 128. Both passed when rerun in the Git checkout. No test was disabled.

| Round | Replayed twice | Skipped prior failures | Candidate verdicts | Model calls | Local tokens | Sum of case times |
| --- | --- | --- | --- | --- | --- | --- |
| First | 2/10 | 0 | 2 passed, 27 failed, 1 blocked | 9 | 7,444 | 344.79 s |
| Retry | 2/10 | 27 | 2 passed, 24 failed, 1 blocked | 8 | 7,016 | 234.85 s |

Both rounds repaired luigi-18 and luigi-25. The retry executed zero previously failed edits by digest. It retested the blocked edit because an infrastructure or collection failure is inconclusive. There was no increase in the ten-case success rate. Elapsed time includes baseline, tracing, model load, ranking and test replay. Caching and host load also varied. The measured difference cannot be attributed solely to failure memory.

A targeted third run on youtube-dl-12 skipped eight failed edits from the two earlier rounds. Three new candidates raised KeyError. The fourth called the predicate with its arguments before negating the result. The selected test passed twice. The model ranked a different edit first. The search took 108.68 seconds and used 775 local tokens. This case was selected after inspecting its failures. No other case received a third round.

The Sanic failure concerned a configuration key. No production statements were traced in the test body. The search cannot currently synthesize a missing dictionary entry. In youtube-dl-12 several similar branch changes produced syntax errors or left the test red. Longer runtime alone cannot generate an edit outside the search space.

## Terminal-independent run

A one-shot macOS launchd job outlived the submitting process. The test project had a cart total that included only the first item. MODAI inferred the example `total([10, 3, -1]) == 12` and located the failing line. The first job passed checks on turn three, reread the files, replaced a correct sum with a loop and tried a stale edit. Two empty replies ended the job at 532.94 seconds and 34,366 local tokens. The unverified final state produced no exported patch. The original repository remained clean. Eleven host samples included a free-memory reading of 19%.

The new path asks one short, tool-free completion question for a small, single-file fix after the explicit acceptance cases, pytest and protected test integrity pass. The model may continue. A positive decision still requires fresh checks. This runs in low-memory solo auto mode on new tasks. It leaves pending work available on errors.

The repeat job received no positive completion decision. It continued reading files and paused on the time budget at 605.25 seconds after 36,076 local tokens. The nine-minute limit is checked between calls. The launcher reported needs_attention and the saved run reported paused. Neither job finished autonomously. Neither used cloud tokens. The two runs do not demonstrate an efficiency gain from the completion question. After observing the retry, we changed the no-progress prompt to avoid demanding another edit after a write. That prompt change was regression-tested with a scripted runtime. It was outside both live jobs.

Both runs produced the same verified intermediate file (SHA-256 859cb6b0c69f0e06bb5ae054c70fb7148c1955b918465157dbc4882c71830125). We separately replayed the saved checkpoint of each in a clean clone. Both passed the two project tests, the additional examples [-100, 20, 0, 5, 2] → -73 and [0, 1] → 1 and a Git patch dry run. The first run's later edit had replaced the passing file. The new `--recover-verified` command recovered its earlier bytes by digest, reproduced the baseline failure and retested the patch twice without model calls. The same recovery command succeeded for the paused job. Both exported patches passed a fresh Git application, pytest and the two hidden inputs again. Recovery was a separate step in both cases.

## History retrieval

The benchmark uses 64 real MODAI commits through 8f50d4b, commit messages and text diffs with eight lines of Git context. It counts **1,110,174** Gemma tokens in redacted message chunks, excluding special tokens. Diffs naturally repeat context and removed code. The count represents cumulative history. Each inference still has a separate small window.

After reopening the SQLite FTS index, 12/12 keyword queries retrieved the intended commit first. For 12 manually written English questions, **5/12** matched first and **10/12** matched within the first five excerpts. Citation enforcement and stale-target handling missed the top five. The two sets use the same target commits. This measures retrieval of a relevant revision. It does not measure the model's ability to answer the question or sustain one million tokens of conversation. The benchmark writes only to a temporary index.

## What to run next

Use a short isolated task, review the diff, replay on a clean checkout and check the protected tests before increasing the budget. The [previous eight-hour trial](soak-8h.json) completed 48 scheduled variations of a cart bug with about 79 minutes of active work. A further eight-hour run is unnecessary for this change. Reserve a continuous soak for a release claim about sustained operation, memory growth, recovery across many dependent tasks or thermal stability. Neither run establishes that a large project can be finished unattended.

## Reproduce

Use the [pinned BugsInPy data and earlier images](replay.md). This script requires successful non-compiled control results, original tarballs and image IDs on the same host. Start with a new output directory. Preserve the report before each retry. The failure cache stays in that directory. Review the local zero-context patch against the broken source in a disposable checkout.

```bash
.venv/bin/python scripts/autonomous_lab.py \
  --dataset memory/validation/BugsInPy --controls memory/validation/lab-100 \
  --output memory/validation/auto-eval --budget 4 \
  --model lmstudio:google/gemma-4-e2b \
  --only luigi-25 luigi-18 youtube-dl-12 youtube-dl-18 youtube-dl-43 \
    sanic-5 youtube-dl-15 tqdm-8 tqdm-7 youtube-dl-3
cp memory/validation/auto-eval/report.json memory/validation/auto-eval/first.json
# Repeat the first command once in the same output folder.
# For the targeted third trial, use only --only youtube-dl-12.

.venv/bin/python scripts/benchmark_history.py --revision 8f50d4b \
  --tokenizer "$HOME/.lmstudio/models/lmstudio-community/gemma-4-E2B-it-MLX-8bit/tokenizer.json"
```

The history script additionally uses the optional Python package tokenizers 0.23.3 and the local MLX 8-bit Gemma tokenizer. The tokenizer SHA-256 was cc8d3a0ce36466ccc1278bf987df5f71db1719b9ca6b4118264f45cb627bfe0f.
