# MODAI 6.5.0 · Staged local repair

15 December 2026 · Developer pilot · 16 GB M1 Pro · [Machine-readable results](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.5.0/staged-repair.json)

## What the model had to do

We introduced two regressions into a disposable copy of [MODAI 6.4](https://github.com/WeAreTheArtMakers/modAI-local/tree/fc41bf592fe5a4fec6abc037efe38511839c5225). The first incorrectly counted an unsuccessful run as verified. The second broke Unicode word matching. The task named both functions in reverse dependency order and gave the requirements. Each writer had to supply its own edit. This measures guided repair on real source files. It does not measure independent discovery of unknown bugs.

The fixture starts with **three failed and seven passed tests**. It contains three added checks, including one that combines both functions, and the seven original distribution tests. Only the fixture limits pytest discovery. The product regression suite runs separately. The fixture tree is `66ce5224a05d1774231dd0d434b3ea82c1beabd2`.

### Reproduce on a trusted Mac

Start in a full checkout with Python dependencies installed. Create a new directory for each trial. Use a local model you already have. Set `GGUF` to the absolute path of a compatible file. The example uses one CPU writer and one delivery worker to reduce contention.

```bash
python scripts/staged_fixture.py /tmp/modai-65-demo
cd /tmp/modai-65-demo
python -m pytest -q
# Expect three failures before starting MODAI.
MODAI_LLAMA_GPU_LAYERS=0 MODAI_DELIVERY_WORKERS=1 modai \
  --auto-mode --staged --allow-write --trust-project-commands \
  --no-internet --low-memory --local-first --mode solo --resume-automatically \
  --num-ctx 4096 --model-max-output 256 --model-timeout 125 --cycles 2 \
  --max-hours 0.15 --gguf "$GGUF" \
  "Fix modai/core/continuity.py:words so that token matching uses Unicode case folding rather than uppercase. Keep the original regular expression and result type.
Fix modai/core/project_history.py:verified so success requires BOTH completed status and PASS verification."
```

For the MLX trial, replace `--gguf "$GGUF"` with `--model lmstudio:google/gemma-4-e2b`. The local LM Studio server must be reachable. The lab used the CLI entry point with private run directories, fresh settings, an eight-turn cap and English output. The harness had no cloud access, external research, transfer example, custom probe inputs or supplied patch.

## Coding trials

| Initial trial | Seconds | Local tokens | Outcome |
| --- | ---: | ---: | --- |
| Qwen2.5-Coder 1.5B Q4_K_M, first prompt | 40.851 | 748 | One step retained, no patch |
| Qwen2.5-Coder 1.5B Q4_K_M, revised prompt | 44.797 | 424 | 10/10 on clean delivery |
| Gemma 4 E2B MLX 8-bit, LM Studio | 119.854 | 0 | Resource pause |
| Gemma 4 E2B MLX 8-bit, second session | 88.993 | 0 | Resource pause |

See the [release record](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.5.0) for final replay trials, including the smaller Gemma build, and the product regression results.

Wall time starts at the CLI entry point and includes loading and automatic retries. It excludes the separate preflight wait for stable resources, model download and project preparation. Each pinned writer ran alone. These are individual observations under varying load. They are insufficient for a general speed or quality ranking.

**Earlier attempts.** Qwen initially repaired the dependency, then proposed `lower()` for the Unicode change. The example containing Straße failed. A second rejected answer left the earlier repair in the isolated checkout without a deliverable patch. After including observed assertions and narrowing text edits to a method selection, Qwen passed 10/10 fixture checks in a clean copy in 44.797 seconds, including 2.782 seconds for delivery. This intermediate run reported 424 local tokens. The final implementation also generates replay checks.

**Where the limits are.** LM Studio used the installed 8-bit MLX variant. Two separate sessions including automatic retries ended in resource pauses after 119.854 and 88.993 seconds, with zero reported tokens and no patch. The first saw active swap during generation and the second during loading. These pauses do not measure model accuracy. The smaller [Google QAT model](https://huggingface.co/google/gemma-4-E2B-it-qat-q4_0-gguf/tree/675cff42a74c774d6cb76f76d8eacb49b48c9b93) runs through llama.cpp. Its file digest is in the result attachment. Model files are excluded from the release.

## How acceptance works

1. MODAI orders explicit targets by local imports and rejects cyclic requests. One top-level function per file, a short unique single-line return statement and a protected pytest witness are required. Discovery examines up to eight candidate nodes per target. A skipped test, collection error or missing call does not establish the initial failure.
2. The model sees the relevant function, short assertion examples and bounded project context. MODAI accepts structured data for a return expression or a text method. It rejects truncated replies and checks the edit scope before trial. The pilot does not execute tests written by a model.
3. Each candidate runs in a fresh Git copy with previously accepted bytes. The checker observes calls to the selected definition. For simple direct calls with literal positional arguments, it derives equality or truth checks and replays them in reverse order after pytest teardown. These extra cases reuse the test expectations. They do not establish correctness on unseen inputs. Use deterministic, side-effect-free functions.
4. Two rejected proposals pause the stage. A pending receipt spans the edit and checkpoint writes. On resume, the base commit, checkout, accepted file hashes and observed tests are checked again. A changed checkout stops work. The full configured suite and clean delivery remain mandatory before patch export.
5. A Git copy only isolates repository changes. Tests, imports and proposed Python run as the current user. Use a trusted repository in an environment appropriate for executing generated code.

## Resource-aware routing

`--auto-model` considers only eligible calibration profiles for the hardware comparison. A writer ranks ahead of a guided-only candidate. Within that role, risk signals include a tight estimated memory margin, at least two matching recent pressure events in the last 24 relevant project sessions, and large calibration swap growth when free memory is low. The memory margin is a heuristic based on size and a macOS pressure estimate. Actual admission and in-flight controls still apply. Selection uses prior task performance within a risk tier. Explicit choices stay pinned. Interrupted sessions contribute pressure evidence separately from completed delivery evidence. Tests use controlled telemetry. The pinned coding trials do not benchmark automatic selection.

## Neural Memory Engine

The lab counted 10,000,770 tokens **across three independent synthetic archives** with the installed Gemma tokenizer, excluding special tokens and transcript framing. Repository metadata supplied module names. The benchmark never executed Requests or Click code and used no private transcripts. A shared key had different values in each archive. It wrote older revisions out of order, left newer drafts unverified, interrupted an append, reopened SQLite, completed the append and tested a same-revision conflict followed by demotion.

| Git tree source | Tokens | Correct first result | Stale or draft hits | Median ms | p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| [MODAI 6.4](https://github.com/WeAreTheArtMakers/modAI-local/tree/fc41bf592fe5a4fec6abc037efe38511839c5225) | 3,333,633 | 101/101 | 0 | 0.373 | 0.619 |
| [Requests 2.32.5](https://github.com/psf/requests/tree/b25c87d7cb8d6a18a37fa12442b5f883f9e41741) | 3,333,633 | 30/30 | 0 | 0.367 | 0.624 |
| [Click 8.2.1](https://github.com/pallets/click/tree/fd183b2ced1cb5857784fe7fb22f4982f671f098) | 3,333,504 | 54/54 | 0 | 0.373 | 0.531 |

Exact revision lookups for a matching file now skip the full-text ranking pass. Queries without matching anchors retain full-text fallback. Timings cover a single local window lookup after reopening, with a 512-byte budget. They exclude indexing and inference. This experiment does not establish semantic recall on arbitrary prompts, a larger context window or unattended overnight reliability.

To repeat from the 6.5 repository, set `TOKENIZER` to a local Gemma tokenizer JSON file, install the optional Python package `tokenizers` and point the three arguments at local Git clones checked out at the commits above. Only Git tree names and commit IDs are read.

```bash
python scripts/benchmark_lifetime.py --tokenizer "$TOKENIZER" \
  --repos "$MODAI_64" "$REQUESTS" "$CLICK"
```
