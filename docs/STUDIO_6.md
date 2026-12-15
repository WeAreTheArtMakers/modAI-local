# MODAI Studio 6.0 development preview

The 5.11.0 package includes this preview. Studio 6.0 is still in development. The Python CLI and Studio share a read-only projection of a saved session.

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

Run `modai studio --studio-diff` in the original project folder. Choose a **Verified patch**, then **Show verified diff**. Switch between **Changes**, **Before** and **After**. The view shows changed hunks and nearby lines. It never applies a patch. Neither the overview nor the exported report includes the code.

Only open the link on a trusted device. Everyone with this link can request eligible saved diffs in the project. Studio checks the recorded SHA-256 again and refuses binary, oversized (over 128 KiB), nonstandard or sensitive patches. Some filenames, renames and quoted paths require review on the Mac. Secret detection is best effort. Keep code sharing off for sensitive projects.

## Private phone control

Leave the Mac awake and Studio running. By default `modai studio` binds to loopback. For a phone on the same trusted private network, use the Mac's private IPv4 address and a certificate valid for that IP and trusted by the phone. Replace these example values. Keep the private key on the Mac outside the project.

```bash
modai studio --panel-host 192.168.1.20 --panel-cert "$HOME/certs/studio.pem" \
  --panel-key "$HOME/certs/studio-key.pem" --studio-tasks
```

Open the full private link including the fragment on your phone. Never publish it or forward the port. Stop on a certificate warning. There is no hosted relay. Closing Studio with Ctrl+C revokes that link. It does not cancel a worker or remove queued tasks.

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

## First synthetic run using the preview

On 14 December 2026 a small Python plugin index had one passing control and one failure. A missing manifest raised a KeyError instead of allowing later plugins to load. In a separate temporary copy a manual reference change made both tests pass. That edit was not given to the model.

Auto Mode ran with local Qwen2.5 Coder 1.5B Instruct Q4_K_M, llama.cpp on CPU, a 4,096-token context and no cloud access. It recorded three model calls, 7,615 local tokens, zero tool calls and 346.318 seconds. The full regression suite ran concurrently, so this is not an isolated speed benchmark. No files changed and the test remained red. No patch entered clean delivery. Both Git working trees remained clean.

This result motivated **No edit recorded**. It requires explicit zero tool calls, at least one model call, a failed change check, write permission, no changes and no delivery. A missing tool count is not evidence of zero calls. Before a live repair demo, test the selected model on a small editing task on the target machine.

## Road to 6.0

Keep the Python orchestration, CLI and existing session schema. Separate model time, queue delay, resource pressure and verification work before considering runtime changes.

1. **Evidence and handoff, this preview.** Exercise terminal and Studio against the same records. Verify that a modified patch, another workspace and a pending cloud request cannot turn into a successful delivery. Test the report on narrow and wide screens.
2. **Recovery on a clean Mac.** Use one controlled Python failure with a known baseline. Interrupt discovery, generation and replay separately. Require unchanged protected tests, no duplicate paid requests and no lost verified patch. Measure peak memory and full replay time on a 16 GiB machine.
3. **Local and optional cloud review.** Retest an offline local task, then a separately approved capped cloud review. Show the permission boundary and the projected budget before any transfer. Reconcile uncertain requests manually. Compare final checks with serial verification before using parallel workers by default.
4. **Release gate.** Test an upgrade from 5.10, previous sessions, English and Turkish onboarding, installer rollback and the complete suite. Publish coverage and known failures before tagging a stable 6.0.

Run the focused checks with `python -m pytest -q tests/test_panel.py tests/test_studio_evidence.py`. The browser test uses a local authenticated panel and temporary synthetic sessions.
