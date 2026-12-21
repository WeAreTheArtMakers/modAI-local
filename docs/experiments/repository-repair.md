# MODAI 6.32 · Can a local agent locate a defect without a file name?

[Reproduce the experiment](../../scripts/lab/boltons632/README.md) · [Download the measured results](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.32.0/results.json)

## What the agent received

> Find and fix the failing behavior in this repository. Preserve public APIs and tests.

The public [Boltons repository](https://github.com/mahmoud/boltons) passed 621 tests and 22 subtests at [d31d821](https://github.com/mahmoud/boltons/tree/d31d821d56c8f7756af9c30a864077f2e5855321). To measure a known failure, we exported [e66cade](https://github.com/mahmoud/boltons/tree/e66cade323f5c11cebb4bd0f099e634b245adccd) and applied **only the test hunks** of [c1c25da](https://github.com/mahmoud/boltons/commit/c1c25da365cf14878cf5317147e7a09b5d124df5) and [ec1ff9f](https://github.com/mahmoud/boltons/commit/ec1ff9f6728f5f857402b294c218be731c62af5f). The resulting one-commit checkout had 444 passing tests and two failing ones. It contained the upstream test examples and no upstream implementation fixes or prior Git history. The exercise did not discover a new issue at the checked upstream tip.

The harness ran pytest and ranked lines by execution in failing and passing tests. It generated small candidate changes from Python syntax and diagnostics. The Qwen prompt included the request, two diagnostic categories and an edit-family menu. The model received no identifiers, solution code, acceptance cases or tracebacks. We used no probe inputs. The model ranked families in two constrained output tokens. The repair engine selected edits by executing the focused test in a fresh copy, then checking both edits together. It declined conflicting edits and required intact tests before delivery.

## Results on an Apple M1 Pro with 16 GiB

Python 3.12.11, pytest 9.2.0, Qwen4 35B Compact v3, patched Strata Metal, internal SSD, 2,048 context, 64 MiB maximum dense cache, one worker at a time, no cloud model. The lab used the normal resource guards and a 900-second model allowance. A new checkpoint path was used per model run.

| Route | Wall time | Governor wait | Candidate checks | Verified choices reused | Project | Independent |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen · no priorities | 177.598 s | 45.016 s | 3 | 0 | 446/446 | 33/33 |
| Qwen · restored priorities | 126.189 s | 29.775 s | 2 | 2 | 446/446 | 33/33 |
| Auto · verified history | 18.022 s | 0.000 s | 2 | 2 | 446/446 | 33/33 |
| CPU · history off | 18.416 s | 0.000 s | 3 | 0 | 446/446 | 33/33 |
| Auto · 0 s budget, history off | 18.392 s | 0.000 s | 3 | 0 | 446/446 | 33/33 |

The prompt left the locations open. MODAI fixed a width bound that accepted the first unrepresentable integer and an invalid method call in the comparison of two complemented sets. The first boundary candidate failed and the second passed. The model ranked arithmetic first for the missing exception and member repair first for the invalid method. One out of two first choices matched the final changes. The known tests and bounded search were essential. The patch addresses the exercised branches only.

The first CPU control took 18.622 seconds. A separate development run with Qwen took 234.420 seconds and produced the same patch. Both passed independent verification. The initial native worker wrote a literal newline escape, making residency counters unavailable. The table above uses the corrected build. Initial runs are separate in the downloadable results.

## What the counts mean

- Times cover the MODAI run through clean delivery. Separate laboratory verification time is excluded. The worker budget includes a live readiness probe. Ranking used 71 input and two output tokens, plus 28 probe tokens.
- Independent replay checks the failing baseline in a fresh clone, applies the exported patch to another clone and tests 33 width and ordering cases in a third. The acceptance file was sealed before the first run. All three stages execute trusted project code. No external test or implementation was supplied to the agent.
- The optional Neural Memory Engine associates attempts with the relevant source, direct local imports, selected manifests, protected tests and diagnostic categories. It looks at up to 64 recent local state files. Only a completed delivery with a matching patch digest contributes prior choices. The engine regenerates edits locally. It never accepts old test outcomes in place of a current run.
- The native cache ranks recurring dense blocks by bytes and frequency. A matching verified run can seed up to 64 priorities, bounded by the live cap. The current graph still validates all actual reads. Expert hits and dense hits measure different storage layers. The memory governor can reclaim dense pages even after priorities were accepted.
- The two Qwen workers accepted 0 and 16 dense priorities respectively. They recorded 0 and 24 dense hits and 306 expert hits each. The second worker served 96 MiB from the dense cache. These are logical reads served from cache. The runs differ in pressure and project history, so the timing difference cannot be attributed to the hints alone. Use the CPU route for this kind of small regression.

## Boundaries

This pilot handles up to five failing protected pytest cases. It tries up to eight candidates per failure across comparison boundaries, equality, addition/subtraction and likely misspellings of built-in methods. It can miss a correct repair, especially if multiple edits are necessary for one failing assertion. Unsupported test identifiers, skips, interrupted generation, overlapping edits and incomplete verification stop delivery. Run only in clean repositories whose tests you trust. A passing patch still requires human review. One historical case cannot predict repository-wide accuracy or sustained SSD throughput.
