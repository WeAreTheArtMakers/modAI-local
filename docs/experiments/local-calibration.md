# Measuring local coding on a 16 GiB M1 Pro

13 December 2026 · Apple M1 Pro · macOS arm64 · Python 3.12.11 · llama.cpp build 10964 · LM Studio 0.4.31+1 · Ollama 0.40.22

All three runtimes used the same [Qwen2.5-Coder-1.5B-Instruct Q4_K_M GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/tree/f86cb2c1fa58255f8052cc32aeede1b7482d4361). The 1,117,320,768-byte file matched the publisher's SHA-256. LM Studio and llama.cpp read a shared file. Ollama imported it as a local model. Calibration does not install any weights. All runs were sequential, with one local writer and zero cloud tokens.

[Measurement record](local-calibration.json) · [Regression tests](../../tests/test_local_calibration.py)

## How the comparison works

```bash
modai --calibrate --calibration-contexts 4096,8192 --calibration-layers auto,0
```

The two short tasks fix an invoice total and a signed distance. Each generated expression must pass six boundary cases and two additional cases withheld from the retry prompt. A bounded arithmetic interpreter checks answers without executing generated programs. At most one retry is allowed for each task. The default context is 4,096. The explicit comparison above adds 8,192 and a four-thread CPU run for llama.cpp.

| Engine | Context | GPU layers | Passed | Retries | Seconds | Peak backend RSS (MiB) | Swap growth (MiB) |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| llama.cpp | 4,096 | auto | 2/2 | 1 | 4.685 | 1445 | 164 |
| llama.cpp | 4,096 | 0 | 2/2 | 1 | 11.685 | 1961 | 0 |
| llama.cpp | 8,192 | auto | 2/2 | 1 | 4.765 | 1500 | 15 |
| llama.cpp | 8,192 | 0 | 2/2 | 1 | 10.181 | 2149 | 238 |
| LM Studio | 4,096 | managed | 2/2 | 1 | 4.702 | 1615 | 33 |
| LM Studio | 8,192 | managed | 2/2 | 1 | 5.994 | 1648 | 493 |
| Ollama | 4,096 | managed | 2/2 | 1 | 5.537 | 1433 | 0 |
| Ollama | 8,192 | managed | 2/2 | 1 | 4.925 | 1522 | 192 |

The recommended profile for this batch was **LM Studio with 4,096 tokens**. A separate request that caps context at 4,096 only considers profiles within that limit.

Times include model setup, validation, sampling and release. Both tasks share one loaded model per configuration. The probes are short and do not fill the requested context window. macOS memory pressure is a system indicator. The sampled RSS is an aggregate across detected local backend processes, including any idle services. Swap growth is the peak increase in system allocation relative to the starting sample. Neither reading isolates model memory. Placement, cache state, other applications and engine templates can change the results. Each setting was measured once per batch. For example, the 4,096-token CPU time changed from 37.789 s to 11.685 s across the two batches.

An early retry dropped the original instruction. A later retry showed a one-list function an extra, confusing level of list nesting. A follow-up LM Studio diagnostic reproduced a wrong expression that took the absolute value of discounts. MODAI rejected it. The revised retry shows actual function calls and keeps the task. For the invoice it limits the second choice to five expressions, including common list operations. The model still selects an expression and must pass every test. The distance task has no such menu. This is a constrained repair benchmark. The JSON includes the earlier comparison as well as the final run.

## Auto Mode in Git projects

| Writer | Invoice | Model calls | Historical parser | Model calls |
| --- | --- | ---: | --- | ---: |
| llama.cpp | PASS in 10.21 s | 2 | PASS in 7.3 s | 1 |
| LM Studio | PASS in 17.73 s | 2 | PASS in 8.34 s | 1 |
| Ollama | PASS in 11.12 s | 2 | PASS in 7.21 s | 1 |
| Automatic (LM Studio) | PASS in 11.35 s | 2 | Not run | — |

The runs below use a clean source repository, a disposable Git checkout for editing and a separate delivery replay. The original repository must remain clean, and the exported patch must pass `git apply --check`. Times include the CLI and verification. The JSON includes patch hashes, model calls and the time spent on delivery.

### Invoice regression

The starter function returned `sum(items[:1])`. The two project tests expected the total of `[5, -2]` to equal 3 and an empty invoice to total 0. Six additional acceptance inputs were frozen before editing. Set up the [cart fixture](gguf-delivery.md#reproduce-the-guided-trial) through the initial commit, then use this prompt without a supplied replacement. Pick a model from `modai --list-models` or replace `--model "$ID"` with `--auto-model`.

```bash
MODAI_HARNESS_MAX_TURNS=8 modai --model "$ID" --auto-mode --low-memory \
  --num-ctx 4096 --cycles 1 --mode solo --allow-write --trust-project-commands \
  --model-timeout 90 --model-max-output 256 --acceptance prices.py:total \
  --oracle sum --finish-on-pass --language en \
  'Fix prices.py total. Include all items, including negative discounts. Preserve the tests and API. Inspect the function and make the smallest edit you need. The harness runs tests.'
```

The initial llama.cpp trial copied an edit into chat as a JSON code block three times. A separate search recovered the patch in a 29.13 s run. For eligible one-line numeric functions, MODAI can now request an expression with a small schema and check it against the frozen contract. Only a validated expression can become a regular edit through this path. The normal gates still run twice before independent delivery.

### A real MODAI parser regression

The test repository contained the original `modai/quality/calibration.py` and the four assertions from `test_contrast_measurements` at [bc55176](https://github.com/WeAreTheArtMakers/modAI-local/commit/bc55176f2a0525a3f7373092ce966bb64c2281f9). This is a focused extraction of one historical bug. The later regression tests were kept out of the writer's checkout.

From the MODAI repository, prepare a disposable project and set `ID` to an installed model identifier.

```bash
DEMO=$(mktemp -d)
mkdir -p "$DEMO/modai/quality"
git show bc55176:modai/quality/calibration.py > "$DEMO/modai/quality/calibration.py"
echo 'from modai.quality.calibration import contrast_ratio' > "$DEMO/test_phase.py"
git show bc55176:tests/test_phase_refactor.py | sed -n '89,93p' >> "$DEMO/test_phase.py"
cd "$DEMO"
git init -q
git add modai/quality/calibration.py test_phase.py
git -c user.name=Fixture -c user.email=test@example.org commit -qm parser
MODAI_HARNESS_MAX_TURNS=8 modai --model "$ID" --auto-mode --low-memory \
  --num-ctx 4096 --cycles 1 --mode solo --allow-write --trust-project-commands \
  --model-timeout 90 --model-max-output 256 --probe-inputs --language en \
  'Inspect the color parser. Fix any reproducible numeric conversion crash by returning None for malformed input while preserving valid results. Keep the tests unchanged.'
```

All three initial free-form attempts failed verification. One made valid colors return `None`. Another caused valid inputs to raise an exception. Failed changes were rolled back. In the revised workflow the harness replays the exception, identifies the statement and asks the model to choose the exception and fallback. For a qualifying numeric assignment the harness builds a narrow guard only when the decision agrees with the observed `ValueError` and the hypothesized `None` contract. The original success path is preserved.

Each final parser patch passed 12 acceptance cases and independent delivery. A separate clean clone for each engine received the three [later regression cases](https://github.com/WeAreTheArtMakers/modAI-local/commit/6acb5a2976afdabd4cff666a45ef82da8a3e7776). Before applying the patch, three tests failed and one passed. After applying it, all four passed. The result measures model-assisted repair with a constrained action. It gives limited evidence about unrestricted coding, other languages or overnight stability.

## Live reference and offline reuse

In a separate parser checkout, we replaced `--low-memory` with `--research --internet` and selected `--auto-model`. The local topic matcher associated “numeric conversion” with the Python [float reference](https://docs.python.org/3/library/functions.html#float). A preliminary trial had selected irrelevant text from the same page. The revised collector scopes the excerpt to the function anchor. The final run took 12.20 seconds and 450 local tokens. The patch digest matched the earlier parser patch. After clean delivery, a second command with `--research-only --no-internet` returned the same digest for the excerpt from this project's cache. This checks the reference path and cache policy. It does not measure a causal improvement in coding accuracy.

The collector retrieved documentation or package metadata from 37 catalog URLs in 28 topics during manual checks. The Pydantic address needed a canonical URL update. NumPy responded on a second check after a timeout. These are point-in-time reachability observations. A release index may contain only a heading. Review the selected sources before relying on them.

## Auto Mode under pressure

The original [Gemma 4 E4B trial](gguf-delivery.md) paused under active swapping. In two controlled CLI checks we injected resource readings on the Mac with a 4,096-token cap and three continuation cycles available. At 9% free memory and at 18% with 99 swap-out pages per second, Auto Mode paused before model startup in 0.62 s and 0.67 s respectively. Both preserved the session and source, with zero model starts, zero generated tokens and no patch. These are simulated pressure signals. The live runs used actual system readings. The test did not exhaust the Mac's physical memory or rerun the original large model under sustained pressure.
