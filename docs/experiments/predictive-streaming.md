# MODAI 6.33 · Can a verified repair guide a different repository?

[Reproduction instructions](../../scripts/lab/repair633/README.md) · [Download structured receipts](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.33.0/results.json)

We asked the same question in two isolated repositories. The user request contained no file names, function names, code or example inputs.

> Find and fix the failing behavior in this repository. Preserve public APIs and tests.

## Historical failures

We exported the source at the parent of each historical fix and applied only upstream test changes. Neither broken checkout contained an implementation fix or upstream history. Each had one local commit. No report or external check was added to the agent tree. The model received the request, an abstract diagnostic and a choice of repair families. The harness traced existing tests and generated candidate Python edits from local syntax.

- [Toolz](https://github.com/pytoolz/toolz/tree/55ce42dc3b6f786ed9d4e38633cc5cfe3622a526) had an unhandled exhausted iterator. The [regression test](https://github.com/pytoolz/toolz/commit/d2eba0374a452c2b18fe188b04527e22bda3548c) left 192 passing tests and one failure. The exported patch guards a discarded iterator advance. Twenty separate tests include lazy consumption, empty iterators and propagation of unrelated errors.
- [Funcy](https://github.com/Suor/funcy/tree/d2b98600021ef2d6760ca7db84b266decb4f2e3b) mishandled an empty suffix. The [upstream test](https://github.com/Suor/funcy/commit/6637a4fd263a0614bd681727662e1cb5fab56f73) left 215 passes and one failure. The patch returns the input when the suffix is empty. Thirty-three external cases include Unicode and bytes.

Toolz used Python 3.14.6 with package metadata built from the same broken snapshot. Funcy used Python 3.12.11. Both used pytest 9.2.0. Acceptance digests were fixed before the first run. Separate replay reproduced a red baseline, applied the patch to a new clone and used a third clone for external checks.

## Seven verified deliveries

| Project | Mode | Through clean delivery | Project | Independent |
| --- | --- | ---: | ---: | ---: |
| Toolz | CPU, no history | 11.584 s | 193 | 20 |
| Funcy | CPU, no history | 7.433 s | 216 | 33 |
| Toolz | Qwen, predictive | 118.506 s | 193 | 20 |
| Funcy | Qwen, predictive and one Toolz vote | 89.001 s | 216 | 33 |
| Toolz | Qwen, synchronous control | 124.345 s | 193 | 20 |
| Toolz | Auto, local recall, zero inference budget | 11.260 s | 193 | 20 |
| Funcy | Auto, local recall, zero inference budget | 7.730 s | 216 | 33 |

Each project produced a single patch digest across all measured routes. An earlier Toolz trial passed the combined suite but stopped without delivery because the final gate missed package-local tests. MODAI now uses full discovery there. This failed development run is excluded from the seven deliveries.

## How much work did the SSD pipeline overlap?

One 16 GiB M1 Pro, internal SSD, Qwen4 35B Strata Compact v3, 2,048 context, 64 MiB dense ceiling and one worker at a time. Each model-assisted run used 61 input tokens and one constrained output token plus a 28-token readiness check. Model inference stayed local. Each worker started with a new checkpoint. The synchronous Toolz control used a separate empty run history.

| Project | Reads issued | Consumed | Discarded | Read errors | MiB served from read-ahead | Governor wait |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Toolz | 89 | 71 | 18 | 0 | 150.875 | 33.548 s |
| Funcy | 80 | 60 | 20 | 0 | 127.500 | 15.386 s |
| Toolz control | 0 | 0 | 0 | 0 | 0 | 29.632 s |

The Metal worker can issue one read for a validated future dense block while the current group runs. It reserves space within the configured cache budget. Only an exact offset and size match can consume it. A discarded or short read still requires the normal checked read. Counters represent logical bytes staged in advance. They cannot quantify physical SSD write wear or total device traffic.

Toolz finished about 4.7% sooner with overlap. One comparison with varying memory pressure is insufficient to establish a general speedup. CPU-only search was fastest on Funcy and close to the best time on Toolz.

## What transferred

The second project received one vote for a guard on observed empty input. Qwen also selected a guard independently. The trace demonstrates transfer of a preference. It cannot establish that the preference improved this result. No earlier source, function identifier, replacement text or test value was added to the receiving prompt. Only matching verified local runs with sharing enabled can contribute. One vote per workspace, shape and family prevents repetition from multiplying its influence. Every candidate still has to pass current checks.

A separate [controlled test](../../tests/test_adaptive_edits633.py) checks synthesis of two missing functions across two existing modules. This requires protected direct integer assertions with at least three distinct examples per function. The two historical projects measured guard generation, not unrestricted programming. The current pilot remains limited to a clean trusted repository, at most five failing cases and bounded candidate search.
