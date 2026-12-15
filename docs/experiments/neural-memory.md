# MODAI 6.1 · What a project remembers

Measurements on 15 December 2026, Apple M1 Pro, 16 GiB unified memory. The host was also running other work. These are individual observations, with no claim of a device or model ranking.

## Where recall helps

A new writer can inspect the project's previous run evidence without copying every past message into its prompt. Look up the same subject from the same project directory with `modai --memory-trace "cart"`. The result includes the source run, byte offset in its session log, a redacted excerpt and the retrieval method. Keep traces private.

The **Neural Memory Engine** is a local indexing and retrieval layer. It does not train a network. Explicit version records such as `cart@2 timeout 30` are keyed by case-sensitive subject and field. The highest revision wins unless it has different values. Exact duplicate pages are suppressed. Ordinary passages use full-text ranking. The writer gets up to four excerpts subject to prompt space, while the existing optional semantic search uses a separately configured model. A passing run provides provenance. An excerpt can still contain mistakes.

The project and privacy profile determine the archive. The first migration preserves the previous archive's verification flags. For newly completed isolated local runs, transcript promotion requires matching workspace, passing test evidence, clean replay and the recorded patch digest. The default trace omits incomplete sessions. The separate diagnostic `--recall` can show them. User notes, decision rules, manual history, active-session recovery and transcript search have different scopes.

## Reproducible index test

From a source checkout run `python -m scripts.benchmark_recall --count 100000`. The fixture writes 100,000 short versioned messages, 100 later revisions and 100 unverified competing revisions in another session. It then makes 100 exact identifier queries.

| Measurement | Result |
| --- | ---: |
| First migration, after ingest | 13,150.02 ms |
| Reopen maintenance on the unchanged index | 3.93 ms |
| Incremental sync of 100 verified revisions | 380.11 ms |
| Median / p95 retrieval | 2.643 / 8.037 ms |
| Correct first result | 100 / 100 |
| Queries returning an unverified session | 0 / 100 |
| SQLite file | 24,915,968 bytes |

Warm maintenance and migration perform different work. These numbers do not measure generation, end-to-end speedup, semantic reasoning or memory across a billion tokens. The next useful test would measure contradictory decisions across branches and real code renames, with irrelevant and stale retrieval reported separately.

## Cart repair and resource protection

The starter exercise has a discount bug in `prices.py`, two unchanged pytest checks and six sum cases. Local runs used the managed 6.0.0 release, a 4,096-token context, low memory mode and one delivery worker. These measurements motivated the 6.1 changes.

| Local attempt | Time | Observation |
| --- | ---: | --- |
| Qwen2.5-Coder 1.5B Q4_K_M, llama.cpp CPU, saved session | 51.82 s | Paused during generation at 9,796 swap-out pages/s |
| Same session after three quieter samples | 9.17 s | Paused at 14,864 pages/s |
| Gemma 4 E2B, LM Studio | 8.93 s | Paused before loading, 1/5 minute load averages 30.3 / 23.4 on 10 CPUs |

No verified local patch in those attempts. No Gemma inference time can be inferred from a preflight pause. A quiet interval alone did not ensure enough sustained capacity. Version 6.1 samples active paging before the first adaptive local Auto Mode load even when memory appears plentiful. It also prints a project-specific continuation command for a paused starter demo. Existing in-flight protection stays enabled.

### Native client comparison

Run `python -m scripts.benchmark_cart --allow-cloud` only if you agree to send the fixed sample to both signed-in clients. The script uses an empty working directory and accepts only a single exact Python syntax tree. It renders the accepted tree canonically, builds a patch locally, applies it to a second fresh fixture and checks it there. This is a constrained function response test, separate from Auto Mode and API-key cloud writing.

| Client and requested model | Response | Total including setup and tests | Local checks |
| --- | ---: | ---: | --- |
| Codex / gpt-6.3-astra | 6.480 s | 18.334 s | 2 pytest + 6 acceptance |
| Claude / claude-opus-5-5 | 67.745 s | 142.449 s | 2 pytest + 6 acceptance |

Claude reported the matching model. Codex returned no independently confirmed model ID. Background load affected fixture creation and verification. Direct API keys were unavailable. CLI subscriptions do not authorize the API writer.

In the separate fixed two-function test (`python -m scripts.benchmark_cloud --allow-cloud --transport cli`), both passed 38/38 checks. Request times were 10.094 s for Codex and 36.119 s for Claude. Outside the specified contract, three additional invalid time inputs were handled by Claude and none by Codex. These probes do not affect the 38-case score.

## Choosing a workflow

[Claude Code](https://code.claude.com/docs/en/memory) documents project instructions and auto memory. [Codex](https://developers.openai.com/codex/memories/) supports local client memories and [repository guidance](https://developers.openai.com/codex/guides/agents-md/). [OpenCode](https://opencode.ai/docs/instructions/) also reads project instructions and [offers compaction controls](https://opencode.ai/docs/config/). Memory alone is a weak reason to switch.

Consider MODAI when you want to bring your own local writer, work inside a small native context, inspect which project evidence was retrieved and review a separately replayed patch before applying it. Try the [phone walkthrough](https://wearetheartmakers.github.io/modAI-local/#mobile) for LAN monitoring. It uses the actual panel with simulated data and a non-pairing QR. A trusted certificate and an awake Mac are required for your own phone.
