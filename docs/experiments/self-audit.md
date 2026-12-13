# MODAI self-audit and recovery of interrupted edits

13 December 2026 · Apple M1 Pro · 16 GiB · LM Studio · `lmstudio:google/gemma-4-e2b` (8-bit)

## Interrupted edits with a 4,096-token context

In three small Python projects, the writer received the exact source and requested replacement, or read the target before editing. Each project had a failing test before the first generation. These trials measure recovery when the repair is known. They leave independent bug discovery to a separate experiment below.

| Trial | Model requests cut | Seconds | Local tokens | Result on fresh pytest replay |
| --- | --- | ---: | ---: | --- |
| Read, then edit | 2 | 48.57 | 4,903 | 1 passed. Only the new edit executed. |
| Two edits in separate turns | 1 and 3 | 40.71 | 6,127 | 2 passed. Each turn recovered once. |
| Interrupt the second edit and its retry | 2 and 3 | 20.77 | 3,680 | 1 passed, 1 failed. The first change survived. The second file stayed untouched. |

[Measured requests, executed edits and outcomes](gemma-recovery.json) · [Repeatable regression tests](../../tests/test_session_recovery.py)

The production coding harness used one local model, temperature zero, a 512-token output limit, no network tools and only the required read and edit permissions. A test transport removed six characters from the end of the real model's native edit arguments before parsing and set `finish_reason` to `length`. It verified that the result was invalid JSON. The replacement call came from a new model request. This simulates a truncated completion, not a disconnected socket.

The fixture asked for `LIMIT = 1` to become `LIMIT = 2` and for `add(a, b)` to return `a + b` instead of `a - b`. The single-edit trial used only the addition function. Before each retry we compared the files' hashes, inodes and modification times. We checked the executed arguments, the unchanged tests and the final session record. On repeated interruption the harness saved 22 records, returned `needs_attention` and kept the failing addition test visible. All three safety checks passed. Only two projects were repaired.

Times include project setup, the baseline test and the harness run. They exclude model loading and the independent final replay. Other tests ran concurrently. Tokens are cumulative across requests. No cloud tokens were used.

## Open-ended Auto Mode on MODAI

An earlier experiment used a clean copy of [the original target](https://github.com/WeAreTheArtMakers/modAI-local/tree/d78d4bb0e8e3c7d256fc80fdd179bd144235393b). The prompt asked Gemma to find and fix one reproducible defect without changing tests, documentation or configuration. The first blind run and eight more guided runs yielded no verified patch.

| Selected run | Context | Seconds | Local tokens | Outcome |
| --- | ---: | ---: | ---: | --- |
| Initial blind review | 8,192 | 364.26 | 24,176 | Incomplete responses, no patch |
| Blind review with revised timeouts | 8,192 | 577.82 | 58,235 | Reached the turn limit, no patch |
| Review with `--probe-inputs` | 8,192 | 118.84 | 16,077 | Input probes reproduced a color parser crash, no verified edit |
| Guided color repair | 4,096 | 142.08 | 9,401 | Regenerated tool response incomplete, no patch |

The unchanged target's 513 tests took 316.42 seconds in the second blind run. A 300-second limit would have interrupted a passing suite. The default pytest allowance is now 600 seconds, subject to the remaining run budget.

The probe exposed a `ValueError` for malformed channels such as `rgb(1..2,0,0)`. A separate check exposed mistakes in file targeting for dotted names and backup suffixes. Both fixes were made outside the Gemma runs. Independent checks went from 13/24 to 24/24 across the two areas. A passing suite on unchanged code alone could not demonstrate either repair.

## Recheck locally

From a trusted checkout with the project dependencies installed, run the deterministic cases first. The [cloud regression tests](../../tests/test_release.py) simulate OpenAI, Anthropic, Google and Groq responses at the HTTP boundary. For each provider, three advisors and one writer repaired a small cart fixture. The checks cover request serialization, token accounting, the resulting patch and the unchanged source checkout. They do not measure live service availability, model quality or billing.

```bash
python -m pytest -q tests/test_session_recovery.py tests/test_self_audit.py tests/test_release.py
env -u PYTEST_ADDOPTS python -m pytest -q
```

For a new live experiment, follow the [local audit guide](../../README.md#audit-a-python-repository-with-gemma). The fixed parser no longer reproduces the original failure. Inspect new findings individually and review the patch before applying it.

**Türkçe özet** · Gemma, çözümü açıkça verilen üç denemenin ikisinde kesilen çağrıları yeniden üretip testleri geçirdi. Aynı düzenleme iki kez kesildiğinde dosya korunarak oturum incelemeye bırakıldı. Serbest depo taramasında modelin tek başına doğruladığı bir yama çıkmadı. Uzun işlerde her adım için önce hatayı gösteren küçük bir test, teslimden önce temiz kopyada tam test paketi kullanın.
