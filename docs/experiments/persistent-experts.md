# MODAI 6.18 · A local repair under memory pressure

A **Qwen2.5 Coder 1.5B** fallback delivered a verified guard in one Auto Mode session on a 16 GiB M1 Pro. **Qwen4 35B did not deliver code.** Its most complete attempt reached the end of the coding prompt prefill before the resource guard interrupted generation. A successful readiness reply alone cannot establish sustainable inference.

[Raw measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.18.0/results.json) · [Fixture, tests and patches](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.18.0/patch-memory-replay.zip) · [Build the Metal experiment](../../scripts/compact/README.md)

## What was measured

- Apple M1 Pro, 16 GiB unified memory, internal SSD. Local traffic only. Other applications stayed open. Hardware pressure varied. An independent supervisor could stop only the disposable Strata process group on sustained alarms.
- Qwen4-35B-A3B Compact v3 with Q4 PLE, Strata 0.2.35 control package and a separate patched Metal engine. One slot, 2,048 tokens, two cache slots per layer. Fallback was Qwen2.5 Coder 1.5B Instruct Q4_K_M through llama.cpp. The original project stayed untouched.
- Historical MODAI v6.14.0 extract with an intentionally regressed Python function and a stricter input contract. Git tree `a45fd99f598e3b6cfbd242bca6e7b80f7a6f1332`. Tests cover positive integer counts, empty history, nonpositive counts, booleans, strings, floats and missing values. The prompt identified the file, function and insertion line. This measures directed editing and verification. It does not measure open-ended bug discovery.

Run the setup from the fixture archive in a disposable directory. Start the lab server as documented above and select an authorized local GGUF. Run only in a project whose test commands you trust.

```bash
modai --workspace "$PWD" --auto-mode --mode solo --no-internet --allow-write \
  --trust-project-commands --no-visual-review --long-memory --cycles 2 \
  --max-hours 0.25 --model-timeout 300 --num-ctx 2048 --low-memory \
  --fallback-model "llamacpp:$WRITER" --model strata:qwen4-35b-a3b-compact \
  "Edit only modai/models/experience.py. In per_delivery(costs, wins) insert before line 49 a guard returning {} unless wins is a strictly positive integer. Reject booleans, floats, strings and None."
```

## Five real Strata starts during development

| Trial | Readiness | Result |
| --- | --- | --- |
| 1 | Paused after 19.056 s | 6,548 swap-out pages/s. The first handoff implementation mistook the empty verification record for completed work. |
| 2 | Paused after 14.371 s | The independent supervisor stopped the server. The shared chat transport reported an LM Studio error. The diagnostic now identifies the Strata service. |
| 3 | Paused after 25.123 s | 9,128 pages/s. The switch expected a wall-clock expiry that ordinary Auto Mode did not set. Both normal and resumable runs now respect their actual deadlines. |
| 4 | Passed in 60.130 s | 26 input tokens, 2 output tokens including stop. The 170-token coding request paused at 4,240 pages/s after 67.219 s. The small writer took over, failed on `True` and rolled back. A separate small-model retry delivered 14/14 in 8.379 s. |
| 5 | Paused after 34.688 s | The guard saw 14,680 pages/s during the readiness call. After three quiet samples, the small writer took over in a fresh project. It rolled back one failed insertion, blocked its recurrence and produced the corrected condition within the same run. |

In trial 5 the full Auto Mode run took **53.706 s** excluding server startup. The fallback used 487 local task tokens across three calls. An incomplete readiness reply is excluded from that count. Clean delivery reran **14/14** tests in 1.605 s. Cloud task tokens were zero. The resulting change uses `type(wins) is not int or wins <= 0`. The original failing version used `isinstance`, which accepts Python booleans. These trials used evolving code and varying host load. They cannot estimate a completion rate.

## Persistent Expert Cache

The lab reuses spare space in the 457,179,136-byte Metal staging allocation, with small CPU tables for identifiers and decaying frequencies. The cache lives for one immutable window. It survives token and request boundaries and ends at unload. No separate copy of expert weights is written to disk. All routed experts are evaluated. The regular macOS installer talks to a server and does not replace its engine.

| Trial 4, completed chunks only | Reads | Hits | Bytes requested | Bytes avoided |
| --- | ---: | ---: | ---: | ---: |
| Cold readiness prefill | 2,722 | 0 | 3,425,075,200 | 0 |
| Two readiness decode steps | 539 | 101 | 698,990,592 | 166,608,896 |
| Coding prefill, 169 rows | 12,462 | 229 | 15,577,612,288 | 374,226,944 |
| Total | 15,723 | 330 | 19,701,678,080 | 540,835,840 |

Recorded avoided bytes were **19.25%** for two short decode steps and **2.67%** over all completed chunks. These are logical bytes at the expert reader, calculated from the selected row sizes. They exclude partial work, dense weights, PLE, paging and filesystem effects. There was no paired throughput benchmark or numerical parity certification. The heavy prefill still dominates I/O. Use the smaller writer for daily coding on a busy 16 GiB Mac.

## Neural Memory Engine v5

A separate 1.5B-only series used another fresh project. Two initial attempts failed in 5.407 and 6.093 s. The third passed 14/14 in 8.152 s. After renaming the helper to `unit_cost(values, count)`, the new task received one structural hint. The model produced a fresh proposal and clean verification passed **14/14 in 8.244 s** with 313 local task tokens. The hint did not replay code or treat a new candidate as an exact failed patch.

The v5 table stores digests for a narrow Python integer guard. It compares the function before and after a proposed guard, normalizes simple argument names and direct calls, checks protected test syntax and binds the other tracked Git entries. A confirmed delivery must match the expected predicate transformation. Changing a tracked dependency, protected assertion, guard result or function body prevents reuse. Expiry, contradictory test evidence and disabled learning also suppress guidance. The 24-hour retention and 512-failure bound still apply. See `modai --memory-trace "count"` for verified links and patterns.

## When the task pauses

An explicit offline GGUF fallback is optional. The switch is limited to solo, isolated, low-memory Auto Mode before any completed edit, with trusted tests and a clean Git copy. MODAI requires three quiet samples with thermal telemetry, sufficient headroom and fewer than 64 swap-out pages/s. It accepts a single file up to 4 GiB and caps the new writer at 2,048 tokens. A missing writer, unknown telemetry, deadline, unsafe session state or continuing pressure keeps the run paused. The optional second cycle requires a successful rollback and recorded protected pytest failure. A saved session can be resumed with `modai --resume RUN_ID`. No uninterrupted overnight guarantee follows from this short test.
