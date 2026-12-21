# MODAI 6.28 · A parcel quote library from protected examples

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.28.0) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.28.0/results.json) · [Fixture](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.28.0/functions-replay.zip) · [Optional Metal lab](../../scripts/compact/README.md)

## What the model did

An offline, solo Auto Mode run used Qwen4 35B A3B Compact v3, Metal, the internal SSD of a 16 GiB M1 Pro, a 64 MiB expert cache ceiling and a 2,048-token context. The Git repository held only one protected pytest file. Its three tests specified function signatures with 12 integer examples each. Before any changes, collection failed with a missing module. The model received a natural-language task and signatures. No implementation, sample program, numeric answers or second writer was supplied to the model.

The live OK check passed. The separate Python coding challenge **failed**. Advisory mode allowed the experiment to continue. Strict mode would have blocked this run. The direct writer failed the required function header at the first ranked decision. MODAI discarded the attempt before accepting a source token. The second request yielded three confirmed operation labels. MODAI built the expressions, inferred imports, compiled the three modules and checked their behavior. The price calculation calls both earlier functions.

| Function | First Qwen choice | Selected outer operation | Dependencies | Candidate pairs considered |
| --- | --- | --- | ---: | ---: |
| Box count | Add | Add | 0 | 1,377 |
| Unused slots | Add | Subtract | 1 | 1,042 |
| Charge | Multiply | Add | 2 | 92,041 |

Only one first choice matched. All three selected operators appeared among the model's ranked alternatives. Protected examples drove the search. The experiment demonstrates a combined system for small integer problems. It gives no estimate of unaided coding ability, prompt-only application development or reliability on unrelated tasks.

## First completed run

| Measurement | Seconds |
| --- | ---: |
| End to end | 391.977 |
| Readiness, including the advisory challenge | 257.378 |
| Rejected direct attempt | 41.944 |
| Ranked synthesis and candidate check | 85.688 |
| Clean delivery | 1.616 |
| Time waiting under the memory governor, included in the above | 106.780 |

The governor held and resumed 30 times. The direct and classification calls accounted for 240 local input tokens, three accepted output tokens and no cloud tokens. The readiness exchanges are separate. Cold prefill, resource pressure and the advisory challenge dominated. The release measurements also record the repeat experiment and the initial host-load pause. The host check now waits for up to five minutes within the task deadline before checkout. If the host remains busy, rerun the original Compact command. A generic session resume cannot reconstruct private engine paths.

A separate clean clone accepted the exported patch and ran all three tests again. Its test file retained SHA-256 `e16beb82f4bec6e9c76c78c6b1a98bb98230072c2aca988efbb4fc6ab881c676`. A separate packing simulation checked quantities 0 through 150, box sizes 11 through 41 and six price pairs. No box size in that sweep occurred in the fixture. All 4,681 box counts, 4,681 unused-slot counts and 28,086 prices matched. These finite checks cover nonnegative units and positive sizes. They make no claim about invalid inputs.

## Replay and model contribution

One attempt paused under high host load before starting a model. After the bounded wait fix, a fresh process waited 5.01 seconds before checkout. The Neural Memory Engine suppressed the identical direct request, and the writer used 125 tokens instead of 243. The previous negative coding probe had expired and failed again. Readiness took 355.130 seconds and synthesis took 74.614 seconds. The second completed run took 441.559 seconds, including 138.585 seconds of governor waits. Both patches had SHA-256 `09523d0632af19a7f93ed3d49e51df5f24c02dc8f9b3d2bcb73c20f021af43a0` and passed the same independent sweep. Load varied between runs.

After delivery we replayed the expression search on the CPU without inference, as a control. Using the same fixed order for all three functions, all 120 permutations of the five operators found a solution. Eight distinct source bundles emerged. All eight passed the independent sweep. The default order found the same bundle in 33,206 candidate pairs, compared with 94,460 for the recorded Qwen ranks. The examples were sufficient for this particular task. These measurements give no evidence that Qwen improved search speed or correctness here.

## Repeat the run

Build the [trusted lab](../../scripts/compact/README.md) separately. Set `CORE` and `RUN` to its absolute control and private run directories. The installer excludes model weights and the native engine. Review the fixture before authorizing project commands. Isolation preserves the source checkout but project commands still run with your permissions. Use a fresh directory containing only the downloaded fixture archive.

```bash
unzip functions-replay.zip -d parcel-quote
cd parcel-quote
git init
git add tests
git commit -m "Protect parcel quote tests"
export MODAI_STRATA_CONTROL="$CORE"
task='Build a Python parcel quoting library. Pack nonnegative units in identical boxes of positive size. Compute the number of boxes, unused slots and total charge with independent per-box and per-unused-slot prices. Support zero units.'
modai --workspace "$PWD" --model strata:qwen4-35b-a3b-compact \
  --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-quality report --compact-learn \
  --compact-functions --compact-candidates 2 --compact-grammar --compact-ssd \
  --no-visual-review --cycles 1 --max-hours 1 --model-timeout 1200 \
  --compact-checkpoint "$(mktemp -d)" --num-ctx 2048 --strata-lab "$RUN" "$task"
```

The result is a patch. Review it and use `git apply --check` in a clean copy before applying it. To measure memory reuse, leave the original project untouched and rerun the command with a fresh checkpoint directory. The release JSON includes the exact trial results and patch digests. For an independent check after applying the patch to a separate clone, run the following from its root.

```python
from capacity import boxes
from fill import spare
from invoice import cost


def check():
    count = pairs = 0
    for units in range(151):
        for size in range(11, 42):
            left, used, empty = units, 0, 0
            while left:
                used += 1
                taking = min(left, size)
                left -= taking
                empty += size - taking
            assert boxes(units, size) == used
            assert spare(units, size) == empty
            pairs += 1
            for box, slot in [(0, 0), (0, 4), (1, 0), (1, 1), (250, 31), (10**6, 100)]:
                bill = sum(box for _ in range(used)) + sum(slot for _ in range(empty))
                assert cost(units=units, size=size, box_fee=box, fill_fee=slot) == bill
                count += 1
    print(f"{pairs} unseen quantity/size pairs, {count} quotes, {2*pairs+count} checks passed")


if __name__ == "__main__":
    check()
```

## Contract and safety limits

- Only a new, isolated, offline solo Compact task is supported. Use one candidate to request operation rankings only or two for direct source followed by synthesis. Keep the single-target `--compact-create` route separate.
- Put `from module import function` at the top of a protected `test_*.py` file. Use simple assertions such as `assert estimate(n=4) == 8` inside top-level pytest test functions. Supply 3–32 distinct cases per function, 1–4 named integer inputs and one integer result. Absolute values are capped at 100 million. Use 2–5 fresh flat modules with one function each. Independent checks outside that example grammar still run in pytest.
- The direct route accepts a set of plain, single-return functions and reconstructs them from checked expressions. A model response cannot supply arbitrary imports or statements. Operation rankings must be echoed by the worker before search starts. Unranked operators are tried last. Search uses parameter names, 0, 1, earlier verified functions with matching parameters and five arithmetic operators. It considers up to seven tree nodes and 300,000 pairs per function. The direct route accepts up to 15 nodes. Dependencies follow increasing arity, then discovery order. Earlier functions cannot call later ones.
- Equivalent example outputs share a search entry. This prunes work but can hide a different expression that would generalize better. Keep separate checks beyond the examples. No complete passing set means no accepted patch. MODAI runs the protected suite in the candidate copy, in the task checkout and on the exported patch in a clean copy.
- With `--compact-learn`, a previously rejected direct format can skip the same greedy request. The key covers the project, revision, task, protected files, target, writer, grammar, synthesis implementation, prompt and output limit. Replacing that flag with `--no-project-memory` disables history. No prior patch or verdict can authorize delivery. The live resource checks and the current tests still apply.
