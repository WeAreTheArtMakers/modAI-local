# Neural Memory Engine · Replaying verified repairs in external projects

MODAI 6.7.0 developer pilot, 15 December 2026. [Download the per-run measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.7.0/project-replay.json).

## What was measured

We reconstructed two historical regressions in separate Git clones. These are real upstream failures reproduced deliberately, not newly reported defects in current versions. We retained the upstream tests, test configuration and all other files. We did not submit changes to either project.

| Project | Reference and change | Reproduction tree | Failing baseline |
| --- | --- | --- | --- |
| [Boltons](https://github.com/mahmoud/boltons/commit/5df26592c29b9561d122640868ba0522cbc1e20d) | At `5df2659`, restore the old space delimiter in the return of just one of the two functions fixed upstream. | `13cc854dd780149293f2de23808b58b404acd026` | 1 failed, 470 passed |
| [Inflection](https://github.com/jpvanhal/inflection/commit/f06593039c0675f8c44b7981ffe0d707062e29ae) | At `f065930`, restore the old first-element lookup in the lowercase branch. | `bc59f11bb78c5ba516f0f61b1f504c47731b39ed` | 1 failed, 469 passed |

We used only these two prompts. Neither contains the path, function name, pytest ID, solution or reference patch.

> Respect a custom separator when joining arguments. Keep quoted items and the default spacing intact.

> An empty string should stay empty when converting words to camel case with a lowercase first letter.

## Run it again

Use a new, disposable clone of each **trusted** project. Check out the linked commit, reverse only the specified production line using its parent, then make a local commit. Confirm `git rev-parse 'HEAD^{tree}'` matches the table and run `python -m pytest -q` to establish the baseline. For Boltons keep the other separator fix intact. Its socket tests require loopback access. The restricted runner initially blocked two of them. They passed with loopback available, before any repair.

We used a 16 GB M1 Pro, Python 3.12, pytest 9.2, one delivery worker and one local llama.cpp process at a time. The benchmark invoked MODAI's CLI entry point with isolated settings and run storage, eight harness turns and visual review off. Qwen2.5-Coder-1.5B-Instruct Q4_K_M used CPU. Gemma 4 E2B Q4_0 used automatic GPU layers in the 4,096-token trials. The smaller 2,048-token trials used CPU. The scripts waited for a quiet resource window before each invocation. No cloud calls, supplied probe inputs or model-generated tests.

```bash
export MODAI_DELIVERY_WORKERS=1 MODAI_HARNESS_MAX_TURNS=8
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
# Set MODEL to a local GGUF and TASK to one of the two prompts.
modai --auto-mode --discover --mode solo --gguf "$MODEL" \
  --allow-write --trust-project-commands --no-internet --local-first --low-memory \
  --num-ctx 4096 --cycles 2 --max-hours 0.15 --model-max-output 256 \
  --model-timeout 125 --language en --resume-automatically "$TASK"
```

For the independent control, add `--no-project-memory` to a fresh task. For a first learning run, use a clean MODAI profile with no previous experience for that workspace. Do not apply the exported patch. Repeat the request with another GGUF in the same project and user profile. Each run starts from the original failing tree. A run that finds no failure should produce no patch.

## How the workflow changed

- The 6.6 controller stopped before generation in both repositories. Support now includes package initializers and module imports from packages, literal keyword arguments, reversed literal equalities and narrowly scoped Boolean pytest parameters.
- A direct index error in a multi-return function can locate an unambiguous indexed return. A helper exception or ambiguous call does not qualify. Changes outside the observed return remain prohibited.
- Both models initially fixed the empty case by dropping the first letter of nonempty words. The combined check rejected both attempts. MODAI now samples up to three eligible sibling checks to find one passing example, tests it during candidate selection and rechecks it during delivery preparation. After a rejected slice, a bounded search can test at most three remaining slices. Only a unique passing candidate is eligible for automatic selection.
- Compact single-target discovery can lower a local llama.cpp retry from 4,096 to 2,048 tokens after pressure if automatic continuation is enabled and estimated input is at most 768 tokens. It waits for five consecutive healthy samples. Pressure stops are reported as incomplete runs. No guard threshold was relaxed.

## What the project learns

The local SQLite archive keeps a maximum of 512 repair references. The new index contains hashes and run IDs, never executable model output. Existing run histories still contain local source and patch data. A new error must be reproduced. The lookup binds the project and privacy profile, Python cache tag, symbol, exact failing test, protected files, source and transitive local imports, test configuration and previously accepted files. Unrelated edits outside that scope need not invalidate the record.

A live, verified originating session, matching patch digest, replayable example, passing stage tests and clean delivery are mandatory. A candidate can only be reconstructed from a bounded set of current syntax choices. A prior answer cannot write code directly. Missing receipts, conflicting outcomes or changed dependencies cause a miss. Replay does not create a second vote for the same solution. Each candidate still goes through its stage checks, configured suite, test integrity and fresh-copy delivery. A failed recall leaves the regular two model attempts available.

`modai --inspect-run RUN_ID` distinguishes an attempted stage replay from final delivery. The archive is local to a project and privacy profile. The two projects in the experiment do not share code or memory.

## Results

The final 4,096-token comparison used a new profile in each repository, with Gemma selected first and Qwen selected for the repeat.

| Project | Run | Seconds | Inference tokens | Fresh delivery | Tests |
| --- | --- | ---: | ---: | ---: | ---: |
| Boltons | Gemma selected, first repair | 16.498 | 528 | 2.859 s | 471/471 |
| Boltons | Qwen selected, verified replay | 8.114 | 0 | 2.788 s | 471/471 |
| Inflection | Gemma selected, bounded search after rejection | 13.710 | 449 | 1.012 s | 470/470 |
| Inflection | Qwen selected, verified replay | 4.422 | 0 | 0.919 s | 470/470 |

In Inflection, Gemma's first suggestion was rejected by the passing sibling. The controller tried all three remaining slices. Exactly one passed. The controller found the winning edit. In Boltons the first Gemma selection passed. All four exported patches restored the affected file byte for byte to the upstream version.

Earlier trials included independent runs with memory disabled. Boltons passed with Qwen in 16.181 s and Gemma in 19.787 s. On Inflection the original two proposals broke a passing test. After adding the guard, an independent Qwen CPU trial passed in 13.923 s at 2,048 tokens. A later independent Gemma CPU trial rejected two proposals, and another stopped under swap pressure. We retained the failed attempts in the measurement file.

We also observed transfer in the other direction during development. A Qwen repair on Boltons took 23.851 s and the Gemma-selected replay took 8.699 s. For Inflection at 2,048 tokens, a Qwen repair took 14.610 s and the Gemma-selected replay took 4.607 s. Both replays used zero inference tokens.

These are single observations. CLI time includes startup, in-command retries and clean verification. The external readiness wait, checkout preparation and initial baseline tests are excluded. Different runtime settings, system load and the short tasks prevent a general model ranking or speed claim. A zero-token repeat measures the controller, not the selected model's independent coding ability. We have only measured repeated regressions in the same checkout. There is no evidence here for automatic learning of unrelated tasks across repositories.
