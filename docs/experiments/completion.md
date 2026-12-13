# Verified completion on a 16 GiB M1 Pro

13 December 2026 · [Recorded results](completion.json) · [Earlier baseline](autonomous.md) · [Commands](../../README.md#overnight-coding-with-a-small-model)

LM Studio served google/gemma-4-e2b locally with a 4,096-token context and a single managed model slot. Total tokens sum separate requests. The model never received the whole project history at once. Test timings include competing host processes. RSS samples and system swap do not measure peak model memory.

## Cart repair and checkpoint replay

Two previous background runs produced correct edits but stalled at 34,366 and 36,076 local tokens. Running the new recovery routine against their stored checkpoints produced two separate review patches in 4.66 and 4.45 seconds. Both passed replay and Git applicability checks. The original statuses and source trees were preserved. A scripted transport failure after a write exercises automatic recovery through the CLI.

A new background run of the cart fault used explicit completion. The original function returned the sum of only the first item. The tests included an empty list and a discount. Six frozen acceptance cases, pytest and protected test integrity ran twice after the repair. The job finished in 62.281 seconds using 5,170 local tokens. The peak recorded prompt estimate was 2,683 tokens. The exported diff applied to a fresh clone, passed pytest and returned the expected sums for two further inputs. This is one measured repair. It cannot establish a general speedup.

## One project, four linked tasks

The [fixture](../../scripts/linked_project.py) creates one small Git repository with four bugs. Each dependent job gets the cumulative patch and earlier acceptance contracts. Each step here had six target cases. All four steps finished and used zero cloud tokens.

| Target | Earlier contracts rechecked | Task seconds | Local tokens |
| --- | ---: | ---: | ---: |
| Sum with discounts | 0 | 52.273 | 5,216 |
| Absolute difference | 1 | 60.102 | 5,670 |
| Reverse a list | 2 | 59.719 | 5,645 |
| Order-preserving deduplication | 3 | 98.140 | 5,941 |
| Total | | 270.234 | 22,472 |

The final cumulative diff applied to a clean clone. All four tests passed. Hidden assertions combined the functions and checked that the original list survived unchanged. The source repository stayed clean. Times sum the individual harness runs, excluding queue setup and final external replay. The functions are deliberately small and the target behavior is supplied. The experiment checks continuity across jobs, not multi-month reliability.

Run from the MODAI checkout using a new output directory with LM Studio running and the model already downloaded.

    .venv/bin/python scripts/linked_project.py --output memory/validation/chain-new

## Previously observed upstream faults

The cases were selected because a previous experiment had found a passing edit for each. They are a regression sample. The [earlier ten-case result](autonomous.md) gives wider context. Only the selected upstream tests ran. Docker limited each test container to one CPU and 1 GiB with networking disabled. LM Studio ran separately on the host. The runner traced the failing tests, generated alternatives and asked Gemma to rank candidates. No source line was supplied to the model ahead of tracing. Passing candidates had to pass again in a fresh container.

| Case | First attempts | Rejections skipped on retry | Retry attempts | First / retry seconds |
| --- | ---: | ---: | ---: | ---: |
| youtube-dl-12 | 3 | 2 | 2 | 105.01 / 45.79 |
| luigi-18 | 4 | 3 | 2 | 97.69 / 21.25 |
| luigi-25 | 2 | 1 | 2 | 47.82 / 16.96 |

Both rounds passed all three selected cases. The first used 2,306 model tokens and 250.52 seconds, the second 2,254 and 84.00 seconds. The retry skipped all six rejected digests. New edits could still raise similar exceptions. Caching and machine load varied, so this does not isolate the effect of memory on time.

One intervening launch stopped before inference when Docker interleaved a SyntaxWarning with a JSON trace at the 32 KiB boundary. Capturing the streams separately fixed parsing. A regression test writes a warning in the middle of a long record. The retry retained the first round's failure database. Another regression test exposed a missing skip record with a one-trial budget. Previously rejected single edits are now recorded before ranking and counting new trials. Pairs remain eligible.

To reproduce, prepare the [offline controls](replay.md) and run this command twice against the same output directory. Save the first report separately before the retry updates it.

    .venv/bin/python scripts/autonomous_lab.py --dataset memory/validation/BugsInPy \
      --controls memory/validation/lab-100 --output memory/validation/replay-new \
      --only youtube-dl-12 luigi-18 luigi-25

## Advisors and provider checks

In the first two-advisor job each local response exhausted its 320-token output limit. No complete advice reached the writer. The job stopped after 42.746 seconds without modifying the project. The revised LM Studio path requests a single structured sentence with room for 768 output tokens. It drops incomplete advice and allows the local writer to continue. Both advisors finished using a combined 175 input and output tokens. The roles ran sequentially in the same model slot. The new background job finished in **119.862 seconds** using **5,546 local tokens** including advice. It passed two rounds, clean patch application, pytest and both hidden inputs. Host load varied. On this small task the single-writer run consumed fewer tokens.

The parallel worker test uses a synchronization barrier. Three cloud advisors and a cloud writer were also exercised through simulated HTTP replies. Tests covered OpenAI, Anthropic, Google and Groq payloads, refusing partial actions, credential redaction, explicit consent, token accounting and budget pause and resume. An early Anthropic fixture omitted the text block type. Correcting that fixture preserved strict parsing. No paid request or physical high-memory server was used.

## Committed snapshot check

The first CI run exposed two failures in the isolated mutation lab. The lab reads committed files using Git, so the first local run still exercised the previous revision. The new decision matcher imported a module missing from the lab copy. The snapshot now includes the concept matcher when present at the requested revision. Replaying the same tests against the new commit and the previous baseline checks compatibility.

## Duration and boundaries

The tested repairs finished well within 30 minutes. An eight-hour minimum would add no verification to these cases. A longer ceiling can accommodate a queue or a slow build. The [earlier eight-hour soak](soak-8h.json) included idle intervals. This experiment did not run one uninterrupted eight-hour task or demonstrate a native million-token context. A patch still requires review against requirements missing from the tests.
