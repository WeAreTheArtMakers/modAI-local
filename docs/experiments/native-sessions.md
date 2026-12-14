# Verified selection, recovery and native CLI sessions

15 December 2026 · Apple M1 Pro · 16 GiB · Python 3.12.11 · [Recorded measurements](native-sessions.json)

## Two scopes for the local repair

The [full repository experiment](project-experience.md) started at 3ab6008 with a failing regression for a missing failure reason. Qwen passed 966 tests. Gemma produced the same patch but three recovery tests failed in a particular order. A repeat with automatic selection exceeded the full pytest budget. A later Gemma attempt paused before generation when the LM Studio load reached its 120-second limit. None of those incomplete or failed deliveries earned a verified win.

After the import fix, we ran the five checks at the end of the [original procedure](project-experience.md#reproduction) in the order that triggered the failure. All five passed in 8.85 seconds on macOS. The [3bc6e46 Linux regression run](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49412103469) passed 992 tests in 395.74 seconds.

For a lightweight follow-up we used a separate Git project containing the original MODAI handoff module and its security helper. It had the same missing-reason regression, a thermal-pressure case and a completed-delivery case. The baseline had one failure and two passes. All three attempts used Auto Mode, a 4,096-token context, one local model at a time, one pytest worker and the same task as the full experiment. The prompt identified the missing field and expected behavior. No file path, line number or probe inputs were supplied. These are repeat measurements of one known defect.

| Writer | Total | Clean replay | Tokens | Clean checks |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5-Coder 1.5B Q4_K_M via llama.cpp CPU | 10.174 s | 1.165 s | 338 | 3/3 |
| Gemma 4 E2B MLX 8-bit via LM Studio | 27.037 s | 1.164 s | 339 | 3/3 |
| Auto Mode selected Qwen | 9.697 s | 1.154 s | 338 | 3/3 |

All three patch digests matched. Each writer had one verified success when the third run began. Both had a smoothed score of 0.666667. Time excluding delivery broke the tie at 9.009 s versus 25.873 s. The preview and the actual run both selected Qwen with `selection=verified_experience`. A repeat of the same writer, base and patch adds no extra win. This is too little evidence for a general ranking.

## Mac load and saved candidates

The new Auto Mode guard pauses on macOS when both one- and five-minute loads exceed twice the logical CPU count, or when the one-minute load exceeds four times that count. These are scheduling heuristics. They do not diagnose or prevent OS crashes. The guard runs before the initial checkout, during adaptive inference checks and before starting clean delivery. A pinned candidate keeps its original fingerprint. Resume delivery when the machine is ready.

```bash
modai --recover-delivery RUN_ID --trust-project-commands
```

The regression simulates pressure after the candidate is pinned. It checks that no patch is exported, the record stays byte-identical during a blocked recovery, and recovery later verifies the same digest in a clean checkout without another model call.

## Native account checks

Two local runs of the [fixed benchmark](../../scripts/benchmark_cloud.py) used the official signed-in Codex and Claude Code clients. We repeated it after adding login checks and excluding environment API keys. The clients received only the fixed two-function task from MODAI. Neither the repository nor its session records were attached. The table shows the second run. Both attempts are in the measurement file.

| CLI and requested model | Identity reported by CLI | Request | Function tests | Restricted builtins | Extra invalid time inputs |
| --- | --- | ---: | ---: | ---: | ---: |
| Codex · gpt-6.3-astra | Unconfirmed | 8.040 s | 38/38 | 38/38 | 0/3 |
| Claude Code · claude-opus-5-5 | Confirmed | 7.758 s | 38/38 | 38/38 | 3/3 |

The extra cases supply `None`, `"60"` and `[]` for a numeric time budget. They are reported separately. The CLI result checks native sign-in and small-task behavior. It does not establish entitlement to a specific API model, available quota, billing, or end-to-end repository repair through a subscription. No client session is copied to the API writer. The CLI benchmark does not contribute project history.

See [Codex authentication](https://developers.openai.com/codex/auth/), [Claude Code authentication](https://code.claude.com/docs/en/authentication) and [Anthropic credential use](https://code.claude.com/docs/en/legal-and-compliance).
