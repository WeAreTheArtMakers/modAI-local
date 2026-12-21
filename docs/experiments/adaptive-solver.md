# MODAI 6.29 · Should this task load a model?

[English video](https://wearetheartmakers.github.io/modAI-local/#ssd) · [Türkçe altyazı](https://wearetheartmakers.github.io/modAI-local/tr.html#ssd) · [Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.29.0) · [JSON measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.29.0/results.json) · [Starting project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.29.0/solver-replay.zip)

## A shipping change to the Compact toolkit

The fixture is the 6.28 Compact toolkit with a new command-line front end and a protected acceptance file. The front end reads available space on a selected volume. The three calculation modules were missing. Pytest initially failed during collection because it could not import the first module. A human supplied the CLI, requirements and examples. No reference function, formula or implementation was supplied to Qwen. The harness extracted the signatures. It used the example values locally to check and refine expressions.

All five offline Auto Mode runs produced byte-identical patches. The three modules from the first run now ship in [the Compact kit](../../scripts/compact/). Run the following from the MODAI repository to inspect an existing volume without allocating space.

```bash
python3 scripts/compact/space_plan.py . --image-bytes 67915964 --copies 3
```

This example needs 65 whole MiB per image, or 195 MiB for three simultaneous images. It is an estimate. Model files, swap, other snapshots and filesystem overhead require additional space. The command exits with 1 if there is a shortfall and 2 for invalid arguments.

## Measured on one 16 GiB Apple M1 Pro

Qwen4 35B A3B ran on Metal via the private Strata Compact v3 worker, on the internal SSD with a 2,048-token context and 64 MiB dense cache ceiling. The model route used one candidate, so Qwen was asked to rank arithmetic operations. It was never asked to emit an entire program. All runs used the same workspace, task, base commit and test digest. Each used a fresh checkout. Timings include preparation, testing and export.

| Route | Calls during solving | Solver plus candidate check | Clean delivery | Total |
| --- | ---: | ---: | ---: | ---: |
| Qwen rankings, live readiness | 1 | 139.768 s | 1.668 s | 557.594 s |
| CPU during the Qwen run | 0 | 4.433 s | 1.645 s | 8.138 s |
| Auto, three verified hints | 0 | 1.248 s | 1.805 s | 5.153 s |
| CPU repeat after Qwen stopped | 0 | 1.404 s | 1.686 s | 5.208 s |
| Auto, history disabled | 0 | 1.333 s | 1.715 s | 5.180 s |

**What changed the result.** Readiness took 409.312 seconds in the model run. This includes a 314.523-second advisory Python probe that failed. Report mode allowed the experiment to continue. Strict mode would stop here. An additional live OK exchange succeeded. The governor recorded 64 holds and resumptions with 218.985 seconds of waiting included in the overall time. The writer used 118 input and three output tokens. Cloud usage was zero. The solver's CPU route uses the shared Compact orchestration interface and may show its backend identifier in run state. Check the selected route, actual model calls, readiness and token counters before attributing any output to a model.

Qwen selected addition first for all three functions. Only the first selection matched. MODAI searched the grammar, refuted four hypotheses using remaining protected examples and combined the functions. Multiplication and subtraction came from the solver's fallback operators. The CPU search alone was sufficient. Verified reuse reduced expression search to zero pairs, but the 27 millisecond difference between automatic runs is too small for a reliable speed claim. Load varied and two runs overlapped. These results do not establish a general coding benchmark.

## How it works

- `--adaptive-solver cpu` requires no model, tokenizer, Metal build, network or checkpoint. It fails closed when the bounded grammar has no answer.
- `--adaptive-solver auto` uses the configured Compact lab. It checks matching verified functions, tries bounded CPU synthesis and starts the selected writer only if the local candidate fails. Strict quality, refresh and restart experiments force live admission. Auto never switches to a cloud service.
- `--adaptive-solver model` starts the worker and honors its readiness policy. With one candidate the writer proposes rankings. With two it first attempts raw Python functions. Only the checked expressions reach the project.
- `--compact-learn` makes up to three expression hints per signature available from recent runs of this workspace. A complete run, passed verification and delivery, and an intact exported patch are required. Trees encode operator names and hashed atom references. Reconstruction uses the current grammar and current parameters. The solver checks all current examples again. This permits reuse after a project revision and rejects stale behavior. The library is local evidence, not a signature of authorship. Keep the run directory private. `--no-project-memory` disables the lookup and saving of recipes.
- Search starts with three distinct examples per function, checks the hypothesis against the remaining rows, adds a counterexample and retries. At most six rounds run per function, with all rows in the final round and a 300,000-pair limit per search. This is finite example-guided synthesis. It cannot prove general behavior outside the supplied contract. The [6.28 integer grammar and input limits](dynamic-functions.md#contract-and-safety-limits) still apply. Additional project tests always run.

## Reproduce the trial

Download the starter archive into a new directory and inspect its code before granting permission to run tests. A separate checkout protects the original project but commands have your local permissions. Use the starter archive instead of the finished toolkit. The starter has no generated modules.

```bash
unzip solver-replay.zip -d storage-task
cd storage-task
git init
git add .
git commit -m "Protect disk planner checks"
task='Complete the disk planner for the Compact toolkit. Count whole storage blocks needed for a payload, reserve space for simultaneous copies and report signed space remaining against a budget. Include partially used blocks and empty payloads.'
modai --workspace "$PWD" --auto-mode --mode solo --low-memory --no-internet \
  --allow-write --trust-project-commands --compact-functions --adaptive-solver cpu \
  --no-project-memory "$task"
```

For Qwen, first prepare the [separate Metal lab](../../scripts/compact/README.md) and set `CORE` and `RUN` to its absolute control and private engine directories. MODAI exports a patch. Leave the starting repository unchanged for each run. Replace `--compact-learn` with `--no-project-memory` for the final control.

```bash
export MODAI_STRATA_CONTROL="$CORE"
for route in model auto; do
  modai --workspace "$PWD" --model strata:qwen4-35b-a3b-compact \
    --auto-mode --mode solo --low-memory --no-internet --allow-write \
    --trust-project-commands --compact-quality report --compact-learn \
    --compact-candidates 1 --compact-grammar --compact-ssd --compact-functions \
    --no-visual-review --cycles 1 --max-hours 1 --model-timeout 1200 \
    --compact-checkpoint "$(mktemp -d)" --num-ctx 2048 --strata-lab "$RUN" \
    --adaptive-solver "$route" "$task"
done
```

Each patch had SHA-256 `899f150da4084ee33e1682bc73afa1d432e69dd6d6cbac4c66c8ea9d65aa6ac6`. Four tests covered 39 integer examples plus CLI behavior at, above and below the storage limit. After delivery each patch was applied to another clean clone. The CLI and tests were unchanged. Run the following independent sweep from each patched clone. None of these six block sizes occurred in the 39 examples.

```python
from page_count import blocks
from image_space import reserve
from free_space import remaining

count = 0
for block in (31, 32, 257, 4096, 65536, 1048576):
    for units in (0, 1, 2, 7, 32, 64, 255, 512, 1048576):
        for offset in (-1, 0, 1):
            size=units * block + offset
            if size < 0:
                continue
            expected=len(range(0, size, block))
            assert blocks(size, block) == expected
            count+=1
            for copies in (1, 2, 3, 4, 9):
                total=sum(expected for _ in range(copies))
                assert reserve(size,block,copies) == total
                count+=1
                for budget in sorted({0,max(0,total-1),total,total+1,total+200}):
                    left=budget
                    for _ in range(copies):
                        left-=expected
                    assert remaining(size,block,copies,budget) == left
                    count+=1
print(count, "independent boundary checks passed")
```
