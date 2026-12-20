# MODAI 6.19 · Can a 16 GiB Mac finish a local repair from SSD?

[Run data](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.19.0/results.json) · [Reproduction fixture](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.19.0/patch-memory-replay.zip) · [Build the separate Metal lab](../../scripts/compact/README.md)

**Auto Mode completed a directed Python repair with local handoff in 263.288 s.** Qwen4 35B passed readiness and generated 51 tokens before the paging guard cancelled the request. No partial output was applied. Qwen2.5 Coder 1.5B took over after three healthy samples. Repair memory blocked a repeated failure and reconstructed the verified guard. A clean delivery run passed all 14 tests in 1.876 s. A standalone 35B repair remains unverified.

## Reproduction

An Apple M1 Pro with 16 GiB unified memory ran Auto Mode on the internal SSD while other applications stayed open. We used Qwen4-35B-A3B Compact v3 with Q4 PLE, Strata 0.2.35 control, and an experimental Metal build from 1503ce9. Only one slot was active. The optional local writer was Qwen2.5 Coder 1.5B Instruct Q4_K_M through llama.cpp. No cloud model, network research or external probes were used.

The fixture extracts part of MODAI v6.14.0, restores a count-validation bug, and adds tests. The resulting Git tree is `a45fd99f598e3b6cfbd242bca6e7b80f7a6f1332`. Initially 8 of 14 tests passed. The task specifies the file, function, insertion line and behavior. This is a controlled editing exercise on historical source. It cannot measure general bug discovery. Each attempt used an isolated Git checkout. The working project was left unchanged.

Use the fixture instructions in a disposable Git directory and a Python environment with the project dependencies. Start the separately built lab on an unused loopback port. Never allow project commands in untrusted repositories. Replace the local fallback path or omit that option to require the large model throughout.

```bash
export MODAI_STRATA_PORT=18089
modai --workspace "$PWD" --auto-mode --mode solo --no-internet --allow-write \
  --trust-project-commands --no-visual-review --long-memory --cycles 2 \
  --max-hours 0.25 --model-timeout 420 --num-ctx 2048 --low-memory \
  --fallback-model "llamacpp:/absolute/path/to/writer.gguf" \
  --model strata:qwen4-35b-a3b-compact \
  "Edit only modai/models/experience.py. In per_delivery(costs, wins) insert before line 49 a guard returning {} unless wins is a strictly positive integer. Reject booleans, floats, strings and None."
```

## Observations

The default port was busy. We left the listener running and moved to 18089. The table follows the order in results.json. Times exclude server startup. Early attempts were development iterations with different builds and host load.

| Run | Observation | End result |
| --- | --- | --- |
| 1–3 | Swap guard at 6,204, 1,188 and 6,712 pages/s | Paused before editing |
| 4 | Readiness stopped after 73.465 s. The small writer first allowed a boolean through its integer check. | Rollback, correction, 14/14 in 93.748 s |
| 5 | Server unavailable during generation | Handoff, verified reconstruction, 14/14 in 38.485 s |
| 6–8 | Swap guard at 5,388, 11,604 and 12,284 pages/s | Handoffs passed in 23.858 and 20.250 s. Run 7 paused. |
| 9–10 | Dense streaming. The first prompt completed in run 9. Paging interrupted both attempts. | Paused before editing |
| 11 | Auto selection found six pressure events with three verified handoffs and chose the small writer immediately. | Reconstructed a previously verified guard and passed 14/14 in 9.280 s, including 1.85 s for clean delivery |
| 12 | Readiness passed. The in-call guard recorded 4,752 swap-out pages/s at 204.655 s into the coding call. | Handoff, blocked duplicate, verified reconstruction, 14/14 in 263.288 s |

The automatic choice used the same exercise and prior outcomes. No independent cold-start speed ratio can be inferred. Paused attempts count as incomplete. The first failed patch, the accepted small-model patch and test inputs are available in the fixture archive.

## What the SSD did

The 26-token readiness request used 25 prefill rows in 22.199 s and two decode steps. Readiness completed in 41.008 s including resource checks. The next request had 170 input tokens. With a fresh 192-row target, the lab processed 169 prefill rows in one 41.860 s pass. The previous 64-row limit would require three passes. No same-load time comparison was made. The last input token starts the decode loop.

The 169-row pass requested 7,815,675,904 expert bytes and 2,003,210,752 dense bytes. Expert cache hits avoided 72,024,064 additional bytes. Staging used 457,179,136 bytes for experts, 128 MiB for dense segments (largest observed segment 92,460,032 bytes), and 8.5 MiB for the tiled output projection. Each full decode step still read a 540,344,320-byte output matrix. These are logical reads and scratch allocations. The mapped GGUF, PLE, KV state, OS and Metal buffers consume additional resources.

Run 12 completed 55 chunks, including two prefill passes, two readiness decode steps and 51 task decode steps. Those task steps took 156.344 s in the Metal window, about 0.33 steps/s. Across all completed chunks the engine requested 29,477,978,112 expert bytes, 110,412,783,104 dense bytes and 28,638,248,960 output bytes. The expert cache avoided 3,471,376,384 bytes (10.5% of expert demand). Dense reads dominate this configuration. The independent supervisor observed up to 16,114,977,341 bytes of system-wide swap in use. The 167 recorded local task tokens in the run record cover the completed small writer call. Interrupted outputs are counted separately above.

The lab waited for seven quiet samples before sending the last request. The supervisor sampled roughly every two seconds. It could stop its own process group on a thermal alarm, free memory below 12% or two successive alarms. The in-call guard sampled independently. A single interval can miss a paging burst, and swap on this Mac includes unrelated applications. Do not rely on the experiment for unattended operation.

## When the project can influence a decision

Use the same CLI with `MOD_AGENT_MODEL=strata:qwen4-35b-a3b-compact` in the environment and replace the explicit `--model` pair with `--auto-model`. Add `--explain-model` to inspect the decision without starting a repair. A matching pressure history can choose only the configured local GGUF, subject to resource checks. Evidence is bounded to the last 32 eligible workspace entries within 24 hours. The task category, language, named file set, hardware, context and port must match. Substantially more free memory, a recent comparable primary success, a changed writer file or missing verification prevents reuse. Explicit model selection and disabled project memory bypass this shortcut.

Neural Memory Engine v6 stores a short-lived validation hint for a single file or up to four Python files connected by direct absolute imports. Promotion requires a matching isolated patch, independent tests and test integrity. Recall checks the tracked tree except top-level README.md and CHANGELOG.md, the protected test snapshot, environment, request family and contradictory failures. The bounded table holds up to 512 fingerprints for 24 hours. Its advice comes from fixed text about bounds, types or missing keys. It cannot apply a patch. The separate existing exact-repair path still requires a fresh proposal and verification. Multi-file behavior was covered by regression tests. The model exercise used a single file.
