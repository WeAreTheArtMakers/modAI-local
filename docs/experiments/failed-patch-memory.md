# MODAI 6.16 · A second attempt with evidence

The question was whether a small writer would propose a different correction after a specific test failure. We used a 16 GB M1 Pro with a 2,048-token context, local inference and an extracted MODAI project. The writer was told where to edit. The original Git checkout stayed unchanged throughout.

## Controlled comparison

Qwen2.5 Coder 1.5B Instruct Q4_K_M ran through llama.cpp. After prompt development in a separate checkout, we ran the same task three times on one clean project, starting with an empty failure table. The first run sets up the second. Timings are individual observations with no cloud tokens.

| Run | Model calls | Tokens | Seconds | Outcome |
| --- | ---: | ---: | ---: | --- |
| First proposal | 1 | 167 | 6.929 | 13/14 tests passed, rollback |
| Same project with evidence | 2 | 330 | 9.248 | One blocked proposal, corrected guard, 14/14 on clean replay |
| Project memory disabled | 1 | 167 | 5.184 | The same boolean failed again in the focused check, rollback |

The first guard used Python's `isinstance`, which accepts booleans as integers. The retry prompt used the current candidate's syntax to suggest checking the exact type. The writer produced `type(wins) is not int or wins <= 0`. The 9.248 seconds include 1.604 seconds of independent delivery verification. The extra generation cost time. This small, guided case measures a specific recovery path and provides no estimate of general repair rates or overnight reliability.

[Download the fixture, prompt and candidate patches](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.16.0/patch-memory-replay.zip) · [Run outcomes including the separate Strata trial](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.16.0/results.json)

## When a candidate can be declined

- The feature runs in local, isolated, write-enabled Auto Mode with project commands trusted and a project archive. Use `--long-memory` explicitly. The new SQLite table stores two digests and a timestamp. Existing session logging is unchanged.
- The key binds the project archive, privacy profile, Git tree, protected inputs, interpreter, machine architecture and exact resulting bytes and modes of one to eight tracked Python files. A changed candidate or different tree has its own key. A failed combination does not disqualify individual files. Model identity is deliberately excluded.
- A failing pytest or pytest_impact run needs a protected test identifier, a failure summary, exit code 1, intact tests and assertion evidence or a supported exception in an edited file. The result must still match the candidate after testing. Timeouts, interrupted runs and missing dependencies alone provide no such evidence.
- Explicit single-block insertions can be checked before the write. One alternative may be requested. An invalid, incomplete or identical retry stops without writing. For other edits, the comparison happens in the isolated checkout before normal test execution. A hit reports failure, never success. Different candidates must go through verification.
- Up to 512 records remain per project and profile. Only records from the last 24 hours count. Run `modai --memory-trace "path/to/file.py"` to see the project-wide `failed_patches.active` count. A missing or locked cache cannot grant a pass. Untracked inputs or custom pytest selection can disable matching.
- Tests can be flaky and external dependencies can change without a Git change. To force a fresh evaluation, use `MODAI_TEST_LEARNING=0` or run with `--no-project-memory`. The latter also disables other project archive features.

## Strata on the internal SSD

The [Compact v3 and PLE-Q4 artifacts](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata/tree/7075570aadec5c33168c9295521d032bc2b83c48) come from a separate download. The [Strata Metal route](https://github.com/Niko1221/Strata/blob/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2/docs/QWEN4_35B.md) converts the Compact file to GGUF. Allow extra space for conversion and the native pack. The two input files alone total about 26.8 GB. MODAI connects to a loaded Strata text model at loopback port 8080. It leaves server installation and lifecycle to the user.

Use `modai --strata-models` to confirm the exact ID. For compact offline edits with thinking disabled, the adapter requests `reasoning_effort=none` and respects the server's output limit. A successful download, conversion or model listing by itself does not count as a successful repair. See the [release notes](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.16.0) for the measured outcome.
