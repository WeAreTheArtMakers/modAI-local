# MODAI 6.44 · Direct expert writes

[Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.44.0) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.44.0/results.json) · [6.43 experiment](journal643.md)

DeepSeek Coder V2 Lite now generates a token in about 0.28 s instead of 0.95 s on the same 16 GiB M1 Pro, with the same amount of data read from the SSD. Complete tasks take about half as long. The generated programs are identical.

| Task, two runs per worker | 6.42 worker | 6.44 worker |
| --- | ---: | ---: |
| toolz, elapsed | 56.7 and 58.7 s | 33.4 and 28.7 s |
| more-itertools, elapsed | 95.1 and 93.0 s | 45.8 and 41.6 s |
| Time per generated token | 0.93 to 1.15 s | 0.27 to 0.31 s |
| Worker reads, toolz | 44.0 and 44.1 GB | 45.5 and 44.2 GB |
| Worker reads, more-itertools | 56.1 and 55.3 GB | 53.3 and 54.3 GB |
| Delivered | 4/4 | 4/4 |

All eight runs used the 6.44 client, a cached calibration, fresh inference and the same GGUF, context, 128 MiB expert cache, commits and contracts. Each project produced one patch digest across all its runs. toolz passed 197 project tests with one skipped and more-itertools passed 785. Elapsed time includes tests and about 7.5 s of waiting for a quiet window. Nothing was pushed to the upstream projects.

Three other runs are not in the table. The first toolz run with the new worker also calibrated the model and passed in 48.1 s with 58.9 GB read. Two later toolz runs, one per worker, were rejected for the reason described [below](#repaired-answers-no-longer-count-as-failures).

**Do not compare these times with the 6.43 report.** There the same tasks took over 350 s because other applications kept the Mac under heavy load. The load average is now 5 to 6. The control runs with the older worker show how much comes from the code.

## Where the time went

A stack sample of the 6.42 worker during generation showed about 56% of its main thread in one Metal call. For every expert read, the worker copied the data into a temporary Metal buffer and then asked the GPU to copy it into the expert bank. On Apple silicon the bank is already in memory that the CPU can address, so both steps were unnecessary.

The reader threads now place each completed read directly in the bank. SSD reads, routing, quantization and the experts used per token do not change.

| Same 6.44 binary, 18-token prompt, 16 greedy tokens | Transfer | Direct |
| --- | ---: | ---: |
| Runs | 3 | 3 |
| Time for 16 tokens, median (range) | 14.2 s (13.8 to 15.6) | 4.1 s (4.0 to 5.2) |
| CPU time, median | 8.7 s | 2.8 s |
| Peak memory footprint, median | 295 MB | 255 MB |
| Reads, median | 10.9 GB | 10.2 GB |

All outputs were identical. An earlier build gave the same picture in nine more runs. Eight reader threads were not faster than four, so four remain the default. Prompt evaluation did not become faster. It takes another route through the memory-mapped file.

## When a direct write is allowed

Writing into memory that the GPU is reading would corrupt an answer. Apple requires CPU and GPU access to [shared memory](https://developer.apple.com/documentation/metal/mtlstoragemode/shared) to be ordered by the application. A direct write therefore needs all of the following:

- The scheduler callback has just waited for all GPU work of the backend. The next command buffer is committed only after every read has completed.
- The bank is in a shared Metal buffer. Private and mapped buffers keep the transfer.
- The read succeeded. A failed read falls back to the memory-mapped file.

During review we found that a second caller of the same upload function does not wait for the GPU. Our first build would have allowed direct writes there. None of our outputs differed, but the final worker keeps the transfer on that path. All results in the tables above come from the corrected worker.

## Repaired answers no longer count as failures

MODAI can fix a missing standard import in a generated program locally. Until now the original answer was still recorded as a failure, even when the repaired program was delivered. The next run then received a longer prompt with failure hints. For toolz that prompt led to two rejected answers with the older and the newer worker alike. An answer is now recorded only if its repair also fails. The toolz runs in the first table include two repeats that pass with this change. Older entries of this kind expire after seven days.

## What still limits speed

Each generated token still needs 0.74 to 0.87 GB from the SSD. We replayed two recorded traces to see what could reduce that:

| Expert cache | Hit rate with LRU | Best possible with perfect foresight |
| ---: | ---: | ---: |
| 128 MiB | 0% | 9 to 10% |
| 1 GiB | 9 to 17% | 38 to 41% |
| 2 GiB | 26 to 29% | 55 to 56% |
| 4 GiB | 46 to 50% | 72 to 73% |

At 128 MiB no replacement policy can save more than about a tenth of the reads. A larger cache helps only if the Mac has free memory. Checking several guessed tokens in one pass would share reads between them. In these traces a block of eight needs at least five or six accepted guesses to break even.

## Reproduce

Extract `predictive-ssd-kit.zip` and run `bash scripts/predictive/build.sh`. The build creates a separate 6.44 worker and keeps older ones. MODAI selects it automatically. Then use the [6.42 command](dependencies642.md#reproduce-on-an-apple-silicon-mac). Check `metal.server.native_worker` and `metal.server.direct_bank_requested` in `state.json`. To repeat the control, set `MODAI_LLAMA_SERVER` to the older `llama-server`.

This is one model on one Mac. Counters are samples of `proc_pid_rusage` for the worker process, not device totals or a measure of SSD wear. The model still needs RAM for shared weights, active experts and attention state.
