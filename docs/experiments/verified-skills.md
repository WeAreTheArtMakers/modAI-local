# MODAI 6.30 · What did the model contribute?

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.30.0) · [Starting project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.30.0/skills-replay.zip) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.30.0/results.json) · [Completed toolkit](../../scripts/compact/)

## A real change with a bounded scope

The Compact Metal toolkit needed a way to summarize run files without dumping the entire task and log into a terminal. The starting point was the [6.29 toolkit](https://github.com/WeAreTheArtMakers/modAI-local/tree/v6.29.0/scripts/compact) plus a supplied Python file reader, CLI and protected tests. The three implementation modules were absent. Pytest initially failed to import `label_text`. The task was offline. The model saw a short request, the three discovered signatures and a menu of operation groups. No example values, function bodies, formulas or reference patch went to Qwen.

> Complete the run report tool. Return tidy lowercase labels with single spacing for run status and model, preserving punctuation and Unicode.

### First five runs on one Apple M1 Pro, 16 GiB

All rows used the same base commit, protected tests and task in isolated Auto Mode. The two live rows used Qwen4 35B A3B with Strata Compact v3 on the internal SSD, Apple Metal, 2,048 tokens of context and a 64 MiB dense cache ceiling. This ceiling covers one cache, not the full memory footprint. The standalone CPU run used no model configuration. No cloud tokens were consumed.

| Route in run order | Preparation | Proposal and candidate test | Clean delivery | Total | Search steps |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen, adaptive | 55.616 s | 48.394 s | 1.694 s | 111.250 s | 113 |
| CPU, memory off | skipped | 1.157 s | 1.570 s | 4.536 s | 104 |
| Auto, three verified skills | skipped | 1.198 s | 1.617 s | 4.737 s | 0 |
| Auto, memory off | skipped | 1.173 s | 1.816 s | 4.968 s | 104 |
| Qwen, report | 159.938 s | 49.490 s | 1.703 s | 216.306 s | 113 |

The total also includes orchestration and workspace setup. The resource governor waited 27.158 s and 64.673 s respectively on the two live runs. These waits overlap the stage timings. The live reply checks took 50.408 s and 35.275 s. Report mode spent an additional 119.454 s on an advisory Python challenge that failed. Strict mode would have stopped there. Adaptive mode scoped admission to the actual ranking task. It recorded the Python challenge as inapplicable. It still required a complete live reply and three ranked token confirmations from the worker. Different resource pressure and run order limit timing comparisons.

**Result.** Both live runs returned the same first preferences, JSON, lines and reuse. The first two were poor starting points. The CPU searched the permitted operations in rank order. For each function it began with three examples and found one additional example that refuted the first hypothesis. It inferred whitespace normalization followed by lowercasing and two JSON projections that reuse the first function. The model supplied three operation priorities in one call with 93 input and three output tokens, separate from the readiness exchange. MODAI synthesized the source. This experiment provides no evidence that Qwen wrote the code unaided or that loading it improved this task. Use the CPU route for contracts this small.

All five patches had SHA-256 `31c8562b7dfbdadd11fabddbad31cc404c5a7c8b7c79cef8875b88aeb1281389`. Each passed the eight project tests including 19 new examples, the existing disk planner and file handling. Each patch was then applied to another clean clone. The independent sweep below made 3,072 checks per patch. Two real MODAI state files also passed the CLI check for emitting exactly the expected model and status. The original checkout remained clean. The three generated modules in the completed toolkit came from the first delivery.

### What changed after those runs

A regression test changed the expected result of a previously useful counterexample. Fingerprinting the input and old answer together lost that clue. The final implementation prioritizes inputs by fingerprint and always takes the expected answer from today's tests. Another test changes a helper and requires its two callers to be searched again. The ranking-only guard also runs at the worker boundary. Release measurements include the additional validation runs separately.

## Try the project

Extract `skills-replay.zip` into an empty directory. Inspect the test commands before allowing them to run with your local permissions. Initialize a Git repository and commit the supplied files. Run from that directory with MODAI installed.

```bash
task="Complete the run report tool. Return tidy lowercase labels with single spacing for run status and model, preserving punctuation and Unicode."
modai --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --compact-contracts tests/test_report.py \
  --adaptive-solver cpu --compact-learn "$task"
```

Run the command twice before applying the patch to measure reuse. Review the exported `changes.patch` and apply it in a clean clone. With the optional [Metal lab](../../scripts/compact/README.md) already configured, set `LAB` to its absolute path. Use a fresh private checkpoint directory for each experiment.

```bash
modai --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --compact-contracts tests/test_report.py \
  --adaptive-solver model --compact-quality adaptive --compact-learn --compact-candidates 1 \
  --compact-grammar --compact-ssd --model strata:qwen4-35b-a3b-compact \
  --strata-lab "$LAB" --compact-checkpoint "$(mktemp -d)/checkpoint" \
  --num-ctx 2048 --max-hours 1 --model-timeout 1200 "$task"
```

- Use `--adaptive-solver auto` with the lab to try verified skills and CPU search before starting Metal. Replace `--compact-learn` with `--no-project-memory` to disable history. The backend identifier alone does not prove a model ran. Check the live gate, calls, and trial records.
- Use `--compact-quality report` to measure an advisory coding task or `strict` to require it. Adaptive readiness cannot authorize a direct source draft, handoff, restart experiment or another candidate. An unacknowledged or partial ranking cannot produce a patch.
- `--compact-contracts` narrows discovery to one protected pytest file. Integrity checks and verification still cover the whole suite. Supply two to five fresh flat modules, one function per module and 3–32 distinct named literal examples per function. Use either [integer contracts](adaptive-solver.md) or a single string argument and string result. Text requires a solver and one candidate.
- Text search supports trimming, collapsing whitespace, case conversion, sorting and deduplicating lines, canonical JSON formatting, extraction of a common top-level string field and calls to earlier verified transforms. Input and output examples are limited to 1,024 UTF-8 bytes each. Search considers up to 16 common identifier keys, four operations per function, 512 retained states per round and 4,096 steps per function. File I/O belongs to the supplied application. Arbitrary programs, nested projections and general file APIs are outside this grammar.
- Verified Skills uses a versioned, workspace-local history of delivered patches. It checks both verdicts, the export digest and each new-file hunk. Step identities bind earlier helpers to their implementation. Skill records contain hashes and a schema. Original local run files still contain project data. Keep them private. Every reused plan must fit all current examples and pass the project and clean delivery tests.

## Independent sweep

Run from a clean clone after applying the patch. These cases were held out of synthesis.

```python
import json, sys
from pathlib import Path
from itertools import product
sys.path.insert(0,str(Path.cwd()))
from label_text import normalize_label
from report_model import model_label
from report_status import status_label
count = 0
labels = [("Foo","foo"),("ÉmILIE","émilie"),("ß","ß"),("ΔΞ","δξ"),("M1-Pro:V3","m1-pro:v3"),("😀","😀"),('a"B\\','a"b\\'),("İ","i\u0307")]
for (l,x),(r,y),pad,sep in product(labels,labels,[""," \r","\t","\u2003"],[" "," \t ","\n   ","\u00a0"]):
    raw=pad+l+sep+r+pad
    expected=x+" "+y
    row=json.dumps(dict(model=raw,status="OTHER",task="ignored"),ensure_ascii=count%2==0)
    alt=json.dumps(dict(status=raw,task="ignore",model="other"),sort_keys=True)
    assert normalize_label(raw)==expected and model_label(row)==status_label(alt)==expected
    count+=3
print(count, "independent boundary checks passed")
```
