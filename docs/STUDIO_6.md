# MODAI Studio 6.0

Run `modai studio` in the project to see recent sessions. The default link stays on your Mac. Code sharing, editing and job execution require separate permission.

## Workspace on the Mac

```bash
modai studio --studio-run --trust-project-commands --studio-apply
```

Use **Workspace → Find models** to query configured local engines and scan for GGUF files. Verify that the selected endpoint and model are local. **Remember** stores a project decision. **Add to queue** records a task for the current Git HEAD. Review the first task and confirm **Run next task**. The worker handles one pending item at a time, in an isolated copy with Auto Mode, a 4,096-token context, no MODAI cloud permission and a one-hour budget. A pending item from the phone is never started by the pairing server. A worker already authorized from a separate terminal may pick it up. Existing interrupted jobs require CLI review. Check `modai --queue` for the full queue.

Use `--studio-memory` alone to display and save decisions without granting worker permissions. Use `--studio-apply` alone for comparison and optional local application. Only apply patches from projects and session data you trust. Studio verifies the saved evidence and the displayed patch hash again, checks HEAD and a clean working tree including untracked files, and runs Git’s application check. A successful action writes the reviewed changes without staging or committing. Inspect `git diff` afterwards. Avoid concurrent editors or other writers during application.

## Continuous resource protection

The local Auto Mode scheduler watches generation calls and managed llama.cpp startup. The per-call time limit is capped by the remaining task budget. On macOS, the guard samples available resource telemetry every few seconds. It pauses on critical heat, low free memory, sustained CPU queueing, or high swap-out activity. Two consecutive readings of at least 512 pages per second or one reading of at least 4,096 trigger a stop even if the free-memory estimate looks healthy. These are conservative thresholds for active paging. Previously allocated swap alone is insufficient.

A guard stop discards the response, interrupts the owned llama.cpp process or the request connection to a local HTTP backend, and preserves the session. A shared server may finish processing after a disconnect. Prior successful edits remain in the isolated checkout. Existing bounded cooldown rules can retry pressure stops. Inspect `modai --inspect-run RUN_ID` before a manual resume. Cloud writers keep their existing permission and billing rules. The guard does not pause arbitrary test subprocesses. Resource observations are best effort and cannot guarantee prevention of a system shutdown.

## From a stopped task to a decision

Open `modai studio` in the original project directory. Use the private link printed by the terminal. Select a session, read **Delivery evidence**, then review the suggested terminal command. Studio never executes that suggestion. Pause and resume remain cooperative controls for a live process.

| Observation | What to do |
| --- | --- |
| Tests scanned, e.g. 200/810 | Inspect the saved discovery progress. No passing-test count is implied. |
| Cloud response uncertain | Check the provider's request history and billing before another attempt. |
| Interrupted delivery or recorded pytest timeout | Inspect the checkout. If you trust the project commands, recovery can validate the candidate and attempt a fresh replay without inference. Its normal eligibility checks can refuse the attempt. |
| Failed checks | Inspect the failures before asking for a new edit. |
| No edit recorded | A write-enabled attempt failed the change check with no changed files and zero recorded tool calls. Check model compatibility before trying a smaller task. |
| Verified patch | Review the exported patch. Run a fresh verification if required. |
| No verified patch | Check the recorded scope. A completed session can be read-only or lack a qualifying replay. |

The green result requires a stopped, completed isolated run, passing recorded checks, matching run and delivery base commits, a passing test integrity check and a matching SHA-256 of the exported patch. Recorded failures, timeouts and unresolved cloud responses take precedence. Where applicable the saved evidence must include pytest, acceptance, a reproduced review case and approval of the matching patch by the cloud reviewer. Missing or inconsistent evidence cannot promote the patch.

The display describes the saved run. It does not recheck the current Git HEAD or prove that the tests cover every requirement. Treat local session records as trusted input from your own installation. File hashes check consistency, not authorship.

## Compare a verified patch

Run `modai studio --studio-diff` in the original project folder. Choose a **Verified patch**, then **Show verified diff**. Switch between **Changes**, **Before** and **After**. The view shows changed hunks and nearby lines. The comparison alone leaves your files unchanged. Neither the overview nor the exported report includes the code.

Only open the link on a trusted device. Everyone with this link can request eligible saved diffs in the project. Studio checks the recorded SHA-256 again and refuses binary, oversized (over 128 KiB), nonstandard or sensitive patches. Some filenames, renames and quoted paths require review on the Mac. Secret detection is best effort. Keep code sharing off for sensitive projects.

## Private phone control

Use a trusted Wi-Fi network and a TLS certificate with the Mac’s private IPv4 address in its subject alternative names. The phone must already trust its issuer. Keep the private key on the Mac. Do not ignore a browser certificate warning or forward the port to the internet. MODAI does not change system trust settings.

Store the files outside the project at `~/.modai/studio/cert.pem` and `~/.modai/studio/key.pem` or pass `--panel-cert` and `--panel-key`. The first command auto-detects en0 or en1 on macOS. If detection selects the wrong network, specify `--panel-host`. The second example requests additional phone access. Substitute your actual private IP address.

```bash
modai remote
modai remote --panel-host 192.168.1.20 --device-minutes 30 --studio-tasks --studio-diff
```

1. Open the private loopback link printed by the terminal on the Mac. Never share this link. Scan the **terminal QR** on your phone. A fresh QR is also available in **Pair phone** in Studio.
2. Compare the phone’s six digits with the pending device in Studio. Click **Approve** only for the matching phone. Reject unexpected requests. A new QR replaces the unused invitation. Invitations and pending confirmations each expire after two minutes.
3. The phone can monitor, pause and resume. `--studio-tasks` adds queue and guidance access. `--studio-diff` permits eligible code previews. Only the Mac console can change project decisions, start a worker, approve devices and apply changes. For these Mac controls, add `--studio-run --trust-project-commands --studio-apply` to the remote command in a trusted project.
4. Select **Revoke** on the Mac to deny future requests. Access expires after 60 minutes by default, adjustable from 5 to 480 minutes. Up to eight pending and active devices share one Studio process. Reloading the phone page requires a new pairing. Credentials live in memory. Closing Studio revokes all access, but does not stop an already started worker, remove queued instructions or erase information a phone already received.

The pairing QR contains a one-use invitation in the fragment. It never contains the Mac's private link. QR generation uses Segno locally. The automated test uses two browser contexts and a temporary TLS listener. Check phone trust, camera scanning and connectivity on your network before unattended use.

## Legacy direct LAN link

Leave the Mac awake and Studio running. By default `modai studio` binds to loopback. For a phone on the same trusted private network, use the Mac's private IPv4 address and a certificate valid for that IP and trusted by the phone. Replace these example values. Keep the private key on the Mac outside the project.

```bash
modai studio --panel-host 192.168.1.20 --panel-cert "$HOME/certs/studio.pem" \
  --panel-key "$HOME/certs/studio-key.pem" --studio-tasks
```

This older mode skips the approval step. Anyone who has the bearer link has its permissions until the server closes. Prefer the QR flow. Open the full private link including the fragment on your phone. Never publish it or forward the port. Stop on a certificate warning. There is no hosted relay. Closing Studio with Ctrl+C revokes that link. It does not cancel a worker or remove queued tasks.

- All Studio links allow monitoring and cooperative pause and resume at the next model turn. The clock keeps running. Active tests and inference finish their current step first.
- With `--studio-tasks`, select a live offline, isolated local Auto Mode run. Choose **Pause**, wait for **Paused**, select **Paused session**, type guidance and press **Send & resume**. This only submits guidance to the coding agent. A cloud writer or cloud grant cannot receive it.
- **Add to queue** saves a new task at the current Git HEAD. Use the project root with a committed revision. The link does not authorize direct shell commands or change permissions. A task can influence model edits and test execution, so treat the link as sensitive. Use only trusted projects.
- Optional `--studio-diff` is independent of task input. Omit both flags for monitoring and pause/resume only.

Review `modai --queue` on the Mac. To run the first unfinished job or wait for one for up to 15 minutes, start one worker in another terminal in the same folder. Choose your own local model. Waiting counts toward the overall hour. The worker exits after one job. Any earlier unfinished job takes priority.

```bash
modai --queue
modai --queue-run 1 --queue-wait 15 --auto-mode --no-internet \
  --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 4096 \
  --allow-write --trust-project-commands --max-hours 1
```

Offline settings restrict MODAI services. Project commands still run on your Mac and can have side effects. A Git copy is not an operating system sandbox. Review the queue again if HEAD changes or the phone loses its connection.

## Take a report to a review

Use **Preview Markdown report** and **Save report**, or substitute the timestamped session ID from the project in this command.

```bash
modai --studio-report RUN_ID
```

The command reads a single session in the selected workspace. It does not require write access, a model, project command permissions or an internet connection. Use shell redirection to save a copy in a location of your choice. The dashboard lists the latest matching sessions among the 80 most recent records, plus active sessions. Use the exact ID to inspect an older run.

- The report contains fixed result labels, writer category, recorded call and token counts, discovery progress, test outcomes, patch match status and timing. Missing observations remain unknown. The clean replay percentage is only computed for a positive elapsed time with a replay inside that time. Pytest is part of replay time, so do not add them.
- A local writer may use separately authorized cloud assistance. A zero token count is not a network audit. The harness offline setting cannot prevent arbitrary project tests from using the network.
- The private dashboard can show the model name and filtered filenames. The exported report omits those fields, prompts, transcripts, code, commands, paths, project and run identifiers. Review even the remaining measurements before sharing. Add approved hardware, model, reproduction steps, baseline and limitations separately.
- Session records and exportable patch checks are each capped at 2,000,000 bytes. A larger patch remains available for manual review but cannot receive the green Studio result. The CLI exits successfully if it produced the report, including when the underlying run failed.

## Evidence from previous work

Three saved local Gemma 4 E2B runs targeting the [historical repository](https://github.com/WeAreTheArtMakers/modAI-local/tree/81ecf4c583d903b10037db646a1f8cc85b56d0ab) were read using the preview. No new model inference was performed for this comparison.

| Previous run | Observation | Studio result |
| --- | --- | --- |
| 5.9.0, 4,096 context | 810 tests passed, 259.903 s replay out of 304.985 s total, digest matched | Verified patch, 85.2% replay |
| 5.9.0, 4,096 context | 809 passed and one failed | Checks failed |
| 5.10.0, 4,096 context | 200 of 810 scanned, zero recorded model calls | Paused |

These are separate records, not a model success rate. The [5.10 experiment](experiments/dependency-memory-5100.md) describes the discovery interruption. The [5.5 experiment](experiments/continuity-550.md) documents an earlier interrupted delivery and clean replay.

## Historical synthetic run before 6.0

On 14 December 2026 a small Python plugin index had one passing control and one failure. A missing manifest raised a KeyError instead of allowing later plugins to load. In a separate temporary copy a manual reference change made both tests pass. That edit was not given to the model.

Auto Mode ran with local Qwen2.5 Coder 1.5B Instruct Q4_K_M, llama.cpp on CPU, a 4,096-token context and no cloud access. It recorded three model calls, 7,615 local tokens, zero tool calls and 346.318 seconds. The full regression suite ran concurrently, so this is not an isolated speed benchmark. No files changed and the test remained red. No patch entered clean delivery. Both Git working trees remained clean.

This result motivated **No edit recorded**. It requires explicit zero tool calls, at least one model call, a failed change check, write permission, no changes and no delivery. A missing tool count is not evidence of zero calls. Before a live repair demo, test the selected model on a small editing task on the target machine.
