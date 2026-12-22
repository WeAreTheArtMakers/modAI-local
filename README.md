# MODAI — Local Coding & Agent Harness

[![Sponsor MODAI on GitHub](site/sponsor.svg)](https://github.com/sponsors/WeAreTheArtMakers)

```text
███╗   ███╗ ██████╗ ██████╗  █████╗ ██╗
████╗ ████║██╔═══██╗██╔══██╗██╔══██╗██║
██╔████╔██║██║   ██║██║  ██║███████║██║
██║╚██╔╝██║██║   ██║██║  ██║██╔══██║██║
██║ ╚═╝ ██║╚██████╔╝██████╔╝██║  ██║██║
╚═╝     ╚═╝ ╚═════╝ ╚═════╝ ╚═╝  ╚═╝╚═╝
              LOCAL CODING & AGENT HARNESS
```

**One prompt. One persistent coder. An orchestra only when the work earns it.**

MODAI turns a local GGUF via llama.cpp, an Ollama model or an LM Studio model into a practical coding harness that inspects the real project, edits files atomically, runs deterministic quality gates, repairs current failures in the same session, and resumes from an append-only transcript. It is designed for Apple Silicon laptops, stays local by default, and keeps the older multi-agent orchestra behind an explicit compatibility mode.

**[Watch the MODAI story on YouTube (6:10)](https://www.youtube.com/watch?v=yj7Tk1TapjE)** · English narration with English and Turkish subtitles.

[![Watch the MODAI story (6:10)](https://img.youtube.com/vi/yj7Tk1TapjE/maxresdefault.jpg)](https://www.youtube.com/watch?v=yj7Tk1TapjE)

Follow MODAI’s first 93 days, from an idea on September 13 to v6.6. See why one persistent coder became the default and how MODAI checks a patch before delivery. Since the video, [v6.7 added verified project replay](docs/experiments/project-replay.md), [v6.8 a terminal conversation that continues](docs/experiments/conversation.md) and [v6.9 website design that a local model can continue](docs/experiments/design-intelligence.md).

[Install on macOS](#install-modai-on-macos) · [Latest release](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest) · [Türkçe kullanım](#gece-modu-ve-yerel-kodlama)

**Code Virtuoso** owns the edits. Adaptive Orchestra adds read-only research and review. You can also request up to four planning roles or explicitly authorize a cloud model to write code.

[Verified repairs and measurements](docs/experiments/completion.md) · [Multiple agents and cloud APIs](#optional-cloud-assistance)

[GitHub](https://github.com/WeAreTheArtMakers/modAI-local) · [We Are The Art Makers](https://wearetheartmakers.com) · [Architecture](docs/HARNESS_ARCHITECTURE.md) · [4.x migration](docs/MIGRATION_FROM_ORCHESTRATOR.md)

[**English homepage**](https://wearetheartmakers.github.io/modAI-local/) · [2:08 installation and coding guide](https://wearetheartmakers.github.io/modAI-local/#video) · [Türkçe site ve altyazılı video](https://wearetheartmakers.github.io/modAI-local/tr.html#video) · [Command builder](https://wearetheartmakers.github.io/modAI-local/#komut) · [Experiments](docs/experiments/README.md)

## MODAI 6.45 · One short command for SSD models

Running a model from the SSD used to need about 15 options. Now MODAI checks the setup, starts the task, shows live progress and continues after an interruption.

```bash
modai ssd            # what is ready, what is missing, and the next step
modai ssd setup      # build the Apple Silicon worker once, after you confirm
modai ssd new        # describe a program by answering a few questions
modai ssd run        # start the task described in task.json
modai ssd apply      # show the verified patch and apply it after you confirm
modai ssd resume     # continue the last paused task of this project
```

- **Faster prompts.** Later prompts in the same worker, such as a second attempt, are read about four times faster than with 6.44. An 18-token prompt takes about 2 s instead of 12 s or more. This needs the new worker. `modai ssd setup` builds it.
- **Project tests first.** MODAI tries the project tests in a clean copy before it loads the model. If they already fail, it names them and stops, so no weights are read for a task that cannot be delivered. Tests for the program that is about to be written may fail at this point.
- **Clear endings.** `modai ssd apply` checks that the patch is the verified one, shows it and asks before it changes your project. A failed one names the test. After Ctrl-C or memory pressure, `modai ssd resume` finds the run by itself.
- **Your consent stays explicit.** MODAI asks before it runs project tests or downloads build files. Scripts add `--trust-project-commands` or `--yes`.

`run` and `resume` use the same offline options as the [measured command](#modai-642--keep-verified-work-across-git-commits), which still works. The model is the last one that delivered, or your only SSD alias. Otherwise choose it with `--model @NAME`. [Details and limits](docs/experiments/ssd645.md)

## MODAI 6.44 · Faster answers from the SSD

[Download 6.44 for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.44.0) · [Method and limits](docs/experiments/direct644.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.44.0/results.json)

A 10.4 GB DeepSeek model now generates a token in about 0.28 s instead of 0.95 s on a 16 GiB M1 Pro with a 128 MiB expert cache. The optional worker writes weights from the SSD directly into the memory that the GPU uses. Two extra copies are gone.

| Same task, same Mac, two runs each | 6.42 worker | 6.44 worker |
| --- | ---: | ---: |
| toolz, complete delivery | 56.7 and 58.7 s | **33.4 and 28.7 s** |
| more-itertools, complete delivery | 95.1 and 93.0 s | **45.8 and 41.6 s** |

All eight runs passed the project tests and produced the same patch for each project. The amount read from the SSD did not change. This release also stops recording locally repaired answers as failures, which had led later runs to a worse prompt.

The speedup needs the 6.44 worker. Extract the [worker kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.44.0/predictive-ssd-kit.zip) and run `bash scripts/predictive/build.sh` once. The [command](#modai-642--keep-verified-work-across-git-commits) stays the same.

## MODAI 6.43 · Continue an interrupted model call

[Download 6.43 for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.43.0) · [Method and limits](docs/experiments/journal643.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.43.0/results.json)

When memory pressure stops a local DeepSeek job, MODAI can now continue the same answer from its last saved tokens. Prompts are also read in one pass over the weights instead of one token at a time.

Both DeepSeek tasks that 6.42 left unfinished are now delivered on the same 16 GiB M1 Pro. One was stopped by memory pressure after 33 generated tokens, resumed at token 33 in a new process and passed 197 project tests. The other passed 785 tests without interruption.

| Fresh delivery of the same two tasks | 6.41 | 6.42 | 6.43 |
| --- | ---: | ---: | ---: |
| Delivered | 2/2 | 0/2 | **2/2** |
| Worker reads after calibration | 276.87 GB | not comparable | **114.27 GB** |
| Two calibration prompts | 54.50 GB | 54.46 GB | **20.24 GB** |

These runs were **not faster overall**. The Mac was busier than during 6.41, and generated tokens still read about 0.87 GB each. The saving comes from prompts. The 6.43 answers were also 17 tokens shorter in total.

- **Persistent Prefill Checkpoints** save the attention state after each 128-token prompt block and every four generated tokens. `--resume RUN_ID` continues from there. A record only matches the same model, worker, commit, contract and prompt. It stays on your Mac for up to 24 hours and contains the prompt and partial code.
- **Swap-Aware Streaming** requests no new weight reads between windows while the Mac is swapping heavily. If the pressure lasts, MODAI stops the model and keeps the saved progress.
- **Inference Cost Predictor** prints a read forecast before generation and learns the rate per token from earlier runs. It does not start a call that clearly exceeds the remaining `--io-budget-gib`.

The [6.42 command](#modai-642--keep-verified-work-across-git-commits) and its optional worker stay the same. The model still needs RAM for shared weights, active experts and attention state.

## MODAI 6.42 · Keep verified work across Git commits

[Download 6.42 for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.42.0) · [Setup and benchmark method](docs/experiments/dependencies642.md) · [DeepSeek measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.42.0/results.json)

If a change is unrelated to a previously verified command-line program, MODAI can recheck the program on the new revision without starting the model. The first supported workflow is **offline Python argv contracts** in a clean Git repository. The original program must have passed independent delivery in the last seven days.

- **Dependency-Aware Inference Reuse** checks the Git ancestry, protected tests, changed paths and Python import graph. It compares individual function bodies for simple named imports from function-only modules. MODAI rebuilds and retests the patch on a clean copy.
- **Hierarchical Expert Cache** can keep recurring ranges of quantized weights in a small host cache when the lossless compression probe selects bypass. Four readers can use 12 MiB of staging and up to 4 MiB of host payload. The worker still needs RAM for model computation.
- **Adaptive Inference Economy** records process reads, model calls, tokens, elapsed time and passed tests. It can learn which request format works better in a given project. A reused delivery is counted separately. Two consecutive rejections can suggest reviewing the contract or model. No unrequested cloud fallback is enabled.

Build the [optional 6.42 Apple Silicon worker](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.42.0/predictive-ssd-kit.zip) with `bash scripts/predictive/build.sh` in the extracted kit. Pin your GGUF once with `modai storage pin "/path/to/model.gguf" --as deepseek-agent`. Run this command in a **trusted** project with a tracked [task.json and tests](docs/experiments/dependencies642.md#reproduce-on-an-apple-silicon-mac). It authorizes project test execution.

```bash
modai --auto-mode --cli-contract task.json --gguf @deepseek-agent \
  --metal --ssd --predictive-cache --expert-cache-mib auto --expert-trace \
  --io-budget-gib 256 --num-ctx 1024 --low-memory --allow-write \
  --trust-project-commands --no-internet --model-timeout 600 --cycles 2
modai --expert-history argv
```

In a disposable lab repository, leave the exported patch unapplied, commit an unrelated README edit and repeat the command. Inspect `verified_reuse.match`, `metal.starts` and the new delivery tests. Add `--fresh-inference` to force generation. The read budget is a sampled threshold per worker and can be exceeded between samples. See the [release report](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.42.0) for the 6.41 comparison, including the cost of interrupted work.

## MODAI 6.41 · Recheck a working program without loading the model again

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.41.0) · [Setup and experiment](docs/experiments/graph641.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/results.json) · [Example programs](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/deepseek-examples.zip)

For offline Python CLI contracts on Apple Silicon, **Verified Inference Reuse** can retrieve a program that passed independent delivery in the last seven days. The project, Git revision, task, tests, Python, local model and engine must match. A new checkout still has to pass acceptance, pytest and integrity checks before MODAI exports a patch. Changing the expert cache size alone no longer invalidates the program.

The optional [6.41 native worker](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/predictive-ssd-kit.zip) adds two policies. **Predictive Expert Graph** learns which experts tend to follow one another and uses that signal in cache eviction. **Adaptive Expert Compression** samples required reads and switches off when lossless compression saves too little. On the DeepSeek Agent Q4_K_M model, the sample saved about 2% with zlib. The worker bypassed compression.

Build the worker with `bash scripts/predictive/build.sh` from the kit root. Register your GGUF once with `modai storage pin "/path/to/model.gguf" --as deepseek-agent`. From a **trusted, clean Git project** with a tracked [task.json and tests](docs/experiments/graph641.md#try-the-workflow), run the following command twice. It authorizes execution of repository tests.

```bash
modai --auto-mode --cli-contract task.json --gguf @deepseek-agent \
  --metal --ssd --predictive-cache --expert-cache-mib auto --expert-trace \
  --io-budget-gib 256 --num-ctx 1024 --low-memory --allow-write \
  --trust-project-commands --no-internet --model-timeout 600 --cycles 2
```

Add `--fresh-inference` to measure a new generation. To disable project memory, remove `--expert-trace` and add `--no-project-memory`. A 256 GiB threshold is a sampled allowance for cumulative reads in one model process. It does not reserve disk space. The model still needs RAM for active weights and attention.

**Measured on a 16 GiB M1 Pro.** DeepSeek completed two small CLI features on local copies of toolz and more-itertools. Both passed on the first response. Repeating the tasks with automatic cache sizing produced identical patches in 4.23 and 15.25 seconds with no additional model calls. Completed generation calls read 271.90 GB combined, down from 340.25 GB in 6.40. Almost all the difference came from a shorter toolz answer. [See the pressure stop, the extra development calibration and the full comparison](docs/experiments/graph641.md#live-results-on-the-m1-pro).

## MODAI 6.40 · Control how much a local coding task reads

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.40.0) · [Reproduce the experiment](docs/experiments/io640.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/results.json) · [Türkçe](#640--disk-okumalarını-yönetme)

Measure reads per **verified delivery**. A smaller cache can save memory and still leave the drive doing more work. MODAI now reports the storage profile, sampled worker reads and pauses alongside acceptance checks. Two offline trials use pinned exports of `toolz` and `more-itertools` with independent library comparisons.

- **Adaptive I/O Governor** pauses the worker under sustained reads with swap pressure. An optional `--io-budget-gib` threshold includes startup, calibration and retries in that process. Sampling can overshoot. A manual resume starts a new budget.
- **Expert Locality Learning** keeps a rolling 16-pass history per expert and gives more weight to the last four passes. Replay compares the new policy with 6.39 using the same recorded routes.
- **Storage-Aware Inference** uses a short latency sample and available volume information to choose two, four or eight readers. The 6.40 worker avoids speculative file hints on slower media or tight expert budgets.

```bash
modai storage pin "/path/to/your/model.gguf" --as deepseek-agent
modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto
```

For a **trusted** Python project with a tracked [CLI contract](docs/experiments/io640.md), build the optional [6.40 native kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/predictive-ssd-kit.zip) first. Run from the project folder.

```bash
modai --auto-mode --cli-contract task.json --gguf @deepseek-agent \
  --metal --ssd --predictive-cache --expert-cache-mib auto --expert-trace \
  --io-budget-gib 256 --num-ctx 1024 --low-memory --allow-write \
  --trust-project-commands --no-internet --model-timeout 600
modai --expert-history argv
```

The two delivered programs passed 197 toolz tests (one version skip) and 785 more-itertools tests. One needed a JSON formatting repair and the other resumed after memory pressure. [Download the programs and run their 20 independent output checks](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/deepseek-examples.zip) with `python3 verify.py` in the extracted folder.

The threshold is a cumulative read count. It does not reserve 256 GiB of space. Expert traces are optional and private. The app and the native worker install separately. Model weights stay on the selected drive. Active weights and attention state still require RAM.

## MODAI 6.39 · Replay real expert routes on Apple Silicon

[Download the macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.39.0) · [Method and setup](docs/experiments/expert639.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/results.json) · [Türkçe](#639--ssd-ve-uzman-önbelleği)

Use a model in place, inspect its GGUF table of contents and check the estimated SSD profile before loading it. The index reader now skips unneeded tokenizer arrays using a 64 KiB window. The alias below is an example. Weights are a separate download.

```bash
modai storage pin "/path/to/deepseek-coder-v2-lite-agent-Q4_K_M.gguf" --as deepseek-agent
modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto
```

For a trusted offline Python CLI project, build the optional [6.39 worker](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/predictive-ssd-kit.zip) and create the [sample project](docs/experiments/expert639.md). From the project folder run

```bash
modai --auto-mode --cli-contract distinct.json --gguf @deepseek-agent \
  --metal --ssd --predictive-cache --expert-trace --expert-cache-mib auto \
  --num-ctx 1024 --low-memory --allow-write --trust-project-commands --no-internet
modai --replay-experts RUN_ID
modai --expert-history argv
```

- **Expert Trace Replay** checks the worker’s per-batch hits before comparing 6.38, 6.39 and alternate slot counts. It runs without loading model weights. Replace `RUN_ID` with the printed ID. Traces are opt-in, local and potentially sensitive.
- **Adaptive Cache Budget** adjusts the next worker’s budget when you select `auto`. It can back off after pressure or increase by one step within the measured host limit. If two tokens would overflow the expert banks, the predictive worker processes one at a time. The small DeepSeek worker also halves the read staging allocation to 32 MiB per device at 128 or 256 MiB cache settings.
- **Neural Memory Engine** compares local outcomes for the same project and task family. It verifies patch digests and delivery checks, tracks rejected attempts and pressure pauses, and recommends a profile only after repeated success. Explicit model, context and cache choices take precedence.

SSD offload still needs RAM. The 10.37 GB Agent Q4_K_M is a community derivative of DeepSeek Coder V2 Lite. The [experiment](docs/experiments/expert639.md) separates measured live generation from cache simulation.

On a 16 GiB M1 Pro, one offline task went from 537 s in 6.38 to 230 s in 6.39 with identical verified code. The generation process read 27.5% more bytes. Both versions needed a missing import repaired. [Try the two verified programs](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/deepseek-examples.zip) and run `python3 verify.py` in the extracted folder.

## MODAI 6.38 · Resume local coding with a saved prompt

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.38.0) · [Setup, measurements and limitations](docs/experiments/residency638.md) · [Türkçe](#638--model-kitaplığı-ve-görev-kurtarma)

### Use a GGUF from any project

```bash
modai storage scan
modai storage pin "/path/to/model.gguf" --as coder
modai storage list
modai storage path @coder
modai --ssd-plan @coder --num-ctx 1024 --expert-cache-mib 128
modai --gguf @coder
```

Use a complete model file or the first shard. Pinning saves a reference in your local MODAI library. The weights stay where they are. Use `/model llamacpp:@coder` inside MODAI. Search for the alias in the model library. A missing or replaced drive cannot silently replace your saved model. Register a custom folder with `modai storage add "/Volumes/My SSD/Weights"`. Direct discovery includes Downloads, MODAI's model folders, local LM Studio folders and the conventional `Models` and `MODAI/Models` directories on mounted Mac volumes. Provider models remain available via their respective servers.

### Run and verify a task

- **Adaptive Expert Residency** keeps a short record of expert reuse per layer. Under repeated misses the optional Apple Silicon worker considers more eviction candidates without increasing the configured slot count. RAM and working space are still required. The [worker kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.38.0/predictive-ssd-kit.zip) is built separately.
- **Execution-Guided Repair** uses failed subprocess checks to correct a narrow set of missing standard imports and output sent to the wrong stream. Every proposal must pass the original examples and clean project replay.
- **Persistent Inference Recovery** is opt-in for offline, single-file CLI contracts. Add `--persist-kv` to the [full command](docs/experiments/residency638.md) and repeat it with `--resume RUN_ID` after interruption. It can save the cost of evaluating an unchanged prompt. A partial answer is discarded. A changed prompt starts cold. Local KV files may contain sensitive context.

### MODAI contributions on GitHub

[<img src="site/modai.png" width="28" height="28" alt="MODAI logo"> **MODAI Harness**](https://github.com/WeAreTheArtMakers/modAI-local/graphs/contributors) · [Example co-authored commit](https://github.com/WeAreTheArtMakers/modAI-local/commit/34391930eb312078389522fd3b3ef1d5237cc1ed)

Run `modai github contributors --repo OWNER/REPO` with GitHub CLI to check the graph data for the official bot ID. GitHub updates its graph and sidebar independently. This read-only check does not create commits. Use [the GitHub publishing commands](#credit-modai-on-github) for work you chose to attribute to MODAI.

## MODAI 6.37 · Recover a local coding task

[macOS build](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.37.0) · [DeepSeek trial and limits](docs/experiments/expert-learning.md) · [Türkçe](#637--yerel-göreve-devam)

**Recover an offline Python CLI job.** Add `--resume RUN_ID` to the original `--auto-mode --cli-contract` command. MODAI checks the project, base commit, model path and contract in a fresh isolated checkout. It discards interrupted model output. A saved program that passed acceptance is checked again before independent replay. `--resume-automatically` permits up to two resource-pressure retries within the same deadline. It does not install a background service.

**Learn from a rejected program.** For argument-based CLI jobs, MODAI remembers failed checks across interrupted replies. It uses up to four failing examples, flags input and output mistakes, and asks for a different implementation when the same approach fails. A known rejected program is skipped before running the tests again. [Download the trial receipts](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/results.json).

**Choose a local writer from project experience.** For equally successful writers with equal evidence, Auto Mode considers observed swap spikes, peak memory, reads and duration. Missing measurements do not count as zero. Explicit model choices still win.

**Expert Access Learning** uses a separately built llama.cpp worker. It learns which experts tend to recur together, checks its guesses and can issue a bounded disk read hint. The native table lives only for that worker's lifetime. The local receipt retains aggregate counts. The [setup guide](docs/experiments/expert-learning.md) includes the build and full command. SSD inference still needs working RAM.

[DiskPlan sample](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/diskplan.zip) · On a 16 GiB M1 Pro, a DeepSeek Coder V2 Lite response failed all seven examples because of an import scoped to a function. On replay MODAI added one missing module-level import. All 21 inputs passed. The [report](docs/experiments/expert-learning.md) separates generation, automated repair and verification.

### Credit MODAI on GitHub

Review and stage only the files you want to publish. These are three independent commands. Substitute your own remote, branch and repository. Open a pull request from a feature branch.

```bash
git diff --cached
modai commit -m "Fix the import and add regression coverage"
modai github push --remote origin
modai github pr --repo OWNER/REPO --title "Fix the import" --body "Includes a regression test."
```

`/commit MESSAGE` in the interactive shell and `modai github commit -m MESSAGE` also commit staged files. Your Git identity remains the author. The commit includes a [MODAI Harness co-author](https://github.com/WeAreTheArtMakers/modAI-local/commit/6996b1627d85444244853e13b50f66f306c25f70). The explicit PR command uses your authenticated GitHub CLI to open a draft with a linked logo. No app installation, new credentials, hooks or global Git configuration are needed. Push and PR commands check the tip and never rewrite earlier commits. Ordinary Git commands remain unchanged. Run `modai github identity` to preview the credit.

## Included from the 6.36 development preview

[Research, test scope and measurements](docs/experiments/deepseek-memory.md) · [Türkçe kullanım](#636-geliştirme-sürümü)

**Check a model before loading it.** `modai storage scan` identifies folders with companion files but no usable base. `modai storage inspect FILE` reads the GGUF index and reports routed weights, other weights and token tables. A multi-part GGUF can keep its expert geometry in the first shard alone. A recognized layout still needs a compatible runtime and sufficient working memory.

**Reconnect without copying.** Use `modai storage scan "/Volumes/My SSD/Models"` or Models → Model library. When a saved path disappears, MODAI can suggest the same files in a new location. Confirm the suggestion with `modai storage reconnect OLD NEW`. Matching requires all parts and the same stored file identities, sizes, timestamps and volume UUID where available. For a copy to another disk, explicitly verify and pin the new file. A relink updates the model reference only. Re-register a moved folder separately.

**Run fewer model calls.** In a trusted Git checkout with failing Python tests and a registered Compact lab, try the following commands. The second one allows an optional local GGUF of at most 3 GiB to suggest a repair family. Only test results can accept a change.

```bash
modai lab repair --library --allow-write --trust-project-commands
modai lab repair --library --small-gguf "/path/to/small.gguf" --allow-write --trust-project-commands
```

On ten fixed cases the automatic route produced the same ten patches as the previous forced Qwen4 ranking run. The deterministic search required zero model calls. The result measures test-driven repairs, not model coding ability. The Compact governor also reduces cache growth as the reclaimable margin shrinks. Rebuild the [native worker](scripts/compact/README.md) to use the new C++ policy. The published 6.35 installer predates these changes.

**DeepSeek on a 16 GiB M1 Pro.** Coder V2 Lite Q2_K opened with direct SSD reads in three trials. Paging interrupted all three before a complete program reached acceptance tests. The revised startup check reserves space for cold expert reads. Run `modai --ssd-plan FILE --num-ctx 1024 --expert-cache-mib 128` to see the estimate. V4.1 Flash was inspected from its file headers only.

## MODAI 6.35 · Find local models from any project

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.35.0) · [Test protocol](docs/experiments/model-library.md) · [Measurement data](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.35.0/results.json)

Open `modai` in a project and choose **Models → Model library**, or type `/model` in the shell. Select a GGUF, paste a path or search by name. Your recent choices follow you to other projects. Saving a default is a separate action. Ollama, LM Studio and optional cloud writers remain available.

```bash
modai storage scan
modai storage path "Qwen4 35B"
modai storage add "/Volumes/Portable SSD/Models"
modai storage pin "$HOME/Downloads/my-model.gguf"
```

- **Files stay in place.** The private index in `~/.modai` stores references. Selecting a split model remembers every shard. Keep all parts together. `storage forget FILE` removes the saved reference and `storage remove FOLDER` unregisters a folder. Files in automatic scan locations can still appear. Only `storage copy` explicitly creates another copy.
- **Discovery has limits.** MODAI checks Downloads, common model directories, registered folders and local Spotlight results on macOS. Use `MODAI_SPOTLIGHT=0` to disable indexed lookup. `modai storage scan --home` or `modai storage scan "/Volumes/My Disk"` widens the search. A bounded scan can miss deep, hidden, inaccessible or linked files. Register the exact folder or pin a file in that case. A missing or changed disk needs attention before use.
- **For chat**, use `/model llamacpp:Qwen4 35B` if that name is unique. On Apple Silicon, supported split Qwen4 MoE weights use the SSD profile with a 2,048-token interactive window. Check the local runtime with `modai --ssd-plan "$(modai storage path 'Qwen4 35B')" --num-ctx 2048 --expert-cache-mib auto`. A successful estimate cannot guarantee a live answer.
- **For repository repair**, [build the separate Compact v3 Metal worker](scripts/compact/README.md). Its converted weights consume additional disk space. Register only a worker you trust. Project tests execute as your user. Review the exported patch before applying it.

```bash
modai storage compact "$RUN"
modai lab repair --library --learn --require-model --allow-write --trust-project-commands
```

Adaptive Expert Residency shares staging slots across layers and shrinks the working set under pressure. Persistent Inference Session can restore the public readiness prompt, then checks a new live reply. `modai lab batch --help` explains optional in-process reuse. Verified Program Synthesis rechecks small integer helper recipes against current examples and tests. All three features are experimental. SSD streaming still requires RAM and may pause during paging.


**Measured on one 16 GiB M1 Pro.** The downloaded two-shard Qwen4 35B responded to a short check via llama.cpp in 47.9 seconds including admission and startup. The separate Strata experiment passed 10/10 independent repairs. CPU-only search produced the same ten patch hashes. Compared with the 6.34 recordings, sampled worker reads fell 15.0% and median time fell 6.5%, while total time rose 23.5%. See [measurements and limitations](docs/experiments/model-library.md#observed-results). For these small reproducible defects, start with `modai lab repair --allow-write --trust-project-commands` in a trusted project.

## MODAI 6.34 · Choose when to start a model

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.34.0) · [Ten-project benchmark](scripts/lab/benchmark634/README.md) · [Measurement guide](docs/experiments/router-benchmark.md) · [Results JSON](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.34.0/results.json)

**Start in a trusted, clean Python checkout with one to five reproducible pytest failures.** The shortest command uses the CPU and works without a model. The prompt is optional. Tests run with your account permissions. MODAI works in a separate Git copy and exports a patch for review.

```bash
modai lab repair --allow-write --trust-project-commands
```

To use a local Qwen4 35B worker, first build the [6.34 Strata Compact v3 Metal kit](scripts/compact/README.md). Set `RUN` to the trusted lab's absolute path and export `MODAI_STRATA_CONTROL` as documented in the kit. The installer does not include weights or the worker.

```bash
modai lab repair --allow-write --trust-project-commands --learn \
  --strata-lab "$RUN" --checkpoint "$(mktemp -d)/image" --inference-budget 900
```

- **Adaptive Intelligence Router** rechecks relevant verified history, tries inexpensive candidates locally and can ask Qwen to rank edits when needed. Pressure or an insufficient inference budget favors CPU search. `--inference-budget 0` disables ranking. The budget applies to inference only. Add `--require-model` to request a live ranking for a controlled experiment. This local repair preset never sends the task to the cloud.
- **Self-Optimizing Weight Streaming** adapts one pending read between 1 and 4 MiB. It can back off after misses or slow completions. It reads the remaining bytes before Metal sees the tensor. Large models still need RAM for active weights, buffers and context. This experimental route can pause or stop under memory pressure.
- **Autonomous Software Engineering Benchmark** separates deterministic edits, model rankings and other model-assisted deliveries. `modai lab benchmark --help` explains the inputs. Each case gets three fresh copies for the baseline, project checks and external acceptance tests.

**Limit unnecessary SSD reads.** Add `--ssd-read-budget-gib 8` to the automatic lab command above. If forecast worker reads exceed 8 GiB, MODAI keeps the model closed and searches locally. This is a startup decision. It cannot cap physical I/O or system swap. Use `modai lab insights` to compare forecast and observed worker counters.

On a 16 GiB M1 Pro both routes passed 1,103 project and 228 external checks across the ten final deliveries. One earlier Semver run stopped without a patch. Median time was 210.990 seconds with live Qwen ranking and 8.104 seconds with a one-second inference allowance that kept the model closed. Both routes produced identical patches in all ten cases.

Only `--learn` enables local evidence reuse in this preset. Add `--share-repair-strategies` on both projects to share strategy preferences. Use `modai lab insights --state "$STATE"` to inspect routing and streaming counters. The [benchmark](scripts/lab/benchmark634/README.md) distinguishes four historical replays from six injected faults, and three complete snapshots from seven focused slices. The model selects edit families in this pilot. MODAI generates and tests the edits.


## MODAI 6.33 · Predictive Weight Streaming and repair across projects

[macOS download](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.33.0) · [Try Toolz and Funcy](scripts/lab/repair633/README.md) · [Measured results](docs/experiments/predictive-streaming.md)

Start with a clean Python Git checkout and a failing pytest suite. Only authorize trusted project code. Tests run with your account permissions. MODAI tests the edits in copies and exports a patch for review.

```bash
modai --auto-mode --mode solo --repair-repo --adaptive-solver cpu \
  --low-memory --no-internet --allow-write --trust-project-commands \
  --compact-learn --share-repair-strategies \
  "Find and fix the failing behavior in this repository. Preserve public APIs and tests."
```

- **Predictive Weight Streaming** overlaps a bounded read of up to 4 MiB with Metal work on a preceding group. Use `--compact-ssd` with the rebuilt [Qwen4 Compact v3 kit](scripts/compact/README.md). Add `--compact-sync-reads` for a control without the asynchronous read.
- **Neural Memory Engine** can use an edit-family preference from another verified local project. Both runs must opt in with `--compact-learn --share-repair-strategies`. Omit the sharing flag for project-only recall. Run `modai lab insights --state "$STATE"` to inspect decisions, transfer votes and read counts.
- **Adaptive Code Generation** adds multi-line guards for observed empty inputs. It can also synthesize small missing integer helpers across existing modules from protected examples. Package-local pytest suites now run at the final repair gate.

On a 16 GiB M1 Pro, Qwen4 35B assisted two historical repairs without target names in the request. Toolz passed 193 project and 20 external tests. Funcy passed 216 and 33. The model selected an edit family. MODAI generated and verified the changes. CPU alone produced the same patches in 11.58 s and 7.43 s. The Metal path remains experimental.

## MODAI 6.32 · Find a regression without naming a file

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.32.0) · [Reproduce the Boltons experiment](scripts/lab/boltons632/README.md) · [Evidence and limits](docs/experiments/repository-repair.md)

In a clean, trusted Python repository with failing pytest tests, start with the CPU route. This makes a local Git copy, observes the failures, tests small source edits and exports a patch for review. Your original checkout stays unchanged.

```bash
modai --auto-mode --mode solo --repair-repo --adaptive-solver cpu \
  --low-memory --no-internet --allow-write --trust-project-commands --compact-learn \
  "Find and fix the failing behavior in this repository. Preserve public APIs and tests."
```

**Only authorize tests you trust.** A clone isolates edits. Test code still runs with your account permissions. This pilot targets one to five failing Python test cases and four edit families. It stops on skipped tests, collection errors or incomplete evidence.

- **Autonomous Repository Repair** traces the failing and passing tests, ranks executed statements and checks candidates in disposable copies. The current suite and a clean delivery replay must pass.
- **Neural Memory Engine** matches source, local imports, manifests and protected tests. It rechecks the previously successful candidates and deprioritizes failed ones. Use `--no-project-memory` instead of `--compact-learn` to disable reuse. Run `modai lab insights --state "$STATE"` with the state file next to the patch to inspect the evidence.
- **Adaptive SSD Residency** lets the optional [Compact Metal lab](scripts/compact/README.md) carry up to 64 dense block priorities between verified runs. The memory governor can shrink the cache to zero. Rebuild the native worker for this feature.

On a 16 GiB M1 Pro we replayed two historical failures in Boltons. The prompt contained no filenames, function names or solution. All five final runs passed 446 project tests and 33 independent checks each. CPU took 18.42 s, Auto with verified history took 18.02 s and the two model-assisted runs took 177.60 s and 126.19 s. Qwen4 35B ranked edit families. MODAI generated and tested the edits. This is a bounded repair experiment.

## MODAI 6.31 · Budget inference, reuse functions, verify the delivery

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.31.0) · [NDJSON exercise](scripts/lab/ndjson/README.md) · [Measurements and limitations](docs/experiments/inference-budget.md)

**Adaptive Inference Budget** estimates time, tokens, worker memory and read volume before opening the Compact Metal worker. In a single-candidate ranking task, combine `--adaptive-solver auto --compact-quality adaptive --inference-budget 300` with the [lab options](scripts/lab/ndjson/README.md). The limit is in seconds. A zero budget allows verified skills and CPU search while keeping the model closed. For machines without the optional lab, choose `--adaptive-solver cpu`. Project verification runs independently of the model allowance.

**Neural Memory Engine · Skill Graph** can now resolve functions declared out of order, share operations between new modules in a Python package and revalidate their dependencies. On the pinned NDJSON exercise, MODAI built three APIs for stable JSON records, multiline cleanup and first-occurrence deduplication. In the final run on a 16 GiB M1 Pro, Qwen4 35B assistance took 249.39 seconds. CPU search took 5.16 seconds and produced the same patch. Qwen ranked operations and MODAI synthesized the Python. Each delivery is checked against 11 project tests and 99 separately held acceptance cases.

**Autonomous Project Laboratory** adds an independent command for checking a delivered Python patch. Keep the acceptance file outside the agent workspace and save its SHA-256 before generation. Review the project and patch before granting permission to run code.

```bash
modai lab verify --project "$PWD" --state "$STATE" \
  --holdout "$ACCEPTANCE" --sha256 "$SEAL" --trust-project-commands
```

`STATE` points to the run's `state.json` next to its exported patch. Use `--python /absolute/path/to/venv/bin/python` for project dependencies. The three disposable clones separate the failing baseline, project tests and independent checks. Test processes run with your permissions.

## MODAI 6.30 · Adaptive Model Readiness and Verified Skills

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.30.0) · [Reproduce the experiment](docs/experiments/verified-skills.md) · [Download the starting project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.30.0/skills-replay.zip)

The Compact toolkit now includes `python3 run_report.py path/to/state.json`. It reads a local run file and prints only its normalized model and status. Three new Python modules came from an offline Auto Mode task with 19 protected examples. Qwen4 35B ranked operations on a 16 GiB M1 Pro. MODAI constructed the functions, rejected three hypotheses and tested the patch in a fresh checkout.

For this small, well-specified task the CPU was the practical choice. It produced the same patch in **4.54 s**. The first model-assisted run took **111.25 s**. All eight project tests and 3,072 extra checks passed for each patch. The result covers these bounded transformations only.

To try it yourself, unzip the starting project into a fresh directory, inspect its code and tests, then commit them to a local Git repository. Run this inside the project only if you trust its test commands.

```bash
modai --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --adaptive-solver cpu \
  --compact-contracts tests/test_report.py --compact-learn \
  "Complete the run report tool. Return tidy lowercase labels with single spacing for run status and model, preserving punctuation and Unicode."
```

Review the exported patch before applying it. The optional Neural Memory Engine rechecks learned transformations, their dependencies and current examples. Use `--no-project-memory` in place of `--compact-learn` to disable reuse. The optional Metal lab adds `--compact-quality adaptive` for single-candidate ranking. It checks a live reply and the actual ranked choices. Strict checks remain available for coding tasks.

## MODAI 6.29 · Adaptive Solver and verified function memory

[Watch the 2:13 SSD field guide](https://wearetheartmakers.github.io/modAI-local/#ssd) · [Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.29.0) · [Results and limitations](docs/experiments/adaptive-solver.md)

[![Inside MODAI on a 16 GB Mac. English audio with English and Turkish captions.](site/ssd-cover.jpg)](https://wearetheartmakers.github.io/modAI-local/#ssd)

Try the actual Compact toolkit task **without downloading a model**. Unzip the [starter kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.29.0/solver-replay.zip) in a new folder, inspect its tests, and commit the files to a local Git repository. From that folder run

```bash
modai --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --adaptive-solver cpu --compact-learn \
  "Complete the disk planner. Count storage blocks, reserve simultaneous copies and report remaining space."
```

Use trusted projects only. The command runs project tests with your permissions. It exports a patch for review. With the [optional Metal lab](scripts/compact/README.md), `--adaptive-solver auto` tries verified functions and CPU search before loading Qwen. `model` requests inference. Each route checks the result in a clean copy.

On one 16 GiB M1 Pro, the Qwen-assisted run took 557.59 seconds. A CPU repeat took 5.21 seconds. Auto with verified expressions took 5.15 seconds. The task was narrow enough for CPU search alone. All three missing modules came from protected integer examples and bounded expression search. Each exported patch passed 4,758 additional boundary checks. The model's advisory Python challenge failed. Read the [experiment](docs/experiments/adaptive-solver.md) before interpreting the timings.

## MODAI 6.28 · Build several Python modules from protected examples

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.28.0) · [Run the experiment](docs/experiments/dynamic-functions.md) · [Tests only](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.28.0/functions-replay.zip)

The optional Qwen4 Compact Metal lab now accepts `--compact-functions --compact-grammar --compact-candidates 2`. Start with a trusted Git repository that contains pytest examples for two to five missing Python modules. MODAI requests a direct implementation first. If that fails, Qwen ranks arithmetic operations and MODAI searches for small expressions that fit the examples. Each function must compile and match its examples before another function can call it. MODAI checks the entire patch again in a clean checkout.

On a 16 GiB M1 Pro, the first offline Auto Mode run delivered a three-module parcel quote library in **391.98 seconds**. The advisory Python challenge failed and the direct response was rejected at the first decision. Qwen supplied three operation choices. MODAI synthesized the source. The patch passed all 36 assertions and **37,448 additional checks** in a separate copy. This lab supports a bounded set of integer functions. General multi-file development and Swift synthesis remain outside this experiment.

## MODAI 6.27 · Faster model preparation for local coding

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.27.0) · [Measurements and commands](docs/experiments/readiness-memory.md) · [Test-only projects](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.27.0/cli-replay.zip) · [Optional Metal setup](scripts/compact/README.md#neural-memory-engine-readiness)

Upgrade an existing installation with `modai --update`. The optional Qwen4 Compact lab adds three ways to control preparation.

- **Reuse an advisory measurement** with `--compact-learn --compact-quality report` and one writer. The Neural Memory Engine retains a successful coding probe for up to six hours or a failure for one hour. Every run still checks system pressure and asks the live model for a complete response.
- **Refresh the measurement** with `--compact-refresh`. Choose `--compact-quality strict` instead to require a fresh passing probe every time.
- **Try source, then ranked operations** with `--compact-candidates 2 --compact-grammar --compact-synthesize`. This adds a bounded fallback for small Python and Swift text CLIs. Every patch still requires clean delivery. See the full command and prerequisites in the report.

On one 16 GiB M1 Pro, Python readiness went from 129.81 to 39.61 seconds and Swift from 189.91 to 27.68 seconds. A third Swift startup took 80.71 seconds. Both advisory challenges failed. Auto Mode used the model's ranked choices, built-in code generation and protected tests to deliver a Python word inventory and a Swift sensor peak tool. All 17 original tests passed across the two projects. Direct generation alone did not deliver either app. These supervised trials describe readiness on a busy machine, with no general speed or correctness guarantee.

## MODAI 6.26 · Repair a line and verify the result

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.26.0) · [Reproduce the experiment](docs/experiments/compiler-synthesis.md) · [Optional Metal lab](scripts/compact/README.md#compiler-repair-and-operation-search) · [Tests only](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.26.0/quickcount-replay.zip)

Run `modai --update` to upgrade. The optional Compact lab adds three controls for a clean, trusted project with protected pytest checks.

- `--compact-repair` asks for one replacement line when the parser or compiler can locate an error in Python, Swift or AppleScript. The whole file must pass fresh checks.
- `--compact-synthesize --compact-grammar` reserves the last candidate for a small AppleScript text language. Set `--compact-candidates 2` to try source first or `1` to measure operation selection alone.
- `--compact-learn` can use verified operations to rank alternatives in a matching project. A new delivery still needs a passing patch in a clean checkout.

**QuickCount on a 16 GiB M1 Pro.** Qwen4 35B selected word counting but missed the dialogs. MODAI tested a second combination and generated a four-line app in 302.83 seconds overall. Three protected tests and eight separate counting examples passed. The coding probe failed and the UI check timed out. This supervised experiment measures a constrained compiler-assisted workflow. General autonomous coding remains unproven.

## MODAI 6.25 · Verify inference and stop repeated drafts

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.25.0) · [Experiment and limits](docs/experiments/independent-inference.md) · [Build the optional Metal lab](scripts/compact/README.md#independent-inference-checks) · [QuickCount tests](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.25.0/quickcount-replay.zip)

Update an existing installation with `modai --update`. The standard package keeps existing providers and excludes the experimental Metal engine and model weights.

**Neural Memory Engine** can stop short loops and task echoes during guided Qwen4 decoding. It remembers failed fingerprints and can rank strategies using verified deliveries for the same project revision, language, tests and writer. **Adaptive Model Orchestra** can release the large model before a separately calibrated local GGUF drafts a solution. This requires explicit opt-in with `--compact-orchestra /absolute/path/to/writer.gguf`. See the [offline workflow](scripts/compact/README.md#sequential-local-writers) for required flags.

With the separate 6.25 kit and trusted control package, check the CPU and Metal output projections.

```bash
export MODAI_STRATA_CONTROL="$CORE"
modai --strata-lab "$RUN" --compact-independent --compact-ssd --no-internet
```

**Measured on a 16 GiB M1 Pro.** The CPU matched all three winning tokens across 744,960 scores. This checks the output layer only. Qwen4 needed 57 ranked decisions to reject three loops versus 227 in the last 6.24 run. Neither Qwen4 alone nor the sequential writer delivered a verified QuickCount app. Keep this lab supervised.

## MODAI 6.24 · Check a Compact model before coding

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.24.0) · [Model checks and QuickCount results](docs/experiments/conversion-integrity.md) · [Build the Metal lab](scripts/compact/README.md#model-conversion-integrity) · [Test-only project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.24.0/quickcount-replay.zip)

**Model Conversion Integrity** checks the pinned Qwen4 35B Compact v3 inputs, tokenizer, chat template, expert offsets, router rankings and selected converted weights. With a trusted staged lab on Apple Silicon, run the audit locally. Set `CORE` to the Strata control directory and `RUN` to the staged lab. Add `--compact-rebuilt-gguf /absolute/path/to/rebuild.gguf` to compare against a separate full conversion.

```bash
export MODAI_STRATA_CONTROL="$CORE"
modai --strata-lab "$RUN" --compact-integrity --no-internet
```

In the [offline Auto Mode example](scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor), `--compact-grammar` filters ranked tokens for small AppleScript, Python and Swift files. `--compact-ssd` favors recurring dense blocks and requests bounded read-ahead when pressure allows. A separate calibrated GGUF writer needs explicit opt-in. Build the 6.24 engine separately. The installer excludes model weights and the Metal engine.

**Experimental on 16 GiB.** The rebuilt GGUF matched byte for byte and all 744,960 measured scores matched the stored paged reference. Qwen alone delivered **0 verified QuickCount patches in 4 sessions**. No generated file was applied. Use `--compact-quality strict` to stop early when the language check fails. The lab still needs supervision.

## MODAI 6.23 · Verify a Qwen4 restart and test candidates before writing

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.23.0) · [Measurements and limitations](docs/experiments/compact-fidelity.md) · [Build the Metal lab](scripts/compact/README.md#numerical-parity-and-cold-replay) · [QuickCount tests only](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.23.0/quickcount-replay.zip)

On one 16 GiB M1 Pro, three next-token distributions matched a separately paged Strata reference across all **744,960 scores**. A fresh process reproduced the same **eight-token prefix** with 0 ms resumed prefill. The unmodified reference stopped under swap pressure. The SSD path took 172.745 s compared with 71.670 s for the adapted reference. This small experiment does not establish a speed advantage or general numerical equivalence.

**QuickCount result.** QuickCount produced no verified patch in either three-candidate session. The original prompt yielded three format rejections. The shorter task produced two compiler failures and one format rejection. No candidate reached application pytest or UI testing. The original project stayed clean. Use this model configuration only under supervision.

The ordinary installer excludes the custom engine and model. With both trusted builds from the lab guide and absolute paths set, run these checks one at a time.

```bash
modai --strata-lab "$RUN" --compact-parity "$REF/build/window_probe" --no-internet
modai --strata-lab "$RUN" --compact-replay --no-internet
```

[Run a supervised offline trial](scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor) in a clean Git project with trusted pytest checks. Choose `--compact-quality strict` to stop before sending the task if a small language check fails, or `report` to observe the result. `--compact-candidates 3` can test up to three proposals in disposable copies. Only a complete passing proposal can reach the normal write and independent delivery checks. `--compact-learn` uses scoped fingerprints and outcomes to rank strategies and avoid repeating failed work. Choose `--no-project-memory` instead for an isolated run. Keep unencrypted checkpoints outside the project and remove them after testing.

## MODAI 6.22 · Resume Qwen4 from an SSD checkpoint

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.22.0) · [Metal lab setup](scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor) · [QuickCount results](docs/experiments/compact-checkpoint.md) · [Test-only project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.22.0/quickcount-replay.zip)

**Keep progress across a private Metal process restart.** With the separately built 6.22 lab, add `--compact-checkpoint "$HOME/.modai-quickcount-622"` to a new offline solo `--compact-create` job. After an interruption, run the same command in the same clean project. MODAI checks the image, model files, engine, prompt, commit and tests. It compares the restored state byte for byte using SHA-256 before continuing the unfinished response. Only a complete answer can reach the protected tests and clean delivery check.

Use a private, empty directory outside the project. Treat it as sensitive, unencrypted data and remove it after verification. To exercise the restart, add `--compact-restart-after 4` on the first run. Omit this test flag for ordinary use. The standard installer excludes the model weights and custom Metal build. This option applies only to one new AppleScript, Swift or Python file with a 2,048-token context and up to 256 output tokens.

**16 GiB M1 Pro result · supervised preview.** Eight real process restarts restored matching images. One response ended before restart. **QuickCount delivered 0 verified patches in 9 development runs.** Use this setup to test recovery under supervision. Keep it out of unattended coding workflows.

## MODAI 6.21 · Adaptive Memory Governor

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.21.0) · [QuickCount experiment](docs/experiments/adaptive-governor.md) · [Metal build instructions](scripts/compact/README.md)

**One writer, one new file, protected tests.** The optional Apple Silicon lab can start its own Qwen4 35B Compact v3 process and talk to it over private pipes. It checks memory and temperature before loading, selects a cache ceiling and requests a pause when paging rises. After two quiet samples it resumes the same generation. The time limit stays in effect. No changes to Docker, shared model servers or cloud settings are needed.

Try the [test-only QuickCount fixture](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.21.0/quickcount-replay.zip) in a new Git repository. Review the checks before authorizing project commands. First build the separate Metal lab and set the absolute paths `RUN` and `MODAI_STRATA_CONTROL` as described in its instructions. The standard installer does not include Strata or the model weights.

```bash
modai --model strata:qwen4-35b-a3b-compact --auto-mode --mode solo \
  --low-memory --no-internet --no-project-memory --allow-write \
  --trust-project-commands --model-timeout 1200 --max-hours 0.75 \
  --strata-lab "$RUN" --compact-create QuickCount.applescript \
  "Create a macOS AppleScript app. Ask for text in a dialog, then show only its word count in a second dialog. Use built-ins. At most four lines."
```

This experimental path is limited to a new top-level AppleScript, Swift or Python file. It requires a complete model reply, protected pytest checks and a clean delivery replay. A partial response cannot create a file. An interrupted attempt leaves a session record. Rerun the original command to start a fresh private engine. See [the measured outcome](docs/experiments/adaptive-governor.md) before choosing this setup for a 16 GiB Mac.

**M1 Pro, 16 GiB, internal SSD.** Qwen4 35B passed readiness and entered the writing turn. QuickCount timed out after 11 native decode steps. Both checkouts stayed clean. This experiment verifies pressure recovery and rejection of partial output. Independent delivery of QuickCount remains unproven.

## MODAI 6.20 · Reuse dense weights on Apple Silicon

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.20.0) · [Trial and limits](docs/experiments/dense-weights.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.20.0/results.json)

**Adaptive dense weight cache.** The [optional Strata Compact v3 lab](scripts/compact/README.md) can reuse dense weight blocks between passes. It borrows unused Metal staging space first. macOS can reclaim additional pages. The allowance shrinks as paging increases. The standard installer adds a local report command and leaves existing engines alone.

Set `RUN` to the directory you created with the lab's preparation script. Use this after a run to see reads, avoided bytes, discarded blocks and peak slots expressed in bytes.

```bash
modai --strata-cache-report "$RUN/native.log"
```

Use `--dense-cache-mib 512` when staging the lab to set the maximum allowance, or `0` for a control. On a 16 GiB M1 Pro a five-pass comparison over a 16 MiB Qwen4 range requested 48 MiB with reuse and 80 MiB without it. All 40 block comparisons matched. These figures describe a controlled slice of the weights. See the report for the separate 35B Auto Mode test.

## MODAI 6.19 · Choose a local writer from verified project results

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.19.0) · [Experiment and limitations](docs/experiments/adaptive-prefill.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.19.0/results.json)

**Auto Mode** can avoid a repeated memory stall. Start Strata on a free loopback port, install llama.cpp with `llama-server`, and substitute your actual model identifiers, port and Python task below. Only allow project commands in a repository you trust.

```bash
export MODAI_STRATA_PORT=18089
MOD_AGENT_MODEL=strata:qwen4-35b-a3b-compact modai --auto-model --auto-mode \
  --mode solo --low-memory --no-internet --num-ctx 2048 --long-memory \
  --fallback-model "llamacpp:/absolute/path/to/writer.gguf" --cycles 2 \
  --allow-write --trust-project-commands "Fix the input bounds in rate.py"
```

With `--auto-model`, two comparable pressure events in 24 hours and a verified handoff to the same local GGUF can select it immediately. See the decision by adding `--explain-model`. Explicit `--model` keeps your chosen starting model. Omit `--fallback-model` to keep the whole task on one writer. `--no-project-memory` disables history-based selection.

**Adaptive Prefill** in the [optional Strata Metal lab](scripts/compact/README.md) adapts prompt chunks to memory pressure and read speed. The normal Mac installer leaves your inference engine unchanged. **Neural Memory Engine v6** can suggest an input validation strategy for up to four connected Python modules when project and test fingerprints still match. Every proposed edit still needs fresh verification.

**16 GiB M1 Pro trial.** Qwen4 35B processed 169 prompt rows in one pass on the internal SSD. Paging interrupted its response after 51 tokens. Qwen2.5 Coder 1.5B completed the task using verified repair memory. All 14 tests passed in a clean checkout. The full run took 263.29 s. An earlier repeat that selected the small writer directly took 9.28 s on the same known problem.

## MODAI 6.18 · Keep a local repair moving under memory pressure

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.18.0) · [Trial and limits](docs/experiments/persistent-experts.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.18.0/results.json)

**Adaptive Model Handoff** can continue an interrupted Strata task with one local GGUF you choose. Start Strata, install llama.cpp with `llama-server` on your PATH and replace both example models below. Run this only in a trusted Git project. Its test commands can execute code on your Mac.

```bash
modai --strata-models
modai --model strata:qwen4-35b-a3b-compact --fallback-model "llamacpp:/absolute/path/to/writer.gguf" \
  --auto-mode --mode solo --low-memory --no-internet --num-ctx 2048 --cycles 2 \
  --allow-write --trust-project-commands --long-memory "Fix the failing count test"
modai --memory-trace "count"
```

The handoff requires a clean isolated checkout, an unanswered first insertion or a failed generation check, and three consecutive healthy macOS samples. Choose one unsplit GGUF up to 4 GiB. Without an authorized writer or enough headroom, MODAI saves the session. Use `--resume RUN_ID` after resolving the cause. The first cycle covers the switch. A second can retry a rolled-back insertion after a protected pytest failure.

**Neural Memory Engine v5** can recognize a previously verified integer guard after a Python function and its parameters are renamed. It compares syntax, tracked dependencies and protected tests. A match guides one new proposal. It supplies no archived code. Delivery still requires fresh tests.

**Persistent Expert Cache** is an [optional Metal experiment](scripts/compact/README.md) for Strata Compact v3. It keeps hot expert rows within the existing buffer while the model is loaded. Standard installations keep using the existing HTTP server.

On a 16 GiB M1 Pro the 35B writer stopped under pressure. The authorized 1.5B writer delivered the directed fix in the same run. **14/14 tests passed in a clean copy, 53.706 s overall.**

## MODAI 6.17 · Check a local writer before it reads the task

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.17.0) · [Reproduce the tests](docs/experiments/inference-readiness.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.17.0/results.json)

**Inference Readiness Gate** asks a loaded Strata model for a short, tool-free answer before Auto Mode sends the project prompt. On macOS it also samples memory, paging and thermal pressure. Start your local Strata server first and replace the example ID with one shown by the first command.

```bash
modai --strata-models
modai --readiness --model strata:qwen4-35b-a3b-compact
modai --memory-trace "modai/models/experience.py"
```

**Neural Memory Engine v4** links a test failure to a later verified repair. On a directed Python task, Qwen2.5 Coder 1.5B initially passed 13/14 tests. A retry passed 14/14. On the next attempt MODAI rebuilt the previously verified condition from the new proposal, matched the file digest and ran all checks again. The repeat used one model call and passed 14/14 in a clean copy.

**16 GB Mac recommendation** — use a small writer for project work. Our [Adaptive Expert Streaming lab](scripts/compact/README.md) ran Qwen4 35B Compact v3 from the internal SSD. The short check passed in 43.21 seconds. The coding request paused under active swap pressure before producing a patch. The optional engine experiment is distributed as source only. MODAI leaves existing Strata, llama.cpp, Ollama and LM Studio installations in place.

## MODAI 6.16 · Stop repeating a failed Python patch

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.16.0) · [Reproduce the experiment](docs/experiments/failed-patch-memory.md) · [Run data](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.16.0/results.json)

In a trusted, isolated Auto Mode session, Neural Memory Engine can recognize a patch that already failed a protected pytest check. On a small MODAI regression, Qwen2.5 Coder 1.5B initially accepted `True` as an integer. The next run caught the identical edit **before writing**, asked for a different condition and passed all 14 tests in a fresh copy. Switching off project memory reproduced the failure. This was a directed edit with a known location.

For a local Strata server already running on `127.0.0.1:8080`, use the loaded text model ID returned by the first command. Adapt the example to an existing project you trust. The last command shows the number of active failure records for this project and privacy profile.

```bash
modai --strata-models
modai --model strata:qwen4-35b-a3b-compact --auto-mode --mode solo \
  --low-memory --num-ctx 2048 --long-memory --no-internet \
  --allow-write --trust-project-commands \
  "Edit only src/cart.py. In total(items) insert before line 12 a guard for missing items."
modai --memory-trace "src/cart.py"
```

Use `--gguf "$WRITER"` in place of `--model strata:…` for a single llama.cpp writer. Exact matches expire after 24 hours. A changed candidate must still pass the normal checks. Use `--no-project-memory` to bypass the project archive, or `MODAI_TEST_LEARNING=0` to disable test learning. Strata and model weights are installed separately.

## MODAI 6.15.1 · A large planner and a small local writer

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.15.1) · [Native build, measurements and limitations](docs/experiments/predictive-rotation.md)

**Start with one writer on a busy Mac.** On a four-test fixture extracted from MODAI, Qwen2.5 Coder 1.5B produced a two-line fix with one local call and 145 tokens. Protected tests and clean replay passed. We specified the file, function and insertion line. In [four separate paired trials](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.15.0/rotation-results.json) on full project copies, memory pressure prevented a complete 35B strategy every time. No two-model patch was delivered.

For a trusted Git project, set `WRITER` to the local GGUF path. Use `--no-project-memory` only for an isolated comparison. In that mode a first, tightly scoped Python insertion can use the compact prompt with a single offline GGUF at up to 4,096 tokens. Project instructions, pending steering or an ambiguous insertion disable this shortcut.

```bash
modai --auto-mode --mode solo --gguf "$WRITER" --low-memory --num-ctx 2048 \
  --no-internet --allow-write --trust-project-commands --no-project-memory \
  "Edit only src/cart.py. In total(items) insert before line 12 a guard for missing items."
```

Adapt the example to an existing function and failing test. If a standalone low-memory GGUF run pauses with `Context budget exhausted`, repeat the command with the same writer, replace the task and `--no-project-memory` with `--resume RUN_ID` and raise `--num-ctx` to 4096. Live resource limits, SSD and planner profiles, calibration and pressure recovery keep their limits. The editor also checks tab-indented changes to valid Python for indentation errors before writing.

On an Apple Silicon Mac, register a folder with `modai storage add "/Volumes/Drive/Models"` or provide full paths. Use a trusted Git project. The following command lets MODAI run project tests and write to an isolated copy. It needs a compatible SSD-capable llama.cpp server and matching fit tool.

```bash
modai --auto-mode --mode solo --allow-write --trust-project-commands --no-internet \
  --metal --ssd --num-ctx 2048 --expert-cache-mib auto \
  --planner-gguf "$PLANNER" --planner-seconds 180 --gguf "$WRITER" \
  "Reproduce the failing Python test and make the smallest correct fix."
```

Set `PLANNER` to the first shard of a supported Qwen4 SSD model and `WRITER` to a distinct small language GGUF. The planner chooses one of four repair strategies without tools. It exits before the writer loads. A missing answer can still lead to a writer-only attempt after the resource check. On our 16 GiB M1 Pro the first 35B attempt hit swap pressure. Qwen2.5 Coder 1.5B took over and produced a targeted edit. A missing-value check exposed an additional edge case. The published fix covers both. Inspect the release evidence before scheduling unattended work.

- **Predictive Expert Cache** is opt-in with `--predictive-cache` and the [separate native build](docs/experiments/predictive-rotation.md). It learns frequent expert transitions, adjusts eviction priority and bounds SSD read-ahead. Check the native activation receipt. Stock llama.cpp continues with its ordinary cache.
- **Neural Memory Engine v3** links verified repairs to their imports and tests. Use `modai --memory-trace "src/cart.py"` to inspect relevant evidence. Leave project memory enabled to learn across runs.
- **Measured routing** compares successful deliveries and resource observations for comparable local writers. Use `modai --auto-model --explain-model --no-internet "Fix src/cart.py"`. Explicit models remain pinned.

## MODAI 6.14.0 · Adaptive Expert Cache and Neural Memory Engine v2

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.14.0) · [Design, evidence and limits](docs/experiments/adaptive-ssd.md)

### Run a local model from an external SSD

Install the [matching llama.cpp tools](docs/experiments/ssd-magnitude.md#reproduce-locally). Register your model directory once using `modai storage add "/Volumes/My Drive/Models"`. Use the first GGUF shard. In a trusted Git project, inspect the plan first.

```bash
MODEL="$(modai storage path IQ2_XXS)" &&
modai --ssd-plan "$MODEL" --num-ctx 2048 --expert-cache-mib auto
```

Check `ssd_profile_available`, `adaptive_cache` and `lookup_supported`. A plan reads GGUF indexes, samples up to 64 KiB of expert data and runs a fit estimate. It never generates code. The example below authorizes local test commands and edits in an isolated checkout.

```bash
modai --gguf "$MODEL" --metal --ssd --expert-cache-mib auto --num-ctx 2048 \
  --auto-mode --mode solo --resume-automatically --max-hours 1 \
  --no-internet --allow-write --trust-project-commands \
  "Reproduce the failing Python test and make the smallest fix"
```

The adaptive setting chooses a cache before launch and can reduce it on a pressure retry. Numeric values remain fixed. If supported, add `--ssd-lookup` for an experiment with two-token n-gram drafts. This uses llama.cpp's built-in matching, without a separate draft model. Speed depends on repeated text and hardware. Large models can still pause on a busy 16 GB Mac.

### Use a running Strata server

Start your own Strata server on `127.0.0.1:8080` and load a text model first. Use the exact ID returned by the first command. This adapter supports the unauthenticated loopback API. MODAI does not install Strata, convert weights or start a download.

```bash
modai --strata-models
modai --model "strata:MODEL_ID" --no-internet "Explain this project"
```

### Continue verified work

With `--long-memory`, a delivered local staged repair can supply a compact reminder of the function and its passing test. The model sees the reminder only while the code, dependencies, test inputs and supporting evidence still match. `--memory-trace "src/cart.py"` exposes the references. Recall grants no write authority and never skips verification.

```bash
modai --memory-trace "src/cart.py"
modai --auto-model --explain-model --no-internet "Fix a failing test in src/cart.py"
```

For small jobs, `--auto-model` can select a smaller calibrated local writer among equally capable candidates. Multi-file work retains the quality ranking. Explicit models stay pinned. Neither SSD mode nor the local router enables cloud access.

## MODAI 6.13.0 · Keep GGUF models on external drives

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.13.0) · [SSD experiment and limits](docs/experiments/ssd-magnitude.md)

Run `modai storage` or type `/storage` in the shell to see attached macOS volumes and your model folders. An HDD works for storage. Random expert reads benefit from a fast SSD. Projects, settings and local memory stay in their existing locations.

**Already have models on a drive?** Register the folder once. The model picker and `modai --list-models` will include its GGUF files when the drive is connected.

```bash
modai storage
modai storage add "/Volumes/My Drive/Models"
modai storage path Qwen4
```

**Want to copy a model?** Point to the first shard and an existing destination. MODAI checks space, copies the complete set under `MODAI/Models`, reads it back, compares SHA-256 digests and registers the new folder. It keeps the originals and refuses to overwrite a target. Keep the disk connected until the operation or inference ends.

```bash
SOURCE="$HOME/Downloads/Qwen4-35B-A3B-UD-IQ2_XXS/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"
modai storage copy "$SOURCE" "/Volumes/My Drive"
# Use a longer unique filename if several models match
MODEL="$(modai storage path IQ2_XXS)" && modai --ssd-plan "$MODEL" --num-ctx 4096 --expert-cache-mib 512
```

Use `modai storage remove "/Volumes/My Drive/Models"` to forget a registered path. No files are deleted. A disconnected or mismatched volume is excluded from the registered catalog.

**Experimental Qwen4 Auto Mode on Apple Silicon.** Install the matching [llama.cpp binaries](docs/experiments/ssd-magnitude.md#reproduce-locally) and check `ssd_profile_available` first. Only authorize commands in a project you trust. The Metal estimate excludes other active RAM. The optional automatic resume flag keeps waiting for a quiet admission window within the task deadline.

With automatic resume and a 512 MiB expert cache, MODAI uses a single CPU thread and small Metal batches. It checks memory pressure again after loading. If the system stays busy, follow the saved session's resume command. A successful load alone does not mean a patch passed its tests.

```bash
# From the trusted Git project, with MODEL set above
modai --metal --ssd --gguf "$MODEL" --num-ctx 4096 --expert-cache-mib 512 \
  --auto-mode --resume-automatically --max-hours 1 --allow-write \
  --trust-project-commands --no-internet "Reproduce the failing test and fix the bug"
```

For a separately running Magnitude service, `modai --magnitude-models` lists its local IDs. [Transport details and measured results](docs/experiments/ssd-magnitude.md#optional-magnitude-transport).

## MODAI 6.12.0 · Build a local Python CLI on Apple Silicon

[Download the macOS pilot](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.12.0) · [Reproduce the experiment](docs/experiments/metal-auto.md) · [Download the starter project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.12.0/metal-fixture.zip) · [Review the 14 checks](docs/experiments/metal-fixture/)

Use one GGUF through llama.cpp. The new Metal option measures two short Python responses, confirms GPU offload and reuses the same process for retries. Under sustained paging it can suspend its own server and resume if capacity recovers. Critical pressure stops inference.

```bash
# In a clean Git project with a reviewed, committed contract.json and tests
MODEL="$HOME/Downloads/llama-3-8b-instruct.Q4_K_M.gguf"
unset MODAI_LLAMA_GPU_LAYERS
modai --calibrate --metal --gguf "$MODEL" --num-ctx 1024 --no-internet
modai --auto-mode --cli-contract contract.json --metal --gguf "$MODEL" \
  --num-ctx 1024 --allow-write --trust-project-commands --no-internet \
  --low-memory --cycles 3 --max-hours 0.2 --no-color
```

Standalone calibration is optional. The first task can run it automatically. This workflow creates a **new single-file Python CLI**. It needs native Apple Silicon macOS and `llama-server` on your PATH. Review project tests before trusting them. They run with your user privileges. Auto Mode tries the program against generated cases, then repeats acceptance in a clean copy alongside project verification. Review the exported patch before applying it. Use `--no-project-memory` to skip the seven-day rejection history.

**What we measured on a 16 GiB M1 Pro.** Llama 3 8B offloaded 33/33 layers. Two short responses took 0.615 s and 0.403 s after startup. A fresh implementation passed 12/20 checks during development and was rejected. A separate replay of the previous Llama output passed both rounds of 20 generated checks and the 14 project checks. [Final runs and limitations](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.12.0).

## MODAI 6.11.0 · Reproduce a real repair on your Mac

[Download the macOS developer pilot](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.11.0) · [Watch the terminal walkthrough](https://wearetheartmakers.github.io/modAI-local/#repair) · [Results, retries and limitations](docs/experiments/independent-lab.md)

Use a GGUF you already own with `llama-server` on your PATH. The new lab rebuilds a historical regression in a separate Git copy. Auto Mode gets the symptom. After a repair, the lab applies the patch to a fresh checkout, runs the upstream tests and checks seven additional examples. A documentation change tests recall across Git revisions. `--control` repeats the task without project memory.

```bash
# Install Git, MODAI and llama.cpp first. Review the upstream test code before granting permission.
git clone https://github.com/jpvanhal/inflection.git
cd inflection
export MODAI_LLAMA_GPU_LAYERS=0
MODEL="$HOME/Downloads/llama-3-8b-instruct.Q4_K_M.gguf"
modai lab --case inflection --repo . --gguf "$MODEL" --out ../trial \
  --num-ctx 2048 --control --trust-project-commands
cat ../trial/report.json
```

Choose a fresh output directory for each run. The original checkout stays untouched. Tests execute with your local account privileges. The lab supports two pinned Python projects, Inflection and Boltons. For your own project, use [Auto Mode](docs/experiments/independent-lab.md#your-own-repository).

**On a busy Mac** the optional `--warm-file` reads a GGUF gradually and records the setup time. The OS can reclaim these pages. If the model still cannot load, let the host settle. The video shows a measured Qwen2.5-Coder 1.5B run. The file name above illustrates how to supply your own local model.

**Manage a small machine.** A verified edit can be rebuilt from current code when its inputs still match. Every check runs again. On Python projects, documentation-only commits can also retain learned strategy rankings. `--trial-token-budget 6000` sets a local launch estimate for staged discovery or alternative comparisons. Allow for tokenizer variance and the cost of the first alternative. Mandatory verification stays enabled.

## MODAI 6.10.0 · Verified repair trials and design continuity

[Coding results and technical map](docs/experiments/strategy-trials.md) · [Five website trials](docs/experiments/design-continuity.md)

**Try it in a project.** Run `modai` in its folder. Press Esc to leave a settings screen without filling in every field. In `modai --shell`, type `/a` to see matching commands. Use `/ask` for a question without file tools. The model menu shows the context limit reported by LM Studio.

**Compare two repairs.** Use a clean Git checkout with a failing pytest test. Review the project's test commands before granting permission. Substitute your own model ID, file and requirement.

```bash
modai --alternatives 2 --allow-write --long-memory --trust-project-commands \
  --model lmstudio:qwen2.5-coder-1.5b-instruct --num-ctx 8192 \
  "Fix billing.py. Change only the return expression so it includes every item."
```

MODAI tests candidates in isolated copies and replays each eligible patch on a fresh copy. Inspect `selected` in `comparison.json` before applying a patch. If nothing qualifies, selection stays empty. With a fixed model, verified results from other tasks can change the strategy order. Every candidate still has to pass. [Reproduce the exact benchmark](docs/experiments/strategy-trials.md#reproduce-the-coding-comparison).

On one 16 GB M1 Pro fixture, Qwen2.5-Coder 1.5B produced the same verified patch in three consecutive release runs. Median wall time was **24.70 seconds** and median local usage was **12,087 tokens** across four calls. Intermediate runs also failed. These figures cover one small repair.

**Continue a design.** MODAI saves the owner's answers, asks for missing items, checks heading styles, and catches dropped facts and mismatched prices in common HTML cards. The browser checks include narrow screens. [See results and limitations](docs/experiments/design-continuity.md).

### Claude designs the website, a local model continues it

[Original design trials in 6.9](docs/experiments/design-intelligence.md)

**Ask for a website and MODAI starts with an art direction, not a template.** Type `/model claude` in the command screen. MODAI then uses your Claude Code sign-in, with no API key. Ask: "make me a website for my bakery".

```text
you › /model claude                       asks first · names what leaves the computer
you › make me a website for my bakery     three questions: what you sell, the feel, where and when
                                          Opus proposes three directions from a dated trends reference
                                          you pick one · Sonnet builds · Opus reviews as a design jury
you › /model lmstudio:qwen2.5-coder-7b-instruct-mlx
you › add a This week's specials section to index.html, following DESIGN.md
                                          one anchor line, the page's own section skeleton
                                          design_system and style_drift keep the look intact
```

- The three answers become facts on the page. Sample copy is used only for what you skip.
- The build puts every colour, font and spacing step in `:root` tokens and writes `DESIGN.md`.
- The jury blocks only breakage a visitor would notice. Matters of taste get at most two polish rounds and then become notes.
- A later edit may add elements, but may not change how existing ones look or add colours and fonts outside `DESIGN.md`.
- Crude placeholders such as "Placeholder:", "00:00" or "Map goes here" fail the page.

`/design trends` refreshes the trends reference from current sources, with their URLs.

MODAI's limits that keep this computer responsive apply only to local models: the context window, write chunks, memory guards and repair turns. Claude gets its own window, larger writes and more review rounds. Claude only answers. MODAI still runs the tools, checks, receipts and `/undo`, and lists every request to api.anthropic.com in `/network`.

`/selftest` checks MODAI with the selected model in a throwaway folder before you rely on it, and `/selftest all` ranks every installed model for this computer. A question about a Python or JavaScript API is answered from local documentation, with its sources.

## Continue a terminal conversation and check its sources

[Terminal trials and limits for 6.8](docs/experiments/conversation.md)

**Ask, follow up, switch models and come back tomorrow without losing the thread.** Type `modai` in a project folder, choose New task and write a question. The answer stays on screen and the conversation continues below it.

```text
you › who are you?                       MODAI answers itself · no model, no files
you › where did that answer come from?   from MODAI's record of the previous turn
you › what does this project do?         read-only · sized for the context LM Studio loaded
you › summarise that                     the previous answer, not the folder
you › /keep on                           this folder's conversation, owner-only, secrets redacted
you › /model                             marks a better-fitting installed model · offers to unload the old one
```

Only a request that names work starts a coding run. MODAI answers questions about itself, current facts and the project without touching files. Weather, exchange rates and the time come from named sources, and `/web` gives cited answers. Every answer ends with a receipt that names network use and changed files. MODAI rewrites a short follow-up to a live answer and shows the rewrite.

Each request fits the smaller of `num_ctx` and the context the model was actually loaded with. If the engine still refuses, MODAI shows both token counts and retries once with the reported window. An answer cut at its length limit stays on screen, and `continue` asks for the rest. `/unload` frees a model's memory, and the next model continues the same conversation.

In a coding run, MODAI refuses a full write that would discard most of an existing file unless the task asks for a rewrite. The model is told why and can make a targeted edit.

Conversations stay in memory unless you type `/keep on` (Turkish `/hatırla aç`) in a folder. MODAI then keeps the last 12 turns in one owner-only file, with secrets redacted. The next time MODAI opens that folder, it restores turns up to 30 days old. `/keep off` deletes the file, and the strict privacy profile never writes one.

A model suggestion names only an installed LM Studio model that fits in measured free memory plus the memory the loaded model would release. MODAI never loads a model by itself.

## Reuse a verified repair across local models

[Reproduce the 6.7 Boltons and Inflection experiments](docs/experiments/project-replay.md)

**If a regression returns, MODAI can try the last verified correction before spending another model token.** Run Auto Mode in a clean, trusted Git project with a reproducible Python test. Describe the symptom in the language of your tests.

```bash
modai --auto-mode --discover --auto-model --low-memory --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet --resume-automatically \
  "Respect a custom separator when joining arguments. Keep quoted items and the default spacing intact."
```

After a successful clean delivery, the local index records fingerprints and a run reference for eligible edits. When another model is selected in the same workspace, MODAI checks the failing test again, matches the source, local imports, protected inputs and preceding repairs, then reconstructs a candidate from the current code. It checks the old receipt and patch digest and **reruns the tests**. A missing receipt, changed inputs or conflicting fixes block reuse. A rejected candidate leaves both model attempts available.

Use `modai --inspect-run RUN_ID` to check `experience_replay`. A `trial_passed` entry means the candidate passed its stage. Check `delivery.verdict` for the final result. Add `--no-project-memory` to a new task for an independent run. A replay may use zero inference tokens even when a model is selected.

Only a bounded set of edits can be reconstructed, including text methods, Boolean connectors, separators and guarded first-element slices. Project memory stays local and separate by workspace and privacy profile. Make a copy of any patch you need before deleting run history. The controller requires the original evidence to reuse a repair.

## Describe a failure without naming files

[Earlier two-file experiment](docs/experiments/task-discovery.md)

**Try this in a clean Git project whose code and tests you trust.** Describe the behavior in the vocabulary of the tests. For example, in a project that tracks the age of a change, run

```bash
modai --auto-mode --discover --auto-model --low-memory --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet --resume-automatically \
  "Fix history aging. The contribution of a change should halve each week and be shared across affected symbols."
```

For a broader search use `"Fix all failing tests"`. MODAI ranks eligible pytest checks and runs **up to 16** in a disposable Git copy. Before the local model can propose an edit, the controller must observe a failed assertion and a matching call to the project function on that line. When it finds no such pair it pauses without asking for a patch. A clean sample does not establish that the entire project passes.

Inspect the selected checks, observed targets, rejected attempts and delivery result with `modai --inspect-run RUN_ID`. To continue, keep the same model and permissions, remove `--discover` and replace the prompt with `--resume RUN_ID`. The harness rechecks earlier work and tests the combined patch in a fresh copy before export. Review the patch before applying it.

**Scope of this pilot** · Local solo Auto Mode, 1–12 Python files, one short top-level function with a single-line return per file. It supports direct literal assertions, including named arguments and simple Boolean parametrization. For a direct index error the traceback must identify a single eligible branch. Project commands and candidate code execute with your user permissions. Git isolation protects your working tree but provides no system sandbox. Use ordinary Auto Mode for cloud writers, refactoring or bugs without a reproducible test.

## Repair named Python functions in dependency order

[Reproduce the 6.5 two-file repair and memory tests](docs/experiments/staged-repair.md)

**Start with two failing tests in a trusted, clean Git repository.** Put one action and one `file.py:function` on each line. This example assumes `price` calls `amount` and both functions need repairs. Replace the paths and requirements with your own. Run `modai --calibrate` first for measured local routing, or replace `--auto-model` with `--gguf /path/to/model.gguf`.

```bash
modai --auto-mode --staged --auto-model --low-memory --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet --resume-automatically \
  "Fix app.py:price to double the amount
Fix core.py:amount to increment the input"
```

MODAI starts with the prerequisite. It observes a failing pytest assertion that calls the target, tries a model edit in a disposable copy and rechecks earlier stages. For direct literal examples, it also generates data cases and repeats them in reverse order. If a stage stalls, the isolated copy retains the accepted changes. Inspect the run, then resume with the original project, trust settings and model. Omit `--staged` on resume. The saved run already specifies the workflow.

```bash
modai --inspect-run RUN_ID
modai --auto-mode --allow-write --trust-project-commands --no-internet \
  --low-memory --num-ctx 4096 --resume RUN_ID
```

**Pilot boundaries.** This opt-in path supports 2–12 distinct Python files with short top-level functions, a single one-line return and directly relevant tests. Use ordinary Auto Mode for cycles, larger refactors, cloud writers or tasks that need exploration. Project tests and proposed code run with your user permissions. Git copies isolate tracked edits but do not sandbox execution. Review the exported patch before applying it.

**Model selection.** When several calibrated writers fit, `--auto-model` considers their size relative to physical memory, current memory pressure, calibration swap growth and recent pauses in this project. It prefers demonstrated quality within a risk tier. See `hardware_ranking` in `modai --explain-model "Fix app.py and core.py"` or the run inspection when comparable profiles exist. Explicit model choices remain pinned.

**Neural Memory Engine.** A matching file decision can now bypass full-text ranking. In a synthetic archive split across three project histories, the expected revision ranked first for 185 of 185 exact-key queries across 10,000,770 tokens. The experiment measured retrieval, including interrupted appends and conflicting revisions. The model context stayed at 4,096 tokens in the separate coding trials.

### Long tasks on small models

**Start by checking the plan.** Name the files you intend to change. The planner follows local Python and JavaScript/TypeScript imports through intermediate files. It puts prerequisites first and groups cycles into the same stage. You can inspect the plan without loading a model.

```bash
modai --plan "Update modai/updates.py and modai/__init__.py"
modai --memory-trace "version ordering"
modai --performance
```

**Run one local writer on a trusted, clean Git project.** The next example assumes your local models have been calibrated. Substitute your own files and task. Check the patch before applying it.

```bash
modai --auto-mode --auto-model --no-internet --low-memory --num-ctx 4096 \
  --resume-automatically --allow-write --trust-project-commands \
  "Fix rounding in src/orders.py and src/pricing.py. Preserve the public API."
```

- **Progress by dependency.** Auto Mode records file fingerprints, related checks and the current step. Changes to tracked inputs invalidate saved step evidence on resume. Suggested tests and edits alone cannot certify behavior. Final project verification and clean delivery still apply.
- **Rehearsal before generation.** With `--transfer-from auto`, the current failure must reproduce. In another disposable copy the adapted expression must pass the named test and up to two related checks from that test file. The writer still has to submit its own edit. Project commands run with your account's privileges.
- **Resource recovery.** After pressure, MODAI releases its own writer and looks for three quiet samples before retrying. Automatic routing can move to a freshly rechecked, calibrated smaller local writer. An explicit model stays pinned. With `--resume-automatically` one retry of the same writer is allowed at the context floor. If the host remains busy, keep the run ID and use `modai --resume RUN_ID` with the same permissions later.
- **Neural Memory Engine.** Retrieval follows the active file and its dependencies. Current decisions take precedence over general text. The byte budget caps the excerpts sent to a small model. The archive can be far larger than the model context.
- **Cost per verified delivery.** `--performance` reports measured seconds, retry cycles, tokens and available cost estimates per successful delivery, including the work spent on eligible failed repairs. With comparable reliability and at least two wins per writer, routing can use these costs to break ties. Cloud writers remain opt-in. Unknown prices never count as zero.

### Transfer a tested repair between models

An expensive model can demonstrate a small fix once. Neural Memory Engine can then offer a local model a **candidate expression** for a matching failure in the same project. This developer pilot runs on the Mac. It does not fine-tune a model. The learner still has to issue an edit, pass the chosen test and satisfy the normal project and clean delivery checks.

### Teach from a successful run

Start with a trusted Python Git repository and a completed, isolated Auto Mode run that changed one source file and passed clean pytest delivery. **Before applying its patch**, review the diff and choose a regression test. Use the run ID shown by MODAI. The example names below refer to the [controlled version-ordering regression](docs/experiments/model-transfer.md). The current MODAI release already passes this test and correctly refuses to learn it as a new failure.

```bash
export TEACHER_RUN='replace-with-your-successful-run-id'
modai --learn-repair "$TEACHER_RUN" --symbol modai/updates.py:version \
  --decision-test tests/test_macos_distribution.py::test_stable_release_only_and_numeric_versions \
  --trust-project-commands
modai --transfer-status "$TEACHER_RUN"
```

MODAI checks the run, project, privacy profile, original commit and patch digest. In two disposable checkouts the same test must call the function, fail with an assertion before the patch and pass after it. Skips, collection errors, unrelated tests and an already passing baseline do not qualify. Only grant command permission to trusted code. Git copies isolate project writes but project commands still run under your account.

### Reuse on a local model

When the failure recurs, check the status again. Name one function and one file. Keep the working tree clean.

```bash
modai --auto-mode --allow-write --trust-project-commands --no-internet --low-memory \
  --model lmstudio:google/gemma-4-e2b --num-ctx 4096 --transfer-from "$TEACHER_RUN" \
  "Fix numeric ordering in modai/updates.py. Change only the return expression of version(tag_text)."
```

For llama.cpp, replace the model option with `--gguf "/path/to/coder.gguf"`. Use `--transfer-from auto` to select among up to eight recent learned repairs for that symbol. Selection favors previous clean deliveries for the same learner, penalizes recorded rollbacks and uses median duration only after at least two verified samples. A paused run earns no success. Selection stops if no current example is eligible. The session pins the chosen run. For a comparison run, replace the entire transfer option with `--no-project-memory`.

After a resource pause, wait for memory pressure to clear and use `modai --resume RUN_ID` with the **learner's** ID. Keep the same local model and permissions. On a tight context budget MODAI omits optional recall first, then shortens the generated file listing for that request. It keeps the saved transcript, objective, policy, checkpoint and test instructions. If the live function and example still cannot fit, it stops before an edit.

The local prompt receives one bounded example using the current input expression. It excludes the teacher's conversation and other project notes. A new failure check runs before the first edit. For a successful scoped edit MODAI can proceed to independent delivery without spending another model call on a summary. Inspect the patch before applying it.

**Scope.** One top-level Python function, one ordinary positional parameter, one return expression and a small vocabulary of built-in transformations. The pilot permits an equivalent parameter rename or formatting change in the source AST. Changed tests, tracked dependencies, incompatible code or a missing teacher patch invalidate the example. Dynamic imports and external state remain outside the static fingerprint. Keep the original run locally. For a larger task, choose one independently testable function at a time.

[Read the real Codex and Claude transfers to Qwen and Gemma](docs/experiments/model-transfer.md) · [macOS install](#install-modai-on-macos)

## MODAI 6.2.0 · Developer pilot

**Your models change. Your project remembers.** Neural Memory Engine can now show which commit, Python symbol and pytest case support a project decision. If a relevant input changes, the old statement drops out of decision recall until you verify it again. A successful check means that the selected test passed and called the symbol. It cannot establish every claim in a note.

### Try a tested decision

In a clean checkout of this repository, use the following example. Review the code first. The verification command executes the selected project's pytest code in a separate Git copy with your user permissions.

```bash
modai --decision releaseOrder "Compare version components numerically." --affects modai/updates.py
modai --verify-decision releaseOrder --symbol modai/updates.py:version \
  --decision-test tests/test_macos_distribution.py::test_stable_release_only_and_numeric_versions \
  --trust-project-commands
modai --decision-status releaseOrder
modai --recall-decision "Review modai/updates.py"
```

The last two commands inspect local records without running tests. The receipt binds the decision revision to the source file, test, static local Python imports, selected config and dependency files, and parent decision revisions. An unrelated documentation edit can leave the receipt valid. A changed file, changed parent, failed test or missing input can withhold it and block dependent decisions. Rerun the verification command after reviewing changes. A decision with no check history stays available locally as an unverified note. The pilot handles one ordinary, non-parameterized pytest function or method per check. Dynamic imports, remote services and installed package versions can change independently.

### Compare memory on and off

Use the same clean starting commit in separate copies. Start with a small trusted repository. Each local Auto Mode task runs in an isolated checkout. The second command suppresses project notes, previous run summaries and long-term memory retrieval for a fresh task. The current task, source code, test evidence and session recovery still work. The setting follows the session on resume. This is a comparison switch, not a data deletion command.

```bash
modai --auto-mode --allow-write --trust-project-commands --low-memory --no-internet \
  --model lmstudio:google/gemma-4-e2b --num-ctx 4096 "Fix the failing release comparison in modai/updates.py"
modai --auto-mode --allow-write --trust-project-commands --low-memory --no-internet \
  --model lmstudio:google/gemma-4-e2b --num-ctx 4096 --no-project-memory "Fix the failing release comparison in modai/updates.py"
```

For an existing GGUF, replace `--model lmstudio:google/gemma-4-e2b` with `--gguf "/path/to/model.gguf"`. On small contexts MODAI can retain a short named Python definition with its original tool call. For a targeted offline edit, name the file and function, for example `Use edit to change only the return expression of version(value) in modai/updates.py`. The focused tool set excludes whole-file replacement. The normal test and clean replay gates still apply.

### Share a single reviewed decision

The cloud writer keeps the local archive off by default. If you already configured a cloud API writer and reviewed the decision text for disclosure, opt in with an exact revision, for example `--share-decision releaseOrder@1`. A stale, unverified or superseded revision is rejected. Specify the same selection when resuming. This option controls decision sharing. An authorized cloud writer can still receive its task, source excerpts and tool results. Keep private work offline.

```bash
modai --auto-mode --cloud-coder --allow-cloud --internet --allow-write \
  --trust-project-commands --share-decision releaseOrder@1 \
  "Review the version comparison in modai/updates.py"
```

**Pilot result on one seeded version-comparison bug.** Six of eight Auto Mode sessions reached clean delivery, one of them after an explicit resume. A seventh patch passed separate replay. Five patches also met the exact edit scope. Gemma added a helper line in both runs. MODAI now checks the surrounding code before writing when a focused local task explicitly asks to `change only the return expression` of a named Python function.

[Read the pilot measurements, interruptions and limits](docs/experiments/decision-pilot.md). These runs cannot establish a general speedup or guarantee unattended overnight completion, error-free code or billion-token recall.

## MODAI 6.1.1

Try a small local repair before pointing MODAI at your project. From an installed terminal run `modai demo --auto-model` with a local writer available. If you have a GGUF or a specific server model, use the [explicit examples](#first-local-repair). Model selection never authorizes cloud access. A model-backed demo saves its project under `~/.modai/demos/`. Each new demo creates a different folder. If your terminal closes or the Mac restarts, run the following from any directory.

```bash
modai demo --list-runs
```

This read-only command lists up to ten recent saved demos with a Studio command. For an unfinished demo, check that the old process has stopped and the folder is still trusted, then run the printed continuation command. The terminal needs the same user and MODAI installation data. A managed upgrade keeps these records. Avoid putting HOME or the data directory in temporary storage. Earlier temporary projects can only be listed while the original files are present.

In a 4,096-token local cart exercise on a 16 GiB M1 Pro, the 6.1.1 candidate resumed a Qwen2.5-Coder 1.5B session, discarded a displayed tool example and requested a new schema-constrained call from llama.cpp. The patch passed two tests and six acceptance checks, then clean replay. The successful attempt took 81.83 s including 2.16 s of clean verification. Gemma 4 E2B also passed after preloading and a quiet interval. On macOS, low-memory Auto Mode now checks for stable memory after it loads an LM Studio model. See the measurement notes for earlier interruptions, preload time and code review findings.

Studio keeps desktop actions on the Mac. In 6.1.1, a paired phone that sends a standard JSON note to the desktop-only endpoint receives a 404 response reliably, even when the request body arrives separately. No note is saved.

[**Watch the 1:06 phone walkthrough**](https://wearetheartmakers.github.io/modAI-local/#mobile) · [Türkçe altyazılı izle](https://wearetheartmakers.github.io/modAI-local/tr.html#mobile) · [6.1 measurements and limitations](docs/experiments/neural-memory.md)

### Neural Memory Engine

Which decision survived a project restart? Ask from the same working directory, even if you changed local models.

```bash
modai --memory-trace "cart"
modai --remember "Use integer cents for cart totals"
modai --memory
```

The trace searches the local transcript archive for this workspace and privacy profile. It shows up to four excerpts, their session IDs and byte offsets, why each was retrieved, and archive-wide exclusion counts. The last two commands manage explicit project notes separately. An empty trace in a new project is expected.

* Local Auto Mode indexes history on disk. After one migration it updates affected entries when a run changes. An explicit record such as `cart@2 timeout 30` outranks an older revision for that subject and field. Conflicting values at the same highest revision are withheld until resolved.
* New isolated runs enter cross-session transcript recall only after test evidence, independent delivery and a matching patch hash. During a run, its own unfinished context can still be used. Treat excerpts as historical evidence and recheck today's code.
* Studio shows last recall counts, revision matches and an estimated archive size when available. Full transcripts stay out of the dashboard. Keep terminal traces private.

In a synthetic 100,200-record test, all 100 identifier queries returned the expected revision first. No unverified run was returned. The index uses SQLite, fingerprints and deterministic revision rules. Optional semantic retrieval is separate. The feature does not train model weights or enlarge the native context window. Billion-token recall remains unmeasured.

### Studio and private phone control

[MIT license](LICENSE) · Copyright © 2026 Baran Güleşen · [Studio guide](docs/STUDIO_6.md)

Open Studio in a Git project. The default link shows test evidence, costs and active session controls. Opening a link does not grant permission to apply patches.

```bash
modai studio
```

For a trusted project, enable the Mac workspace. This allows local test execution and optional changes to your working tree after you review a patch and confirm.

```bash
modai studio --studio-run --trust-project-commands --studio-apply
```

1. Open the private link on the Mac. Use **Workspace → Find models**, then choose an installed local writer.
2. Save project decisions, add a task, review the next item and choose **Run next task**. One isolated local worker runs with a 4,096-token context and a one-hour limit.
3. Review **Delivery evidence**, compare **Changes / Before / After**, then confirm **Apply reviewed patch** if appropriate. Studio requires a verified patch, matching Git HEAD and a clean working tree. Changes remain unstaged.

For phone monitoring on a trusted LAN, configure your phone-trusted TLS certificate once using the [pairing guide](docs/STUDIO_6.md#private-phone-control). Launch `modai remote`, scan the two-minute QR code, compare six digits and approve on the Mac. To allow task messages, add `--studio-tasks`. To share eligible code previews, add `--studio-diff`. You can revoke a paired phone at any time.

**Resource protection.** Local Auto Mode monitors model calls while they are in flight. On macOS the guard checks active swapping, free memory, CPU load and thermal state. A wall-clock limit also covers streaming responses. A stopped call cannot apply a late tool edit. Check the saved session before resuming. [Thresholds and limitations](docs/STUDIO_6.md#continuous-resource-protection)

### First local repair

Auto Mode now uses task-specific calibration, live tool behaviour and verified project results when choosing eligible writers. It can pause under sustained Mac load. Run `modai --check-logins` to inspect native client sign-in status. This check does not grant cloud access. [Studio 6](docs/STUDIO_6.md) adds optional verified diff review and private LAN task control.

Try a disposable exercise with Git, llama.cpp's `llama-server` and your own local model. Replace the path before running.

```bash
modai --list-models
modai demo --gguf "$HOME/Models/coder.gguf"
```

With a running local model server, use `modai demo --model lmstudio:google/gemma-4-e2b` or your local Ollama model ID. `modai demo` alone prepares an example without running a model. Each invocation makes a fresh Git project with a discount bug. The preparation-only example uses a temporary directory. The model variant authorizes local edits and tests in an isolated copy with a 4,096-token context and an explicit sum check. The terminal prints a Studio command for the demo project. Review the saved diff before reusing the approach on real code.

[Report a reproducible problem](https://github.com/WeAreTheArtMakers/modAI-local/issues/new/choose) · [Share a local model result](https://github.com/WeAreTheArtMakers/modAI-local/discussions) · [Copyright © 2026 Baran Güleşen](COPYRIGHT)

## Install MODAI on macOS

[Download MODAI for Mac](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/modai-macos.zip) · [Releases and SHA-256 checksums](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest) · [Türkçe kurulum](#macos-için-hızlı-kurulum)

Unzip the download and open **Install MODAI.command**. You can also install from Terminal with one command. Use this only if you trust the published installer. You can download and inspect `install.sh` first.

```bash
curl -fsSL https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/install.sh | /bin/bash
```

Open a new terminal in any project folder, then type `modai`. To use the current shell immediately, run `export PATH="$HOME/.local/bin:$PATH"`. The menu opens in the current directory. Use `modai --shell` for a text prompt.

Every menu works with the arrow keys. Enter opens an item and Esc goes back one level; in a settings list Esc discards the unsaved draft. Numeric settings offer common values, so typing is optional. In the command screen, type `/` to see matching commands: ↑ ↓ select, Tab completes, Esc clears the line or returns to the menu. A general question is answered by the local model without file access. A question about the project gets a read-only answer that names the files it used. Only an explicit change request ("create", "fix", "update" …) starts a coding session with write access. If LM Studio's server is off, MODAI offers to start it on 127.0.0.1 before creating a run.

Only a request that names work starts a coding session: a change verb such as fix, create or add, or something to build such as a landing page. Everything else is answered without touching files, including greetings with a typo. Questions about MODAI itself, such as who are you, who made you or how do I use you, get an instant answer from MODAI. That answer names the model in use, the folder and the network state and lists ways to use MODAI, without asking the model to guess. If your wording reads as a question, `/task TASK` runs it as a task. Press Ctrl+C to stop a running task; the receipt still lists the changed files and `/undo` takes them back.

An answer does not end the conversation. A request typed under New task opens a conversation on the same screen; keep typing, and Esc returns to the menu. The local model sees the recent questions and answers, trimmed to fit its context window, so "why?" keeps its subject. A short follow-up to a live answer is rewritten into a full question and the rewrite is shown: after a forecast, "what about Ankara?", "tomorrow?" or "should I take an umbrella?" fetch the forecast again for the new place or day, and after an exchange rate "and euros?" or "and 250?" keep the other currency. Only the place, the days or the currencies reach the source, never the rest of the sentence. `/forget` clears the conversation. `/unload [MODEL]` removes LM Studio or Ollama models from memory and reports the memory freed. `/model` opens a picker; when another model is still in memory, MODAI offers to unload it first. The conversation lives in MODAI, not in the model, so the next model continues it and MODAI says how many questions were handed over. When the selected model is not loaded but another one is, MODAI offers to unload the other one and continue with your choice instead of loading both.

Ask where an answer came from and MODAI replies from its own record without asking the model. The source may be MODAI's own facts, this computer's clock, Open-Meteo or Frankfurter, the cited web sources or the files the model read. Every request to the local model fits the smaller of `num_ctx` and the context LM Studio loaded the model with. MODAI drops older turns first, then shortens file excerpts. If the engine still refuses, the message shows both token counts and MODAI retries once with the reported window. An answer cut at its length limit stays on screen, and `continue` asks for the rest. After an answer MODAI may name a clearly better installed model for that kind of request. The suggestion gives its size, the usable memory and the `/model` command to switch; MODAI never loads the model by itself. `/keep on` remembers this folder's conversation across sessions in an owner-only file with secrets redacted, and `/keep off` deletes it.

`/selftest` (or `modai --selftest`) checks MODAI on this computer with the selected model before you rely on it. It runs in a throwaway folder and touches no project file. It covers an identity question without the model, the write guard, a general question, a project question, a file task, `/undo` and, when the internet is on, live facts. The report card gives the time for each step and says what to do about any failure. It also notes when the model printed a tool call as Markdown and needed one schema-constrained retry. That retry is now on in every mode, including one-shot `modai "TASK"`; `--no-recover-tools` turns it off. A summary, translation or rewrite of "that" or "it" applies to the previous answer, not to files. When a run's checks fail, MODAI replays the static-site, browser and Python-quality checks on the folder as it was before the run. A failure that was already there is reported and left alone, and is never handed to the model to "repair". A failure the run introduced still blocks delivery. Repair tasks, failing tests, missing requested files and checks that could not run never count as old failures. A task that names one file and its exact text ("create hello.txt containing the line: …") ends as soon as MODAI has checked the file. Such a task may write only that file, and it is not complete until the file holds the text. The write guard compares every write with the file as you had it before the run. Two writes in a row cannot wipe it in steps. For a page it compares the words a reader sees, so a same-size page about something else, or a menu replaced by a placeholder, is refused. The refusal names the dropped words. Only an explicit "rewrite" or "from scratch" lifts the guard. When an edit's old text is not in the file, the error shows the closest real lines, numbered, for the model to copy. A website task must also reach the page: a page the task names ("add a toggle to index.html") has to change, and a new script or stylesheet has to be loaded by a page. Otherwise the run is not done, and MODAI tells the model which tag to add where. When the task only adds something, text the page had before the run must still be there. A button the run adds for a toggle or a switch must be handled by a script. The model gets the current text of the files the task names to change (up to 12 KB each), so it edits what is really there. Text appended after a page's </html> is refused. An edit whose old text differs from the file only in spacing ("<body >" for "<body>") is applied when the match is unique. When a page overflows on a phone or tablet because a flex row does not wrap, the browser check names that row and its item count. The repair request lists every CSS rule that sets the row to nowrap, including those inside @media, with file and line. When padding and border make a full-width box wider than its container (box-sizing: content-box), the check says so and asks for box-sizing: border-box. If the task names exactly one file and the model sends an edit without a path, the edit goes to that file; it still has to match the file's text. An empty edit object next to a real one is dropped instead of failing the whole call. An edit aimed at text that an earlier change in the same run removed gets an error that says so and shows how the file now ends.

`/model claude` (or `/model claude:opus`) brings Claude into the conversation through your Claude Code sign-in (your claude.ai subscription); no API key is needed. MODAI asks first and names what leaves the computer: your questions, the task, the files MODAI reads and tool output go to Anthropic. Claude only answers. MODAI keeps running the tools, the checks, the receipts and `/undo`. The Claude Code CLI runs as a plain model: its own tools, settings, MCP servers and session history are switched off, and every request shows in `/network` as api.anthropic.com. The local model stays selected; `/model MODEL` switches back. Website tasks ("a one-page website", "a web page", any `*.html`) now load the landing-page and frontend design skills. A tool call that a cloud model wraps in prose or writes as XML is never run; MODAI asks once for the plain JSON call. The browser check clicks a dark-mode or theme button once, as a visitor would, and fails when nothing visible changes. A cloud run is budgeted for the cloud model's window (160,000 tokens for Claude), never for the window a local model happens to be loaded with. Reading the same unchanged file a third time returns the full text again instead of a reminder to reuse it. MODAI's limits that keep this computer responsive (context window, bounded write chunks, memory and thermal guards) apply to local models only: a cloud model may write up to 60,000 characters at once. The cloud token budget guards money on API keys and does not apply to a Claude Code subscription. With Claude selected, the visual design review is Claude's too: the mobile and desktop screenshots travel inside the request (no file tools), and Claude's verdict can block delivery like a local vision model's. A local model is told it may write only as much at once as its reply limit can hold (about 2.5 characters per reply token, 4,000 to 16,000 characters); larger files continue with append. A page section whose only content is a note that content will come later ("<!-- Bread items will be added here -->") fails the check unless a script fills it.

**Design intelligence for websites.** With Claude selected, a request to create or redesign a website ("make me a website for my bakery") starts with an art direction. MODAI gives Claude its current, dated and sourced trends reference (`resources/skills/landing-page-design/references/trends.md`). Claude proposes three strongly different directions: palette, display and text fonts, layout signature, and one signature moment true to the business. You pick one in a menu. The builder follows it, puts every colour, font, spacing step and radius in `:root` tokens, and writes `DESIGN.md`. Claude then reviews the mobile and desktop screenshots as an award jury. A page that looks like a generic template gets one polish round with concrete CSS-level changes; after that a page scoring 7 or more is delivered and the remaining notes stay visible. Later edits, by Claude or by a small local model, read `DESIGN.md` first. They may not add colours or fonts outside it (the `design_system` check). `/design` shows which trends reference is in use; `/design trends` rewrites it from current sources, with their URLs, into `~/.modai/design/trends.md`. A cloud run gets up to eight repair turns and four jury reviews; a local run keeps three and two, to spare this computer. Pages may not show crude placeholders ("Placeholder:" labels, "00" figures, "00:00" hours): sample copy reads finished, unknown facts are left out or labelled once in a small "Sample content" note. The jury lists defects (clipping, overlap, low contrast), which always block, separately from elevations (taste), which earn at most two polish rounds before the page is delivered with the notes. A change task that only prints code in its reply is told that MODAI never copies printed code into files and asked once more to edit the file; such a task ("add … to index.html") is never "completed" without a changed file. For an "add …" task on a page, MODAI shows the model the page and one exact anchor line to insert before (`</main>`, a footer or `</body>`), so a small model writes only the new part instead of reprinting the page. Placeholder checks only count what the run introduced: a local edit is not blamed for text the page already had. An insertion that is already in the file is refused with "an earlier edit added it", so a model cannot add the same section again and again. When the work is done and checked but the model's closing note reads like a plan for it, MODAI shows its own summary of the changed files and passed checks instead.

Before the art direction, MODAI asks three short questions: what you sell, how it should feel, and where and when. Enter skips a question. The answers go into the directions and onto the page as facts, so sample copy is only needed for what you leave out. Design judgement sits on the stronger model: with `/model claude`, Opus proposes the art directions and chairs the design jury, while the session's model (Sonnet by default) writes the code. If Opus is unavailable, the session's model takes over. For an "add …" task, the recipe now also shows the page's own section skeleton (its section tag and heading classes) to copy, and says not to repeat an existing "Sample content" note. A page with a DESIGN.md keeps a visual baseline: after every run that passes all checks, MODAI stores the computed styles of the page's elements (font, size, weight, colour, background, radius) in `.modai/design/baseline.json`. The next edit may add elements but not change how existing ones look; that is the `style_drift` check. A task that asks for a new look ("redesign", "change the colours", "restyle") is exempt. The jury calls only visitor-visible breakage a defect (clipping, overlap, unreadable contrast, horizontal scrolling); space, balance and rhythm are elevations. Past the jury's review limit, a cloud-built page whose deterministic checks all pass is delivered with the jury's last points as notes. LM Studio loads a model on first use with its own default context, often 8,192 tokens. When MODAI unloads one model for another, it loads the new one itself with the session's context size (`context_size`), provided the model and that context fit in memory. With less than 4 GB to spare it uses 16,384 tokens; with less than 2 GB, or without a memory measurement, LM Studio's default stays. Small models sometimes copy line numbers ("47: ") into an edit or write newlines as backslash-n. When such an edit matches nothing, MODAI removes both and applies it, but only if the cited line numbers are the real ones and the text then matches exactly once.

**A designed site stays honest when a local model continues it.**

- MODAI saves the interview answers with the site in `.modai/design/facts.json`, and every later edit receives them.
- A change task that asks for things without naming them ("add three seasonal bakes") gets one question first: which ones, with prices? Enter writes sample items without prices, and Esc cancels.
- On a site MODAI designed, the page fails when a run adds prices, clock times or phone numbers the owner never gave. A "Sample content" note that labels them lets the page pass.
- A new section heading must follow the page's pattern: the class every heading shares and the accent they all use, such as one word in `<em>`. The model is told the pattern before it writes.
- `DESIGN.md` now holds copyable HTML for each component.
- An "add" task is done only when the part the run added shows the owner's facts the task gives. A page that is unchanged apart from spacing fails. A new section written on its own is answered with the edit call to use; sent again, it is inserted before `</main>`, with its own ids.

**Choosing and checking a design.** The three art directions also open as one preview page in the browser (`.modai/design/directions.html`). Each is shown as a small hero in its own palette and fonts. When the trends reference is more than 30 days old, MODAI offers to refresh it first.

The browser check finds text a visitor cannot read, without any vision model:

- text cut off by a box that hides overflow;
- blocks of text lying on each other.

Tickers, carousels, flip cards and positioned stickers are left alone. This is the local model's visual check. A second local vision model of about 6 GB would not fit next to the writer on a 16 GB Mac.

**Lower cloud cost.** A cloud request no longer resends the full text of files written before the last three model turns. The files are on disk, and the session record keeps everything. Only the first design-jury review uses Opus. A polish round that leaves the screenshots unchanged, or uses up its turns, is delivered with the jury's notes after the checks run again. A spent Claude subscription allowance is reported as such and not retried. A Claude reply with several complete tool calls runs them in order. A call to a tool that this phase does not grant is answered with the tools that are, and any other malformed call gets up to two corrections. When a rotated element overflows a phone screen, the repair hint names the rotation.

`/selftest all` (or `modai --selftest --all-models`) tests every installed LM Studio and Ollama chat model in turn and ranks them for this computer. A file task counts most, and among equals the faster model ranks first. Models that do not fit in measured memory are skipped with the reason, and so are models whose names mark their safety training as removed. Afterwards the models that were loaded are loaded again with their context. A question that names a Python or JavaScript API ("what is a tuple in Python?", "what does Array.map do in JavaScript?") is answered from local documentation and lists its sources. Python documentation comes from the installed interpreter's `pydoc`. JavaScript and DOM documentation comes from TypeScript's library files, which editors such as VS Code bundle; set `MODAI_TS_LIB` to use another copy. A task that changes no page, style, script or image no longer triggers a visual review.

Before a release, `scripts/tour/run_tour.py --model MODEL` drives the real terminal through a scripted tour: menu, questions, slash commands, a file task with `/undo`, memory and models, a documentation answer, `/selftest` and a reopened folder. It checks MODAI's own markers at every step and fails on any Python traceback or Turkish letter on an English screen. See `scripts/tour/README.md`.

Questions about current facts never start a coding session. A local model cannot know today's weather or prices, so MODAI fetches them and writes every number itself: weather from Open-Meteo (places found through OpenStreetMap Photon, which tolerates typos), exchange rates from the European Central Bank reference rate via Frankfurter, and the date and time from this computer's clock. Each answer names its source and fetch time. `/web QUESTION` searches the web, reads the top pages and lets the local model answer from them with numbered citations. MODAI then checks the answer: it warns when the answer cites nothing, cites a missing source or contains a number that appears in no source, and it prints the strongest source lines verbatim beneath it. When internet access is off, MODAI asks first and names the hosts that will be contacted. You can allow it for one question or for the session. If you decline, MODAI says it cannot answer instead of guessing. Only the question and the place or currency are sent; project files never leave the machine.

Every request in the terminal ends with a receipt line such as `Receipt · network: none · 1 file changed: notes.txt · undo: /undo RUN_ID`. It answers three questions: what reached the network, which files changed, and how to take the change back. `/undo [RUN_ID]` restores every file a run wrote to its state before the run, in any folder, with or without Git: edited files get their old bytes and permissions back and created files are removed. Undo is all or nothing. If any of those files changed after the run, MODAI lists them and touches nothing, so your later edits are never overwritten. Changes made by commands the agent ran (for example a build) are not covered. `/network` lists every connection MODAI opened beyond this computer in the session, with time, host and purpose. The ledger sits under the socket layer, so every library inside MODAI is covered. Only address and purpose are kept, never content, in an owner-only `memory/egress.jsonl`. The local model on 127.0.0.1 is not counted. Separate programs such as git, lms, codex and claude open their own connections and are outside the ledger.

```bash
cd "/path/to/project"
modai
```

The installer runs under your macOS account. It downloads a checked copy of uv, Python 3.12, locked packages and ripgrep. It leaves your model library alone. For local use, start LM Studio or Ollama, or provide a GGUF with llama.cpp installed. Git is needed for isolated tasks. Install Apple command line tools with `xcode-select --install` if Git is missing. For browser checks, install Chromium once with `"$HOME/.local/share/modai/current/.venv/bin/python" -m playwright install chromium`.

**Compatibility.** Tested on an Apple Silicon Mac. The Intel download path is included and awaits hardware testing. The shell installer has no Apple signature or notarization. If macOS warns you, stop and verify the official release and SHA-256. See [Apple’s guidance](https://support.apple.com/en-us/102445). [Sentinel](https://github.com/alienator88/Sentinel) is an optional third-party utility. It cannot verify the publisher. Keep system protections enabled. A network connection is needed for installation. The installer refuses to replace a different command at `~/.local/bin/modai`. If you use a source checkout, keep updating that checkout with Git or move its launcher aside before switching. Set `MODAI_NO_PROFILE=1` in the installer environment to manage PATH yourself.

### Installation video

The [2:08 setup guide](https://wearetheartmakers.github.io/modAI-local/#video) covers macOS installation, local models, Auto Mode, Studio, parallel tests, recovery, cloud review and patch inspection. The tutorial uses English speech synthesized locally with Kokoro. Choose **TR** for Turkish instructions and automatic Turkish subtitles. The player keeps your position across language changes when the browser permits session storage. The terminal language can be set independently with `modai --language en` or `modai --language tr`.

[![MODAI video guide](site/cover-en.jpg)](https://wearetheartmakers.github.io/modAI-local/#video)

### Update MODAI

```bash
modai --version
modai --check-update
modai --update
```

The installed interactive menu checks GitHub for stable releases at most once per day while internet access is enabled. No project files, task text or model data go into this check. Set `MODAI_UPDATE_CHECK=0` or launch with `--no-internet` to skip the notice. Only `--update` installs a newer release. It verifies the GitHub asset digest, prepares a separate version and switches after a startup check. Configuration and sessions live under `~/.local/share/modai/data`, project notes under `~/.modai`. The previous release remains under `~/.local/share/modai/previous`.

### Resume safely on a busy Mac

Auto Mode checks sustained system load before starting a checkout, at adaptive inference checks and before clean delivery. If the CLI shows `delivery_pending`, wait for load to fall, review the project commands and run `modai --recover-delivery RUN_ID --trust-project-commands`. MODAI checks the saved patch and replays it without another model call. A paused candidate is never counted as a success. [Load thresholds and local replay](docs/experiments/native-sessions.md)

### Choose a writer using verified results

```bash
modai --explain-model "Write tests for billing.py"
modai --auto-model --allow-write --trust-project-commands "Refactor billing.py and preserve behavior"
```

MODAI separates bug repair, compatibility, multi-file work, test writing, refactoring, performance and new features. It reads up to 250 recent run directories and keeps up to 12 matching outcomes per writer and scope. The data stays in local session records. No training or weight updates are involved.

For a trusted Git project, preview the same low-memory settings you will use for the task. The first command only explains the choice. The second permits edits in an isolated checkout and runs project commands.

```bash
task="Fix the KeyError in billing.py. Preserve the tests."
modai --explain-model --auto-mode --allow-write --trust-project-commands \
  --low-memory --num-ctx 4096 "$task"
modai --auto-model --auto-mode --allow-write --trust-project-commands \
  --low-memory --num-ctx 4096 --local-first --no-internet "$task"
modai --inspect-run RUN_ID
```

**Verified project experience** matches the task category, detected language, requested error class or acceptance rule when available, and local memory mode and context. The most specific matching file, folder, language or scenario with at least two observations across eligible writers and a successful repair can decide the choice. Look for `selection: verified_experience` and `experience.models` in the preview or under `model_plan` in a saved run. The score is `(passes + 1) / (attempts + 2)`. Ties favor more evidence, then shorter median time outside clean delivery. That time includes setup and focused checks.

MODAI rechecks the saved patch digest and base revision against the clean delivery record. Repeating one successful patch on the same base with the same model contributes one vote. A failed test replay can count after rollback. Missing tests, mixed writers and timeouts do not count as model failures. A missing or modified patch loses its vote. Calibration still limits eligible local writers and an explicit model choice is preserved.

With too few matches, the broader ranking gives project results double weight and caps older benchmark batches at six observations. Without usable evidence it falls back to calibration or the configured model. [Repository experiment and limitations](docs/experiments/project-experience.md) · [Measurements](docs/experiments/project-experience.json)

Cloud writers require a separate explicit pool. To preview the decision offline, list only providers you intend to use. Replace these example IDs with models available to your accounts. A new cloud coding task checks the selected key before creating a checkout. Auto Mode only credits a cloud writer when the provider confirms its identity. A missing key does not authorize trying another provider.

```bash
modai --explain-model --cloud-candidate openai:gpt-6.3-astra \
  --cloud-candidate anthropic:claude-opus-5-5 "Write tests for billing.py"
```

To run a new task, enable cloud coding in `/cloud setup` and configure the corresponding keys. The selected API receives the task and project context. Only trust reviewed projects. Costs can apply.

```bash
modai --auto-model --cloud-coder --internet --allow-cloud --allow-write \
  --trust-project-commands --cloud-token-budget 30000 \
  --cloud-candidate openai:gpt-6.3-astra --cloud-candidate anthropic:claude-opus-5-5 \
  "Write tests for billing.py"
```

Only the named writers compete. Insufficient evidence selects the first listed writer. The tool does not switch providers after an error. Local and cloud histories stay separate. To resume, configure the original provider and model and follow the [cloud writer instructions](#use-an-api-model-as-the-writer) without a new candidate pool. [Measured release results](docs/experiments/macos-540.md).

## Studio 6.0 verification and reports

Run `modai studio --studio-diff` for a read-only **Changes / Before / After** view of verified patch hunks. The default view omits source code. [Private phone control](docs/STUDIO_6.md#private-phone-control) requires a trusted LAN and TLS. Enable `--studio-tasks` separately for new queued instructions or to guide a paused offline Auto Mode session.

From your project folder, choose a saved session in `modai studio`. Check its discovery progress, delivery time, and patch fingerprint, then preview and save the report. For the same report in a terminal, replace `RUN_ID` with the session ID.

```bash
modai --studio-report RUN_ID > modai-evidence.md
```

The report reads saved evidence without invoking a model or executing project commands. It omits the project name, paths, prompts, code and model identifier. Review it before sharing. A **Verified patch** describes a saved isolated run and its matching exported patch. It does not certify the current checkout. [Evidence rules, limitations and release plan](docs/STUDIO_6.md)

## Cross-file repair memory in 5.10.0

Suppose `calc.py` imports `KEY` from `fields.py`, which gets the value from `settings.py`. Changing just `settings.py` can make yesterday's edit wrong. Local Auto Mode and `--repair-search` now group verified Python edits by the local modules they import, including indirect imports. In a four-commit example the two versions needed opposite edits. On each return visit the first candidate passed clean replay.

```bash
# Use a clean, trusted Python repository with a reproducible failure.
modai --repair-search --trust-project-commands --allow-write --search-budget 8
# Inspect a saved Auto Mode run.
modai --inspect-run RUN_ID
```

Look for `dependency_changed` in `solution_memory.reason` or `repair_memory.conditions`. It means the current function matches but no verified import snapshot matches. Old evidence without an import snapshot cannot rank an edit on its own. `exact` still requires verification. Set `MODAI_REPAIR_LEARNING=0` to opt out.

MODAI parses static Python imports in the project root and `src/` without loading project modules. It stores a digest. If the scan encounters a linked, unreadable or oversized dependency or exceeds its limits, normal search continues without that recommendation. Runtime imports, environment variables and installed package versions can still change behavior. [Measurements, limits and reproduction steps](docs/experiments/dependency-memory-5100.md).

[Support MODAI on GitHub Sponsors](https://github.com/sponsors/WeAreTheArtMakers)

## When MODAI can reuse a repair in 5.9.0

The same line can need different fixes when an earlier statement changes. In a small Python project, the same failing test needed `n + 2` in one version and `n + 4` in another. With a one-candidate budget, 5.9.0 selected the correct edit on both return visits. [Read the experiment and its limits](docs/experiments/repair-context-590.md).

Local Auto Mode and `--repair-search` now compare the enclosing function, its owner, the Python module and protected test snapshot. Blank lines and comments can move. A recommendation still requires current checks. You can inspect `repair_memory.conditions` by line with `modai --inspect-run RUN_ID` or read `solution_memory.reason` in a search report.

| Decision | Why MODAI made it |
| --- | --- |
| `exact` | The current code structure and protected checks match a successful repair. |
| `transfer` | The surrounding module changed. The same solution worked in at least two distinct module versions with the same function and test conditions. |
| `routine_changed` or `insufficient_contexts` | The function or protected conditions changed, or too few distinct versions support transfer. Ordinary search continues. |
| `contradicted` or `conflicting_solutions` | An applicable rejection or different successful solutions prevented a recommendation. |

A failed single-edit recommendation can be withdrawn even if the search runs out of candidates. Timeouts and missing test results do not count as rejections. In local Auto Mode, only a repeat of the same failure on the exact single edit can withdraw the hint. The 5.8 database upgrades locally. Old votes without recoverable evidence cannot influence the new ranking.

## Choose a previously verified repair in 5.8.0

When a Python regression returns, MODAI can try the approach that worked before. It builds the edit from the **current checkout**. The old patch is evidence for ranking. It never replaces a fresh test run.

First review the test commands in a clean, trusted Git project. For a failure you still need to find, ask a local writer to investigate.

```bash
modai --auto-mode --local-first --no-internet --allow-write \
  --trust-project-commands --model lmstudio:google/gemma-4-e2b \
  --num-ctx 4096 "Find reproducible bugs, fix them and run the tests"
modai --list-runs
modai --inspect-run RUN_ID
```

For an existing failing pytest case, you can also search small changes to the executed lines without loading a model.

```bash
modai --repair-search --search-budget 6 --allow-write --trust-project-commands
```

| Where to look | What the result means |
| --- | --- |
| `repair_memory.selection` in an Auto Mode run | A local clean delivery matched a supported diagnosis, method, source line, protected test and configuration. `adopted` shows whether the writer used the suggestion. It may choose another valid option or abstain. |
| `solution_memory` in the search report | `prioritized` means the preferred candidate ran first. `learned` means a new single-edit success was recorded after a stable replay. A line can move across commits. Changing the tests, contract or baseline results prevents reuse. |
| `delivery.verdict` and the exported patch | Inspect both before applying an Auto Mode result. A suggestion or a model response alone never confirms a repair. Repeating an identical patch adds no vote. |

Without a clear match, MODAI keeps the ordinary ordering. The tables hold hashes, outcomes and timestamps, up to 512 rows per database. Evidence expires from ranking after 90 days. Use `MODAI_REPAIR_LEARNING=0` to turn off this ranking and its writes. Existing failure memory, test ordering and session logs are separate. Local project history stays out of the normal [cloud writer flow](#use-an-api-model-as-the-writer).

In a small controlled project, a moved line took **one candidate instead of four** on the same revision. MODAI also reproduced an older two-method regression in its own repository without `--probe-inputs`. [See the measurements, model constraints and reproduction steps](docs/experiments/solution-selection-580.md).

## Learn which tests to run first in 5.7.0

A fix to one Python method can break a test that calls it indirectly. MODAI now remembers that relationship even when the writer later repairs the mistake in the same session. In a controlled MODAI checkout, the relevant parameterized test was missing from the first four static suggestions. The next bad change reached that test first and stopped after **1.32 seconds**. [Read the experiment and its limits](docs/experiments/change-history-570.md).

Start with a clean Git project whose commands you have reviewed. A local model and protected pytest tests are enough to use this feature. No separate training command is needed.

```bash
modai --auto-mode --local-first --no-internet --allow-write \
  --trust-project-commands "Fix a reproducible bug and run the tests"
modai --list-runs
modai --inspect-run RUN_ID
```

Replace `RUN_ID` with the saved identifier. Look under `verification.checks` for `pytest_impact` and its `details.change_history`. The entries show the current test name, the number of distinct failed source versions and the ranking score. For distributed delivery, `delivery.change_history` shows the priorities passed to the file scheduler.

| Stage | What happens |
| --- | --- |
| Candidate check | Up to three learned tests lead a four-test preflight. Pytest stops at the first failure. Protected checks, earlier confirmed regressions and static analysis supply the remaining candidates. |
| Clean delivery | Eligible independent workers start higher-risk files early, then use measured durations. The complete suite and acceptance checks still run for successful delivery. A model cannot override a failed check. |
| Next run | Each distinct failed source version contributes once per test. Its weight halves every seven days and is split across the functions changed together. The score only determines order. |

The new index under `~/.modai/projects` holds at most 256 associations per project path and privacy profile. It stores hashes, counts and times. It ignores evidence older than 30 days, changed tests and changed protected configuration. Current test selectors are reconstructed from the checkout. Parameter values, source, prompts and test logs are excluded from this index. This feature is for POSIX hosts and small, identifiable Python changes. Missing evidence leaves the existing checks in place.

Set `MODAI_TEST_LEARNING=0` to disable reads and writes for this index. Existing project notes, verified runs and duration history have separate storage. Use `MODAI_DELIVERY_WORKERS=1` if test files share resources.

## Faster clean delivery in 5.6.0

On a 16 GiB M1 Pro, three workers rechecked the same patch against all 810 tests in **233.25 seconds** with file timings, down from **279.72 seconds** with three workers on 5.5.0. The first isolated run took 247.82 seconds. These are individual runs under varying load. [See the controls, Gemma run and cloud checks](docs/experiments/distribution-560.md).

Use the following in a **trusted** repository whose test modules can run independently. From a clean checkout, review its test commands first.

```bash
MODAI_DELIVERY_WORKERS=adaptive modai --auto-mode --local-first --allow-write \
  --trust-project-commands --no-internet "Find and fix a reproducible bug"
```

With a saved patch, re-run verification without calling the model. Replace `RUN_ID` with the ID from `modai --list-runs`. Leave the original source revision and run directory intact.

```bash
MODAI_DELIVERY_WORKERS=adaptive modai --verify-delivery RUN_ID --trust-project-commands
```

## Recoverable runs and MODAI Studio

On an M1 Pro with 16 GiB, we interrupted Gemma 4 E2B at the delivery checkpoint. Restarting took 499.29 seconds and passed all 810 tests in the target 5.4.0 checkout. Token usage stayed at 353 and the exported patch matched the original candidate byte for byte.

Start in the clean root of a Git repository you trust. Review its test commands before granting permission. Auto Mode edits an isolated checkout and exports a patch for inspection. Your working tree stays untouched.

```bash
modai --overnight --resume-automatically --max-hours 12 \
  --local-first --model lmstudio:google/gemma-4-e2b --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet \
  "Find a reproducible bug, fix it and run the tests"
```

For automatic local selection, omit `--model`. Use `--intelligent` for a fresh Auto Mode job with measured model selection. Use `--overnight` with `--resume-automatically` for bounded recovery. Twelve hours is a ceiling. The job can finish much earlier.

| Situation | Action |
| --- | --- |
| Watch progress | Run `modai studio` in another terminal in the same folder. Open the private loopback link. The page shows live controls, recent sessions, peak context, memory samples, token accounting, cloud estimates, changed paths, checks and clean delivery. |
| Terminal closed during editing | Run `modai --overnight --resume-automatically --local-first --no-internet --allow-write --trust-project-commands --resume RUN_ID` from the original project. Use `modai --list-runs` to locate the ID. Reuse the original cloud consent and review options if applicable. |
| Interrupted verification or pytest timeout | Run `modai --recover-delivery RUN_ID --trust-project-commands`. This starts fresh verification of the saved candidate without calling a model. It checks the base, profile and patch digest. Changed inputs, ordinary test failures and missing permission cannot qualify as a pass. |
| Long background work on macOS | Use the [background commands](#overnight-coding-with-a-small-model) with `--overnight --resume-automatically` for a local job. A stopped process needs an explicit restart. Pause takes effect at the next turn boundary and the clock keeps running. |

Transient failures can wait 10, 30, 120 and 300 seconds, subject to the remaining cycles and original deadline. A longer provider retry interval is respected or the job stops. Paid writer requests only qualify for this automatic service retry on a rate limit. Missing credentials, exhausted budgets and ordinary assertion failures require separate handling. Auto Mode samples resource pressure before one optional retry of a timed-out pytest delivery.

**Small contexts.** The local archive, project decisions, relevant failures and digest-checked examples share a bounded extract. At 4,096 context tokens the extract has a 2,048-byte ceiling. This keeps the active prompt small even with a million-token history. Changed functions, previously reproduced cases and matching failed tests inform a short early check. A clean delivery still runs the full detected test suite. [Read the Mac measurements and limitations](docs/experiments/continuity-550.md).

### Optional second opinion with one local writer

Add `--local-first` to a trusted local task to keep one writer. Run live research separately from this mode. To enable a read-only cloud opinion, configure a provider and model with `/cloud setup`, supply the [provider credential](#optional-cloud-assistance) and set the current positive input and output rates in `MODAI_CLOUD_INPUT_USD_PER_MILLION` and `MODAI_CLOUD_OUTPUT_USD_PER_MILLION`. Select the guarded privacy profile. The model used for writing stays local.

```bash
modai --intelligent --local-first --allow-write --trust-project-commands \
  --internet --allow-cloud --cloud-budget-usd 2 --cloud-review \
  "Fix the failing invoice test and verify the result"
```

A repeated eligible failure can request one suggestion for the next local attempt. With `--cloud-review`, a separate approval of the exact patch is mandatory before clean delivery. Without the flag, a successful local run needs no cloud call. The opinion includes up to 420 task characters, selected check names and a text diff of at most 3,200 bytes across six paths. An oversized task cannot be approved from a partial description. Sensitive paths and obvious secrets are screened. Only enable this for code you may send to that provider.

The USD limit uses the configured rates and a reservation before each request. Provider billing can differ. Unknown usage prevents another opinion. A rejection, missing response, oversized review or insufficient budget blocks a required approval. Inspect the saved attempt before starting a revised task. For a cloud writer or parallel local advisers, use the [other execution modes](#choose-who-writes-the-code) separately.

[View the Studio dashboard](docs/experiments/studio-550.png)

## Choose who writes the code

Run `modai` in the project directory to pick a model or `modai --shell` for a text prompt. Use `/cloud setup` in the shell only if you want a provider. Start with one failing example and tell the writer which behavior must stay unchanged.

| Workflow | Writer | Good starting point |
| --- | --- | --- |
| Local GGUF | llama.cpp | [Open a model file directly](#run-a-gguf-directly-with-llamacpp). One private server process per active writer. |
| Local, no API account | LM Studio or Ollama | [Solo repair](#overnight-coding-with-a-small-model) with `--low-memory` or [compare installed engines](#calibrate-a-local-writer). On a longer project, [queue small tasks](#chain-small-tasks-in-one-project) with a test for each step. |
| Local with optional cloud research | Local model | [Hybrid mode](#optional-cloud-assistance) with an explicit budget. Review the data you permit the provider to receive. |
| Cloud API | OpenAI, Anthropic, Google or Groq | [Cloud writer](#use-an-api-model-as-the-writer) with protected tests and an isolated Git copy. Keep API keys out of prompts. |

On a larger machine, add [read-only advisors](#multiple-advisors-and-one-writer) for independent suggestions. One writer still owns the changes. Only enable project commands after reviewing the repository's test scripts.

## Calibrate a local writer

Run this once after installing a model or changing engines. The default compares one small installed model per available engine at 4,096 tokens. No account or API key is needed. This command uses built-in tasks and leaves the current project alone.

```bash
modai --list-models
modai --calibrate
modai --explain-model --low-memory --num-ctx 4096 "Fix invoice totals"
```

To compare specific models, repeat `--calibration-model` with IDs from the list. A single `--gguf` or `--model` also works. For a larger comparison, use the following command. It tests the contexts sequentially. The GPU layer list applies only to llama.cpp. The value `0` means CPU only.

```bash
modai --calibrate --calibration-contexts 4096,8192 --calibration-layers auto,0
```

### Check capabilities before a task

Run `--calibrate` separately. It tests two arithmetic repairs against eight cases each, then opens a temporary Python file and asks the model to read it, edit it, request a check and correct a newly failing boundary case. MODAI performs real file operations in that directory. A restricted expression interpreter checks the answers. The probe never executes model-generated code or the project's commands.

| JSON result | How to use it |
|---|---|
| `writer` | Both arithmetic repairs and all four tool steps passed through the normal tool protocol. Eligible for general local writing. |
| `guided` | At least one step required structured arguments. Automatic use is limited to supported, trusted low-memory Auto Mode repairs. A matching pytest failure must be reproduced first. |
| `unqualified` | A required check failed. Try a different model or engine. |
| `paused` or `skipped` | Check resource pressure or model occupancy. Close idle workloads and measure again. |

The JSON report includes stage attempts and timings, token usage, memory samples and swap growth. A guided result alone can return exit code 0 with `recommended: null`. Check `guided` separately. Cold measurements need idle engines. MODAI never pulls weights. During calibration it can spend up to 60 additional seconds waiting for transient memory pressure to clear. Persisting pressure pauses the measurement.

The last measured batch is stored with owner-only permissions at `~/.modai/calibration-v2.json`. Rerun calibration after upgrading from v1, changing the runtime or changing quantization. Profiles expire after 30 days and must match the hardware, installed model, context cap and available resources. `--auto-model` uses relevant project results among eligible candidates. A matching failed capability test excludes that writer from automatic selection. Explicit `--model` choices remain available.

On a 16 GiB M1 Pro at 4,096 tokens, Gemma 4 E2B passed the tool protocol. Qwen2.5-Coder 1.5B passed with structured assistance. Both produced the same verified patch for one synthetic missing-key bug. [Pilot, commands, failed attempts and limitations](docs/experiments/preflight-pilot.md) · [Measurements](docs/experiments/preflight-pilot.json)

### Adaptive routing during Auto Mode

In a clean Git repository whose test commands you trust, run calibration first, then start a repair.

```bash
modai --auto-model --auto-mode --local-first --no-internet --low-memory \
  --num-ctx 4096 --cycles 2 --allow-write --trust-project-commands \
  "Find and fix a bug in calibration. Keep the tests unchanged."
modai --performance
modai --inspect-run RUN_ID
```

Replace `RUN_ID` with the run identifier. Auto Mode tracks useful reads, edits, rejected replies and verification results per writer. After an unusable reply it asks for a smaller, valid action. A cached read cannot clear the error streak. A failing check after an edit can prompt a focused repair. A baseline failure or timeout alone cannot trigger a model change.

With the settings above, two consecutive unusable generations can spend **one** remaining cycle on a different local `writer`. MODAI checks the alternate's calibration, current resources, context limit, Git revision, working tree and protected tests again. It requires an unchanged isolated checkout and time left. It keeps the session and token accounting. This handoff never enables cloud access or overrides `--model`, an explicit fallback or a reviewer. If no eligible alternate exists, inspect the saved run before resuming.

Look for `adaptive_routing` in the run report. The last 24 decisions contain model identifiers and reason codes without prompts or tool arguments. When memory is tight after releasing the first writer, MODAI can wait up to ten two-second intervals before refreshing the candidate list. It keeps the original memory threshold and deadline. In low-memory reviews with at least 40 protected Python files, MODAI tries to release the local model it loaded before replaying the test. Existing user-loaded models stay in place.

On MODAI's own repository, Gemma 4 E2B and Qwen2.5-Coder 1.5B each produced a patch that passed all 932 tests on the benchmark revision. The first Qwen attempt failed and rolled back. In a separate two-test pilot, we deliberately cut two Qwen responses short. MODAI discarded both, rechecked memory and transferred the clean task to Gemma. Both tests passed in a 68.6-second run. [Reproduction, timings and limitations](docs/experiments/adaptive-routing.md) · [Run data](docs/experiments/adaptive-routing.json)

### Optional API calibration

After `/cloud setup`, opt in to a separate, potentially billable run with one configured API model.

```bash
modai --calibrate --cloud-coder --internet --allow-cloud --cloud-token-budget 6000
```

Only synthetic challenges and temporary example text are sent. This tests structured JSON responses, so a successful API rehearsal is labelled `guided`. It cannot change local recommendations. The token ceiling is the lowest of the configured budget, the requested budget and 12,000 tokens. Estimates use configured rates when available. Check the provider's billing console for actual charges. `missing_api_key` means the request stopped before inference.

In a clean Git project, inspect its test commands before granting permission. Start with one reproducible failure.

```bash
modai --auto-model --auto-mode --mode solo --low-memory --num-ctx 4096 \
  --allow-write --trust-project-commands "Fix invoice totals without changing tests"
```

Auto Mode checks memory before loading and before generation. Under sustained paging it can switch once to an automatically selected, verified model at least 10% smaller at the same or a smaller context. Otherwise it can lower a larger context to 4,096. If neither step helps, the run pauses with its checkpoint. Close other heavy processes and resume with the same permissions and `--resume RUN_ID` in place of the task. An explicit writer stays pinned.

[Measured on a 16 GiB M1 Pro](docs/experiments/local-calibration.md) · [Measurement record](docs/experiments/local-calibration.json)

## Look up primary sources before coding

For a library migration or a change in algorithm behavior, preview current evidence without starting a writer. The following examples fetch selected documentation using public HTTPS requests.

```bash
modai --research-topics
modai --research-only --internet "HTTPX timeouts and retry behavior"
modai --research-only --internet --research-topic heapq "priority queue heappush"
```

To apply the findings, start a new foreground coding task in a clean repository. Review the test scripts before granting command permission.

```bash
modai --auto-model --auto-mode --mode solo --num-ctx 4096 \
  --research --internet --allow-write --trust-project-commands \
  "Fix HTTPX timeout handling. Preserve the supported versions and add regression coverage."
```

- The brief matches up to three topics locally, or you can repeat `--research-topic NAME`. It uses a curated [catalog](modai/core/research.py) including Python algorithms, React hooks, library documentation and release notes. For supported packages it reads [PyPI release metadata](https://docs.pypi.org/api/json/) and shows simple version constraints from the project's `requirements.txt`. Check the installed runtime and lockfile before adopting newer APIs.
- If no topic matches the request, MODAI can choose one reference topic from the project root. It checks `pytest.ini` or `conftest.py`, recognized entries in `requirements.txt`, `tsconfig.json`, then `package.json`, in that order. The CLI marks this choice with `project →`. Check its relevance with `--research-only` or override it with `--research-topic NAME`.
- Only fixed public addresses leave the reference collector. It does not send a prompt, project code or credentials as a search query. Local research alone grants no cloud access. Existing cloud authorization, general browsing outside this mode and project script permissions are separate. Test scripts can access the network.
- The writer gets a bounded excerpt as untrusted reference data. The CLI prints the selected URLs. `modai --inspect-run RUN_ID` includes source status, fetch time, excerpt and digest. A source can be unavailable. If no usable reference is found, the research task stops before editing. A successful fetch does not establish applicability.
- After a successful patch and independent delivery replay, live excerpts become eligible for reuse in the same project for 24 hours. `--research` without `--internet` reads only this cache, including with `--low-memory`. The standalone preview never trains a model or populates the delivery cache. Old run records preserve their original evidence.
- Use vendor release information to plan supported updates and run regression tests. No dependency upgrade or installation takes place during research.

[Live documentation and offline reuse experiment](docs/experiments/local-calibration.md#live-reference-and-offline-reuse)

### Review a repository with live references

Run this in a clean Git checkout whose code and test commands you trust. This example authorizes writing in an isolated copy and running project code locally. The reference collector requires network access.

```bash
modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands \
  --mode solo --num-ctx 4096 --cycles 3 \
  "Find and reproduce one user-facing bug. Make the smallest fix. Keep existing tests unchanged."
```

**Several repairs in one delivery.** Ask to “find and fix multiple bugs” in a trusted, untargeted local solo review. MODAI can group up to three confirmed read-only tool issues in the same Python file. Each must reproduce twice. The writer proposes a bounded edit for each finding. An abstention cancels the group, and conflicting edits are rejected before writing. MODAI rechecks every finding against the combined change, then repeats those checks and runs the full suite in a clean Git copy. This avoids a full delivery per intermediate edit.

```bash
modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 --cycles 4 \
  "Inspect the project. Find and fix multiple bugs. Reproduce each one and keep existing tests unchanged."
```

These diagnostics use calls already made by protected pytest tests. They repeat a directory listing with different limits and compare equivalent regular expressions in ripgrep searches. A missing observation cannot pass. No `--probe-inputs` flag, target file or new test in the reviewed checkout is needed. The harness supplies these checks and narrows the edit choices. This is limited to supported API shapes. [Read the self-review and timing report](docs/experiments/batched-delivery.md).

**Which tests run first?** In a trusted Python repair with protected tests, MODAI reads the changed functions from the Git diff. It follows imports and callers for up to three hops and runs up to four connected pytest cases with `-x`. If one fails, the writer gets the failure before running a more expensive check. If an identifier cannot be collected, the normal suite runs. Missing graph data, explicit pytest filters and a discovery cap disable this extra selection. A passing priority check cannot replace full clean delivery.

**How can passing tests reveal a new bug?** MODAI can replay an existing read with slightly smaller, exact and slightly larger character budgets. For a small temporary search fixture, it can compare an exact match count with a one-row reduction. These checks detected a missing final line, a clipped line reported as complete and a search limit that hid omitted results. The model chooses among predefined edit strategies or abstains. Later deliveries can replay up to six relevant checks from verified runs when the implementation changes again and the protected test still matches. This needs no `--probe-inputs`. [Read the method, measurements and limits](docs/experiments/learned-delivery.md).

**How MODAI decides what to repair.** For a new, untargeted local solo review, MODAI connects Python functions to existing tests through imports and calls. It checks up to four hypotheses, with up to three related tests each. The first pass looks for locale-dependent reads of structured text, variable divisors and input conversions. It has a shared 45-second budget. Static matches only set priorities.

A test must fail consistently in separate clean checkouts before the model gets an edit request. If a normal control passes, MODAI can run the same tests with Python's `EncodingWarning` treated as an error only at the selected parser input lines. This checks a portability risk that a normal run may miss. MODAI replays the group after each edit, follows the same failure across up to three lines and runs the full suite for clean delivery. It skips the priority pass on resume, with a pytest selector or with `MODAI_REVIEW_MAX_TESTS` set.

If no candidate is confirmed, the resumable scan below continues. Repeated searches are skipped. A model claiming success without a reproduced failure cannot complete an open-ended repair. Use `modai --inspect-run RUN_ID` and look at `review_evidence` for the last 32 steps, including the hypothesis, test IDs, result and next action. An example sequence is `control → strict_encoding → clean_replay → candidate_verification → clean_delivery`.

On a 16 GiB M1 Pro, three separate reviews of MODAI produced five verified UTF-8 edits across the supervisor, report reader and Python repair code. Auto selection used Qwen2.5-Coder 1.5B in LM Studio. The first attempt missed a restart branch, which led to grouped replay. [Measurements and limits of the experiment](docs/experiments/evidence-review.md)

For an open-ended request to find and fix a bug, trusted local solo Auto Mode can run the repository's existing Python tests. It tries the C locale with Python UTF-8 mode disabled to catch platform-dependent failures. Each discovery pass runs for up to 180 seconds and stops at an application exception. MODAI reruns that exact test in a fresh copy before asking the model for an edit. Test-only failures are excluded from repair targets. If there is no reproducible exception, MODAI can inspect the source for further evidence.

The model receives the failing expression and parameter names when the runtime provides them. MODAI can follow up to three distinct lines in the same file if the same exception moves. Clean delivery replays the selected test under the original failure conditions and runs the full discovered suite in the normal environment. Review the result with `modai --inspect-run RUN_ID`.

**Resume long reviews.** A pass saves the last completed test position. If a test times out, the next pass retries that test. With `--cycles 3`, Auto Mode can start up to three additional passes while it makes progress and has time left. A paused review has no patch. In the same repository, replace `RUN_ID` with the ID printed at the pause. Research from the initial request stays with the run.

```bash
modai --inspect-run RUN_ID
modai --auto-model --auto-mode --allow-write --trust-project-commands \
  --mode solo --num-ctx 4096 --cycles 3 --resume RUN_ID
```

- `review_progress` tracks discovery only. A new revision, test selection or collection order resets the position. Use `MODAI_REVIEW_MAX_TESTS=20` to cap each discovery pass at 20 cases. The cap and cursor never shorten delivery checks.
- `modai --graph` reports how many files were parsed, reused or removed. MODAI checks file content and rebuilds import relationships. The project index and discovery position stay under `~/.modai/projects/`.
- With long memory enabled, a verified Python repair can suggest a strategy to another local model in the same project and privacy profile. The new model writes its own edit and repeats verification. Check `project_index` and `repair_memory` in the run report.

On a 16 GiB M1 Pro, MODAI reached all 638 tests after two timeouts without `--probe-inputs`. It found no reproducible application failure and left the checkout unchanged. Rebuilding the graph of 185 unchanged files took a median 34.01 ms with the index, down from 394.04 ms. [Test conditions, results and the separate Qwen-to-Gemma repair](docs/experiments/review-continuity.md)

**Optional input generation.** For a Python lookup that folds case and returns a list of labels, `--probe-inputs` can compare a tested string with a word from the root README. It checks the original and uppercase controls, then repeats a missing-label result separately. The writer can suggest a narrow character replacement. Review that assumption for your project's language with `modai --inspect-run RUN_ID`. A confirmed input failure skips the optional tracing pass. The isolated delivery check still runs the full discovered suite.

**Independent follow-up.** With no file, error, test or generated input supplied, Auto Mode found a new failure while copying source code containing Turkish characters. Qwen2.5-Coder 1.5B chose a one-line UTF-8 fix using 197 local tokens. Clean delivery passed in 276.10 seconds out of 475.96 seconds total. [Attempts, developer changes and measurements](docs/experiments/parallel-delivery.md).

If a trusted, untargeted review keeps reading the same unchanged lines, MODAI asks for a search. If that search yields nothing useful or the inspection budget runs out without a confirmed failure, it stops for review. A follow-up scan of the fixed repository found no second reproducible defect within the time limit. This is an inconclusive result.

**Measured on MODAI itself.** With no generated inputs, file hints or test selection, the harness reproduced a queue failure. Qwen2.5-Coder 1.5B in LM Studio chose two UTF-8 edits over two turns using 411 local tokens. The clean delivery check took 543.29 of 653.24 seconds. [Results and limits](docs/experiments/independent-review.md).

**Previous experiment with generated inputs.** On a 16 GiB M1 Pro, automatic selection chose Qwen2.5-Coder 1.5B in LM Studio. The general request alone did not produce a patch. After adding a targeted check for documented spellings, MODAI repaired a Turkish lookup in one line with 389 local tokens. Independent verification took 384.11 of 403.32 seconds. [Read the experiment and its limitations](docs/experiments/repository-self-review.md).

During open-ended inspection, an invalid local JSON tool request can be retried once per turn, including the second and later turns. Until the first change, the compatibility retry is limited to available inspection tools. Once a directory listing succeeds, retries move on to reading or searching files. If the next response is invalid, check the saved run before retrying. Project tests and acceptance checks still determine whether a patch can be delivered.

## Run a GGUF directly with llama.cpp

Use a **text or instruct GGUF** that you trust. MODAI runs the installed [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) over a private Unix socket. No Ollama or LM Studio service, model import, public port or account is required. Your original model stays in place.

On a new Mac, install the runtime and run setup once from the MODAI source directory. Existing MODAI installations only need `llama-server` on PATH or the executable path in `MODAI_LLAMA_SERVER`.

```bash
brew install llama.cpp
./setup.sh --llamacpp
```

From your project directory, set `MODEL` to an actual file. Check the model's response and tool support first. Only authorize commands in a clean Git project whose tests you trust.

```bash
MODEL="$HOME/Models/my-coder.gguf"
modai --gguf "$MODEL" --num-ctx 4096 doctor
modai --gguf "$MODEL" --num-ctx 4096 --mode solo --isolate --protect-tests \
  --allow-write --trust-project-commands \
  "Reproduce the failing test, fix the smallest cause and preserve the tests."
```

- `modai --list-models` and the model menu include GGUF files from `~/Models`, `~/.lmstudio/models` registered storage folders and directories in `MODAI_GGUF_DIR` (colon-separated). You can also use `--model "llamacpp:$MODEL"`. Select the main GGUF or its first shard. MLX weights still require a compatible backend such as LM Studio.
- The server loads on demand with one inference slot. `--low-memory` limits the context to at most 8,192 tokens and uses smaller processing batches. Start at 4,096. MODAI releases its server on task exit and pressure cooldown. A persistent memory warning is a reason to use a smaller quantization or model. Use `MODAI_LLAMA_GPU_LAYERS` to limit the number of layers on the GPU. The default is `auto`. A value of `0` runs on four CPU threads and may be much slower.
- Performance depends on quantization, available memory, prompt length and hardware. Compare the same task and model before changing defaults. A long project can span many small model calls.

For one failing Python function whose specification is known, use the [reproducible cart example](docs/experiments/gguf-delivery.md). With `--mode solo --isolate --allow-write --trust-project-commands --acceptance prices.py:total --oracle sum --finish-on-pass`, a single edit passed both verification rounds and independent replay in **31.34 seconds** on a 16 GiB M1 Pro. The prompt supplied the exact fix. The original Gemma E4B Auto Mode trials paused under active swap pressure. The [later local comparison](docs/experiments/local-calibration.md) uses smaller weights.

## Continue a project and verify delivery

```bash
modai --handoff
modai --memory
modai --list-runs
modai --inspect-run RUN_ID
```

The handoff shows the latest recorded outcome, prior verified work, failed check names, pending files and next action for this workspace and privacy profile. Isolated patches are checked against their saved SHA-256 before being listed as verified. A verified patch can still be awaiting review and application. Inspect it before starting dependent work.

To continue a paused local Auto Mode task with a different local writer, keep the same project and replace `RUN_ID` with its ID. Local-to-cloud promotion is never implicit. Cloud resumes require the same authorized provider and writer.

```bash
modai --gguf "$MODEL" --num-ctx 4096 --mode solo --low-memory \
  --auto-mode --allow-write --trust-project-commands --resume RUN_ID
```

**Independent delivery check.** For an isolated repair with trusted project commands, MODAI applies the candidate patch in a second clean clone of the original Git commit. It reruns discovered project commands with inherited `PYTEST_ADDOPTS` removed, checks protected tests, and replays current and inherited acceptance cases. It rejects changed bases, failing checks and altered patches. Auto Mode and cloud writing require project command trust to deliver a patch. Only installed dependencies are available. The clone does not include untracked files, ignored dependency folders or credentials from project files.

Repeat the check before applying the patch, from the same clean source revision. This command makes no model request. It accepts patches with a saved delivery fingerprint.

```bash
modai --verify-delivery RUN_ID --trust-project-commands
```

**Retry a delivery timeout without a second model call.** Keep the original clean revision and the isolated checkout. If the candidate checks passed and only the delivery pytest command timed out, MODAI can reconstruct the exact diff, check its saved SHA-256 fingerprint and run the entire verification again. A changed patch, a failed assertion or a missing checkout blocks recovery. The recheck prints a separate report. It leaves the old run, project and exports untouched. On a 16 GiB M1 Pro, the preserved three-fix candidate passed all 671 original tests and all three diagnostics in 618.11 seconds including checkout and integrity checks.

```bash
MODAI_PYTEST_TIMEOUT=900 modai --verify-delivery RUN_ID --trust-project-commands
```

A pass covers the discovered checks. Inspect `delivery.commands` and `delivery.checks` for coverage. A project without a test suite needs explicit acceptance examples or manual review.

### Persistent verification memory

**A project inside a folder called `build` could look empty.** Auto Mode reproduced the problem in both `ls` and `find` with an existing test, without `--probe-inputs`. Both tools now apply exclusions relative to the project root. The harness supplies the relocation check and guides the model to generate a path expression.

After a successful isolated Python review, MODAI indexes up to 64 verified runs per workspace and privacy profile. The local index stores a run identifier and hashes of the source path and final record. Keep the original run and exported patch. The index points to that evidence and becomes unusable if either is missing or changed. This lets a project keep its own history even after 250 newer sessions elsewhere.

Up to two previously relevant verified tests can fill available slots after the function-level matches in the four-test candidate check. MODAI checks the file, protected test fingerprint, profile and verified patch. Ordinary pytest reproductions can influence this order. Supported boundary checks also run again during clean delivery. A previous pass cannot certify a new patch.

Use `modai --inspect-run RUN_ID` to see `pytest_impact` → `details.remembered` when tests were recalled and `delivery.recalled_diagnostics` when earlier checks were replayed. [Reproduction and timing report](docs/experiments/verification-memory.md).

### One automatic retry after a pytest timeout

In a trusted, isolated Auto Mode run, MODAI saves the first timeout before checking macOS memory, swap activity, CPU load and the remaining task time. If pytest is the only project command and its process timeout is the only failure, MODAI can run the same patch **once more** in a fresh Git copy. It checks the original commit, patch hash and protected tests, then runs the entire suite without another model call. An assertion failure, a worker crash or a timeout message printed by a test cannot trigger this retry.

The task deadline stays fixed. Adaptive retries use at most two workers. Missing telemetry, sustained pressure or too little time leaves the candidate for inspection. Set `MODAI_DELIVERY_RETRY=0` to turn this off. Use `modai --inspect-run RUN_ID` to check `delivery.first_attempt`, `recovered_from_timeout`, `total_seconds` or `retry_skipped`. Only a complete pass allows export.

**Self-review without `--probe-inputs`.** A new check reproduced two errors in `read` and `grep`. Embedded form feeds and Unicode separators could change line numbers or clip a match. The harness generated the examples and applied the local model's choice of line handling. Under pressure, Auto Mode skipped the retry. A separate two-worker recheck of the same patch passed 724 tests and both examples in 528.61 seconds. [Self-review, controlled recovery and cloud comparison](docs/experiments/timeout-retry.md).

### How MODAI learns a delivery timeout

**Earlier self-review on a 16 GiB M1 Pro.** With LM Studio and Qwen2.5 Coder 1.5B, Auto Mode repaired three read and search bugs on the previous revision. The full 690-test suite passed in a clean copy. System load led to one worker and a 900-second budget. The pytest stage took 843.10 seconds. [See what the model and harness each did](docs/experiments/learned-delivery.md).

Leave `MODAI_PYTEST_TIMEOUT` unset to use the learned budget for a full clean pytest run. MODAI keeps up to 12 recent durations and timeout observations per workspace, privacy profile and Python environment. It favors runs with the same worker count. A timeout gives a lower bound on the time needed. The automatic budget ranges from 600 to 900 seconds, subject to any earlier task deadline. A large suite forced to run serially by resource pressure gets 900 seconds. An explicit `MODAI_PYTEST_TIMEOUT` of 1–900 seconds overrides the estimate.

```bash
modai --performance
modai --inspect-run RUN_ID
```

The performance panel shows the latest clean delivery with runtime data, including its duration, result and number of earlier checks replayed. It also shows the last saved budget, the 90th percentile of successful sample times and recent timeouts. Inspect `delivery.pytest_budget`, `delivery.timings`, `delivery.recalled_diagnostics` and the candidate's `pytest_impact` check for details. Stored durations contain no code or test output.

### Faster clean delivery for independent pytest modules

In one repeat on a 16 GiB M1 Pro, the same patch, one worker, 690 tests and three extra checks took **832.00 s** for clean delivery, down from **850.48 s**. The observed difference was 2.17%. System load varied. [Measurement details](docs/experiments/verification-memory.md).

**Earlier 604-test measurement on a 16 GiB M1 Pro.** Rechecking the same patch on the same commit with all 604 tests took 428.20 seconds with one worker and 294.87 seconds with two. That is 31.1% less wall time in one comparison. [Method, limitations and self-review results](docs/experiments/parallel-delivery.md).

In a later run, two workers took 265.69 s and four took 286.09 s for the same patch under changing load. More workers can slow delivery. For supported groups, three findings now share one complete suite run. [Measurements and limitations](docs/experiments/batched-delivery.md).

MODAI's own `pytest.ini` opts into `delivery_workers = adaptive`. Other projects keep their usual pytest command by default. To try parallel delivery for a saved patch, use a trusted checkout with independent test files and `pytest-xdist` installed in MODAI's Python environment.

```bash
MODAI_DELIVERY_WORKERS=adaptive modai --verify-delivery RUN_ID --trust-project-commands
MODAI_DELIVERY_WORKERS=2 modai --verify-delivery RUN_ID --trust-project-commands
MODAI_DELIVERY_WORKERS=1 modai --verify-delivery RUN_ID --trust-project-commands
```

**If the timeout remains unresolved**, keep the original isolated checkout and run directory. Inspect `modai --inspect-run RUN_ID`. Once memory pressure eases, run one of the commands above from the same clean repository. Use two workers only for independent test modules. The manual recheck preserves the original report, so save the new output separately. [Earlier two-worker recovery of 709 tests](docs/experiments/delivery-709-recheck.json).

To opt in for a repository, commit a `[modai]` section with `delivery_workers = 2` in the root `pytest.ini`. The environment setting takes precedence. Choose 2–4 workers for independent modules. Keep 1 for suites that share ports, databases, session fixtures or ordering across files. On macOS, detected memory pressure can reduce the count to one. MODAI also avoids nested workers and falls back to the original command when xdist is unavailable.

Concurrent top-level `adaptive` deliveries on the same POSIX account queue their pytest phases. `delivery.timings.pytest_queue` records the wait. On macOS, `adaptive` uses memory headroom, recent swap activity, CPU count and system load. It caps a 16 GiB machine at three workers and larger machines at four. Missing telemetry or severe pressure selects serial execution. Parallel runs and serial runs with at least 40 protected Python files can prepare a fresh checked-hash bytecode cache for Python and pytest imports. Child processes can reuse these imports within the command. Look for `delivery.pytest_runtime` (`checked_hash` or `cold`). Project imports remain isolated. If preparation fails, tests run cold. No cache survives the clean checkout. Look for `pytest_counts` when pytest reports a summary and `replayed_diagnostics` for a group.

For POSIX delivery with at least eight protected Python files and two or more workers, each pytest process starts in its own Git copy of the same staged patch. MODAI checks the worker locations, the ordered test collection, setup, call or setup skip, teardown, file ownership, Git state and protected files. Checkouts separate files. They still share the host, network, user account and external services. Insufficient estimated disk space causes serial verification. Set `MODAI_DELIVERY_WORKERS=1` for shared resources. To compare with the previous parallel layout, set `MODAI_DELIVERY_ISOLATION=0`.

The first run groups tests by file. After a successful delivery MODAI stores hashed module names, protected file fingerprints and elapsed times under the local project profile. It uses those times to schedule expensive modules early. Modified files lose their estimates. Look for `delivery.distribution` in the saved run, including the test-list digest, collected count, and test counts and active time per process. A zero exit status alone cannot complete an isolated run with missing evidence.

Parallel delivery assigns whole files to workers. The targeted reproduction, full suite, protected-file checks and acceptance cases still run. A worker or test failure blocks delivery. No previous test result substitutes for a fresh run. Use `modai --inspect-run RUN_ID` to see `delivery.timings`, `pytest_workers` and `pytest_mode`. The recheck command prints its own measurements without changing the original report.

## Overnight coding with a small model

For new installs, the interactive interface starts in English. Existing language choices are preserved. Run `modai --language tr` for Turkish. Start in a clean, trusted Git repository. Inspect the tests before allowing local commands. A Git copy protects your working tree, but project code still runs on your computer.

In `modai --shell`, type `/help` to see available commands or `/exit` to quit.

```bash
modai --list-models
modai --model lmstudio:google/gemma-4-e2b doctor
modai --remember "All totals include negative discounts. Keep prices in cents."
modai --memory
modai --locate --data-flow --trust-project-commands
caffeinate -i modai --auto-mode --allow-write --trust-project-commands \
  --model lmstudio:google/gemma-4-e2b --mode solo --low-memory --num-ctx 4096 \
  --max-hours 0.5 --cycles 2 --finish-on-pass --acceptance prices.py:total --oracle sum \
  "Fix total in prices.py to sum all items, including discounts. Preserve tests."
```

Use the example oracle only for a function that should sum a list. For an open-ended task omit `--finish-on-pass`, `--acceptance` and `--oracle`. For this foreground command, leave the terminal open and the Mac awake. See the background option below to close Terminal. The example allows 30 minutes. Eight hours is optional. A completed task, safety stop or exhausted budget can end the session earlier. A running model call or check may finish after the limit.

### Resume after an interrupted edit

With a local writer, `--auto-mode`, `--low-memory` or `--recover-tools` enables one fresh generation per affected model turn when time and context allow. If a native call is cut off or its arguments contain malformed JSON, the entire batch is discarded before execution. A second broken call in the same turn stops the attempt with `needs_attention`. The transcript remains available. A connection timeout has its own retry limit. Cloud writers do not automatically repeat paid calls through this recovery path.

Inspect the last check and the diff first. For a resumable run started with the solo LM Studio example above, replace `RUN_ID` with its actual ID and reauthorize the same permissions.

```bash
modai --list-runs
modai --inspect-run RUN_ID
modai --auto-mode --allow-write --trust-project-commands --mode solo \
  --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 4096 --resume RUN_ID
```

In [three controlled Gemma trials](docs/experiments/self-audit.md), two repairs passed their tests. In the third, a repeated cut left the second file unchanged and its test correctly stayed red. Before applying a patch, review the diff and rerun the unfiltered suite in a clean copy.

### Audit a Python repository with Gemma

Start LM Studio's local server and install the model. Run this in a clean Git checkout whose code and tests you trust. The command allows local execution, including imports and calls with generated arguments. Use a disposable environment for projects that can touch external services or real data.

```bash
modai --auto-mode --allow-write --trust-project-commands --probe-inputs \
  --mode solo --low-memory --model lmstudio:google/gemma-4-e2b \
  --num-ctx 8192 --cycles 1 --max-hours 0.5 \
  "Find and fix one reproducible bug. Preserve valid behavior and leave tests unchanged."
```

`--probe-inputs` is an optional local foreground check for open-ended tasks. It looks for direct Python assertions that pass literal strings to an imported function with both successful and `None` results. It perturbs numeric fields, replays a crash separately and treats returning `None` as a **hypothesis** to review. The low-memory writer can propose up to eight replacement lines at the observed location. A failing example stops that candidate before the expensive suite. A passing example still requires normal verification. If neither a crash nor a spelling mismatch is reproducible, ordinary inspection continues. For a known target use `--acceptance` instead.

Use `modai --inspect-run RUN_ID` to review the isolated changes. Check the [self-audit measurements](docs/experiments/self-audit.md) for the difference between model discovery and automated input testing.

- The default pytest timeout is 600 seconds. Clean delivery can raise it to 900 seconds using local history and resource limits. Values are bounded to 1–900 seconds. Explicit tool timeouts take precedence. Trace and candidate trials also respect the remaining time.
- Auto Mode skips automatic line tracing above 12 protected Python files unless a pytest selector is present. Explicit `--locate` still runs. To investigate a subset, prefix a command with `PYTEST_ADDOPTS="-k test_name"`. Trace and candidate search share `-k` and `-m` filters. **A filtered pass covers only that subset.** Clear the variable and rerun the full suite before release.
- With thinking disabled, MODAI requests `reasoning_effort=none` only when the LM Studio catalog advertises optional reasoning. A cut-off repair response can be retried once with a shorter prompt. Partial tool calls are discarded. A stale edit can return nearby source lines, but writing still requires one exact match.

| Tool | What to check |
| --- | --- |
| `modai --knowledge-graph prices.py` | Historical links between attempts, changed files, suspected functions, decision revisions, protected tests and errors. The graph retains the latest 500 attempts per project and privacy profile. A protected test may not have run. |
| `modai --locate --data-flow --trust-project-commands` | Failing pytest calls, return sites and possible scalar argument links within one caller. Shared constants can coincide. Trace output omits runtime values. |
| `modai --performance` and `modai --resources` | Project history and current system pressure. Close heavy applications before increasing context or switching models. |
| `modai --live`, `modai --list-runs`, `modai --inspect-run RUN_ID` | Progress, inspection and the patch path. Review the diff and rerun project tests before applying. |
| `modai --auto-mode --allow-write --resume RUN_ID` | Continue a saved session from the same project. Re-authorize any required trusted commands or fallback settings. |

Auto mode keeps a journal of managed writes. After failed checks it restores the last verified content or the original baseline. A hash mismatch stops restoration before overwriting an external edit. A pause preserves pending work. After a model stalls on an eligible Python repair, MODAI can try up to six small syntax-tree changes, including operator, integer, slice and call edits in fresh copies. This requires explicit project command trust, reproducible failures, a clean candidate baseline and remaining time. A replayed candidate goes back through the coding harness and its quality gates. The source project is never automatically patched.

Use `--auto-model` in place of `--model` for history-based selection. With two or more tested results per model for the same oracle, task category and language, the latest 12 matching results take precedence over broader project history. Inspect the evidence using `--explain-model` with the same target, oracle and prompt. To approve one local escalation, add `--fallback-model lmstudio:SECOND_MODEL_ID` using an installed model you have tested on your machine. Auto mode only switches once and requires that choice again on resume if the switch is still pending. It cannot infer model strength from size alone. Low-memory mode keeps network tools off. Cloud research remains available separately with [explicit authorization](#optional-cloud-assistance).

### Stop when the repair is proven

`--finish-on-pass` is for a single existing Python function with a reproducible failing case and protected pytest tests. In Auto Mode or explicitly trusted isolated local solo mode, a changed target, unchanged Git base and index, and two fresh passing rounds are required. Each round includes pytest, the frozen acceptance cases, test integrity and all inherited contracts. Extra files, pending user input or a changed target between checks prevent the shortcut. A green result covers the specified behavior. Check the diff against any requirements outside those tests.

On a 16 GiB M1 Pro, Gemma 4 E2B finished the background cart case in **62.281 seconds** with **5,170 local tokens**. In a separate four-step Git fixture it delivered one cumulative patch in **270.234 seconds** of summed task time, with **22,472 local tokens** and **zero cloud tokens**. The final replay passed all four tests and hidden integration checks. [Evidence, real-repository trials and scope](docs/experiments/completion.md).

### Chain small tasks in one project

Use a clean project with the example functions and tests, or substitute your own targets. Copy the first job's `id` into `PARENT_ID`. The offline worker processes the project's existing queue in order.

```bash
modai --enqueue --finish-on-pass --acceptance prices.py:total --oracle sum \
  "Fix total in prices.py to include discounts."
modai --enqueue --after PARENT_ID --finish-on-pass --acceptance balance.py:gap --oracle gap \
  "Fix gap in balance.py to return the absolute difference."
modai --queue
modai --queue-run 2 --auto-mode --allow-write --trust-project-commands \
  --model lmstudio:google/gemma-4-e2b --mode solo --low-memory --num-ctx 4096 --max-hours 1
```

A child inherits the hash-checked cumulative patch and up to 32 earlier acceptance contracts. Review and apply the last patch once. A failed dependency blocks its children. To remember a decision across tasks, use `modai --decision request "Timeout after 10 seconds"` and `modai --recall-decision "Zaman aşımı"`. The offline matcher uses a small English/Turkish vocabulary, current revisions and parent links. Explicit keys and file dependencies take priority. Long-memory runs include matching decisions automatically.

### Run a bounded repair after closing Terminal

On macOS, start in the project directory with a clean Git checkout. Start LM Studio's local server and download the model first. Use a repository whose test commands you trust. The task can run project code with your account's permissions. Keep secrets out of prompts and review logs locally.

```bash
modai --background --auto-mode --allow-write --trust-project-commands \
  --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 4096 \
  --mode solo --cycles 2 --max-hours 0.5 \
  "Find the cause of failing Python tests. Fix production code and preserve tests."

modai --jobs
modai --inspect-run RUN_ID
```

The launcher returns a job ID. Run `modai --jobs` in the same project for status, log location and the **run ID** once the harness starts. Only a verified run can export a patch. Inspect the patch, run `git apply --check /path/to/changes.patch` and test it on a review branch. A submitted job may still fail. The per-user launchd job uses `caffeinate -i` and runs once while logged in. Keep the lid open and power connected. Logout, reboot, forced sleep or stopping the model server can interrupt it. After interruption, use the saved run ID with `--resume` and reauthorize trusted commands. The background launcher accepts local auto mode only. Foreground [optional cloud assistance](#optional-cloud-assistance) remains available.

### Recover a tested version after a model stalls

Auto mode with trusted project commands attempts recovery on eligible stalled single-file repairs. Look for `RECOVERED FOR REVIEW` or the `recovery` field in `--inspect-run`. Recovery produces a separate candidate and keeps the original status. Dependent jobs do not use this shortcut.

For manual replay, if a protected isolated Python run ends in `needs_attention` or `paused` after passing its explicit acceptance target, you can recover the verified version of that single file. Keep the same clean project and Git revision. This path requires a trusted test suite and uses no inference.

```bash
modai --recover-verified RUN_ID --allow-write --trust-project-commands
```

MODAI checks the saved hash, reproduces the failure, then replays the earlier candidate twice in clean copies with pytest and the original acceptance cases. A successful search writes a separate review patch. It leaves the project, the later attempted edit and the job status untouched. If no verified checkpoint exists, inspect the failure and try the bounded search below.

### How failed repairs guide the next attempt

- `modai --locate --data-flow --trust-project-commands` ranks executed Python lines and extracts small, literal input/output examples from failing pytest functions. Auto mode can use those examples as hints. No expected values are inferred from arbitrary code.
- `modai --repair-search --search-budget 6 --allow-write --trust-project-commands` tests small edits on clean copies. The search interleaves different edit types, moves families with recorded failures later and skips identical known failures for seven days. The report lists skipped candidates and reasons. A different commit resets exact rejection skips. Verified choices can transfer across commits only with matching protected tests, acceptance contract, baseline results and current edits. A failed single edit can still be tested in a pair. Timeouts and blocked tests stay eligible.
- A recovered multi-file candidate is checked as a group. The journal stores original bytes before applying it in the isolated checkout. Write errors trigger rollback. Resume checks interrupted writes. An external edit stops automatic restoration for review.
- For a small single-file repair with an explicit acceptance target, low-memory solo auto mode can ask the model once whether any work remains after pytest, acceptance and test integrity pass. A completion decision still goes through final verification. A missing or unclear decision leaves normal coding enabled.
- Adaptive local runs reduce the context cap at attempt boundaries and space calls under memory or thermal pressure. Repeated actions reduce the history and tool excerpts and increase the pause between calls. Fresh progress clears the repetition delay. Two healthy readings lift the throttle. Severe pressure can still pause work. The active model's allocated window may be larger than the prompt budget.

On a 16 GiB M1 Pro, the 4,096-token Gemma 4 E2B search repaired **2 of 10** historical faults in each of two rounds without a supplied line. Round two skipped all 27 known failed edits. An extra targeted retry fixed one further case. In two separate cart jobs, Gemma made a passing edit but did not finish autonomously. Both earlier patches were recovered and independently retested with `--recover-verified`. In 1,110,174 tokens of real Git history, 10 of 12 English questions returned the expected commit among the first five excerpts. Start with a short, bounded run and extend it only when tests show progress.

[Measured repairs, retrieval and limitations](docs/experiments/autonomous.md) · [Git history queries](docs/experiments/git-history.json)

**Türkçe kısa kullanım** · Temiz ve güvendiğiniz proje klasöründe yukarıdaki komutu çalıştırın. Görevi Türkçe yazabilirsiniz. Terminali kapattıktan sonra aynı klasörde `modai --jobs` ile durumu kontrol edin. `modai --inspect-run RUN_ID` ile test kanıtlarını inceleyin. Başarısız yamalar tekrar denenmeden önce geçmiş sonuçlar kontrol edilir. Mac oturumunu açık tutun. Önce 30 dakikalık bir sınır ve iki ek deneme kullanın. Süreyi yalnızca ilerleme varsa uzatın.

### What ran overnight

[Eight-hour results](docs/experiments/soak-8h.json) · [Method and limitations](docs/experiments/replay.md) · [Live panel run](docs/experiments/panel-smoke.json)

On a 16 GiB M1 Pro, LM Studio and Gemma 4 E2B completed **48/48** scheduled cart repairs over eight hours. Each ran in a fresh Git copy at a 6,144-token context. All 48 patches passed hidden-input replay and applied cleanly in dry runs. The originals stayed clean. Median trial time was 75 seconds. Local usage totaled 501,655 tokens across requests, with zero cloud tokens.

The clock included idle time between ten-minute starts. Active trial time totaled about 79 minutes. These were variations of one fault with a known sum oracle. The soak used the frozen [starting revision](https://github.com/WeAreTheArtMakers/modAI-local/commit/fe9fae602b6adb5627132143ba92a7e6845688f9). The new controls and recovery paths were tested separately. One continuous eight-hour coding task and a million-token native context remain untested here.

[Repository results](docs/experiments/repository-replay.json) show that 98 of 100 historical faults reproduced with their upstream fixes. In a separate ten-case experiment with the faulty line identified, Gemma’s free-form proposals passed 0/10. Bounded edit search passed 3/10 on repeat testing. Two had only one candidate. The model ranked the passing option first in the third.

[Run the 100-case repository lab and eight-hour soak](docs/experiments/replay.md). These optional experiments require additional disk space and time. The repository lab uses Docker.

### Monitor from another device

In a second terminal in the same project, run `modai --panel` and open the private terminal link. The default is loopback only. For a phone or tablet on your private LAN, use the computer’s private IPv4 address and a TLS certificate trusted by the device for that address.

```bash
modai --panel --panel-host 192.168.1.20 --panel-port 8765 \
  --panel-cert /path/to/certificate.pem --panel-key /path/to/private-key.pem
```

The link grants live control. Keep it private and reopen it after a page reload. The panel shows the current model turn and only allows pause or resume on a running auto-mode attempt. Pause takes effect at the next turn boundary. The deadline still runs while paused. Resume before closing the panel with Ctrl+C. Saved sessions use the terminal resume command above. No cloud account, public tunnel or GitHub Pages connection is needed.

### Optional cloud assistance

Configure a provider in the terminal with `/cloud setup`. Never paste the key into the website or task. Explicit hybrid mode keeps the writer local. Provider requests can incur charges.

```bash
modai --auto-mode --allow-write --trust-project-commands --mode orchestra --internet --allow-cloud \
  --cloud-token-budget 10000 "Review the discount logic and fix prices.py"
```

### Multiple advisors and one writer

```bash
modai --mode orchestra --advisors 4 --isolate --protect-tests \
  --allow-write --trust-project-commands "Fix receipt rounding and check compatibility"
```

`--advisors 1` through `4` add architecture, tests, compatibility and reliability in order. They receive the task, have no tools and return short suggestions. One writer owns the files. `MODAI_MAX_PARALLEL_AGENTS` caps concurrency. Low-memory mode, managed local loading, detected RAM up to 16 GiB or low free memory serialize local advice. A capable backend can handle parallel requests. Incomplete local reports are discarded. The writer can continue without them. On the same cart fixture, two local advisors plus the writer took 119.862 seconds and 5,546 tokens. Solo used fewer tokens. Check `advisors.workers` and `advisors.completed` in `--inspect-run`. Use `--review-model` with a distinct installed model for an independent local reviewer.

### Use an API model as the writer

After `/cloud setup`, run this in a clean, trusted Git project. You can also configure `MODAI_CLOUD_ENABLED=true`, `MODAI_CLOUD_PROVIDER` and `MODAI_CLOUD_MODEL` with the corresponding `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY` or `GROQ_API_KEY` in your environment. Choose a model that follows JSON tool instructions.

```bash
modai --cloud-coder --internet --allow-cloud --allow-write \
  --trust-project-commands --advisors 3 --cloud-token-budget 30000 \
  "Fix rounding in receipt.py. Preserve tests."
```

**Data and cost** · `--cloud-coder` sends the task, coding instructions, project context, file excerpts and tool results to the configured provider. Review the project for confidential data first. Redaction is best effort. Each advisor can add a paid call. Usage is checked after responses and concurrent calls can exceed a limit. Check provider billing independently. This mode uses an isolated checkout and protected tests. It requires separate project-command trust for tests. It cannot be combined with low-memory mode, offline queues, background jobs or local orchestra mode. To resume, repeat the authorization flags and the same provider, model, project and auto-mode choice with `--resume RUN_ID` in place of the prompt. Keep the token budget above recorded usage. The local and hybrid paths remain available without `--cloud-coder`.

### Check ChatGPT and Claude Code sign-ins

Run `modai --check-logins` or type `/cloud logins` in `modai --shell`. The check asks the native clients for their sign-in method from an empty directory. It makes no model request, prints no account identifiers and does not enable cloud writing. Exit status 0 means at least one client reported `chatgpt` or `claude.ai`. Check each line separately. For a signed-out client, use `codex login` or `claude auth login` in your own terminal and repeat the check.

The optional CLI benchmark below checks the session first and excludes environment API keys. It stops on an API-key, signed-out or unknown status. It uses a fixed prompt and can consume plan quota. `--cloud-coder` continues to require separate API credentials. MODAI does not import subscription tokens. [Measurements and limits](docs/experiments/native-sessions.md)

### Compare cloud coding quality

Run either command from the MODAI source directory. The first uses configured API keys. The second uses signed-in Codex and Claude CLIs. Both can consume quota. Use `--provider openai` or `--provider anthropic` for one model. Use an absolute path outside the project for `MODAI_CODEX_CLI` or `MODAI_CLAUDE_CLI` if needed.

```bash
python -m scripts.benchmark_cloud --transport api --allow-cloud
python -m scripts.benchmark_cloud --transport cli --allow-cloud
```

The benchmark sends a fixed two-function prompt for `gpt-6.3-astra` and `claude-opus-5-5` without attaching your project. It checks generated code in a limited child process. Run it in a disposable environment. Compare request time, reported tokens, 38 functional checks, the same checks with only the allowed builtins and three extra invalid inputs. Check `model_confirmed` before attributing results to a model. [Measured CLI results and limits](docs/experiments/timeout-retry.md).

## Gece modu ve yerel kodlama

[**MODAI’nin hikâyesini YouTube’da izle (6:10)**](https://www.youtube.com/watch?v=yj7Tk1TapjE&cc_load_policy=1&cc_lang_pref=tr) · İngilizce anlatım, Türkçe ve İngilizce altyazı. Video ilk fikirden 6.6’ya kadar geçen 93 günü anlatıyor. [6.7’de eklenen proje belleğini](docs/experiments/project-replay.md), [6.8’deki süren sohbeti](docs/experiments/conversation.md) ve [6.9’da yerel modelin sürdürebildiği web tasarımını incele](docs/experiments/design-intelligence.md) veya [macOS kurulumuna geç](#macos-için-hızlı-kurulum).

### Yoğun bir Mac’te çalışmayı sürdürme

Auto Mode, yalıtılmış kopyayı hazırlamadan önce, modelin kaynak kontrollerinde ve temiz teslimden önce sistem yükünü değerlendirir. `delivery_pending` durumunda yükün düşmesini bekle. Proje komutlarını inceledikten sonra `modai --recover-delivery RUN_ID --trust-project-commands` çalıştır. Kaydedilen yama yeniden model çağırmadan temiz bir kopyada sınanır. Duraklatılmış deneme başarı sayılmaz. [Kaynak eşikleri ve yerel deney](docs/experiments/native-sessions.md)

### 6.45 · SSD modelleri için tek kısa komut

Modeli SSD’den çalıştırmak eskiden yaklaşık 15 seçenek istiyordu. Artık MODAI kurulumu denetliyor, görevi başlatıyor, canlı ilerleme gösteriyor ve kesintiden sonra sürdürüyor.

```bash
modai ssd            # hazır olan, eksik olan ve sıradaki adım
modai ssd setup      # Apple Silicon çalıştırıcısını onayınla bir kez kur
modai ssd new        # birkaç soruyla programı tarif et
modai ssd run        # task.json dosyasındaki görevi başlat
modai ssd apply      # doğrulanmış yamayı gör, onaylayınca uygula
modai ssd resume     # bu projede duraklayan son görevi sürdür
```

- **Daha hızlı istem.** Aynı çalıştırıcıdaki sonraki istemler, örneğin ikinci deneme, 6.44’e göre yaklaşık dört kat hızlı okunuyor. 18 tokenlık istem en az 12 sn yerine yaklaşık 2 sn sürüyor. Bunun için yeni çalıştırıcı gerekir. `modai ssd setup` kurar.
- **Önce proje testleri.** MODAI modeli yüklemeden önce proje testlerini temiz bir kopyada dener. Zaten başarısızlarsa adlarını yazar ve durur. Yazılacak programın kendi testleri bu aşamada başarısız olabilir.
- **Anlaşılır sonuç.** `modai ssd apply` yamanın doğrulanan yama olduğunu denetler, gösterir ve projeyi değiştirmeden önce sorar. Başarısız görev testin adını yazar. Ctrl-C veya bellek baskısından sonra `modai ssd resume` görevi kendisi bulur.
- **Onay sende.** Proje testlerini çalıştırmadan ve derleme dosyalarını indirmeden önce sorar. Betiklerde `--trust-project-commands` veya `--yes` ekle.

Model olarak son başarılı teslimdeki veya tek SSD takma adı kullanılır. Diğer durumda `--model @AD` ile seç. [Ayrıntılar ve sınırlar](docs/experiments/ssd645.md)

### 6.44 · SSD’den daha hızlı yanıt

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.44.0) · [Yöntem ve sınırlar](docs/experiments/direct644.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.44.0/results.json)

10,4 GB’lık DeepSeek modeli, 16 GiB M1 Pro üzerinde 128 MiB uzman önbelleğiyle artık bir tokenı 0,95 sn yerine yaklaşık 0,28 sn’de üretiyor. İsteğe bağlı çalıştırıcı SSD’den okunan ağırlıkları doğrudan GPU’nun kullandığı belleğe yazıyor. Aradaki iki gereksiz kopya kalktı.

| Aynı görev, aynı Mac, ikişer koşu | 6.42 çalıştırıcısı | 6.44 çalıştırıcısı |
| --- | ---: | ---: |
| toolz, tam teslim | 56,7 ve 58,7 sn | **33,4 ve 28,7 sn** |
| more-itertools, tam teslim | 95,1 ve 93,0 sn | **45,8 ve 41,6 sn** |

Sekiz koşunun tamamı proje testlerini geçti ve her projede aynı yamayı üretti. SSD’den okunan miktar değişmedi. Bu sürüm ayrıca yerelde onarılan yanıtları başarısızlık olarak kaydetmeyi bırakıyor. Eski davranış sonraki koşuları daha kötü bir isteme yönlendiriyordu.

Hızlanma için 6.44 çalıştırıcısı gerekir. [Çalıştırıcı paketini](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.44.0/predictive-ssd-kit.zip) aç ve bir kez `bash scripts/predictive/build.sh` çalıştır. Komut aynı kalır.

### 6.43 · Yarıda kesilen model çağrısını sürdürme

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.43.0) · [Yöntem ve sınırlar](docs/experiments/journal643.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.43.0/results.json)

Bellek baskısı yerel bir DeepSeek görevini durdurduğunda MODAI aynı yanıta son kaydedilen tokenlardan devam edebilir. İstem de artık tek tek tokenlarla değil, ağırlıklar üzerinde tek geçişte işlenir.

6.42’de yarım kalan iki DeepSeek görevi aynı 16 GiB M1 Pro üzerinde teslim edildi. Biri 33 token üretildikten sonra bellek baskısıyla durdu, yeni bir süreçte 33. tokendan sürdü ve 197 proje testini geçti. Diğeri kesintisiz tamamlandı ve 785 testi geçti.

| Aynı iki görevin yeni üretimi | 6.41 | 6.42 | 6.43 |
| --- | ---: | ---: | ---: |
| Teslim | 2/2 | 0/2 | **2/2** |
| Kalibrasyon sonrası okuma | 276,87 GB | karşılaştırılamaz | **114,27 GB** |
| İki kalibrasyon istemi | 54,50 GB | 54,46 GB | **20,24 GB** |

Bu koşular **toplamda daha hızlı değildi**. Mac 6.41 ölçümüne göre daha yüklüydü ve üretilen her token hâlâ yaklaşık 0,87 GB okuyor. Kazanç istem işlemeden geliyor. 6.43 yanıtları toplamda 17 token daha kısaydı.

- **Persistent Prefill Checkpoints** dikkat durumunu her 128 tokenlık istem bloğundan ve üretilen her dört tokendan sonra kaydeder. `--resume KOŞU_KİMLİĞİ` buradan sürdürür. Kayıt yalnızca aynı model, çalıştırıcı, commit, sözleşme ve istemle eşleşir. En fazla 24 saat Mac’inde kalır, istemi ve yarım kodu içerir.
- **Swap-Aware Streaming** Mac yoğun takas yaparken pencereler arasında yeni ağırlık okuması istemez. Baskı sürerse model kapanır, kaydedilen ilerleme korunur.
- **Inference Cost Predictor** üretimden önce okuma tahminini yazar ve token başına maliyeti önceki koşulardan öğrenir. Kalan `--io-budget-gib` sınırını açıkça aşacak çağrıyı başlatmaz.

Komut ve isteğe bağlı çalıştırıcı 6.42 ile aynıdır. Ortak ağırlıklar, etkin uzmanlar ve dikkat durumu için yine de RAM gerekir.

### 6.42 · Git geçmişi değişse de doğrulanmış kodu yeniden kullanma

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.42.0) · [Kurulum ve deney](docs/experiments/dependencies642.md) · [6.41 ile ölçüm karşılaştırması](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.42.0/results.json)

- **Dependency-Aware Inference Reuse** çevrimdışı Python CLI görevlerinde daha önce doğrulanmış programın yeni Git sürümünde kullanılabilirliğini inceler. İlgisiz bir README değişikliği veya bağımsız bir fonksiyon güncellemesi sonrasında aynı programı modeli açmadan tekrar sınayabilir. Yeni testler, değişen bağımlılıklar ve belirsiz durumlarda yeniden üretime döner.
- **Hierarchical Expert Cache** dört okuyucu için 16 MiB’lik tampon alanının en fazla 4 MiB’sini sık kullanılan ağırlık aralıklarına ayırabilir. Sıkıştırmanın etkisiz kaldığı modellerde devreye girer. SSD kullanımı için yine de RAM gerekir.
- **Adaptive Inference Economy** model çağrılarını, okuma miktarını, süreyi, tokenları ve geçen testleri kaydeder. İki doğrulanmış teslimden sonra benzer işlerde hangi yanıt biçiminin daha uygun olduğunu ölçümlere göre seçebilir. Kullanıcının seçtiği modeli değiştirmez.

Güvendiğin bir Git projesinde [6.42 komutunu](#modai-642--keep-verified-work-across-git-commits) çalıştır. Önceki teslim yedi günden eskiyse veya doğrulama kanıtları eksikse MODAI yeniden üretim yapar. Değişiklikleri almadan önce yama ve test sonuçlarını incele. Yeni üretim için `--fresh-inference` kullan. Proje belleğini kapatmak için `--expert-trace` seçeneğini kaldırıp `--no-project-memory` ekle.

### 6.41 · Doğrulanmış kodu modeli tekrar açmadan sınama

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.41.0) · [Kurulum ve ölçüm yöntemi](docs/experiments/graph641.md) · [Örnek uygulamalar](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/deepseek-examples.zip)

- **Verified Inference Reuse** aynı proje, Git sürümü, görev, test, Python, model ve motor için son yedi gün içinde doğrulanmış CLI programını yeniden kullanabilir. Önbellek boyutu değişse de önceki kod yeniden sınanabilir. Her teslimde temiz kopya, kabul örnekleri, proje testleri ve bütünlük kontrolleri yeniden çalışır.
- **Predictive Expert Graph** bir sonraki katmanda gerekebilecek uzmanları geçmiş erişimlerden öğrenir. Düşük doğrulukta tahminlerin önbellek kararına etkisini kapatır.
- **Adaptive Expert Compression** LZ4 ve zlib ile örnekleme yapar. Kazanç %12,5’in altındaysa ek sıkıştırmayı kapatır. DeepSeek Agent Q4_K_M ile bu koruma devreye girdi.

Apple Silicon için [6.41 motorunu](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/predictive-ssd-kit.zip) açıp paket kökünde `bash scripts/predictive/build.sh` çalıştır. Model dosyası pakete dahil değildir. Güvendiğin temiz bir Git projesinde, testler ve kayıtlı CLI görev tanımı ile [yukarıdaki komutu](#modai-641--recheck-a-working-program-without-loading-the-model-again) tekrarla. Yeni üretimi zorlamak için `--fresh-inference` ekle. Proje belleğini kapatmak için `--expert-trace` seçeneğini kaldırıp `--no-project-memory` ekle.

**16 GiB M1 Pro ölçümü** — DeepSeek iki yerel depo kopyasına küçük birer komut satırı aracı ekledi. İlk yanıtta toolz için 197 test geçti, bir sürüm testi atlandı. more-itertools için 785 test geçti. Otomatik önbellek ayarıyla tekrarlandığında aynı yamalar sırasıyla 4,23 ve 15,25 saniyede model açılmadan yeniden doğrulandı. Tamamlanan üretim çağrılarının toplam okuması 340,25 GB’tan 271,90 GB’a indi. Farkın neredeyse tamamı toolz yanıtının kısalmasından geldi. [Duraklatılan denemeler ve karşılaştırma](docs/experiments/graph641.md#live-results-on-the-m1-pro).

### 6.40 · Disk okumalarını yönetme

[macOS paketi](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.40.0) · [Deney ve kullanım](docs/experiments/io640.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/results.json)

- `modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto` ile diskin gecikme örneğini, önerilen okuma sayısını ve bellek tahminini incele. Ağırlıklar yerinde kalır.
- Yeni [6.40 çalışma motorunu](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/predictive-ssd-kit.zip) açıp `bash scripts/predictive/build.sh` ile derle. Motor son 16 geçişte hangi uzmanların tekrar kullanıldığını öğrenir. Yavaş depolamada eşzamanlı okumaları azaltır.
- Çevrimdışı Metal CLI görevinde `--io-budget-gib 256` ile işçi başına okuma eşiği koyabilirsin. Açılış, kalibrasyon ve tekrarlar bu sayaca dahildir. Örnekleme sırasında eşik aşılabilir. Duraklatılan görevi aynı komuta `--resume KOŞU_ID` ekleyerek yeni bütçeyle sürdür.
- `modai --expert-history argv` son görevlerdeki okuma maliyetini ve duraklamaları gösterir. `--expert-trace` ile kaydettiğin özel izleri `modai --replay-experts KOŞU_ID` ile modeli yüklemeden karşılaştırabilirsin.

`toolz` görevinde elle yazılan JSON çıktısı Unicode testinde kaldı. MODAI kayıtlı kodun biçimlendirmesini modeli yeniden çağırmadan düzeltti. 197 test geçti, bir sürüm testi atlandı. `more-itertools` görevi bellek baskısında durduktan sonra dört okuyucuyla devam etti ve 785 testi geçti. [İki örneği indirip](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/deepseek-examples.zip) açtığın klasörde `python3 verify.py` ile 20 kontrolü tekrarlayabilirsin.

Ölçümler 16 GiB M1 Pro ve dahili SSD üzerinde iki küçük Python aracıyla yapıldı. Fiziksel SD kart ve harici disk performansı ölçülmedi. Süreç okuma sayacı SSD aşınmasını göstermez.

### 6.39 · SSD ve uzman önbelleği

16 GiB M1 Pro ve dahili SSD ile yaptığımız tek karşılaştırmada doğrulanmış teslim 537 saniyeden 230 saniyeye indi. Kod üretiminde süreç %27,5 daha fazla veri okudu. İki sürüm de eksik bir içe aktarmayı düzelterek aynı sonucu verdi. [İki örneği indirip](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/deepseek-examples.zip) açtığın klasörde `python3 verify.py` ile 16 kontrolü çalıştırabilirsin.

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.39.0) · [Kurulum ve deney yöntemi](docs/experiments/expert639.md) · [Deney verisi](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/results.json)

`modai storage pin "/modelin/yolu.gguf" --as deepseek-agent` dosyayı kopyalamadan kaydeder. `modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto` ile çalıştırmadan önce tahmini bellek gereksinimini inceleyebilirsin.

- Yeni 6.39 Apple Silicon işçisiyle çevrimdışı CLI görevine `--expert-trace` eklersen uzman seçimleri yerel koşu klasörüne kaydedilir. Kayıtları özel tut. `modai --replay-experts KOŞU_ID` aynı seçimleri modeli açmadan tekrar oynatır.
- `--expert-cache-mib auto` sonraki çalıştırmada bellek baskısı ve doğrulanmış proje deneyimini değerlendirir. İki tokenın seçebileceği uzmanlar ayrılan alana sığmıyorsa MODAI bunları tek tek işler. Elle verdiğin MiB değeri korunur.
- `modai --expert-history argv` bulunduğun projedeki model, bağlam, önbellek, süre ve okuma miktarlarını gösterir. `--no-project-memory` ile deneyim aktarımı ve uzman kaydı kapatılır.

SSD kullanımı RAM ihtiyacını azaltabilir. Daha az okuma her zaman daha hızlı kod üretimi anlamına gelmez. Deneydeki 10,37 GB Agent modeli topluluk tarafından V2 Lite üzerine eğitilmiş bir sürümdür.

### 6.38 · Model kitaplığı ve görev kurtarma

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.38.0) · [Deney ve kurulum](docs/experiments/residency638.md)

```bash
modai storage scan
modai storage pin "/modelin/yolu/model.gguf" --as kod
modai storage list
modai --gguf @kod
```

Kısayol, ağırlıkları kopyalamadan modelin konumunu kaydeder. İstediğiniz klasörde kullanabilir veya model kitaplığında `@kod` diye arayabilirsiniz. Harici diskin özel bir dizinini eklemek için `modai storage add "/Volumes/Diskim/Modeller"` çalıştırın. Bağlantı kesilirse kayıt korunur. Dosya ya da disk kimliği değiştiğinde konumu yeniden doğrulamak gerekir.

Yeni SSD motoru aynı önbellek bütçesi içinde yakın zamanda tekrar kullanılan uzmanlara öncelik verir. Komut satırı görevlerinde MODAI bazı çalışma zamanı hatalarını test çıktısından saptar, küçük bir yama dener ve tüm kontrolleri yineler. Çevrimdışı `--cli-contract` görevlerinde `--persist-kv` ile aynı istemin hesaplarını saklayabilirsiniz. Devam etmek için özgün komuta `--resume KOŞU_ID` ekleyin. Yarım cevaplar uygulanmaz. Bu kayıtlar özel proje bağlamı içerebilir.

[GitHub katkı grafiği](https://github.com/WeAreTheArtMakers/modAI-local/graphs/contributors) için `modai github contributors --repo WeAreTheArtMakers/modAI-local` komutu resmî uygulama kimliğini ve katkı sayısını kontrol eder.

### 6.37 · Yerel göreve devam

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.37.0) · [DeepSeek deneyi ve sınırlar](docs/experiments/expert-learning.md)

Çevrimdışı Python komut satırı görevinde özgün komuta `--resume KOŞU_ID` ekleyin. MODAI temiz bir kopyada aynı proje sürümünü, model yolunu ve görev koşullarını denetler. Yarım kodu atar. Kabul testlerinden geçen bir dosya kaydedildiyse yeniden doğrular. `--resume-automatically` aynı zaman bütçesinde kaynak baskısından sonra en fazla iki ek denemeye izin verir.

MODAI, kesilen yanıttan sonra önceki test hatalarını korur. Komut satırı programlarında en fazla dört başarısız örneği kullanır ve modele farklı bir uygulama yaklaşımı önerir. Daha önce reddedilen kodu tanıyıp aynı testleri tekrar çalıştırmaz. [Deneme kayıtlarını indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/results.json).

Otomatik seçim, doğrulanmış başarı oranı ve kanıt miktarı eşit yerel modellerin takas, RAM, okuma ve süre ölçümlerini karşılaştırır. Uzman erişimlerini öğrenen SSD motoru ayrı derlenir. Normal kurulum için bu ek motor gerekmez.

[DiskPlan örneği](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/diskplan.zip) · 16 GiB M1 Pro'da DeepSeek Coder V2 Lite'ın ürettiği program ilk yedi kontrolde başarısız oldu. Kayıtlı yanıtı tekrar işleyen MODAI, fonksiyon içindeki bir modülün dosya düzeyinde eksik olduğunu saptadı. Tek satırlık otomatik düzeltmeden sonra 21 girdinin tamamı geçti.

GitHub'da katkı göstermek için önce dosyaları kendiniz seçip `git add` ile hazırlayın. `git diff --cached` ile denetleyin. `modai commit -m "Düzeltme ve test"` veya etkileşimli `/commit Düzeltme ve test` kendi Git kimliğinizi koruyarak MODAI Harness hesabını ortak yazar olarak ekler. `modai github push --remote origin` aynı adlı dala gönderir. `modai github pr --repo SAHİP/DEPO --title "Düzeltme"` oturum açılmış GitHub CLI ile logolu taslak PR oluşturur. Sıradan Git işlemleriniz değişmez.

### 6.36 geliştirme sürümü

**Dosya adından önce içeriğe bakın.** Yama, görüntü bileşeni ve yardımcı tahmin dosyaları tek başına sohbet modeli olarak kullanılamaz. `modai storage scan` bu klasörleri bildirir. `modai storage inspect` model yüklemeden ağırlık dağılımını hesaplar. `--ssd-plan` ayrıca kurulu llama.cpp araçlarını denetler.

```bash
MODEL="$(modai storage path 'DeepSeek-Coder-V2-Lite-Instruct-Q2_K')" &&
modai storage inspect "$MODEL" &&
modai --ssd-plan "$MODEL" --num-ctx 1024 --expert-cache-mib 128
```

**16 GiB M1 Pro ölçümü.** DeepSeek Coder V2 Lite Q2_K üç denemede de SSD üzerinden açıldı. Takas yükü yüzünden üçü de tam program üretilmeden durdu. Başlangıç kontrolü artık ilk komutu işlerken erişilebilecek uzman ağırlıkları için de pay ayırıyor. V4.1 Flash için yalnızca dosya başlıkları incelendi. [Ölçümler ve deney koşulları](docs/experiments/deepseek-memory.md)

**Taşınan dosyaları bağlayın.** Aynı diskte konum değiştiyse yeni klasörü tarayın. Kitaplıkta önerilen yolu onaylayın veya `modai storage reconnect "ESKİ_YOL" "YENİ_YOL"` çalıştırın. Başka diske kopyaladıysanız yeni dosyayı doğrulayıp `modai storage pin "YENİ_YOL"` ile kaydedin.

**Güvendiğiniz Python depolarında** tek veya birden çok hata için `modai lab repair --library --allow-write --trust-project-commands` önce düşük maliyetli düzenlemeleri sınayabilir. Büyük model sıralamasını zorlamak için `--require-model` kullanın. Bu yol kayıtlı Strata Compact laboratuvarı gerektirir. [DeepSeek ile deney ve sınırlar](docs/experiments/deepseek-memory.md)

### MODAI 6.35 · Yeni klasörde de aynı model kitaplığı

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.35.0) · [Deney ve sınırlar](docs/experiments/model-library.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.35.0/results.json)

Proje klasöründe `modai` yazın. Model menüsünden **Model kitaplığı** seçeneğini açın veya sohbette `/model` yazın. Arama için `Qwen4 35B` yeterli. Tek eşleşme varsa `/model llamacpp:Qwen4 35B` ile doğrudan seçebilirsiniz. Esc geri döner. Seçtiğiniz GGUF sonraki projelerde kayıtlı görünür. Varsayılan modelinizi değiştirmek için menüdeki ayrı kaydetme seçeneğini kullanın.

```bash
modai storage scan
modai storage scan --home
modai storage add "/Volumes/Harici SSD/Models"
modai storage path "Qwen4 35B"
```

- Downloads, yaygın model klasörleri ve kayıtlı konumlar taranır. macOS’ta Spotlight ile görünür kullanıcı klasörlerine de bakılır. `MODAI_SPOTLIGHT=0` bu aramayı kapatır. Derin, gizli veya erişilemeyen klasörler atlanabilir. `modai storage pin "/tam/yol/model.gguf"` ile doğrudan kaydedebilirsiniz.
- Kayıt yalnızca konum ve dosya bilgisi tutar. Ağırlıklar taşınmaz veya çoğaltılmaz. Downloads’ı temizlerseniz model de silinir. Parçaları birlikte tutun. Harici diski yeniden bağlayın ve `modai storage scan` çalıştırın. `storage forget DOSYA` kaydı siler. `storage remove KLASÖR` klasörü listeden çıkarır. Otomatik taranan konumlar yine görünebilir.
- GGUF sohbeti için uyumlu llama.cpp gerekir. Apple Silicon üzerinde desteklenen parçalı Qwen4 modeli 2.048 token ve ölçülen bellek bütçesiyle başlar. Kapasite yoksa yükleme bekleyebilir.
- SSD destekli depo onarımı için ayrı [Strata Compact v3 kiti](scripts/compact/README.md) ve dönüştürülmüş ağırlıklar gerekir. Dönüştürme ayrıca yer kaplar. Güvendiğiniz kurulumu bir kere `modai storage compact "$RUN"` ile kaydedin. Testler sizin yetkilerinizle çalışır.

```bash
modai lab repair --library --learn --require-model --allow-write --trust-project-commands
```

İşlem yalıtılmış kopyada yürür. Yama dışa aktarılır. `--require-model` olmadan yönlendirici basit hataları işlemcide çözebilir. SSD kullanımı RAM ihtiyacını azaltabilir. Yüksek takas altında süre sınırı aşılabilir. Kesintisiz çalışma garantisi yoktur.


**16 GiB M1 Pro ölçümü.** Downloads’taki iki parçalı Qwen4 35B, llama.cpp üzerinden kısa kontrolü yükleme dahil 47,9 saniyede tamamladı. Ayrı Strata deneyinde 10/10 depo bağımsız doğrulamadan geçti. İşlemci kontrolü aynı 10 yamayı üretti. 6.34 kayıtlarına göre örneklenen okuma %15,0 ve ortanca süre %6,5 azaldı. Toplam süre %23,5 arttı. Bu tür küçük hatalarda güvendiğiniz bir depoda önce `modai lab repair --allow-write --trust-project-commands` deneyin. [Deney ayrıntıları](docs/experiments/model-library.md#observed-results)

### MODAI 6.34 · Modeli gerektiğinde çalıştırın

[macOS indirme](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.34.0) · [On depoluk deney](scripts/lab/benchmark634/README.md) · [Deney raporu](docs/experiments/router-benchmark.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.34.0/results.json)

Temiz bir Git deposunda bir ile beş arasında tekrarlanabilir pytest hatası varsa aşağıdaki komutla başlayın. Yalnızca güvendiğiniz depolarda çalıştırın. Testler hesabınızın izinlerini kullanır. MODAI ayrı kopyalarda çalışır ve inceleyebileceğiniz bir yama üretir. Model ve görev metni gerekmez.

```bash
modai lab repair --allow-write --trust-project-commands
```

Qwen4 35B için önce [6.34 Metal kitini](scripts/compact/README.md) derleyin. `RUN` değişkenini güvenilir Strata laboratuvarının tam yoluna ayarlayın ve kılavuzdaki `MODAI_STRATA_CONTROL` değişkenini tanımlayın. Model dosyaları ve çalıştırıcı kurulum paketinden ayrı sağlanır.

```bash
modai lab repair --allow-write --trust-project-commands --learn \
  --strata-lab "$RUN" --checkpoint "$(mktemp -d)/image" --inference-budget 900
```

- **Adaptive Intelligence Router** doğrulanmış geçmişi ve düşük maliyetli adayları önce yerel olarak sınar. Gerektiğinde Qwen'den onarım türlerini sıralamasını ister. Bu komut buluta geçmez. `--inference-budget 0` model çağrısını kapatır. Süre sınırı yalnızca çıkarım içindir. Karşılaştırma için pozitif bütçe ve `--require-model` kullanın.
- **Self-Optimizing Weight Streaming** sıradaki yoğun ağırlık grubunun 1–4 MiB'lık bölümünü önceden okur. Geciken veya kullanılmayan okumalarda pencereyi azaltır. Kalan veriyi hesaplamadan önce tamamlar. Etkin ağırlıklar, bağlam ve çalışma alanı hâlâ RAM gerektirir. Deneysel Metal yolu yoğun takasta bekleyebilir veya durabilir.
- **Bağımsız deney laboratuvarı** aynı görevi dosya ve fonksiyon adı vermeden ölçer. `modai lab benchmark --help` ile komut seçeneklerini, `modai lab insights --state "$STATE"` ile yönlendirme kararını ve SSD sayaçlarını inceleyin.

**Gereksiz SSD okumalarını azaltın.** Otomatik komuta `--ssd-read-budget-gib 8` eklediğinizde tahmini okuma 8 GiB’ı aşarsa model açılmaz. Bu eşik başlatma kararı içindir. Fiziksel disk erişimini ve sistem takasını kesin olarak sınırlamaz.

16 GiB M1 Pro üzerinde iki yol da on depoda aynı yamaları üretti. Son teslimlerin her serisinde 1.103 proje testi ve 228 bağımsız kontrol geçti. Semver’de önceki bir deneme yama üretmeden durdu. Ortanca süre Qwen ile 210,990 saniye, modelin açılmadığı bir saniyelik çıkarım bütçesiyle 8,104 saniyeydi.

`--learn` proje geçmişini açar. Farklı projelerde çözüm tercihlerini paylaşmak için iki tarafta da `--share-repair-strategies` ekleyin. On depodaki dört geçmiş hata senaryosunu altı kontrollü bozulmadan ayrı değerlendirin. Üç tam depo ve yedi odaklı kesit kullanılır. Qwen onarım türünü seçer. MODAI düzenlemeyi üretir ve bağımsız kopyalarda sınar.


### MODAI 6.33 · SSD’den önden okuma ve projeler arası öğrenme

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.33.0) · [Toolz ve Funcy deneyi](scripts/lab/repair633/README.md) · [Sonuçlar](docs/experiments/predictive-streaming.md)

Temiz bir Python Git deposunda mevcut testlerden hata bulmak için önce CPU yolunu deneyin. Testler hesabınızın yetkileriyle çalışır. Yalnızca güvendiğiniz projelerde komut çalıştırma izni verin.

```bash
modai --auto-mode --mode solo --repair-repo --adaptive-solver cpu \
  --low-memory --no-internet --allow-write --trust-project-commands \
  --compact-learn --share-repair-strategies \
  "Hataları bul ve düzelt. Mevcut API'leri ve testleri koru."
```

**Predictive Weight Streaming** yeni Metal motorunda sıradaki katman için en fazla 4 MiB veriyi önceden okur. `--compact-ssd` ile etkinleşir. Karşılaştırma için `--compact-sync-reads` ekleyin. Neural Memory Engine, iki projenin de izin vermesi halinde doğrulanmış düzenleme türlerini yeni projede önceliklendirebilir. Yalnızca proje içi bellek için `--share-repair-strategies` seçeneğini kaldırın.

MODAI boş girdiler için çok satırlı kontroller, uygun tamsayı örneklerinden de birbiriyle bağlantılı yardımcı fonksiyonlar üretebilir. Klasör içindeki pytest paketlerini son kontrolde yeniden çalıştırır. Toolz ve Funcy’nin geçmiş sürümlerindeki iki hata için 409 proje testi ve 53 bağımsız kontrol geçti. Qwen4 35B düzenleme türlerini seçti. Değişiklikleri MODAI üretip doğruladı.

### MODAI 6.32 · Dosya adı vermeden hata bulma

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.32.0) · [Deneyi tekrarla](scripts/lab/boltons632/README.md) · [Ölçümler ve kapsam](docs/experiments/repository-repair.md)

Temiz, güvendiğiniz bir Python Git deposunda başarısız pytest testleri varsa önce CPU yolunu deneyin. MODAI ayrı bir Git kopyasında çalışır ve incelemeniz için bir yama üretir. Testler hesabınızın yetkileriyle çalıştığından `--trust-project-commands` seçeneğini yalnızca güvendiğiniz kodlarda kullanın.

```bash
modai --auto-mode --mode solo --repair-repo --adaptive-solver cpu \
  --low-memory --no-internet --allow-write --trust-project-commands --compact-learn \
  "Depodaki hataları bul ve düzelt. Mevcut API'leri ve testleri koru."
```

Bu pilot, bir ila beş başarısız testi ve dört düzenleme türünü kapsar. Atlanan test veya eksik kanıt varsa teslim durur. Neural Memory Engine kaynak, yerel bağımlılık ve test değişimlerini kontrol eder. Önceden başarılı olmuş değişiklikleri yeniden sınar. Bellekten yararlanmak istemiyorsanız `--compact-learn` yerine `--no-project-memory` kullanın.

Yamanın yanındaki `state.json` dosyasının yolunu `STATE` değişkenine atayın. `modai lab insights --state "$STATE"` ile hata kanıtlarını, elenen denemeleri ve önbellek ölçümlerini inceleyin. Strata Metal deneyinde SSD üzerinde bulunan modele ait en fazla 64 yoğun ağırlık bloğunun önceliği sonraki oturuma taşınır. Bellek baskısı artarsa önbellek sıfıra inebilir.

16 GiB M1 Pro üzerinde Boltons’un geçmiş bir sürümündeki iki hatayı yeniden ürettik. Son beş koşunun her birinde 446 proje testi ve 33 bağımsız kontrol geçti. CPU ile teslim 18,42 saniye, doğrulanmış bellek kullanan Auto ile 18,02 saniye sürdü. Model destekli koşular 177,60 ve 126,19 saniyede tamamlandı. Qwen4 35B düzenleme türlerini sıraladı. Kod değişikliklerini MODAI oluşturdu ve test etti.

### MODAI 6.31 · Çıkarım bütçesi, beceri grafiği ve bağımsız doğrulama

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.31.0) · [NDJSON deneyi](scripts/lab/ndjson/README.md) · [Ölçümler](docs/experiments/inference-budget.md)

**Adaptive Inference Budget** model açılmadan önce süreyi, token sayısını, çalışan sürecin bellek ihtiyacını ve okuma miktarını tahmin eder. Compact Metal laboratuvarında tek adaylı sıralama için [diğer ayarlarla birlikte](scripts/lab/ndjson/README.md) `--adaptive-solver auto --compact-quality adaptive --inference-budget 300` kullanabilirsiniz. Sınır saniye cinsindendir. Sıfır değerinde yalnızca doğrulanmış beceriler ve işlemci kullanılabilir. Laboratuvar kurulu değilse `--adaptive-solver cpu` seçin. Doğrulama testleri model bütçesinden bağımsızdır.

**Neural Memory Engine · Skill Graph** artık sırasız tanımlanan işlevlerin bağımlılıklarını çözer ve ortak dönüşümleri yeni Python modüllerinde paylaşır. Son NDJSON denemesinde 16 GiB M1 Pro üzerinde Qwen4 35B destekli çalışma 249,39 saniye, aynı yamayı üreten CPU araması 5,16 saniye sürdü. Qwen işlemleri sıraladı. MODAI üç işlevi oluşturdu. Teslimler 11 proje testi ve önceden ayrı tutulan 99 kabul testiyle kontrol edilir.

**Autonomous Project Laboratory** bir Python yamasını üç temiz kopyada değerlendirir. Kabul dosyasını çalışma alanı dışında tutun ve SHA-256 değerini üretimden önce kaydedin. Yalnızca incelediğiniz projelerin testlerine çalışma izni verin.

```bash
modai lab verify --project "$PWD" --state "$STATE" \
  --holdout "$ACCEPTANCE" --sha256 "$SEAL" --trust-project-commands
```

`STATE`, yamanın yanındaki `state.json` dosyasının yoludur. Projeye özel bağımlılıklar için `--python /tam/yol/venv/bin/python` seçeneğini ekleyin. Testler kendi kullanıcı izinlerinizle çalışır.

### MODAI 6.30 · Göreve göre model hazırlığı ve doğrulanmış beceriler

[macOS paketini indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.30.0) · [Deney raporu](docs/experiments/verified-skills.md) · [Başlangıç projesi](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.30.0/skills-replay.zip)

Compact araç setindeki `python3 run_report.py path/to/state.json` komutu, oturum dosyasından yalnızca model ve durum bilgisini çıkarır. Auto Mode bu araç için üç Python modülü oluşturdu. 16 GiB M1 Pro’da Qwen4 35B işlemleri sıraladı. MODAI, 19 korumalı örnekle üç hatalı varsayımı eledi ve yamayı temiz kopyada doğruladı.

İlk Qwen destekli çalışma **111,25 saniye**, yalnızca işlemciyle yapılan deneme **4,54 saniye** sürdü. İki yol da aynı yamayı üretti. Her yama 8 proje testini ve 3.072 ek kontrolü geçti. Bu sonuç küçük ve sınırları belirli bir veri dönüştürme görevi için geçerli.

Denemek için başlangıç projesini boş bir dizine açın. Kodu ve testleri inceleyin, dosyaları yerel bir Git deposuna kaydedin. Test komutlarına güveniyorsanız proje klasöründe çalıştırın.

```bash
modai --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --adaptive-solver cpu \
  --compact-contracts tests/test_report.py --compact-learn \
  "Rapor aracını tamamla. Model ve durum etiketlerini tek boşluklu küçük harfe dönüştür. Noktalama ve Unicode karakterleri koru."
```

Üretilen yamayı uygulamadan önce inceleyin. Neural Memory Engine, öğrenilen dönüşümleri, bağımlılıklarını ve güncel örnekleri yeniden denetler. Belleği kapatmak için `--compact-learn` yerine `--no-project-memory` kullanın. İsteğe bağlı Metal laboratuvarında `--compact-quality adaptive` yalnızca tek adaylı sıralamada kullanılabilir. Canlı yanıt ile seçilen işlemleri denetler. Kod yazma görevlerinde `strict` seçeneği korunur.

### MODAI 6.29 · Adaptive Solver ve doğrulanmış işlev belleği

[Türkçe altyazılı SSD videosu](https://wearetheartmakers.github.io/modAI-local/tr.html#ssd) · [macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.29.0) · [Deney raporu](docs/experiments/adaptive-solver.md)

[Başlangıç projesini](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.29.0/solver-replay.zip) yeni klasörde açın, testleri inceleyin ve dosyaları yerel Git deposuna kaydedin. Aşağıdaki komut bu klasörde model indirmeden çalışır. Yalnızca güvendiğiniz projelerde test çalıştırma izni verin.

```bash
modai --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --adaptive-solver cpu --compact-learn \
  "Disk planlayıcısının eksik işlevlerini tamamla. Blok sayısını, kopyalar için gereken ve kalan alanı hesapla."
```

Çözücü, ilk adayın yanlış sonuç verdiği örnekleri aramaya ekler. Neural Memory Engine daha önce teslim edilen işlevleri güncel testlere göre tekrar denetler. [Metal deney ortamında](scripts/compact/README.md) `auto` önce işlemciyle çözmeyi dener. `model` seçeneği Qwen'i çalıştırır. Her iki yol da yamayı temiz bir kopyada sınar.

16 GiB M1 Pro'da Qwen destekli koşu 557,59 saniye, işlemciyle tekrar 5,21 saniye, bellekli otomatik seçim 5,15 saniye sürdü. Üç modüllü disk planlayıcı her koşuda 4.758 ek kontrolü geçti. Qwen ayrı Python ön değerlendirmesini geçemedi. Sonuçlar sınırlı tam sayı işlevlerine ait.

### MODAI 6.28 · Örneklerden birden çok Python modülü üretme

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.28.0) · [Deney ve komutlar](docs/experiments/dynamic-functions.md) · [Yalnızca kabul testleri](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.28.0/functions-replay.zip)

İsteğe bağlı Qwen4 Compact Metal ortamında `--compact-functions --compact-grammar --compact-candidates 2` ile başlayın. Testler, oluşturulacak 2–5 Python modülünü ve beklenen davranışı tanımlar. MODAI önce modelden doğrudan kod ister. Bu deneme başarısız olursa Qwen işlemleri sıralar, MODAI örnekleri karşılayan kısa ifadeleri arar. Bir işlev ancak derleme ve örnek kontrollerinden sonra diğer işlevlerde kullanılabilir. Yamanın tamamı temiz bir Git kopyasında yeniden sınanır.

16 GiB M1 Pro'daki ilk çevrimdışı Auto Mode koşusu üç modüllü kargo ücretlendirme kütüphanesini **391,98 saniyede** teslim etti. Qwen ön değerlendirmedeki Python görevini geçemedi. Doğrudan kod denemesi ilk adımda reddedildi. Modelin üç işlem tercihiyle MODAI'nin oluşturduğu kod 36 kabul koşulunu ve ayrı bir kopyadaki **37.448 ek kontrolü** geçti. Bu deney küçük tam sayı fonksiyonlarıyla sınırlı. Genel amaçlı çok dosyalı uygulamalar ve Swift bu deneyin kapsamı dışında.

### MODAI 6.27 · Neural Memory Engine ile daha kısa model hazırlığı

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.27.0) · [Deney sonuçları ve komutlar](docs/experiments/readiness-memory.md) · [Yalnızca testleri içeren projeler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.27.0/cli-replay.zip)

Güncellemek için `modai --update` çalıştır. Qwen4 Compact laboratuvarında tek modelle `--compact-learn --compact-quality report` kullanıldığında Neural Memory Engine başarılı kodlama ölçümünü altı saate, başarısız ölçümü bir saate kadar hatırlar. Her açılışta sistem yükü ve model yanıtı canlı denetlenir. Ölçümü yenilemek için `--compact-refresh`, her seferinde başarılı canlı sınama şartı için `--compact-quality strict` kullan.

16 GiB M1 Pro'da hazırlık Python için 129,81 saniyeden 39,61 saniyeye, Swift için 189,91 saniyeden 27,68 saniyeye indi. Üçüncü Swift hazırlığı 80,71 saniye sürdü. Her iki dilin ön testi başarısız oldu. Yeni `--compact-synthesize` desteğiyle modelin sıraladığı işlemlerden kod üreten MODAI, Python kelime envanterinde 8, Swift sensör uygulamasında 9 testi geçti. Doğrudan kod üretimi tek başına başarılı olmadı. Deney küçük komut satırı uygulamalarını kapsıyor. Sistem yükü toplam süreyi hâlâ etkiliyor.

### MODAI 6.26 · Derleyici destekli onarım ve doğrulanmış işlem belleği

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.26.0) · [Komut ve deney raporu](docs/experiments/compiler-synthesis.md) · [Metal kurulumu](scripts/compact/README.md#compiler-repair-and-operation-search) · [Yalnızca testler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.26.0/quickcount-replay.zip)

Güncellemek için `modai --update` çalıştır. İsteğe bağlı Compact laboratuvarında `--compact-repair`, Python, Swift veya AppleScript hatasında yalnızca işaretlenen satırı yeniden ister. `--compact-synthesize --compact-grammar` kısa AppleScript metin işlemlerini testlerle seçer. `--compact-learn` aynı ortamda temiz kopyada doğrulanmış işlemleri sıralamaya katar. Her yeni yama yeniden sınanır.

16 GiB M1 Pro’da Qwen4 35B kelime sayımını seçti. İlk öneri pencere testinde kaldı. MODAI ikinci bileşimde iki pencereyi ekledi. Toplam 302,83 saniyede doğrulanmış bir yama çıktı. Üç kabul testi ve sekiz sayım örneği geçti. Modelin ön kodlama testi başarısız oldu ve arayüz denetimi zaman aşımına uğradı. Bu deney yalnızca sınırlı metin işlemlerini kapsıyor.

### MODAI 6.25 · Çıkarım denetimi ve sıralı yerel modeller

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.25.0) · [Ölçümler](docs/experiments/independent-inference.md) · [Metal laboratuvarı](scripts/compact/README.md#independent-inference-checks)

Güncellemek için `modai --update` çalıştır. Ayrı kurulan 6.25 Metal laboratuvarında `--compact-independent` çıkış katmanını CPU’da yeniden hesaplar. Tam model karşılaştırması için uyumlu ikinci bir motorun ölçümleri gerekir.

**Neural Memory Engine** görev metninin kopyalanmasını ve tekrarlanan üretimleri erken durdurur. **Adaptive Model Orchestra** açık izinle büyük modeli kapatıp kalibrasyonu doğrulanmış küçük bir GGUF modelini kullanabilir. [Sıralı kullanım rehberi](scripts/compact/README.md#sequential-local-writers) gerekli seçenekleri açıklar.

16 GiB M1 Pro deneyinde Qwen4 üç tekrarı 227 yerine 57 adımda tespit etti. Aynı görevde büyük modelin gereksiz yüklemesi atlanınca iki reddedilen taslağın tekrar kontrolü 249,29 saniyeden 12,15 saniyeye indi. QuickCount için kabul testlerini geçen uygulama üretilemedi. Bu deneysel yolu gözetim altında kullan.

### MODAI 6.24 · Kodlamadan önce model dönüşümünü doğrula

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.24.0) · [Ölçümler ve QuickCount raporu](docs/experiments/conversion-integrity.md) · [Metal kurulumu](scripts/compact/README.md#model-conversion-integrity)

**Model Conversion Integrity** kaynak dosyalarını, sözcük ve özel token eşlemelerini, sohbet şablonunu, uzman konumlarını ve 40 katmandaki seçili ağırlıkları kontrol eder. Ayrı kurulan 6.24 Metal laboratuvarında `MODAI_STRATA_CONTROL` değişkenini ayarladıktan sonra `modai --strata-lab "$RUN" --compact-integrity --no-internet` komutunu çalıştır. İkinci bir dönüşümün tamamını karşılaştırmak için `--compact-rebuilt-gguf /tam/yol/rebuild.gguf` ekle.

[Auto Mode örneğinde](scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor) `--compact-grammar` AppleScript, Swift ve Python için modelin ürettiği token seçeneklerini sınırlar. `--compact-ssd` sık okunan büyük bloklara öncelik verir. Başka bir yerel GGUF modeline geçiş açık izin ve geçerli kalibrasyon gerektirir.

**16 GiB M1 Pro deneyi.** Yeniden dönüştürülen dosya ve 744.960 puanın tamamı ilgili referansla eşleşti. Qwen4 35B dört QuickCount koşusunda doğrulanmış yama üretemedi. Proje değişmedi. Dil kontrolü başarısız olduğunda erken durmak için `--compact-quality strict` kullan. Bu deneysel yapı gözetim gerektirir.

### MODAI 6.23 · Qwen4 yeniden başlatma ve aday testi

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.23.0) · [Ölçümler](docs/experiments/compact-fidelity.md) · [Metal kurulumu ve komutlar](scripts/compact/README.md#numerical-parity-and-cold-replay) · [QuickCount kabul testleri](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.23.0/quickcount-replay.zip)

16 GiB M1 Pro’da üç istem için 744.960 puan uyarlanmış referansla birebir eşleşti. İlk tokendan sonra kapatıp açtığımız motor sekiz tokenlık diziyi yeniden üretti. Geri yükleme sonrası istemi tekrar işleme süresi 0 ms oldu. Değiştirilmemiş referans bellek baskısı yüzünden tamamlanamadı. Bu denemede SSD sürümü 172,745 saniye, uyarlanmış referans 71,670 saniye sürdü.

**QuickCount sonucu.** Üçer aday değerlendirilen iki oturumda da doğrulanmış yama çıkmadı. İlkinde üç biçim hatası, kısa görevde iki derleme ve bir biçim hatası görüldü. Hiçbir aday uygulama testlerine veya arayüz kontrolüne ulaşmadı. Kaynak proje değişmedi. Bu model yapılandırmasını gözetimli kullanın.

Metal deneyi ayrı kurulum gerektirir. `--compact-parity` üç girdinin tüm puanlarını, `--compact-replay` kesintisiz üretim ile SSD’den devam eden çıktıyı karşılaştırır. `--compact-quality strict` kısa kod sorusu başarısızsa asıl görevi göndermeden durur. Deney amacıyla `report` kullanılabilir. `--compact-candidates 3` en fazla üç adayı geçici proje kopyalarında dener. `--compact-learn` aynı proje, test, görev ve motorla sınırlı bir deneme geçmişi kullanır. Geçmişi kullanmak istemiyorsanız bunun yerine `--no-project-memory` seçin. Yalnızca güvendiğiniz testleri çalıştırın ve şifrelenmemiş kayıtları proje dışında tutun.

### MODAI 6.22 · Qwen4 ile SSD kaydından devam

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.22.0) · [Metal kurulumu](scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor) · [QuickCount ölçümleri](docs/experiments/compact-checkpoint.md) · [Yalnızca testleri içeren proje](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.22.0/quickcount-replay.zip)

**Özel Metal süreci kapandığında son kayıttan devam edin.** 6.22 Metal motorunu ayrıca derleyin. Tek modelli, çevrimdışı bir `--compact-create` görevine `--compact-checkpoint "$HOME/.modai-quickcount-622"` ekleyin. Kesinti sonrasında aynı komutu aynı temiz projede çalıştırın. MODAI model dosyalarını, motoru, istemi, Git sürümünü ve testleri kontrol eder. Geri yüklediği durumu yeniden dışa aktarır ve SHA-256 özetini karşılaştırır. Yarım yanıt dosyaya yazılmaz.

Kayıt için proje dışında size özel, boş bir klasör seçin. Kayıt şifrelenmez ve kaynak kod bilgisi içerebilir. Doğrulamadan sonra klasörü kaldırın. Yeniden başlatmayı sınamak için ilk çalıştırmada `--compact-restart-after 4` ekleyin. Normal kullanımda bu test seçeneğini atlayın. Standart yükleyici model ağırlıklarını ve özel Metal derlemesini içermez. Bu özellik tek bir yeni AppleScript, Swift veya Python dosyasıyla, 2.048 token bağlam ve en fazla 256 token çıktıyla sınırlı.

**16 GiB M1 Pro sonucu · gözetimli önizleme.** Sekiz gerçek süreç yeniden başlatmasında kayıtlar doğrulandı. Bir yanıt kesinti noktasından önce bitti. **Dokuz QuickCount denemesinde doğrulanmış yama üretilemedi.** Bu yapılandırmayı gözetimsiz kodlama için önermiyoruz.

### MODAI 6.21 · Adaptive Memory Governor

[macOS için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.21.0) · [QuickCount deneyi](docs/experiments/adaptive-governor.md) · [Metal kurulum adımları](scripts/compact/README.md)

**Tek modelle yeni bir dosya oluşturma.** İsteğe bağlı Apple Silicon deneyi, Qwen4 35B Compact v3 motorunu kendi süreci olarak başlatır. MODAI bellek ve sıcaklık ölçümlerine göre önbellek üst sınırını seçer. Takas trafiği yükseldiğinde motoru güvenli bir okuma sınırında bekletir. Art arda iki sakin ölçümle aynı üretime devam eder. Bekleme süresi görev bütçesine dahildir. Diğer uygulamalara müdahale etmez.

[Yalnızca testleri içeren QuickCount paketini](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.21.0/quickcount-replay.zip) temiz bir Git deposuna alın. Proje komutlarına izin vermeden önce testleri inceleyin. Standart kurulum paketi Strata ve model dosyalarını içermez. Önce ayrı Metal motorunu derleyin. Kurulum kılavuzundaki `RUN` ve `MODAI_STRATA_CONTROL` yollarını ayarlayın.

```bash
modai --model strata:qwen4-35b-a3b-compact --auto-mode --mode solo \
  --low-memory --no-internet --no-project-memory --allow-write \
  --trust-project-commands --model-timeout 1200 --max-hours 0.75 \
  --strata-lab "$RUN" --compact-create QuickCount.applescript \
  "Create a macOS AppleScript app. Ask for text in a dialog, then show only its word count in a second dialog. Use built-ins. At most four lines."
```

Bu deney tek bir yeni AppleScript, Swift veya Python dosyasıyla sınırlı. MODAI eksik cevabı diske yazmaz. Başarı için korunan pytest kontrollerinin ve temiz kopyadaki teslim doğrulamasının geçmesi gerekir. Kesilen denemenin kaydı saklanır. Yeni bir özel motor başlatmak için aynı komutu tekrar çalıştırın. 16 GB Mac’te kullanmadan önce [ölçülen sonuçları](docs/experiments/adaptive-governor.md) inceleyin.

**M1 Pro, 16 GB, dahili SSD.** Qwen4 35B hazırlık kontrolünü geçti ve kod üretimine başladı. QuickCount isteği 11 üretim adımından sonra zaman aşımına uğradı. Her iki çalışma kopyası da temiz kaldı. Bellek baskısından sonra devam etme ve yarım yanıtı reddetme doğrulandı. QuickCount’un bağımsız teslimi doğrulanamadı.

### MODAI 6.20 · Apple Silicon’da yoğun ağırlıkları yeniden kullanma

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.20.0) · [Deney ve sınırlar](docs/experiments/dense-weights.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.20.0/results.json)

[Strata Compact v3 deney motoru](scripts/compact/README.md) tekrar kullanılan yoğun ağırlık bloklarını önce Metal tamponunun boş bölümünde tutar. Ek alanı macOS geri alabilir. Takas trafiği arttığında bütçe daralır. Standart kurulum mevcut motoru değiştirmeden yerel raporlama komutunu ekler.

`RUN` değişkenini deney motorunu hazırladığınız klasöre ayarlayın. Okunan ve önbellekle atlanan baytları, düşürülen blokları ve en yüksek önbellek kullanımını görmek için çalıştırın.

```bash
modai --strata-cache-report "$RUN/native.log"
```

Deney motorunu hazırlarken `--dense-cache-mib 512` ile üst sınırı, `0` ile kontrol koşulunu seçebilirsiniz. 16 GB M1 Pro’da Qwen4 ağırlıklarının 16 MiB’lık bir bölümünde beş geçişte 80 MiB yerine 48 MiB mantıksal okuma yapıldı. Karşılaştırılan 40 bloğun tümü eşleşti. Bu ölçüm yalnızca seçilen bölümü kapsar. Tek modelli 35B Auto Mode deneyi raporda ayrıca açıklanıyor.

### MODAI 6.19 · Projede doğrulanmış sonuçlarla yerel model seçimi

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.19.0) · [Deney ve sınırlar](docs/experiments/adaptive-prefill.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.19.0/results.json)

**Auto Mode**, son 24 saatte benzer koşullarda iki kez bellek baskısı ve aynı GGUF dosyasına doğrulanmış bir devir gördüyse göreve küçük modelle başlayabilir. Strata’yı boş bir yerel portta başlatın, llama.cpp ile `llama-server` kurun. Aşağıdaki örnekte portu, modelleri ve görevi kendi projenize uyarlayın. Proje komutlarına yalnızca güvendiğiniz depolarda izin verin.

```bash
export MODAI_STRATA_PORT=18089
MOD_AGENT_MODEL=strata:qwen4-35b-a3b-compact modai --auto-model --auto-mode \
  --mode solo --low-memory --no-internet --num-ctx 2048 --long-memory \
  --fallback-model "llamacpp:/absolute/path/to/writer.gguf" --cycles 2 \
  --allow-write --trust-project-commands "rate.py dosyasındaki girdi sınırlarını düzelt"
```

Kararı önceden görmek için `--explain-model` ekleyin. Başlangıç modelini `--model` ile sabitleyebilirsiniz. Tek model için `--fallback-model` seçeneğini çıkarın. `--no-project-memory` geçmişe göre seçimi kapatır.

**Adaptive Prefill**, [isteğe bağlı Strata Metal deneyinde](scripts/compact/README.md) girdiyi bellek baskısına ve okuma hızına göre böler. Standart kurulum mevcut motoru değiştirmez. **Neural Memory Engine v6**, proje ve test kayıtları eşleştiğinde birbirine bağlı en fazla dört Python modülünde girdi denetimi önerebilir. Her yeni yama tekrar doğrulanır.

**16 GB M1 Pro deneyi.** Qwen4 35B dahili SSD ile 169 satırı tek geçişte işledi. Bellek baskısı 51 token sonra yanıtı kesti. Qwen2.5 Coder 1.5B, doğrulanmış düzeltme belleğiyle görevi tamamladı. Temiz kopyada 14 test geçti. Toplam süre 263,29 saniyeydi. Aynı bilinen sorunda doğrudan küçük modeli seçen önceki tekrar 9,28 saniye sürdü.

### MODAI 6.18 · Bellek baskısında yerel görevi sürdürme

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.18.0) · [Deney ve sınırlar](docs/experiments/persistent-experts.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.18.0/results.json)

**Adaptive Model Handoff** ile Strata durduğunda görevi seçtiğiniz küçük GGUF devralabilir. Strata sunucusunu başlatın, llama.cpp içindeki `llama-server` komutunu PATH’e ekleyin ve örnekteki iki model adını kendi sisteminize uyarlayın. Test komutları Mac’inizde kod çalıştırabildiği için yalnızca güvendiğiniz bir Git projesinde kullanın.

```bash
modai --strata-models
modai --model strata:qwen4-35b-a3b-compact --fallback-model "llamacpp:/absolute/path/to/writer.gguf" \
  --auto-mode --mode solo --low-memory --no-internet --num-ctx 2048 --cycles 2 \
  --allow-write --trust-project-commands --long-memory "Başarısız sayım testini düzelt"
modai --memory-trace "count"
```

Geçiş için en fazla 4 GiB boyutunda tek dosyalık bir GGUF, temiz bir çalışma kopyası, sonuçlanmamış ilk ekleme çağrısı veya başarısız üretim kontrolü ve art arda üç sağlıklı macOS ölçümü gerekir. Yeterli kaynak veya izinli model yoksa oturum kaydedilir. Sorunu giderince `--resume KOŞU_ID` ile dönün. İlk ek hak model değişimine ayrılır. İkincisi, korunan pytest testi başarısız olan ve geri alınan bir eklemeyi tekrar denemeye yarar.

**Neural Memory Engine v5** işlev ve parametre adları değişse bile daha önce doğrulanmış bir Python tamsayı kontrolünü tanıyabilir. Kod yapısı, izlenen bağımlılıklar ve korunan testler eşleşirse yeni bir öneriye yön verir. Arşivden kod taşımaz. Teslim için testler yeniden çalışır.

**Persistent Expert Cache** Strata Compact v3 için [ayrı derlenen Metal deneyinde](scripts/compact/README.md) model açık kaldığı sürece sık kullanılan uzmanları mevcut tamponda tutar. Standart kurulum mevcut HTTP sunucusuyla çalışır.

16 GiB M1 Pro deneyinde 35B bellek baskısında durdu. İzin verilen 1.5B model aynı oturumda hedefi belirtilmiş düzeltmeyi tamamladı. **Temiz kopyada 14/14 test geçti. Toplam süre 53,706 saniyeydi.**

### MODAI 6.17 · Yerel modeli işe başlamadan önce sınayın

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.17.0) · [Deney raporu](docs/experiments/inference-readiness.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.17.0/results.json)

**Inference Readiness Gate** ile Auto Mode, proje istemini göndermeden önce Strata modelinden kısa bir yanıt ister. macOS’ta bellek, takas hareketi ve sıcaklık durumunu da ölçer. Sunucuyu açın ve ikinci komutta ilk komutun listelediği model kimliğini kullanın.

```bash
modai --strata-models
modai --readiness --model strata:qwen4-35b-a3b-compact
modai --memory-trace "modai/models/experience.py"
```

**Neural Memory Engine v4** başarısız test ile daha sonra doğrulanan çözümü ilişkilendirir. Dosyası ve hedef satırı belirtilen Python görevinde Qwen2.5 Coder 1.5B önce 13/14, ikinci çalıştırmada 14/14 aldı. Üçüncü çalıştırmada MODAI doğrulanmış koşulu yeni öneriden tekrar oluşturdu. Dosya özeti eşleşti ve tek model çağrısıyla temiz kopyada 14 test yeniden geçti.

**16 GB Mac’te günlük işler için küçük model öneriyoruz.** [Adaptive Expert Streaming deneyinde](scripts/compact/README.md) dahili SSD’deki Qwen4 35B Compact v3 hazırlık kontrolünü 43,21 saniyede geçti. Kodlama isteği sırasında takas baskısı yükseldi. Oturum kaydedildi, yama üretilmedi. Deneysel Metal motorunu ayrı kaynak paketi olarak sunuyoruz. Standart kurulum mevcut motorlara dokunmaz.

### MODAI 6.16 · Aynı başarısız yamayı yeniden denemeyi önleme

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.16.0) · [Deney ve sınırlar](docs/experiments/failed-patch-memory.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.16.0/results.json)

Yerel Auto Mode, güvenilen Git projelerinin yalıtılmış kopyalarında, korunan pytest testlerinde başarısız olan aynı yamayı tanır. MODAI’den alınan küçük bir örnekte Qwen2.5 Coder 1.5B ilk seferde `True` değerini tamsayı kabul etti. Sonraki çalıştırmada Neural Memory Engine aynı yamayı yazmadan durdurdu. Modelin ürettiği yeni koşul temiz kopyada 14 testin tamamını geçti. Proje belleğini kapattığımızda aynı hata tekrarlandı. Bu deneyde dosya, işlev ve satır belirtildi.

Strata’yı ayrıca başlatın. `modai --strata-models` çıktısındaki yüklü metin modelinin adını kullanın. Güvendiğiniz projede dosyayı ve satırı uyarlayın.

```bash
modai --model strata:qwen4-35b-a3b-compact --auto-mode --mode solo \
  --low-memory --num-ctx 2048 --long-memory --no-internet \
  --allow-write --trust-project-commands \
  "Sadece src/cart.py dosyasını düzenle. total(items) işlevinde boş girdi kontrolünü 12. satırdan önce ekle."
modai --memory-trace "src/cart.py"
```

`failed_patches.active` proje ve gizlilik profili genelindeki etkin kayıt sayısıdır. Kayıtlar 24 saat sonra etkisizleşir. `--no-project-memory` proje belleğini devre dışı bırakır. `MODAI_TEST_LEARNING=0` ile testlerden öğrenmeyi kapatabilirsiniz.

### MODAI 6.15.1 · Büyük model planlar, küçük model kodu yazar

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.15.1) · [Deney, kurulum ve sınırlamalar](docs/experiments/predictive-rotation.md)

**Yoğun bir Mac’te tek küçük modelle başla.** MODAI’den ayrılan dört testlik örnekte dosya, işlev ve satırı belirttik. Qwen2.5 Coder 1.5B tek çağrı ve 145 yerel token ile iki satır ekledi. Korumalı testler ve temiz kopyada doğrulama geçti. Tam depo kopyalarında iki modelle yapılan [dört denemede](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.15.0/rotation-results.json) 35B planı tamamlanamadı. Bu koşullarda iki modelin birlikte doğrulanmış teslimi yok.

Tek GGUF ile düşük bellek modunda bağlam dolarsa aynı model ve proje için aşağıdaki komutu kullan. `RUN_ID` yerine kayıtlı oturum kimliğini yaz. Yalnızca güvendiğin projelerin komutlarına izin ver. Canlı kaynak, kalibrasyon, SSD ve planlayıcı sınırları geçerliliğini korur.

```bash
modai --auto-mode --mode solo --gguf "$WRITER" --low-memory --num-ctx 4096 \
  --no-internet --allow-write --trust-project-commands --resume RUN_ID
```

Apple Silicon Mac'te uyumlu llama.cpp sunucusu ile eşleşen fit aracını kullanın. Model klasörlerini kaydedin. Aşağıdaki örnekte `PLANNER` büyük modelin ilk GGUF dosyası, `WRITER` farklı bir küçük modeldir. Komut izole bir kopyada kodu değiştirebilir ve testleri çalıştırabilir. Yalnızca güvendiğiniz depolarda kullanın.

```bash
PLANNER="$(modai storage path IQ2_XXS)"
WRITER="$(modai storage path qwen2.5-coder-1.5b)"
modai --auto-mode --mode solo --allow-write --trust-project-commands --no-internet \
  --metal --ssd --num-ctx 2048 --expert-cache-mib auto \
  --planner-gguf "$PLANNER" --planner-seconds 180 --gguf "$WRITER" \
  "Başarısız Python testini yeniden üret ve en küçük doğru düzeltmeyi yap."
```

Planlayıcı araç kullanmadan dört onarım yaklaşımından birini seçer. Süreci kapandıktan sonra küçük model yüklenir. Geçerli yanıt gelmezse kaynak kontrolünün ardından küçük model tek başına deneyebilir. 16 GB M1 Pro'da ilk 35B denemesi takas baskısıyla durdu. 1.5B modelin ürettiği yama negatif teslim sayısını düzeltti. Ek sınamada eksik sayıyla hata verdi. Yayımlanan düzeltme iki durumu da kapsıyor.

- **Predictive Expert Cache** için [ayrı yerel derlemeyi](docs/experiments/predictive-rotation.md) hazırlayıp `--predictive-cache` ekleyin. Motor tekrar eden uzman seçimlerini öğrenir, önbellekten çıkarma sırasını ayarlar ve sınırlı önden okuma ister. Etkinleştiğini oturum kaydından doğrulayın.
- **Neural Memory Engine v3** doğrulanmış onarımı bağımlılıktan veya testten bulabilir. `modai --memory-trace "src/cart.py"` ile geçmiş kanıtları inceleyin.
- **Donanıma göre seçim** benzer başarıdaki yerel modellerin müdahale, bellek, disk ve süre ölçümlerini karşılaştırır. `modai --auto-model --explain-model --no-internet "src/cart.py hatasını düzelt"` ile sıralamayı inceleyin.

### MODAI 6.14.0 · Uyarlanabilir uzman önbelleği ve Neural Memory Engine v2

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.14.0) · [Mimari ve deney sonuçları](docs/experiments/adaptive-ssd.md)

Önce [uyumlu llama.cpp araçlarını](docs/experiments/ssd-magnitude.md#reproduce-locally) kurun. Harici model klasörünü bir kez kaydedin. Planlama komutu en fazla 64 KiB örnek uzman verisi okur ve bellek tahminini gösterir.

```bash
modai storage add "/Volumes/Diskim/Modeller"
MODEL="$(modai storage path IQ2_XXS)" &&
modai --ssd-plan "$MODEL" --num-ctx 2048 --expert-cache-mib auto
```

`ssd_profile_available` değerini kontrol edin. Aşağıdaki komut izole bir kopyada değişiklik yapabilir ve proje testlerini çalıştırabilir. Yalnızca güvendiğiniz Git depolarında kullanın.

```bash
modai --gguf "$MODEL" --metal --ssd --expert-cache-mib auto --num-ctx 2048 \
  --auto-mode --mode solo --resume-automatically --max-hours 1 \
  --no-internet --allow-write --trust-project-commands \
  "Başarısız Python testini yeniden üret ve en küçük düzeltmeyi uygula"
```

`auto` önbelleği başlangıçta seçer ve bellek baskısından sonra yeni denemede küçültebilir. Sayısal boyutlar sabit kalır. `lookup_supported` açıksa tekrar eden kodlarda iki token taslak denemesi için `--ssd-lookup` ekleyebilirsiniz. Bu seçenek deneysel. 16 GB bir Mac’te model yüklenebilse bile üretim sırasında görev duraklayabilir.

Strata kullanıyorsanız önce kendi sunucunuzda bir metin modeli yükleyin. MODAI, `127.0.0.1:8080` adresindeki anahtarsız yerel API'ye bağlanır. İlk komutun döndürdüğü tam kimliği kullanın.

```bash
modai --strata-models
modai --model "strata:MODEL_ID" --no-internet "Projeyi açıkla"
modai --memory-trace "src/cart.py"
modai --auto-model --explain-model --no-internet "src/cart.py içindeki hatayı düzelt"
```

`--long-memory` ile doğrulanmış aşamalı onarımlardan ilgili işlev ve test bilgisi geri çağrılır. Kod, bağımlılıklar veya test kanıtı değişirse eski adım kullanılmaz. `--auto-model` küçük görevlerde benzer başarıdaki kalibre edilmiş modellerden daha az bellek isteyen modeli seçebilir. Çok dosyalı görevlerde başarı sıralaması korunur. Elle seçtiğiniz model değiştirilmez.

### MODAI 6.13.0 · Harici HDD ve SSD’den GGUF kullanımı

[macOS sürümünü indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.13.0) · [Deney ve ölçümler](docs/experiments/ssd-magnitude.md)

Terminalde `modai storage`, MODAI içinde `/storage` yazın. Bağlı diskleri, boş alanı ve kayıtlı model klasörlerini görebilirsiniz. HDD üzerinde model saklayabilirsiniz. Uzman ağırlıklarını sık sık okuyan büyük modeller için hızlı bir SSD önerilir. Proje belleğiniz, ayarlarınız ve kaynak kodunuz yerinde kalır.

**Model diskteyse** klasörünü bir kez ekleyin. Model, disk bağlıyken seçim menüsünde ve `modai --list-models` çıktısında görünür.

```bash
modai storage
modai storage add "/Volumes/Diskim/Modeller"
modai storage path Qwen4
```

**Modeli kopyalamak için** ilk parçayı ve bağlı diski gösterin. Tüm parçalar `MODAI/Models` altına kopyalanır. MODAI dosyaları yeniden okuyup SHA-256 özetlerini karşılaştırır ve klasörü kaydeder. Kaynak dosyalar korunur. Mevcut hedefin üzerine yazılmaz. Kopyalama veya üretim bitene kadar diski bağlı tutun.

```bash
SOURCE="$HOME/Downloads/Qwen4-35B-A3B-UD-IQ2_XXS/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"
modai storage copy "$SOURCE" "/Volumes/Diskim"
MODEL="$(modai storage path IQ2_XXS)" && modai --ssd-plan "$MODEL" --num-ctx 4096 --expert-cache-mib 512
```

Birden fazla sonuç varsa daha uzun bir dosya adı kullanın. `modai storage remove "/Volumes/Diskim/Modeller"` yalnızca kayıtlı klasörü listeden çıkarır. Dosyalar silinmez. Disk çıkarılır veya yerine aynı isimli farklı bir disk takılırsa kayıtlı klasör atlanır.

**Apple Silicon’da deneysel Qwen4 Auto Mode.** Önce [uyumlu llama.cpp sürümünü](docs/experiments/ssd-magnitude.md#reproduce-locally) kurun ve `ssd_profile_available` alanını kontrol edin. Metal tahmini tüm sistemin RAM kullanımını kapsamaz. Güvendiğiniz Git projesinin klasöründe çalıştırın. `--resume-automatically` etkinse kaynakların uygun hale gelmesi için görev süresi boyunca bekleyebilir.

Otomatik devam ve 512 MiB uzman önbelleği birlikte seçildiğinde MODAI tek CPU iş parçacığı ve küçük Metal grupları kullanır. Yüklemeden sonra bellek baskısını tekrar ölçer. Sistem hâlâ yoğunsa kaydedilen oturumun ekranda gösterdiği komutla devam edin. Modelin yüklenmesi yamanın testleri geçtiği anlamına gelmez.

```bash
modai --metal --ssd --gguf "$MODEL" --num-ctx 4096 --expert-cache-mib 512 \
  --auto-mode --resume-automatically --max-hours 1 --allow-write \
  --trust-project-commands --no-internet "Başarısız testi tekrar çalıştır ve hatayı düzelt"
```

Ayrıca çalışan yerel Magnitude sunucusundaki modelleri `modai --magnitude-models` ile görebilirsiniz.

### MODAI 6.12.0 · Apple Silicon’da tek bir GGUF ile komut satırı uygulaması üretin

[macOS pilot sürümünü indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.12.0) · [Deneyi tekrarla](docs/experiments/metal-auto.md) · [Deneme projesini indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.12.0/metal-fixture.zip) · [14 kontrolü incele](docs/experiments/metal-fixture/)

Apple Silicon üzerinde çalışan macOS, Git ve `llama-server` gerekir. Modeli kendiniz sağlarsınız. LM Studio, Ollama ve bulut hesabı gerekmez. `--calibrate --metal` iki kısa Python yanıtını ölçer ve GPU’ya aktarılan katmanları kontrol eder. Ayrı kalibrasyonu atlarsanız ilk görev ölçümü kendisi yapar. MODAI aynı görevdeki denemelerde modeli bellekte tutar. Disk takası sürerse kendi sürecini kısa süre duraklatır. Kaynaklar toparlanmazsa üretimi durdurur.

```bash
# contract.json ve gözden geçirdiğiniz testleri içeren temiz Git projesinde
MODEL="$HOME/Downloads/llama-3-8b-instruct.Q4_K_M.gguf"
unset MODAI_LLAMA_GPU_LAYERS
modai --calibrate --metal --gguf "$MODEL" --num-ctx 1024 --no-internet
modai --auto-mode --cli-contract contract.json --metal --gguf "$MODEL" \
  --num-ctx 1024 --allow-write --trust-project-commands --no-internet \
  --low-memory --cycles 3 --max-hours 0.2 --no-color
```

Bu akış **yeni ve tek dosyalı bir Python aracı** üretir. Proje testleri kendi kullanıcı yetkilerinizle çalışır. Yalnızca incelediğiniz projelerde izin verin. MODAI üretilen programı yeni girdilerle sınar ve temiz kopyada proje testleriyle birlikte tekrar doğrular. Kaynak klasörünüze dokunmaz. Oluşan yamayı uygulamadan önce inceleyin. Yedi günlük hata belleğini kapatmak için `--no-project-memory` kullanın.

**16 GB M1 Pro ölçümü.** Llama 3 8B’nin 33 katmanı GPU’ya aktarıldı. Yükleme sonrası iki kısa yanıt 0,615 ve 0,403 saniye sürdü. Geliştirme sırasında yeni kod 20 kontrolden 12’sini geçebildi ve elendi. Önceki Llama çıktısı ayrı bir deneyde iki turdaki 20’şer kontrolü ve projenin 14 kontrolünü geçti. [Son koşular ve sınırlar](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.12.0).

### MODAI 6.11.0 · Mac’te gerçek bir Python hatasını yeniden dene

[macOS geliştirici sürümünü indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.11.0) · [Türkçe altyazılı terminal videosu](https://wearetheartmakers.github.io/modAI-local/tr.html#repair) · [Ölçümler ve sınırlar](docs/experiments/independent-lab.md)

Bilgisayarındaki GGUF dosyasını doğrudan llama.cpp ile kullanabilirsin. Terminalde `llama-server` erişilebilir olmalı. Komut, Inflection’ın geçmiş bir hatasını ayrı bir kopyada yeniden oluşturur. Testler hesabının izinleriyle çalışır. Önce projeyi incele.

```bash
git clone https://github.com/jpvanhal/inflection.git
cd inflection
export MODAI_LLAMA_GPU_LAYERS=0
modai lab --case inflection --repo . --out ../deney --num-ctx 2048 \
  --gguf "$HOME/Downloads/llama-3-8b-instruct.Q4_K_M.gguf" \
  --control --trust-project-commands
cat ../deney/report.json
```

Her denemede yeni bir çıktı klasörü seç. İlk aşamada model yalnızca sorunun tarifini alır. Laboratuvar, yamayı temiz bir kopyada tüm proje testleri ve yedi ek örnekle denetler. Belge değişikliğinin ardından aynı işi önce bellek açıkken, sonra `--control` ile kapalıyken tekrarlar. İlk depo değişmez. Deney için Inflection veya Boltons seçebilirsin. [Kendi projende kullanma örneği](docs/experiments/independent-lab.md#your-own-repository).

**Mac yoğunken** isteğe bağlı `--warm-file` GGUF dosyasını kademeli okur ve hazırlık süresini kaydeder. macOS bu belleği geri alabilir. Model yine yüklenemezse sistemin sakinleşmesini bekle. Videoda Qwen2.5-Coder 1.5B ile ölçülen koşu yer alıyor. Yukarıdaki komut kendi GGUF dosyanın yolunu nasıl vereceğini gösteriyor.

Proje belleği aynı girdilerle doğrulanan onarımı güncel koddan yeniden oluşturabilir. Model çağrısı gerekmese bile doğrulama tekrarlanır. Aşamalı onarım ve aday karşılaştırmasında `--trial-token-budget 6000` ile yeni üretimler için tahmini yerel bütçe belirleyebilirsin. İlk adayın maliyeti ve token sayımındaki farklar yüzünden bu tutar aşılabilir.

### MODAI 6.10.0 · Doğrulanmış onarım denemeleri ve tasarım sürekliliği

[Ölçümler ve teknik yol haritası](docs/experiments/strategy-trials.md#teknik-yol-haritası) · [Beş işletme deneyi](docs/experiments/design-continuity.md)

Seçtiğin klasörde `modai` yaz. Parametreleri doldurmadan geri dönmek için Esc tuşuna bas. `modai --shell` içinde `/a` yazınca eşleşen komutlar görünür. Dosyalara erişmeden soru sormak için `/ask` kullan. LM Studio'nun modele ayırdığı gerçek bağlam sınırını model menüsünde görebilirsin.

Hatalı bir pytest testi olan temiz Git deposunda proje komutlarını inceleyip güvendiğinde iki yama dene. Model kimliğini ve görev metnini kendi projene uyarla.

```bash
modai --alternatives 2 --allow-write --long-memory --trust-project-commands \
  --model lmstudio:qwen2.5-coder-1.5b-instruct --num-ctx 8192 \
  "billing.py dosyasındaki hatayı düzelt. Sadece dönüş ifadesini tüm öğeleri toplayacak şekilde değiştir."
```

Kaynak klasörün değişmez. `comparison.json` içindeki `selected` alanında temiz kopyada doğrulanmış yamayı incele. Hiçbiri geçmezse seçim boş kalır. Sabit bir modelle başka görevlerden gelen kanıtlar deneme sırasını değiştirebilir. Her yama yeniden sınanır.

16 GB M1 Pro'daki tek bir küçük görevde Qwen2.5-Coder 1.5B ile son üç koşu aynı doğrulanmış yamayı verdi. Ortanca süre **24,70 saniye**, dört çağrıdaki ortanca kullanım **12.087 yerel token** oldu. [Ara denemelerdeki başarısızlıklar ve deney tarifi](docs/experiments/strategy-trials.md).

Web sitesi çalışmalarında işletme sahibinin yanıtları saklanır. MODAI eksik bilgileri sorar, yeni bölümün başlıklarını ve ürünlerle fiyatların eşleşmesini denetler.

#### Siteyi Claude tasarlar, yerel model sürdürür

[6.9 tasarım denemeleri](docs/experiments/design-intelligence.md)

Komut ekranında `/model claude` yaz. MODAI, Claude Code oturumunu kullanır; API anahtarı gerekmez. Sonra "fırınım için bir web sitesi yap" de. MODAI hazır bir şablonla değil, bir sanat yönetimiyle başlar.

```text
sen › /model claude                          önce sorar · bilgisayardan neyin çıkacağını söyler
sen › fırınım için bir web sitesi yap        üç soru: ne satıyorsun, nasıl hissettirmeli, nerede ve ne zaman
                                             Opus tarihli trend kaynağından üç yön önerir
                                             birini seçersin · Sonnet yazar · Opus jüri olarak inceler
sen › /model lmstudio:qwen2.5-coder-7b-instruct-mlx
sen › index.html'e DESIGN.md'ye uyarak "Bu haftanın özel ürünleri" bölümü ekle
                                             tek çapa satırı, sayfanın kendi bölüm iskeleti
                                             design_system ve style_drift görünüşü korur
```

- Üç cevap sayfaya bilgi olarak girer. Örnek metin yalnızca boş bıraktıkların için kullanılır.
- Site her rengi, yazı tipini ve boşluk adımını `:root` değişkenlerine koyar ve `DESIGN.md` yazar.
- Jüri yalnızca ziyaretçinin fark edeceği bozuklukları engeller. Zevke dair öneriler en çok iki cila turu alır, sonra not olarak kalır.
- Sonraki bir düzenleme öğe ekleyebilir. Ama mevcut öğelerin görünüşünü değiştiremez, `DESIGN.md` dışında renk veya yazı tipi de ekleyemez.
- "Placeholder:", "00:00" veya "Map goes here" gibi kaba yer tutucular sayfayı geçemez.

`/design trends`, trend kaynağını güncel kaynaklardan bağlantılarıyla birlikte yeniler.

Bilgisayarın yanıt vermeye devam etmesini sağlayan sınırlar yalnızca yerel modellere uygulanır: bağlam penceresi, yazma parçaları, bellek korumaları ve onarım turları. Claude kendi penceresini, daha büyük yazmaları ve daha çok inceleme turunu kullanır. Claude yalnızca yanıt verir. Araçları, kontrolleri, makbuzları ve `/geri-al`'ı MODAI çalıştırır. api.anthropic.com'a giden her istek `/ağ` ekranında listelenir.

`/selftest`, MODAI'yi güvenmeden önce seçili modelle geçici bir klasörde sınar. `/selftest all` kurulu bütün modelleri bu bilgisayar için sıralar. Python veya JavaScript API'si hakkındaki bir soru, kaynakları gösterilerek yerel belgelerden yanıtlanır.

### Süren ve kaynağını bilen terminal sohbeti

[6.8 terminal denemeleri ve sınırlar](docs/experiments/conversation.md)

Bir proje klasöründe `modai` yaz, Yeni görev'i seç ve sorunu yaz. Yanıt ekranda kalır, sohbet altında sürer. Soru sor, takip et, model değiştir, ertesi gün kaldığın yerden devam et.

```text
sen › sen kimsin?                     MODAI kendisi yanıtlar · model ve dosya yok
sen › bu bilgi nereden geldi?          önceki yanıtın MODAI kaydından
sen › bu proje ne yapıyor?             salt okunur · LM Studio'nun yüklediği bağlama göre
sen › bunu kısaca özetle               klasörü değil önceki yanıtı özetler
sen › /hatırla aç                      bu klasörün sohbeti, yalnızca sende, gizli bilgiler maskeli
sen › /model                           daha uygun kurulu modeli işaretler · eskisini çıkarmayı önerir
```

Kod oturumunu yalnızca yapılacak bir iş söyleyen istek başlatır. MODAI'ye, güncel bilgiye ve projeye dair sorular dosyalara dokunmadan yanıtlanır. Hava durumu, döviz kuru ve saat adı verilen kaynaklardan gelir. `/web` kaynak göstererek yanıt verir. Her yanıtın altında ağ kullanımını ve değişen dosyaları gösteren bir makbuz bulunur. Canlı bir yanıttan sonra gelen kısa takip sorusu tam bir soruya çevrilir ve bu çeviri ekranda gösterilir.

Her istek `num_ctx` ile modelin gerçekte yüklendiği bağlamın küçüğüne sığdırılır. Motor yine de reddederse MODAI iki token sayısını da gösterir ve bildirilen pencereyle bir kez yeniden dener. Uzunluk sınırında kesilen yanıt ekranda kalır, `devam` yazınca gerisi gelir. `/boşalt` modelin belleğini boşaltır, sonraki model aynı sohbeti sürdürür.

Kod oturumunda, mevcut bir dosyanın çoğunu silecek tam yazma reddedilir. Görev açıkça yeniden yazmayı istiyorsa izin verilir. Modele nedeni bildirilir, model hedefli bir düzenleme yapabilir.

Sohbet, bir klasörde `/hatırla aç` yazılmadıkça yalnızca bellekte kalır. Açıldığında son 12 tur, gizli bilgiler maskelenerek, yalnızca senin okuyabildiğin tek bir dosyada tutulur. MODAI o klasörde yeniden açılınca 30 güne kadar eski turlar geri yüklenir. `/hatırla kapat` dosyayı siler. Katı gizlilik profilinde hiç dosya yazılmaz.

Model önerisi yalnızca kurulu bir LM Studio modelini önerir; o model ölçülen boş belleğe, yüklü modelin bırakacağı bellek de eklenince sığmalıdır. MODAI hiçbir modeli kendiliğinden yüklemez.

[Gerçek terminal denemeleri, ölçümler ve sınırlar](docs/experiments/conversation.md)

### Doğrulanmış proje deneyimini yeniden kullanma

Aynı hata geri geldiğinde Neural Memory Engine daha önce teslim edilen düzeltmeyi yeni bir model çağrısından önce sınayabilir. Örneğin Boltons deneyinde Qwen’in ürettiği düzeltme Gemma seçili ikinci çalışmada yeniden oluşturuldu. Yeni model çağrısı gerekmedi ve 471 test yeniden geçti.

Aşağıdaki `--discover` akışında bellek varsayılan olarak açıktır. Aynı proje klasöründe model değiştirebilirsin. Eşleştirme başarısız teste, kaynak dosyanın ve bağımlılıkların içeriğine, önceki adımlara ve doğrulanmış teslim kaydına bağlıdır. Kayıt kaybolursa, girdiler değişirse veya çözümler çelişirse bellekten yama alınmaz.

`modai --inspect-run RUN_ID` çıktısında `experience_replay` alanını incele. `trial_passed` yalnızca o adımın testlerinin geçtiğini gösterir. Sonuç için `delivery.verdict` alanına bak. Bağımsız bir karşılaştırma için yeni göreve `--no-project-memory` ekle. Bu sürümde projeler arasında otomatik aktarım yoktur.

[İki açık kaynak deposunda ölçümler ve deney yöntemi](docs/experiments/project-replay.md)

### Dosya adı vermeden hata keşfi

Güvendiğin, kaydedilmemiş değişiklik içermeyen bir Git deposunda çalıştır. Testlerde geçen ifadelerle sorunu tarif edebilir veya genel tarama yapabilirsin.

```bash
modai --auto-mode --discover --auto-model --low-memory --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet --resume-automatically \
  "Başarısız testleri bul ve düzelt"
```

MODAI en fazla 16 uygun pytest kontrolünü geçici bir Git kopyasında çalıştırır. Başarısız koşulu o satırda çalışan proje fonksiyonuyla eşleştirirse yerel modelden sınırlı bir düzeltme ister. Kanıt yoksa yama üretmeden durur. Bu tarama tüm projenin hatasız olduğunu göstermez.

`modai --inspect-run RUN_ID` ile bulunan hedefleri ve reddedilen denemeleri incele. Kaldığın yerden devam etmek için aynı model ve izinlerle `--discover` seçeneğini çıkarıp görev metni yerine `--resume RUN_ID` yaz. Önceki adımlar yeniden kontrol edilir. Birleşik yama temiz kopyada doğrulanır.

Pilot, doğrudan ve sabit girdilerle sınanan kısa Python fonksiyonlarını destekler. Dosya başına tek üst düzey fonksiyon, tek satırlık düzenleme ve en fazla 12 dosya gerekir. Desteklenen örnekler arasında adlandırılmış argümanlar, basit mantıksal parametreler ve hata satırı belirlenebilen ilk öğe erişimleri var. Testler ve önerilen kod kendi kullanıcı izinlerinle çalışır. Bulut modelleri ve kapsamlı değişiklikler için standart Auto Mode kullan.

[Gemma ve Qwen ile deneyler, süreler ve sınırlar](docs/experiments/task-discovery.md)

### Adlarını bildiğin Python fonksiyonlarını bağımlılık sırasıyla düzeltme

Temiz ve güvendiğin bir Git deposunda her satıra bir dosya, fonksiyon ve beklenen davranışı yaz. Örnekte `price` fonksiyonu `amount` fonksiyonunu çağırıyor. İkisinin de başarısız olan ayrı pytest kontrolleri var. Dosya adlarını kendi projene göre değiştir.

```bash
modai --auto-mode --staged --auto-model --low-memory --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet --resume-automatically \
  "Düzelt app.py:price tutarın iki katını döndürsün
Düzelt core.py:amount girdiyi bir artırarak döndürsün"
```

MODAI önce bağımlılığı düzeltir, ardından her aday yamada önceki adımların testlerini de çalıştırır. Doğrudan örneklerden üretilen kabul kontrollerini ters sırayla tekrarlar. Kesilen çalışmayı `modai --inspect-run RUN_ID` ile incele. Aynı model ve izinlerle görevin yerine `--resume RUN_ID` yaz ve `--staged` seçeneğini çıkar. Kaydedilen dosyalar ve test sonuçları tekrar kontrol edilir. Teslimden önce yama temiz kopyada sınanır.

Pilot akış 2–12 ayrı Python dosyasındaki kısa, tek satırlık `return` içeren üst düzey fonksiyonlar içindir. Proje testleri ve aday kod kullanıcı izinlerinle çalışır. Bulut modelleri veya daha kapsamlı değişiklikler için standart Auto Mode kullan. `--calibrate` ile ölçülen yerel modeller arasında seçim yaparken bellek baskısı ve geçmiş duraklamalar da değerlendirilir. Elle seçilen model korunur.

[İki dosyalı deney, bellek ölçümleri ve sınırlar](docs/experiments/staged-repair.md)

### Küçük modellerle uzun görevler

`modai --plan "modai/updates.py ve modai/__init__.py dosyalarını güncelle"` ile bağımlılık sırasını model yüklemeden incele. Auto Mode değişen girdileri yeniden denetler. İlgili testleri önerir ve son doğrulamayı korur. `--transfer-from auto` ile öğrenilen ifade, modelden düzenleme istenmeden önce ayrı bir kopyada sınanır.

`--auto-model --low-memory --resume-automatically` ile kaynaklar rahatladığında uygun yerel modelle sınırlı yeniden denemeyi açabilirsin. Elle seçilen model korunur. Komut çalıştırma iznini yalnızca güvendiğin projelerde ver. `modai --performance` doğrulanan teslim başına maliyeti, `modai --memory-trace "sorgu"` ilgili bellek kayıtlarını gösterir. [6.4 deneyi ve sınırları](docs/experiments/stage-memory.md)

### Modeller arası proje deneyimi

Neural Memory Engine, bir modelin temiz teslimden geçmiş düzeltmesini aynı projede başka bir modele örnek olarak sunabiliyor. [Komut örnekleri](#teach-from-a-successful-run) ve [deney sonuçları](docs/experiments/model-transfer.md) ile başlayabilirsin.

1. Başarılı Auto Mode yamasını incele. Uygulamadan önce `--learn-repair` ile bir fonksiyon ve bir regresyon testi belirt. Test önce aynı fonksiyonu çağırarak hata vermeli, yama sonrasında geçmeli.
2. `modai --transfer-status OTURUM_KİMLİĞİ` ile güncelliği denetle. Bu komut test çalıştırmaz. Değişen test, bağımlılık veya uyumsuz kaynak kodu eski örneği devre dışı bırakır.
3. Yeni çevrimdışı Auto Mode görevinde `--transfer-from OTURUM_KİMLİĞİ` ile örneği seç. `--transfer-from auto` uygun örnekleri bu yerel modelin doğrulanmış sonuçlarına göre sıralar. Karşılaştırma için aktarım seçeneğini kaldırıp `--no-project-memory` kullan.

Bu pilot tek parametreli bir Python fonksiyonundaki dönüş ifadesine odaklanır. Alıcı model, güncel değişken adlarıyla hazırlanmış aday ifadeyi görür. Öğretici modelin konuşması aktarılmaz. Uzun işlerde her parçayı ayrı bir kabul testiyle doğrula. Kesintisiz gece çalışması veya hatasız üretim garantisi yoktur.

### MODAI 6.2.0 · Geliştirici pilotu

Neural Memory Engine artık proje kararını belirli bir Git sürümü, Python fonksiyonu ve pytest testi ile ilişkilendiriyor. [Yukarıdaki örneği](#try-a-tested-decision) temiz bir MODAI kopyasında deneyebilirsin. `--verify-decision` güvenilen projenin kodunu ayrı Git kopyasında kendi kullanıcı izinlerinle çalıştırır. Testin geçmesi ve ilgili fonksiyonu çağırması gerekir. `--decision-status releaseOrder` herhangi bir test çalıştırmadan kanıtı gösterir.

- **verified** durumunda seçilen test ve izlenen dosyalar kaydedilen kanıtla uyumludur.
- **stale**, **failed** veya **blocked** durumunda karar otomatik geri çağrılmaz. Dosyaları inceleyip aynı testi yeniden doğrula.
- **unverified** henüz sınanmamış yerel nottur. Bulutla paylaşılamaz.

Yerel Auto Mode geçmiş proje bilgisini varsayılan olarak kullanır. Aynı görevin yeni denemesinde `--no-project-memory` ile eski not ve oturum ipuçlarını dışarıda bırakabilirsin. Devam kaydı ve testler korunur. Bulut yazarı için yalnızca paylaşmak istediğin doğrulanmış metnin sürümünü `--share-decision releaseOrder@1` biçiminde belirt. Normal bulut yazarı API yapılandırması ister. Deneylerde kullanılan abonelik istemcileri ayrı bir ölçüm düzenine aittir.

Gece boyunca her görevin tamamlanması, kusursuz kod üretimi ve milyar token ölçeğinde doğru hatırlama bu pilotta kanıtlanmadı. [Deney raporunda](docs/experiments/decision-pilot.md) başarılar ve kesintiler birlikte yer alıyor.

### Studio 6.1 ve Neural Memory Engine

`modai demo --auto-model` yüklü bir yerel modelle ayrı bir Git projesinde küçük bir onarım dener. Modelle başlattığın örnek proje `~/.modai/demos/` altında saklanır. Terminal kapandıysa veya Mac yeniden başladıysa `modai demo --list-runs` ile kayıtlı demoları listele. Önceki sürecin durduğunu ve klasöre hâlâ güvendiğini doğruladıktan sonra ekranda gösterilen devam komutunu kullan. `modai --memory-trace "cart"` aynı proje ve gizlilik profilindeki oturum kayıtlarını tarar. Sürüm eşleşmelerini, kaynağı ve elenen kayıt sayılarını gösterir. `modai --memory` ise açıkça kaydettiğin proje notlarını gösterir. Arşiv disktedir. Modelin bağlam sınırı korunur.

[Telefonla takip ve yönlendirme videosu](https://wearetheartmakers.github.io/modAI-local/tr.html#mobile) İngilizce anlatım ve Türkçe altyazı içerir. Örnek oturumdaki QR kodu eşleştirme yapmaz.

```bash
modai studio
modai studio --studio-run --trust-project-commands --studio-apply
```

İkinci komutu yalnızca test komutlarına güvendiğin projede kullan. Mac’te **Workspace → Find models** ile yerel model seç. Proje kararını kaydet, görev ekle ve sıradaki işi kontrol ettikten sonra başlat. Onaylanan tek iş 4.096 bağlamda ve yalıtılmış Git kopyasında yürütülür. **Apply reviewed patch** yalnızca doğrulanmış, görüntülediğin yama ile temiz ve aynı commit’teki çalışma ağacında kullanılabilir. İşlem commit atmaz.

Telefon için aynı güvenilir ağda Mac’in yerel IP adresine ait ve telefonda güvenilen TLS sertifikasını hazırla. Sertifikayı `~/.modai/studio/cert.pem`, özel anahtarı `~/.modai/studio/key.pem` konumunda tutabilir veya dosyaları parametre olarak verebilirsin.

```bash
modai remote
modai remote --studio-tasks --device-minutes 30
```

İlk komutla oturumu takip edebilir, duraklatabilir ve sürdürebilirsin. İkinci komut görev iletimine izin verir. QR’ı iki dakika içinde tara. Mac’teki özel bağlantıyı aç, iki cihazdaki altı haneyi karşılaştır ve eşleşiyorsa onayla. **Revoke** erişimi iptal eder. Kaynak kodunu telefonda görmek için ayrı olarak `--studio-diff` ekle. Şifreleme uyarısı alırsan dur. Genel internete port açma.

Yerel Auto Mode üretim sırasında takas hızını, kalan belleği, sistem yükünü, sıcaklığı ve geçen süreyi takip eder. Durdurulan isteğin yarım düzenlemesi uygulanmaz. Mevcut oturumu ve önceki düzenlemeleri kontrol ettikten sonra devam et. MODAI 6.0, [MIT lisansıyla](LICENSE) dağıtılır.

Proje klasöründe `modai studio` ile bir oturum seç. Taranan test sayısını, temiz doğrulamanın süredeki payını ve yama eşleşmesini incele. **Preview Markdown report** ile raporu gözden geçir, **Save report** ile kaydet. Aynı özeti terminalde `modai --studio-report RUN_ID` ile alabilirsin. Komut, kayıtlı kanıtları okur. Testleri veya modeli yeniden çalıştırmaz. `modai studio --studio-diff` doğrulanmış yamanın değişen bölümlerini önce ve sonra gösterir. Kaynak görünümü varsayılan olarak kapalıdır.

Telefon desteği için Mac açık ve aynı güvenilir yerel ağda olmalı. TLS ve kişisel bağlantı gerekir. `--studio-tasks` izniyle sıraya yeni iş ekleyebilir veya duraklatılmış, çevrimdışı ve yalıtılmış yerel Auto Mode oturumuna talimat gönderebilirsin. İşleri başlatma yetkisi Mac’te kalır. `modai demo --model lmstudio:google/gemma-4-e2b` ayrı bir Git örneğinde indirim hatasını dener. `modai --check-logins` yerel istemcilerin oturum durumunu kontrol eder. [Kapsam ve sınırlamalar](docs/STUDIO_6.md)

### 5.10.0 ile dosyalar arası proje belleği

`calc.py`, `fields.py` üzerinden `settings.py` içindeki bir değeri kullanıyorsa yalnızca ayar dosyasındaki değişiklik bile doğru çözümü değiştirebilir. Yerel Auto Mode ve `--repair-search` artık doğrudan ve dolaylı Python bağımlılıklarını karşılaştırıyor. Öncelik kararı için ek bir model çağrısı gerekmiyor.

Güvendiğin temiz bir Git deposunda `modai --repair-search --trust-project-commands --allow-write --search-budget 8` komutunu kullanabilirsin. `solution_memory.reason` veya `modai --inspect-run RUN_ID` içindeki `repair_memory.conditions` alanında `dependency_changed` görürsen MODAI uygun bir bağımlılık kaydı bulamamıştır. Normal arama devam eder. `MODAI_REPAIR_LEARNING=0` bu sıralamayı kapatır.

Kök dizindeki ve `src/` altındaki statik Python içe aktarmaları izlenir. Çalışma anında seçilen modüller, haricî paket sürümleri ve ortam değişkenleri kapsam dışındadır. [Deney sonuçları ve sınırlar](docs/experiments/dependency-memory-5100.md) · [MODAI'yi destekle](https://github.com/sponsors/WeAreTheArtMakers)

### 5.9.0 ile çözümün geçerli olduğu koşulları hatırlama

Aynı satır, önceki bir işlem değiştiğinde farklı bir düzeltme gerektirebilir. Yerel Auto Mode ve `--repair-search` artık fonksiyonun yapısını, ait olduğu sınıfı, Python dosyasını ve korunan testleri birlikte değerlendiriyor. Boş satırlar veya açıklama satırları değişebilir. Sonuç her seferinde yeniden sınanır.

`modai --inspect-run RUN_ID` çıktısında `repair_memory.conditions` alanı her konumu ayrı gösterir. Test güdümlü aramada `solution_memory.reason` alanına bakabilirsin.

- `exact` güncel kod yapısının ve korunan testlerin eşleştiğini gösterir.
- `transfer` aynı fonksiyon ve test koşullarında çözümün en az iki farklı dosya sürümünde işe yaradığını gösterir.
- `routine_changed` veya `insufficient_contexts` durumunda normal arama devam eder.
- `contradicted` veya `conflicting_solutions` durumunda çelişen kanıt nedeniyle öneri verilmez.

Test güdümlü aramada son deneme de olsa doğrulanmış bir ret önceki öneriyi geri çektirebilir. Zaman aşımı ret sayılmaz. Yerel Auto Mode’da tek bir düzenlemeyi izleyen aynı hata aynı testte ve satırda yeniden oluşursa öneri geri çekilir. Önceki kayıtların güvenilirliği yeniden doğrulanamıyorsa bunlara öncelik verilmez. [Karşılaştırma, testler ve model ölçümleri](docs/experiments/repair-context-590.md).

### 5.8.0 ile başarılı onarımlardan öğrenen çözüm seçimi

Aynı Python hatası geri geldiğinde MODAI daha önce doğrulanmış yaklaşımı önerebilir. Düzenlemeyi güncel dosyadan oluşturur. Önce güvendiğin temiz Git projesinin test komutlarını incele. Hatanın yerini bilmiyorsan yerel modelle şu akışı kullan.

```bash
modai --auto-mode --local-first --no-internet --allow-write \
  --trust-project-commands --model lmstudio:google/gemma-4-e2b \
  --num-ctx 4096 "Projede birden fazla hata bul, yeniden üret ve testleri değiştirmeden düzelt"
modai --list-runs
modai --inspect-run RUN_ID
```

`RUN_ID` yerine oturum kimliğini yaz. `repair_memory.selection` öneriyi, `adopted` modelin tercihini gösterir. Model başka bir geçerli seçeneği kullanabilir veya düzenleme yapmaktan vazgeçebilir. Yamayı uygulamadan önce `delivery.verdict` değerini ve değişiklikleri incele.

Elinde zaten başarısız bir pytest testi varsa model yüklemeden küçük değişiklikleri deneyebilirsin.

```bash
modai --repair-search --search-budget 6 --allow-write --trust-project-commands
```

Aynı kaynak satırı başka bir konuma taşınsa bile doğrulanmış aday ilk sıraya gelebilir. `solution_memory.prioritized` bunu, `learned` yeni bir başarı kaydını gösterir. Öğrenmek için tek düzenlemenin bütün hataları gidermesi ve temiz tekrarda da geçmesi gerekir. Eşitlikte, yetersiz kanıtta veya korunan testler değiştiğinde eski tercihe öncelik verilmez.

Yeni tablolarda veritabanı başına en çok 512 kayıt tutulur. 90 günü aşan kanıtlar sıralamaya girmez. `MODAI_REPAIR_LEARNING=0` bu özelliği kapatır. Başarısız deneme belleği ve test sıralaması ayrı çalışır. [Ölçümler, model denemeleri ve sınırlar](docs/experiments/solution-selection-580.md).

### 5.7.0 ile geçmiş hatalardan öğrenen test sırası

MODAI, hangi Python fonksiyonundaki değişikliğin hangi testi bozduğunu proje bazında hatırlar. Görev daha sonra başarıyla tamamlansa bile ara denemelerden öğrenebilir. Aynı sınıf ve fonksiyon yeniden değiştiğinde ilgili testi öne alır. Hatalı aday erken elenir. Başarılı bir adayın temiz tesliminde test paketi eksiksiz çalışır.

```bash
modai --auto-mode --local-first --no-internet --allow-write \
  --trust-project-commands "Hatayı yeniden üret, düzelt ve testleri çalıştır"
modai --list-runs
modai --inspect-run RUN_ID
```

Komutları yalnızca incelediğin ve güvendiğin temiz Git projesinde çalıştır. `RUN_ID` yerine kayıt numarasını yaz. `pytest_impact` içindeki `details.change_history` bölümünde seçilen testi, farklı hatalı sürüm sayısını ve puanı görebilirsin.

Aynı yamanın tekrarı puanı artırmaz. Her kaydın ağırlığı yedi günde yarıya iner. 30 günü aşan kayıtlar ve değişen testler dikkate alınmaz. En fazla 256 ilişki yerelde tutulur. Bu özelliği kapatmak için komutun başına `MODAI_TEST_LEARNING=0` ekle. [Deney sonuçları ve kapsam](docs/experiments/change-history-570.md).

### 5.6.0 ile bağımsız süreçlerde teslim doğrulaması

[Türkçe altyazılı rehber](https://wearetheartmakers.github.io/modAI-local/tr.html#video) İngilizce sesle açılır. Kurulum, yerel model, Auto Mode, Studio, doğrulama, kesilen görev, bulut incelemesi ve yamanın uygulanması sekiz bölümde gösterilir.

Güvendiğin projenin test komutlarını incele. Temiz Git klasöründe, test dosyaları birbirinden bağımsızsa şu komutu kullan.

```bash
MODAI_DELIVERY_WORKERS=adaptive modai --auto-mode --local-first --allow-write \
  --trust-project-commands --no-internet "Hatayı yeniden üret, düzelt ve testleri çalıştır"
```

MODAI kendi deposunda uyarlamalı seçimi açar. Uygun projelerde her süreç aynı yamayı ayrı Git kopyasında sınar. Önceki test süreleri yalnızca çalışma sırasını belirler. Eksik, çift veya tutarsız test kayıtları teslimi durdurur. Testler aynı veritabanını, portu veya dosyalar arası ortak durumu kullanıyorsa `MODAI_DELIVERY_WORKERS=1` seç.

M1 Pro’da aynı yama ve üç süreçle 810 testin temiz doğrulaması 279,72 saniyeden 233,25 saniyeye indi. [Ölçümler ve sınırlamalar](docs/experiments/distribution-560.md).

### 5.5.0 ile kaldığın yerden devam et

M1 Pro ve 16 GiB bellekte, Gemma 4 E2B ile teslim aşamasını kontrollü kestik. Oturum sürdürülünce 810 test 5.4.0 hedef deposunda geçti. Yama değişmedi, sayaç 353 tokenda kaldı. Kurtarma 499,29 saniye sürdü.

Güvendiğin temiz bir Git deposunda başla. `--trust-project-commands` proje komutlarını çalıştırma izni verir. Önce bu komutları gözden geçir. MODAI izole bir kopyada çalışır ve başarılı teslimden sonra incelenebilir bir yama üretir.

```bash
modai --overnight --resume-automatically --max-hours 12 \
  --local-first --model lmstudio:google/gemma-4-e2b --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet \
  "Projeyi incele, bir hatayı yeniden üret, düzelt ve testleri çalıştır"
```

- **Görevi izle.** Aynı klasördeki ikinci terminalde `modai studio` yaz, yalnızca kendi bilgisayarında açılan özel bağlantıyı kullan. Görev adımlarını, testleri, model kullanımını, son bellek örneğini ve değişen yolları gör. Duraklatma sonraki tur sınırında devreye girer. Süre sayacı işlemeye devam eder.
- **Oturumu sürdür.** `modai --list-runs` ile oturum kimliğini bul. Model çalışırken kapanmış bir göreve aynı izinlerle `modai --overnight --resume-automatically --local-first --no-internet --allow-write --trust-project-commands --resume RUN_ID` yazarak dön. Otomatik bekleme geçici servis sorunlarıyla sınırlıdır. Kapanan bir süreç yeniden başlatılmalıdır. 12 saat bir üst sınırdır.
- **Teslimi kurtar.** Doğrulama kesildiyse veya pytest zaman aşımına uğradıysa `modai --recover-delivery RUN_ID --trust-project-commands` kullan. Kayıtlı yama, temel commit ve gizlilik kapsamı kontrol edilir. Temiz kopyada tam testler baştan çalışır. Model yeniden çağrılmaz. Başarısız testler başarılı sayılmaz.
- **Küçük bağlamı koru.** 4.096 token bağlamda bellek özeti en çok 2.048 bayt kullanır. İlgili kararlar, geçmiş hatalar ve doğrulanmış örnekler seçilir. Kaynak ve test kaydı eşleşen eski hatalar erken kontrol edilir. [Deney raporunda](docs/experiments/continuity-550.md) bir milyon tokenlık arşiv ölçümü ve iki yerel modelin sonuçları var.

**Yerel yazıcıya bulut desteği** için `/cloud setup` ile sağlayıcı ve modeli ayarla. API anahtarını sağlayıcının ortam değişkeninde tut. Güncel birim fiyatları `MODAI_CLOUD_INPUT_USD_PER_MILLION` ve `MODAI_CLOUD_OUTPUT_USD_PER_MILLION` olarak tanımla. `guarded` profilinde, paylaşma yetkin olan projelerde kullan.

```bash
modai --intelligent --local-first --allow-write --trust-project-commands \
  --internet --allow-cloud --cloud-budget-usd 2 --cloud-review \
  "Fatura hesabındaki hatayı düzelt ve testleri doğrula"
```

Tekrarlanan uygun bir hatada yerel yazıcı en fazla bir kez görüş isteyebilir. `--cloud-review` seçilirse teslim öncesi aynı yama için bağımsız onay gerekir. Buluta yalnızca görevden en çok 420 karakter, seçili kontrol adları ve en çok altı dosyadan toplam 3.200 baytlık fark gönderilir. Büyük yamalar ya da eksik görev açıklamaları onaylanmaz. Ücret tahmini sağlayıcının faturasıyla farklılık gösterebilir. Kullanım belirsizse yeni danışma yapılmaz. Bulutun doğrudan kod yazması için ayrı `--cloud-coder` seçeneği kullanılabilir.

Terminalde proje dizinine geçip `modai` yaz. [Yerel kalibrasyon](#yerel-modeli-ölç-ve-otomatik-seç) veya [belge araştırması](#kodlamadan-önce-güncel-belge-araştırması) ile başlayabilirsin.

### macOS için hızlı kurulum

Paket imzasızdır. Uyarı alırsan resmî sürümü ve SHA-256 değerini kontrol et. [Apple’ın açıklamasını](https://support.apple.com/tr-tr/102445) incele. İhtiyaç duyarsan [Sentinel](https://github.com/alienator88/Sentinel) bağımsız bir yardımcı araçtır. Yayıncıyı doğrulamaz. Sistem korumalarını açık tut.

[Mac paketini indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/modai-macos.zip) · [Sürümler ve SHA-256 özetleri](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest)

ZIP dosyasını açıp **Install MODAI.command** dosyasını çalıştır. Terminal üzerinden de kurabilirsin. Bu komut yayımlanan betiği çalıştırır. İstersen önce `install.sh` dosyasını indirip incele.

```bash
curl -fsSL https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/install.sh | /bin/bash
```

Yeni bir Terminal penceresi aç, projenin klasörüne gir ve `modai` yaz. Aynı pencerede devam etmek için önce `export PATH="$HOME/.local/bin:$PATH"` çalıştır. Yazılı komut ekranı için `modai --shell` kullan.

Menülerde ok tuşlarıyla gezin. Enter açar, Esc bir üst seviyeye döner; ayar listesinde Esc kaydedilmemiş taslağı iptal eder. Sayısal ayarlarda hazır değerler listelenir, yazmak isteğe bağlıdır. Komut ekranında `/` yazınca eşleşen komutlar görünür: ↑ ↓ seçer, Tab tamamlar, Esc satırı temizler veya menüye döner. Genel bir soru dosyalara erişmeden yerel modelle yanıtlanır. Proje hakkındaki soru salt okunur yanıtlanır ve dayandığı dosyalar gösterilir. Yalnızca açık bir değişiklik isteği ("oluştur", "düzelt", "güncelle" …) yazma izinli kod oturumu başlatır. LM Studio sunucusu kapalıysa MODAI, görev kaydı oluşturmadan önce sunucuyu 127.0.0.1 üzerinde başlatmayı önerir.

Kod oturumunu yalnızca yapılacak bir iş söyleyen istek başlatır: düzelt, oluştur veya ekle gibi bir değişiklik fiili ya da landing page gibi yapılacak bir şey. Geri kalan her şey, yazım hatalı selamlar dahil, dosyalara dokunmadan yanıtlanır. Sen kimsin, seni kim yarattı veya seni nasıl kullanırım gibi MODAI'nin kendisiyle ilgili sorulara MODAI anında yanıt verir. Bu yanıt kullanılan modeli, klasörü ve internet durumunu gösterir, kullanım yollarını listeler ve modele tahmin yaptırmaz. İsteğiniz soru gibi okunuyorsa `/görev GÖREV` onu görev olarak çalıştırır. Çalışan bir görevi Ctrl+C durdurur; makbuz yine de değişen dosyaları listeler ve `/geri-al` onları geri alır.

Bir yanıt sohbeti bitirmez. Yeni görev ekranına yazılan istek aynı ekranda bir sohbet açar; yazmaya devam edin, Esc menüye döner. Yerel model son soruları ve yanıtları bağlam penceresine sığacak kadar görür; böylece "neden?" konusunu kaybetmez. Canlı bir yanıttan sonra gelen kısa takip sorusu tam bir soruya çevrilir ve bu çeviri ekranda gösterilir: hava durumundan sonra "peki Ankara?", "ya yarın?" veya "şemsiye almalı mıyım?" yeni yer ya da gün için tahmini yeniden alır; kurdan sonra "peki euro?" veya "ya 250?" diğer para birimini korur. Kaynağa yalnızca yer, gün veya para birimi gider, cümlenin geri kalanı gitmez. `/unut` sohbeti temizler. `/boşalt [MODEL]` LM Studio veya Ollama modellerini bellekten çıkarır ve boşalan belleği gösterir. `/model` bir seçici açar; başka bir model hâlâ bellekteyse MODAI önce onu çıkarmayı önerir. Sohbet modelde değil MODAI'de tutulur; bu yüzden sonraki model sohbeti sürdürür ve MODAI kaç sorunun aktarıldığını söyler. Seçili model bellekte değil de başka bir model yüklüyse MODAI ikisini birden yüklemek yerine diğerini çıkarıp sizin seçtiğinizle devam etmeyi önerir.

Bir yanıtın nereden geldiğini sorarsan MODAI modele sormadan kendi kaydından yanıtlar. Kaynak MODAI'nin kendi bilgileri, bu bilgisayarın saati, Open-Meteo ya da Frankfurter, gösterilen web kaynakları veya modelin okuduğu dosyalar olabilir. Yerel modele giden her istek `num_ctx` ile LM Studio'nun modeli yüklediği bağlamın küçüğüne sığdırılır. Önce eski turlar, sonra dosya alıntıları kısaltılır. Motor yine de reddederse mesaj iki token sayısını da gösterir ve MODAI bildirilen pencereyle bir kez yeniden dener. Uzunluk sınırında kesilen yanıt ekranda kalır, `devam` yazınca gerisi gelir. MODAI bir yanıttan sonra o tür sorular için açıkça daha uygun, kurulu bir modelin adını verebilir. Öneri modelin boyutunu, kullanılabilir belleği ve geçiş için `/model` komutunu gösterir; MODAI modeli kendiliğinden yüklemez. `/hatırla aç` bu klasörün sohbetini oturumlar arasında, gizli bilgiler maskelenerek, yalnızca senin okuyabildiğin bir dosyada saklar. `/hatırla kapat` bu dosyayı siler.

`/selftest` (veya `modai --selftest`) MODAI'yi, ona güvenmeden önce bu bilgisayarda seçili modelle sınar. Geçici bir klasörde çalışır ve hiçbir proje dosyasına dokunmaz. Sınanan adımlar şunlardır: modelsiz kimlik sorusu, içerik silme koruması, genel soru, proje sorusu, dosya görevi, `/geri-al` ve internet açıksa güncel bilgi. Karne her adımın süresini verir ve başarısız adımlar için ne yapılacağını söyler. Modelin araç çağrısını Markdown olarak yazıp şemayla bir kez daha sorulması gerekip gerekmediğini de gösterir. Bu yeniden deneme artık tek seferlik `modai "GÖREV"` dahil her kipte açıktır; `--no-recover-tools` kapatır. "Bunu" veya "onu" özetleme, çevirme ya da yeniden yazma istekleri dosyalara değil önceki yanıta uygulanır. Bir görevin kontrolleri başarısız olursa MODAI statik site, tarayıcı ve Python kalitesi kontrollerini klasörün görevden önceki hâlinde yeniden çalıştırır. Zaten var olan bir başarısızlık raporlanır ve olduğu gibi bırakılır; modele "onarması" için verilmez. Görevin yarattığı başarısızlık teslimi engellemeye devam eder. Onarım görevleri, başarısız testler, istenen dosyanın eksik olması ve çalıştırılamayan kontroller hiçbir zaman eski hata sayılmaz. Tek bir dosyayı ve içeriğini birebir veren bir görev ("hello.txt oluştur ve içine şu satırı yaz: …") MODAI dosyayı denetlediği anda biter. Böyle bir görev yalnızca o dosyaya yazabilir ve dosya o metni içerene kadar tamamlanmış sayılmaz. Yazma koruması her yazmayı dosyanın görevden önceki hâliyle karşılaştırır; art arda iki yazma onu adım adım silemez. Bir sayfada okuyucunun gördüğü kelimelere bakar. Aynı boyutta ama başka bir konudan söz eden sayfa ya da yerini bir yer tutucuya bırakmış bir menü reddedilir; ret mesajı düşen kelimeleri sayar. Korumayı yalnızca açıkça "baştan yaz" ya da "sıfırdan" demek kaldırır. Bir düzenlemenin eski metni dosyada yoksa hata, modelin kopyalayabilmesi için en yakın gerçek satırları numaralarıyla gösterir. Bir web sitesi görevi sayfaya da ulaşmalıdır. Görevin adını verdiği sayfa ("index.html'e bir düğme ekle") değişmiş olmalı, yeni bir betik ya da stil dosyası da bir sayfadan yüklenmelidir. Aksi hâlde iş bitmiş sayılmaz; MODAI modele hangi etiketi nereye ekleyeceğini söyler. Görev yalnızca bir şey eklemeyi istiyorsa, sayfanın görevden önceki metni yerinde kalmalıdır. Görevin bir düğme ya da anahtar için eklediği düğmeyi de bir betik karşılamalıdır. Model, görevin değiştirmesini istediği dosyaların güncel metnini (her biri 12 KB'a kadar) baştan alır; böylece gerçekte orada olanı düzenler. Bir sayfanın </html> etiketinden sonrasına ekleme reddedilir. Eski metni dosyadan yalnızca boşluklarla ayrılan bir düzenleme ("<body>" yerine "<body >") tek bir eşleşme varsa uygulanır. Bir sayfa telefonda ya da tablette sarmayan bir flex satırı yüzünden taşarsa, tarayıcı kontrolü o satırı ve öğe sayısını söyler. Onarım isteği, satırı nowrap yapan her CSS kuralını (@media içindekiler dahil) dosya ve satır numarasıyla listeler. Dolgu ve kenarlık tam genişlikteki bir kutuyu kapsayıcısından genişletiyorsa (box-sizing: content-box), kontrol bunu söyler ve box-sizing: border-box ister. Görev tek bir dosya adı veriyorsa ve model yolu olmayan bir düzenleme gönderirse, düzenleme o dosyaya uygulanır; yine de dosyanın metniyle eşleşmesi gerekir. Gerçek bir düzenlemenin yanındaki boş düzenleme nesnesi, tüm çağrıyı geçersiz saymak yerine atlanır. Aynı görevde daha önce silinmiş bir metni hedefleyen düzenleme, bunu söyleyen ve dosyanın şimdi nasıl bittiğini gösteren bir hata alır.

`/model claude` (veya `/model claude:opus`) Claude'u Claude Code oturumunla (claude.ai aboneliğinle) sohbete getirir; API anahtarı gerekmez. MODAI önce sorar ve bilgisayardan nelerin çıkacağını söyler: soruların, görev, MODAI'nin okuduğu dosyalar ve araç çıktıları Anthropic'e gider. Claude yalnızca yanıt verir; araçları, kontrolleri, makbuzları ve `/geri-al`'ı MODAI çalıştırmaya devam eder. Claude Code CLI düz bir model olarak çalışır: kendi araçları, ayarları, MCP sunucuları ve oturum geçmişi kapalıdır. Her istek `/ağ` listesinde api.anthropic.com olarak görünür. Yerel model seçili kalır; `/model MODEL` ile geri dönülür. Web sitesi görevleri ("tek sayfalık web sitesi", "web sayfası", herhangi bir `*.html`) artık açılış sayfası ve ön yüz tasarım becerilerini yükler. Bir bulut modelinin metinle sardığı ya da XML olarak yazdığı araç çağrısı asla çalıştırılmaz; MODAI düz JSON çağrıyı bir kez yeniden ister. Tarayıcı kontrolü bir karanlık mod veya tema düğmesine, bir ziyaretçi gibi bir kez tıklar ve görünür hiçbir şey değişmezse başarısız sayar. Bulut görevlerinin bağlam bütçesi bulut modelinin penceresine göre ayarlanır (Claude için 160.000 token); yerel modelin o an yüklendiği pencere bunu hiçbir zaman sınırlamaz. Değişmemiş aynı dosya üçüncü kez okunursa, "öncekini kullan" hatırlatması yerine tam metin yeniden verilir. MODAI'nin bu bilgisayarı yormamak için koyduğu sınırlar (bağlam penceresi, sınırlı yazma parçaları, bellek ve ısı korumaları) yalnızca yerel modellerde geçerlidir; bir bulut modeli tek seferde 60.000 karaktere kadar yazabilir. Bulut token bütçesi API anahtarlarındaki harcamayı korur, Claude Code aboneliğine uygulanmaz. Claude seçiliyken görsel tasarım incelemesini de Claude yapar: mobil ve masaüstü ekran görüntüleri isteğin içinde gider (dosya aracı açılmaz). Claude'un kararı, yerel görüntü modelininki gibi teslimi durdurabilir. Yerel modele, tek seferde yalnızca yanıt sınırına sığacak kadar yazabileceği söylenir (yanıt tokenı başına yaklaşık 2,5 karakter, 4.000 ile 16.000 karakter arası); daha büyük dosyalar append ile devam eder. İçeriği yalnızca "içerik sonra eklenecek" notundan oluşan bir sayfa bölümü ("<!-- Bread items will be added here -->") onu dolduran bir betik yoksa kontrolden geçemez.

**Web siteleri için tasarım zekâsı.** Claude seçiliyken bir web sitesi oluşturma veya yeniden tasarlama isteği ("fırınım için bir web sitesi yap") bir sanat yönetimiyle başlar. MODAI, Claude'a güncel, tarihli ve kaynaklı trend dosyasını (`resources/skills/landing-page-design/references/trends.md`) verir. Claude birbirinden belirgin biçimde farklı üç yön önerir: palet, başlık ve metin yazı tipi, yerleşim imzası ve işe özgü tek bir unutulmaz an. Sen menüden birini seçersin. Sayfayı yazan bu yönü izler, bütün renk, yazı tipi, boşluk ve köşe değerlerini `:root` tokenlarına koyar ve `DESIGN.md` yazar. Ardından Claude mobil ve masaüstü ekran görüntülerini bir ödül jürisi gibi inceler. Hazır şablon gibi görünen bir sayfa, CSS düzeyinde somut değişikliklerle bir cila turu alır; ondan sonra 7 ve üzeri puan alan sayfa teslim edilir, kalan notlar görünür kalır. Sonraki düzenlemeler, Claude da yapsa küçük bir yerel model de yapsa, önce `DESIGN.md`'yi okur. `DESIGN.md` dışında renk veya yazı tipi ekleyemez (`design_system` kontrolü). `/design` hangi trend dosyasının kullanıldığını gösterir; `/design trends` onu güncel kaynaklardan, URL'leriyle birlikte `~/.modai/design/trends.md` dosyasına yeniden yazar. Bulut görevi en fazla sekiz onarım turu ve dört jüri incelemesi alır; yerel görev bu bilgisayarı yormamak için üç ve iki turda kalır. Sayfalar kaba yer tutucular gösteremez ("Placeholder:" etiketleri, "00" sayılar, "00:00" saatler). Örnek metin bitmiş gibi okunmalıdır; bilinmeyen bilgiler ya hiç yazılmaz ya da küçük bir "Sample content" notunda bir kez belirtilir. Jüri kusurları (kesilme, üst üste binme, düşük kontrast) zevke dayalı yükseltme önerilerinden ayrı listeler. Kusurlar her zaman teslimi durdurur; öneriler en fazla iki cila turu kazandırır, ardından sayfa notlarla birlikte teslim edilir. Yanıtında yalnızca kod basan bir değişiklik görevine MODAI'nin basılan kodu dosyaya kopyalamadığı söylenir ve dosyayı düzenlemesi bir kez daha istenir. Böyle bir görev ("index.html'e … ekle") hiçbir dosya değişmeden hiçbir zaman "completed" olmaz. Bir sayfaya "… ekle" görevinde MODAI modele sayfayı ve önüne ekleme yapacağı tek ve kesin bir çapa satırını (`</main>`, bir footer ya da `</body>`) gösterir. Böylece küçük bir model sayfayı yeniden basmak yerine yalnızca yeni kısmı yazar. Yer tutucu kontrolleri yalnızca o görevin eklediği metni sayar; yerel bir düzenleme sayfada zaten olan metin yüzünden suçlanmaz. Dosyada zaten bulunan bir ekleme "önceki bir düzenleme bunu ekledi" uyarısıyla reddedilir; böylece bir model aynı bölümü tekrar tekrar ekleyemez. İş yapılmış ve denetlenmişken modelin kapanış notu bunu yapılacak bir plan gibi anlatıyorsa, MODAI onun yerine değişen dosyaları ve geçen kontrolleri gösteren kendi özetini yazar.

Sanat yönetiminden önce MODAI üç kısa soru sorar: ne satıyorsun, nasıl hissettirmeli, nerede ve ne zaman. Enter soruyu atlar. Cevaplar yönlere ve sayfaya bilgi olarak girer; örnek metin yalnızca boş bıraktıkların için gerekir. Tasarım kararı daha güçlü modele verilir: `/model claude` ile sanat yönlerini Opus önerir ve tasarım jürisine Opus başkanlık eder; kodu oturumun modeli (varsayılan Sonnet) yazar. Opus erişilemezse oturumun modeli devralır. "… ekle" görevinde tarif artık sayfanın kendi bölüm iskeletini (bölüm etiketi ve başlık sınıfları) kopyalanmak üzere gösterir ve var olan "Sample content" notunun tekrarlanmamasını söyler. DESIGN.md'si olan bir sayfa görsel bir referans tutar: bütün kontrollerden geçen her görevden sonra MODAI sayfadaki öğelerin hesaplanmış stillerini (yazı tipi, boyut, ağırlık, renk, arka plan, köşe) `.modai/design/baseline.json` dosyasına kaydeder. Sonraki düzenleme öğe ekleyebilir, ama var olanların görünüşünü değiştiremez; bu `style_drift` kontrolüdür. Yeni bir görünüm isteyen görevler ("yeniden tasarla", "renkleri değiştir") bu kontrolden muaftır. Jüri yalnızca ziyaretçinin bozuk diyeceği şeyleri kusur sayar (kesilme, üst üste binme, okunmayan kontrast, yatay kaydırma); boşluk, denge ve ritim önerilere girer. Jürinin inceleme sınırı dolduğunda, belirleyici kontrollerinin hepsi geçen bulut yapımı bir sayfa, jürinin son notlarıyla birlikte teslim edilir. LM Studio bir modeli ilk istekte kendi varsayılan bağlamıyla, çoğu zaman 8.192 tokenla yükler. MODAI bir model için diğerini bellekten çıkardığında yenisini oturumun bağlam boyutuyla (`context_size`) kendisi yükler; bunun için model ve bağlam belleğe sığmalıdır. 4 GB'tan az pay kalıyorsa 16.384 token kullanır. 2 GB'tan az pay varsa ya da bellek ölçülemiyorsa LM Studio'nun varsayılanı geçerli kalır. Küçük modeller bazen düzenlemeye satır numaralarını ("47: ") da kopyalar ya da satır sonlarını ters bölü n olarak yazar. Böyle bir düzenleme hiçbir yere uymazsa MODAI ikisini de temizleyip uygular. Bunu yalnızca gösterilen satır numaraları doğruysa ve metin dosyada tam bir kez geçiyorsa yapar.

**Tasarlanmış site, yerel model sürdürürken de dürüst kalır.**

- MODAI görüşme cevaplarını siteyle birlikte `.modai/design/facts.json` dosyasında saklar. Sonraki her düzenleme bu cevapları alır.
- Adını vermeden bir şey isteyen değişiklik görevine ("üç mevsimlik ürün ekle") önce tek bir soru sorulur: hangileri, fiyatlarıyla? Enter fiyatsız örnek ürünler yazdırır, Esc vazgeçer.
- MODAI'nin tasarladığı bir sitede, görevin eklediği ama sahibin hiç vermediği fiyat, saat veya telefon numarası sayfayı geçirmez. Bunları bir "Sample content" notuyla işaretlemek yeterlidir.
- Yeni bölüm başlığı sayfanın kalıbına uymalıdır: bütün başlıkların paylaştığı sınıfa ve hepsinin kullandığı vurguya, örneğin `<em>` içindeki tek bir kelimeye. Model bu kalıbı yazmadan önce öğrenir.
- `DESIGN.md` artık her bileşenin kopyalanabilir HTML'ini de içerir.
- Bir "ekle" görevi, ancak eklenen kısım görevin verdiği sahip bilgilerini gösteriyorsa bitmiş sayılır. Boşluklar dışında değişmeyen bir sayfa geçmez. Tek başına yazılan yeni bir bölüme kullanılacak edit çağrısı gösterilir; aynı bölüm yeniden gönderilirse kendi kimlikleriyle `</main>`'in önüne eklenir.

**Tasarımı seçmek ve denetlemek.** Üç sanat yönü tarayıcıda tek bir önizleme sayfası olarak da açılır (`.modai/design/directions.html`). Her yön, kendi paleti ve yazı tipleriyle küçük bir giriş bölümü olarak görünür. Trend kaynağı 30 günden eskiyse MODAI önce yenilemeyi önerir.

Tarayıcı kontrolü, ziyaretçinin okuyamayacağı metni görüntü modeli olmadan bulur:

- taşmayı gizleyen bir kutunun kestiği metin;
- üst üste binen metin blokları.

Kayan yazılar, kaydırmalı galeriler, çevrilen kartlar ve konumlandırılmış çıkartmalar kapsam dışıdır. Yerel modelin görsel kontrolü budur. Yaklaşık 6 GB'lık ikinci bir yerel görüntü modeli, 16 GB'lık bir Mac'te yazar modelin yanına sığmaz.

**Daha düşük bulut maliyeti.** Bulut isteği, son üç model turundan önce yazılan dosyaların tam metnini artık yeniden göndermez. Dosyalar diskte durur, oturum kaydı her şeyi saklar. Tasarım jürisinin yalnızca ilk incelemesi Opus'la yapılır. Ekran görüntülerini değiştirmeyen ya da turlarını bitiren bir cila turu, kontroller yeniden çalıştırıldıktan sonra jürinin notlarıyla teslim edilir. Claude aboneliğinin kullanım hakkı dolduğunda MODAI bunu açıkça söyler ve isteği boşuna yeniden denemez. Claude bir yanıtta birkaç tam araç çağrısı gönderirse çağrılar sırayla çalışır. O aşamada izin verilmeyen bir araç çağrılırsa izinli araçlar söylenir; diğer bozuk çağrılara en çok iki düzeltme fırsatı verilir. Döndürülmüş bir öğe telefon ekranından taşarsa onarım ipucu döndürmeyi açıkça belirtir.

`/selftest all` (veya `modai --selftest --all-models`) kurulu her LM Studio ve Ollama sohbet modelini sırayla sınar ve bu bilgisayar için sıralar. Dosya görevi en çok puanı taşır; eşit puanlı modellerden hızlı olan öne geçer. Ölçülen belleğe sığmayan modeller ve adı güvenlik eğitiminin kaldırıldığını belirten modeller nedenleriyle birlikte atlanır. Sınamanın sonunda daha önce yüklü olan modeller kendi bağlamlarıyla yeniden yüklenir. Bir Python ya da JavaScript API'sini anan soru ("Python'da tuple nedir?", "JavaScript'te Array.map ne yapar?") yerel belgelerden yanıtlanır ve kaynaklarını listeler. Python belgeleri yüklü yorumlayıcının `pydoc`'undan, JavaScript ve DOM belgeleri ise VS Code gibi editörlerin içinde gelen TypeScript kütüphane dosyalarından okunur. Başka bir kopya için `MODAI_TS_LIB` ayarlanabilir. Sayfa, stil, betik ya da görsel değiştirmeyen görevler artık görsel inceleme başlatmaz.

Sürümden önce `scripts/tour/run_tour.py --model MODEL` gerçek terminali sırayla şu adımlardan geçirir: menü, sorular, eğik çizgi komutları, `/geri-al` ile dosya görevi, bellek ve modeller, belge yanıtı, `/selftest` ve yeniden açılan klasör. Her adımda MODAI'nin kendi işaretlerini denetler. İngilizce bir ekranda Python hata izi veya Türkçe harf görünürse turu başarısız sayar. Ayrıntılar `scripts/tour/README.md` dosyasında.

Güncel bilgi soruları kod oturumu başlatmaz. Yerel model bugünün hava durumunu veya fiyatları bilemez. Bu yüzden MODAI bu verileri kendisi alır ve tüm sayıları kendisi yazar. Hava durumu Open-Meteo'dan gelir; yer adları yazım hatalarını tolere eden OpenStreetMap Photon ile bulunur. Döviz kurları Frankfurter üzerinden Avrupa Merkez Bankası referans kurundan, tarih ve saat bu bilgisayarın saatinden alınır. Her yanıt kaynağını ve alındığı saati gösterir. `/web SORU` web'de arar, ilk sayfaları okur ve yerel modelin bu sayfalara numaralı kaynak vererek yanıt yazmasını ister. MODAI ardından yanıtı denetler: kaynak gösterilmemişse, olmayan bir kaynağa atıf yapılmışsa ya da hiçbir kaynakta geçmeyen bir sayı varsa uyarır. Yanıtın altına kaynaklardaki en ilgili satırları aynen ekler. İnternet kapalıysa MODAI önce izin ister ve bağlanılacak adresleri gösterir. İzni yalnızca o soru için ya da oturum boyunca verebilirsiniz. İzin vermezseniz tahmin yürütmez, yanıt veremeyeceğini söyler. Yalnızca soru ile yer adı veya para birimi gönderilir; proje dosyaları bilgisayardan çıkmaz.

Terminaldeki her istek bir makbuz satırıyla biter, örneğin `Makbuz · ağ: yok · 1 dosya değişti: notes.txt · geri al: /geri-al KOŞU_ID`. Makbuz üç soruyu yanıtlar: internete ne gitti, hangi dosyalar değişti ve değişiklik nasıl geri alınır. `/geri-al [KOŞU_ID]`, bir görevin yazdığı tüm dosyaları görevden önceki hâline döndürür. Bu, Git kullanılsın ya da kullanılmasın her klasörde çalışır: düzenlenen dosyalar eski içeriğine ve izinlerine kavuşur, oluşturulan dosyalar silinir. Geri alma ya tamamen yapılır ya da hiç yapılmaz. Bu dosyalardan biri görevden sonra değiştiyse MODAI onları listeler ve hiçbir dosyaya dokunmaz; böylece sonradan yaptığınız düzenlemelerin üzerine asla yazılmaz. Ajanın çalıştırdığı komutların (ör. bir derleme) yaptığı değişiklikler kapsam dışıdır. `/ağ`, bu oturumda MODAI'nin bilgisayar dışına açtığı her bağlantıyı saat, adres ve amaçla listeler. Kayıt soket katmanında tutulduğu için MODAI içindeki tüm kütüphaneleri kapsar. İçerik hiç kaydedilmez; yalnızca adres ve amaç, yalnızca sahibinin okuyabildiği `memory/egress.jsonl` dosyasına yazılır. 127.0.0.1 üzerindeki yerel model sayılmaz. git, lms, codex ve claude gibi ayrı programlar kendi bağlantılarını açar ve bu kaydın dışında kalır.

Kurulum kendi kullanıcı hesabında yapılır. İnternetten uv, Python 3.12, sürümleri sabitlenmiş bağımlılıklar ve ripgrep indirilir. Mevcut modellerin korunur. Yerel çalışma için LM Studio veya Ollama sunucusunu başlat ya da llama.cpp ile GGUF kullan. Yalıtılmış işler için Git gerekir. Eksikse `xcode-select --install` çalıştır. Tarayıcı kontrolleri için bir kez `"$HOME/.local/share/modai/current/.venv/bin/python" -m playwright install chromium` komutunu kullan.

Apple Silicon üzerinde denendi. Intel için indirme yolu var ancak gerçek Intel Mac üzerinde sınanmadı. Kurucu Apple imzası ve noter onayı taşımıyor. Kurucu `~/.local/bin/modai` konumundaki farklı bir kurulumu değiştirmez. Kaynaktan çalışıyorsan Git ile güncellemeye devam edebilir veya geçişten önce eski komut bağlantını başka bir konuma taşıyabilirsin.

```bash
modai --version
modai --check-update
modai --update
```

İnternet açıkken paketle kurulan etkileşimli menü günde en fazla bir kez GitHub'daki kararlı sürümü denetler. Denetimde proje ve görev içeriği gönderilmez. `MODAI_UPDATE_CHECK=0` veya `--no-internet` bildirimi kapatır. Yeni sürüm yalnızca sen `--update` çalıştırınca kurulur. Dosya özeti ve açılış doğrulanır. Ayarlar ve oturumlar `~/.local/share/modai/data`, proje notları `~/.modai` içinde korunur. Önceki kurulum `~/.local/share/modai/previous` altında kalır.

### Kodlamadan önce güncel belge araştırması

```bash
modai --research-topics
modai --research-only --internet "HTTPX timeout ayarlarını kontrol et"
modai --research-only --internet "İkili arama için bisect_left kullanımını incele"
```

İlk komut desteklenen konuları listeler. `--research-only` modeli başlatmadan ve projeyi değiştirmeden kaynakları gösterir. Konuyu elle seçmek için `--research-topic heapq` gibi bir seçenek ekleyebilirsin. Gerçek bir düzeltme için test betiklerine güvendiğin temiz bir Git projesinde aşağıdaki örneği kullan.

```bash
modai --auto-model --auto-mode --mode solo --num-ctx 4096 \
  --research --internet --allow-write --trust-project-commands \
  "HTTPX zaman aşımı davranışını düzelt. Desteklenen sürümleri koru ve testleri çalıştır."
```

Araştırma modülü görev metnini ve kaynak kodunu arama sorgusu olarak göndermez. En fazla üç başlık için belirlenmiş resmî adresleri okur. Desteklediği Python paketlerinde PyPI bilgisini `requirements.txt` içindeki basit sürüm sınırlarıyla birlikte gösterir. Kaynak tarihi, bağlantı, kısa alıntı ve içerik özeti `--inspect-run RUN_ID` ile incelenebilir. Yeni bir sürüm yayımlanmış olması otomatik yükseltme gerekçesi sayılmaz.

Testlerden ve temiz kopyadaki teslim doğrulamasından geçen oturumların kaynakları aynı proje için 24 saat kullanılabilir. İnternetsiz çalışırken `--research --low-memory` kullan. Canlı araştırma için `--low-memory` seçeneğini kaldır ve `--internet` ekle. Yeterli kaynak bulunamazsa araştırma görevi dosya düzenlemeden durur. Kaynak belleği model ağırlıklarını değiştirmez.

### Canlı kaynaklarla depoyu incele

Görev metninde bir başlık eşleşmezse MODAI proje kökünde sırayla `pytest.ini` veya `conftest.py`, `requirements.txt` içindeki desteklenen paketler, `tsconfig.json` ve `package.json` üzerinden bir konu seçebilir. Terminalde `project →` bu seçimi gösterir. Önce `--research-only` ile kaynağı inceleyebilir, konuyu `--research-topic NAME` ile belirleyebilirsiniz.

Aşağıdaki komut proje kodunu ve testleri yerel bilgisayarınızda çalıştırır. Yalnızca güvendiğiniz temiz bir Git deposunda kullanın. Yama ayrı bir kopyada hazırlanır.

```bash
modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands \
  --mode solo --num-ctx 4096 --cycles 3 \
  "Kullanıcıyı etkileyen bir hatayı bul, yeniden üret ve en küçük düzeltmeyi yap. Mevcut testleri değiştirme."
```

**Bir teslimde birden fazla onarım.** Hedef dosya vermeden yerel solo incelemede “birden fazla hatayı bul ve düzelt” isteyebilirsin. MODAI aynı Python dosyasındaki salt okunur araçlarla ilgili en çok üç bulguyu birleştirebilir. Her hata iki kez yeniden üretilir. Model bir düzeltmeden emin değilse grup uygulanmaz. Çakışan düzenlemeler yazma öncesinde reddedilir. MODAI birleşik yamada her bulguyu ayrı ayrı sınar. Temiz Git kopyasında aynı kontrolleri tekrarlar ve tam test paketini bir kez çalıştırır.

```bash
modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 --cycles 4 \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

Bu denetimler korunan pytest testlerindeki çağrıları gözlemler. Listelemeyi farklı sınırlarla tekrarlar ve ripgrep aramalarında eşdeğer düzenli ifadeleri karşılaştırır. Çağrı gözlenemezse denetim başarılı sayılmaz. `--probe-inputs`, dosya ipucu veya incelenen depoya yeni test eklemek gerekmez. MODAI bu kontrolleri ve modelin seçebileceği düzenlemeleri belirli araç yapıları için sağlar. [Öz inceleme ve süre raporunu oku](docs/experiments/batched-delivery.md).

**Hangi testler önce çalışır?** Proje komutlarına izin verdiğinde MODAI, korunan testleri olan Python projelerinde hangi işlevlerin değiştiğini Git üzerinden belirler. İçe aktarmaları ve çağıran işlevleri üç bağlantıya kadar izler. En fazla dört ilişkili test seçip bunları `pytest -x` ile çalıştırır. İlk başarısızlıkta kodu düzenleyen ajan sonucu hemen görür. Pytest seçilen testi bulamazsa normal paket çalışır. Grafik verisi yoksa, açık pytest filtresi veya keşif sınırı varsa bu ek seçim yapılmaz. Temiz teslimde tüm paket yine çalışır.

**Geçen bir test yeni hatayı nasıl ortaya çıkarır?** MODAI, bir okuma çağrısının çıktısı örneğin 100 karakterse aynı çağrıyı 99, 100 ve 101 karakter sınırlarıyla tekrarlayabilir. Küçük geçici arama dizinlerinde sonuç sınırını değiştirerek eksik eşleşmelerin bildirildiğini denetler. Bu kontroller tam sığan son satırın kaybolduğunu, kesilen satırın tam gösterildiğini ve eksik arama sonuçlarının bildirilmediğini ortaya çıkardı. Model önceden tanımlanmış düzeltmeler arasından seçim yapabilir veya değişiklikten vazgeçebilir. Aynı uygulama dosyası tekrar değişirse ve korunan test hâlâ eşleşirse MODAI önceki doğrulanmış oturumlardan en çok altı ilgili kontrolü yeniden çalıştırabilir. `--probe-inputs` gerekmez. [Yöntem, ölçümler ve kapsam](docs/experiments/learned-delivery.md).

**MODAI hangi hatayı onaracağına nasıl karar veriyor?** Hedef belirtilmeyen yeni bir yerel solo incelemede MODAI, Python işlevleriyle mevcut testleri içe aktarmalar ve işlev çağrıları üzerinden eşleştirir. Yapılandırılmış metinlerin sistem diline bağlı okunmasını, değişken bölenleri ve girdi dönüşümlerini inceler. Öncelikli incelemede toplam 45 saniyelik süre içinde en fazla dört olası sorun ve her biri için en fazla üç ilişkili test seçilir. Kodda bir örüntü bulunması yalnızca kontrol sırasını belirler.

Modelden düzenleme istemeden önce MODAI hatayı ayrı temiz kopyalarda doğrular. Normal kontrol geçtiğinde aynı testlerde Python'un `EncodingWarning` uyarısını yalnızca seçilen dosya okuma satırlarında hataya dönüştürebilir. Böylece farklı sistemlerde ortaya çıkabilecek bir kodlama sorununu sınar. Düzenleme sonrasında test grubunu yineler, aynı hatayı üç ayrı satıra kadar izler ve temiz teslimde tüm test paketini çalıştırır. Devam eden bir oturumda, pytest filtresi varken veya `MODAI_REVIEW_MAX_TESTS` ayarlandığında bu ön incelemeyi atlar.

Ön incelemede hata doğrulanamazsa aşağıdaki taramaya geçilir. Aynı arama tekrarlanmaz. Modelin başarı beyanı tek başına görevi tamamlamaz. `modai --inspect-run RUN_ID` çıktısındaki `review_evidence` alanında son 32 adımı, incelenen varsayımı, test kimliklerini, sonucu ve sıradaki işlemi görebilirsiniz.

16 GiB M1 Pro'da üç ayrı incelemede gözetici, rapor okuyucu ve Python onarım kodunda toplam beş UTF-8 düzenlemesi doğrulandı. MODAI, LM Studio'daki Qwen2.5-Coder 1.5B'yi seçti. İlk denemede gözden kaçan yeniden başlatma yolu, ilişkili testlerin birlikte sınanmasıyla bulundu. [Ölçümler ve deneyin sınırları](docs/experiments/evidence-review.md)

Yerel Auto Mode, hedef dosya belirtilmeden bir hata bulup düzeltmesi istendiğinde mevcut Python testlerini ayrı bir Git kopyasında çalıştırabilir. Bu akışta `--probe-inputs` gerekmez. Sistem diline bağlı hataları yakalamak için `LC_ALL=C` ve `PYTHONUTF8=0` kullanır. Her keşif turu en fazla 180 saniye sürer. MODAI, uygulama koduna ulaşan ilk istisnayı yeni bir kopyada aynı testle doğrular. Sadece test kodunda oluşan hataları onarım hedefi olarak seçmez. Tekrarlanabilir bir hata bulamazsa normal incelemeye devam eder.

Python hata kaydında varsa modele hatanın oluştuğu ifade ve işlevin parametre adları verilir. Aynı istisna yeni bir satıra taşınırsa MODAI aynı dosyada en fazla üç ayrı satırı ele alır. Temiz teslim kontrolü önce aynı testi hatanın oluştuğu ortamda, ardından tüm testleri normal ortamda çalıştırır. Sonucu `modai --inspect-run RUN_ID` ile inceleyebilirsiniz.

**Uzun incelemeye devam etme.** MODAI son tamamlanan testin sırasını kaydeder. Süresi dolan testi sonraki turda yeniden dener. `--cycles 3` ile Auto Mode ilerleme ve süre kaldıkça üç ek tur başlatabilir. Duraklayan keşifte yama üretilmez. Aynı depoda aşağıdaki `RUN_ID` yerine ekrandaki oturum kimliğini yazın. İlk isteğin araştırma sonuçları oturumda korunur.

```bash
modai --inspect-run RUN_ID
modai --auto-model --auto-mode --allow-write --trust-project-commands \
  --mode solo --num-ctx 4096 --cycles 3 --resume RUN_ID
```

- `review_progress` keşif sırasını gösterir. Git sürümü, test seçimi veya sırası değişirse tarama baştan başlar. Her keşif turunu 20 testle sınırlamak için `MODAI_REVIEW_MAX_TESTS=20` kullanın. Bu sınır ve ilerleme kaydı teslim kontrollerini kısaltmaz.
- `modai --graph` yeniden çözümlenen, dizinden kullanılan ve kaldırılan dosya sayılarını gösterir. MODAI her dosyanın içeriğini denetler ve bağımlılık ilişkilerini yeniden kurar. Dizin ve keşif kaydı `~/.modai/projects/` altında tutulur.
- Uzun süreli bellek açıkken doğrulanmış Python onarımları, aynı proje ve gizlilik profilindeki başka bir yerel modele yöntem önerebilir. Yeni model düzenlemeyi kendisi yazar ve doğrulamayı tekrarlar. Oturum raporundaki `project_index` ve `repair_memory` alanlarını inceleyebilirsiniz.

16 GiB M1 Pro'da MODAI, `--probe-inputs` kullanmadan iki zaman aşımından sonra 638 testin sonuna ulaştı. Tekrarlanabilir uygulama hatası bulamadı ve depoyu değiştirmedi. Değişmeyen 185 dosyanın grafiğini oluşturma süresinin ortancası 394,04 ms'den 34,01 ms'ye düştü. [Test koşulları, sonuçlar ve ayrı bir projede Qwen'den Gemma'ya aktarılan yöntem](docs/experiments/review-continuity.md)

**İsteğe bağlı girdi üretimi.** `--probe-inputs`, büyük ve küçük harfleri eşleştiren ve etiket listesi döndüren Python işlevlerinde testteki bir sözcüğü README'deki yazımıyla da dener. Özgün girdi ve büyük harfli biçimi geçmeli, belgede kullanılan biçim aynı etiketi iki denemede de kaybetmelidir. Küçük modelin önerdiği karakter değişikliğini ve dil varsayımını `modai --inspect-run RUN_ID` ile inceleyin. İlgili satır belirlendiğinde ek izleme adımı atlanır. Temiz kopyadaki teslim kontrolü tüm testleri çalıştırır.

**Yeni bağımsız deneme.** Auto Mode, dosya, hata, test ipucu ve üretilmiş girdi olmadan Türkçe karakter içeren kaynak kodunu kopyalarken oluşan bir hatayı buldu. Qwen2.5-Coder 1.5B tek satırlık UTF-8 düzeltmesi için 197 yerel token kullandı. 475,96 saniyenin 276,10 saniyesi temiz teslim kontrolünde geçti. [Denemeler, ek düzeltmeler ve ölçümler](docs/experiments/parallel-delivery.md).

Hedefsiz incelemede aynı satırlar tekrar okunursa MODAI yeni kanıt aramak için dosya ya da içerik aramasına geçer. Arama sonuç vermezse veya hata doğrulanmadan inceleme sınırına ulaşılırsa oturum insan incelemesi için durur. Düzeltilen depoda ek tarama süresi içinde ikinci bir hata doğrulanamadı. Bu sonuç tüm hataların giderildiğini göstermez.

**MODAI kendi deposunda denedi.** Dosya ipucu, test seçimi ve üretilmiş girdi olmadan görev kuyruğundaki bir hatayı tekrar üretti. LM Studio'daki Qwen2.5-Coder 1.5B, iki turda 411 yerel token kullanarak iki UTF-8 düzenlemesi seçti. 653,24 saniyenin 543,29 saniyesi temiz teslim kontrolüne gitti. [Sonuçlar ve deneyin sınırları](docs/experiments/independent-review.md).

**Üretilen girdilerle önceki deney.** 16 GiB M1 Pro üzerinde MODAI, LM Studio'daki Qwen2.5-Coder 1.5B modelini seçti. Genel istek tek başına yama üretmedi. Belgelerdeki yazımları sınayan denetimi ekledikten sonra MODAI Türkçe konu eşleştirmesini 389 yerel tokenla tek satırda düzeltti. 403,32 saniyenin 384,11 saniyesi bağımsız doğrulamaya gitti. [Deneyin kapsamı ve sonuçları](docs/experiments/repository-self-review.md).

Genel incelemede geçersiz bir JSON araç çağrısı, ikinci ve sonraki turlar dahil her turda bir defa yeniden denenebilir. İlk değişikliğe kadar uyumluluk modundaki yeniden deneme yalnızca izinli okuma araçlarını kullanır. Dizin bir kez listelendikten sonra yeniden denemeler dosya okumaya ve aramaya yönelir. İkinci yanıt da geçersizse oturum kaydını kontrol edin. Teslimden önce testlerin ve kabul örneklerinin geçmesi gerekir.

### Yerel modeli ölç ve otomatik seç

```bash
modai --calibrate
modai --calibrate --calibration-contexts 4096,8192 --calibration-layers auto,0
modai --explain-model --low-memory --num-ctx 4096 "Fatura toplamını düzelt"
```

İlk komut llama.cpp, LM Studio ve Ollama için bulabildiği en küçük yerel modelleri sırayla 4.096 token bağlamda ölçer. İkinci komut daha kapsamlı bir karşılaştırma yapar. `auto,0` yalnızca llama.cpp için otomatik GPU yerleşimi ile CPU kullanımını dener. Aynı ağırlıkları karşılaştırmak için `modai --list-models` çıktısından aldığın her kimliği ayrı bir `--calibration-model` ile ver. Komut model indirmez, buluta bağlanmaz ve proje dosyalarını kullanmaz. Ölçümden önce kullanmadığın modelleri boşalt. Servisler açık kalabilir.

Kalibrasyonu görevden önce ayrı çalıştır. MODAI önce iki Python onarımını sekizer örnekle sınar. Ardından geçici bir dosyada okuma, düzenleme, kontrol isteme ve başarısız bir sınır örneğini düzeltme adımlarını ölçer. Gerçek dosya işlemleri bu geçici dizinde yapılır. Kısıtlı bir yorumlayıcı sonuçları denetler. Modelin yazdığı Python kodu ve projenin komutları çalıştırılmaz.

- `writer` dört adımı normal araç çağrılarıyla geçti. `--auto-model` genel kod yazımında bu profili değerlendirebilir.
- `guided` en az bir adımda yapılandırılmış JSON desteği kullandı. Otomatik seçim yalnızca desteklenen, düşük bellekli ve güvenilen Auto Mode onarımlarında kullanılabilir. Görevle eşleşen pytest hatası yeniden üretilemezse bu profille düzenleme yapılmaz. Yalnızca bu sonuç varsa komut başarıyla çıkabilir ve `recommended` boş kalır.
- `unqualified` gerekli kontrollerden birini geçemedi. `paused` veya `skipped` görürsen bellek baskısını ve yüklü modelleri kontrol et. Geçici bellek baskısında kalibrasyon toplam 60 saniyeye kadar ek bekleme yapabilir.

Son ölçüm grubu `~/.modai/calibration-v2.json` dosyasına yazılır. Donanım, model ve bağlamla eşleşen sonuçlar 30 gün geçerlidir. v1 kullanıyorsan, motoru veya modelin nicemlemesini değiştirdiysen yeniden ölç. Elle seçtiğin model korunur. [Gemma ve Qwen pilotu, başarısız denemeler ve ölçümler](docs/experiments/preflight-pilot.md)

### Auto Mode sırasında uyarlamalı model seçimi

Kalibrasyondan sonra, test komutlarına güvendiğin temiz bir Git deposunda çalıştır.

```bash
modai --auto-model --auto-mode --local-first --no-internet --low-memory \
  --num-ctx 4096 --cycles 2 --allow-write --trust-project-commands \
  "Kalibrasyondaki bir hatayı bul ve düzelt. Testlere dokunma."
modai --performance
modai --inspect-run RUN_ID
```

`RUN_ID` yerine oturum kimliğini yaz. MODAI her modelin okuma, düzenleme, geçersiz yanıt ve doğrulama sonuçlarını izler. İlk hatalı yanıttan sonra daha küçük bir işlem ister. Önbellekten aynı dosyayı tekrar okumak hata sayacını sıfırlamaz. Düzenlemeden sonra başarısız olan test yeni düzeltmeye yön verir. Başlangıçta başarısız olan bir test veya zaman aşımı tek başına model değişikliğine yol açmaz.

Bu ayarlarla arka arkaya iki kullanılamayan yanıttan sonra MODAI kalan turlardan birini başka bir yerel `writer` için kullanabilir. Bu devir oturum başına en fazla bir kez yapılır. Süre, kaynaklar, kalibrasyon, bağlam, Git sürümü, temiz çalışma kopyası ve korunan testler yeniden kontrol edilir. Oturum ve token hesabı korunur. Bu özellik buluta geçmez, elle seçtiğin modeli, yedek modeli veya inceleme modelini değiştirmez. Uygun bir aday yoksa kayıtlı oturumu inceleyebilirsin.

`adaptive_routing` alanında son 24 kararın gerekçesi bulunur. Bu kayda istemler ve araç argümanları eklenmez. İlk model kapandığında bellek yetersiz görünüyorsa MODAI süre sınırını ve bellek eşiğini koruyarak ikişer saniye arayla en fazla on kez yeniden ölçer. Düşük bellekli incelemelerde korunan en az 40 Python dosyası varsa MODAI testi tekrarlamadan önce kendi yüklediği modeli bellekten çıkarmayı dener. Önceden açık modellerini korur.

Gemma 4 E2B ve Qwen2.5-Coder 1.5B, MODAI deposunun deney sürümünde 932 testin tümünü geçen birer yama üretti. Qwen'in ilk denemesi başarısız oldu ve geri alındı. Ayrı bir pilotta Qwen'in iki yanıtını kontrollü olarak kestik. MODAI iki yanıtı da uygulamadan attı, belleği yeniden ölçtü ve görevi temiz kopyada Gemma'ya devretti. İki test de geçti. Toplam süre 68,6 saniyeydi. [Deney, süreler ve sınırlar](docs/experiments/adaptive-routing.md) · [Ölçümler](docs/experiments/adaptive-routing.json)

**İsteğe bağlı bulut ölçümü** için önce `modai --shell` içinde `/cloud setup` ile API sağlayıcısını kur. Bu ayrı komut ücretli olabilir.

```bash
modai --calibrate --cloud-coder --internet --allow-cloud --cloud-token-budget 6000
```

Yalnızca yapay deneme verileri gönderilir. API denemesi yapılandırılmış JSON üzerinden yürür ve yerel profili değiştirmez. Başarılı sonuç `guided` olarak görünür. `missing_api_key` sağlayıcıya istek gönderilemediğini gösterir. Anahtarını görev metnine yazma.

Komutlarına güvendiğin temiz bir Git deposunda tek bir hatayla başla.

```bash
modai --auto-model --auto-mode --low-memory --num-ctx 4096 --mode solo \
  --allow-write --trust-project-commands "Fatura toplamını düzelt, testleri koru"
```

Auto Mode model yüklemeden önce bellek baskısını kontrol eder. Baskı sürerse otomatik seçimde doğrulanmış en az %10 daha küçük bir modele bir kez geçebilir veya büyük bağlamı 4.096'ya düşürür. Aynı ayarlarla tekrar yükleme yapmak yerine oturumu kaydeder. Bellek rahatlayınca görev metninin yerine `--resume RUN_ID` yazarak aynı izinlerle devam edebilirsin. [M1 Pro ölçümleri ve deneyin sınırları](docs/experiments/local-calibration.md)

### Terminalden başlama

**Model ve parametreler** menüsünden llama.cpp, Ollama veya LM Studio modelini seç. Ajan dosyaları okuyabilir, kodu düzenleyebilir ve projenin testlerini çalıştırabilir. LM Studio ile ilk kurulum için `./setup.sh --lmstudio`, bağlantı ve araç çağrısını denemek için `modai --model 'lmstudio:MODEL_KİMLİĞİ' doctor` kullan. Model kimliklerini `modai --list-models` gösterir.

Yerelde MODAI hesabı, üyelik veya API anahtarı gerekmez. LM Studio veya Ollama ile kendi modelini kullanabilirsin. İstersen yerel kodlayıcıya bulut üzerinden araştırma desteği ekleyebilirsin. Web sitesi komutları tarayıcı içinde hazırlar. Görevler kendi bilgisayarındaki terminalde çalışır.

Metin tabanlı terminal için `modai --shell` kullan. Uzun projelerde her göreve bir kabul testi ekle ve doğrulanmış adımları sırayla ilerlet. 16 GB bellekte önce tek yerel yazıcıyla başla. Bulutta araştırma için [hibrit modu](#isteğe-bağlı-bulut-desteği), kodu API modelinin yazması için [bulut yazıcısını](#use-an-api-model-as-the-writer) seç. İki seçenekte de önce `/cloud setup` ile sağlayıcıyı kur ve bir token bütçesi belirle.

### GGUF dosyasıyla doğrudan çalışma

Mac'te `brew install llama.cpp` ile çalışma motorunu kur. İlk MODAI kurulumunda `./setup.sh --llamacpp` kullanabilirsin. Elindeki ana GGUF dosyasını seç. LM Studio ile indirilmiş GGUF dosyaları da aynı yerden açılır. MLX modellerini LM Studio ile kullanmaya devam et.

```bash
MODEL="$HOME/Models/kod-modelim.gguf"
modai --gguf "$MODEL" --num-ctx 4096 doctor
modai --gguf "$MODEL" --num-ctx 4096 --mode solo --low-memory \
  --auto-mode --allow-write --trust-project-commands \
  "Başarısız testi yeniden üret, hatayı düzelt ve mevcut testleri koru."
modai --handoff
modai --inspect-run RUN_ID
modai --verify-delivery RUN_ID --trust-project-commands
```

`RUN_ID` yerine `modai --list-runs` çıktısındaki kimliği yaz. `--handoff` son doğrulanmış çalışmayı, başarısız denemeleri, bekleyen dosyaları ve sıradaki adımı gösterir. Duraklayan görevi başka bir yerel modelle sürdürmek için görev metni yerine `--resume RUN_ID` kullan. Bulut yazıcısına geçiş ayrı yetkilendirme gerektirir.

**Ölçüm** · 16 GB M1 Pro üzerinde Gemma 4 E4B Q4_K_M ile düzeltmesi açıkça verilen tek iş, izole solo modda 31,34 saniyede tamamlandı. Auto Mode aynı bilgisayarda yoğun takas belleği kullanımı nedeniyle durakladı. [Tekrar çalıştırılabilir örnek ve sınırlar](docs/experiments/gguf-delivery.md)

**Teslim zaman aşımından sonra modeli tekrar çağırmadan doğrula.** Kaynak depoyu aynı temiz sürümde ve yalıtılmış çalışma kopyasını yerinde bırak. Aday kontrolleri geçtikten sonra yalnızca teslimdeki pytest komutu süreyi aşmışsa MODAI değişiklikleri yeniden çıkarır ve kayıtlı SHA-256 özetiyle karşılaştırır. Eşleşirse tüm kontrolleri baştan çalıştırır. Değişmiş yama, gerçek bir test hatası veya eksik çalışma kopyası bu kurtarmayı engeller. Komut ayrı bir rapor verir. Eski kaydı değiştirmez ve kendiliğinden yama yayımlamaz. 16 GiB M1 Pro üzerinde bu yolla kurtarılan üç düzeltmeli aday, 671 testin ve üç davranış kontrolünün tamamından geçti. Temiz kopya ve bütünlük denetimleri dahil toplam süre 618,11 saniyeydi.

```bash
MODAI_PYTEST_TIMEOUT=900 modai --verify-delivery RUN_ID --trust-project-commands
```

Teslimden önce MODAI yamayı temiz bir Git kopyasına uygular. Algılanan testleri, üst görevlerden gelen kabul örneklerini ve korunan dosyaları yeniden denetler. `--verify-delivery` aynı kontrolü model çağırmadan tekrarlar. Proje komutlarına yalnızca güvendiğin depolarda izin ver. Yama otomatik olarak asıl projeye uygulanmaz.

### Kalıcı doğrulama belleği

**Üst klasörün adı `build` olduğunda proje boş görünebiliyordu.** Auto Mode, `--probe-inputs` olmadan mevcut bir testle hem `ls` hem de `find` için hatayı tekrarladı. İki araç artık dışlama kurallarını proje köküne göre uyguluyor. MODAI konum kontrolünü sağlıyor ve modeli göreli yol ifadesi üretmeye yönlendiriyor.

MODAI, temiz kopyada doğrulanmış Python incelemelerinden her proje dizini ve gizlilik profili için en fazla 64 oturumu ayrı bir dizinde tutar. Bu dizinde oturum kimliği ile kaynak yolunun ve son oturum kaydının özetleri bulunur. Başka projelerde 250 yeni oturum açılsa bile bu kayıtlar erişilebilir kalır. Asıl oturumu ve dışa aktarılan yamayı sakla. Bunlar kaybolur veya değişirse ilgili kayıt kullanılamaz.

Aynı dosyada yeni bir düzenleme yapılırsa dört öncelikli testin en fazla ikisi geçmişte hata gösteren testlerden seçilir. Profil, dosya, korunan test ve yama özetleri denetlenir. Normal pytest hatalarını ortaya çıkaran testler de bu sıralamaya katılır. Desteklenen sınır kontrolleri ayrıca temiz teslimde yeniden çalışır. Yeni yamanın kabulü için tam paket yine geçmelidir.

`modai --inspect-run RUN_ID` ile hangi testlerin hatırlandığını `pytest_impact` → `details.remembered` alanında görebilirsin. Yeniden çalıştırılan geçmiş kontroller `delivery.recalled_diagnostics` alanında gösterilir. [Deneyin yöntemi ve süreler](docs/experiments/verification-memory.md).

### Pytest zaman aşımından sonra otomatik doğrulama

İzin verdiğin yalıtılmış Auto Mode görevinde MODAI ilk sonucu kaydeder. Projenin tek test komutu pytest ise ve yalnızca bu süreç zaman aşımına uğradıysa macOS bellek durumunu, takas hareketini, işlemci yükünü ve kalan süreyi denetler. Koşullar uygunsa **bir kez** yeni bir Git kopyası açar. İlk sürümü, yama özetini ve korunan testleri denetler. Modeli çağırmadan tüm testleri çalıştırır. Başarısız bir doğrulama koşulu, işçi çökmesi veya testin yazdırdığı zaman aşımı mesajı tekrarı başlatmaz.

Görev süresi uzamaz. Uyarlamalı tekrarda en fazla iki işçi kullanılır. Ölçüm alınamazsa, yük yüksekse veya süre yetmezse aday saklanır. `MODAI_DELIVERY_RETRY=0` otomatik tekrarı kapatır. `modai --inspect-run RUN_ID` çıktısında `delivery.first_attempt`, `recovered_from_timeout`, `total_seconds` ve varsa `retry_skipped` alanlarını incele. Yama ancak tüm kontroller geçince dışa aktarılır.

**MODAI kendi kodunu `--probe-inputs` olmadan inceledi.** Yeni denetim, `read` ve `grep` araçlarında bazı özel karakterlerin satır numaralarını kaydırdığını veya eşleşmeyi kestiğini gösterdi. Örnekleri MODAI üretti, yerel modelin seçtiği satır okuma kuralını uyguladı. Kaynak baskısı yüzünden Auto Mode tekrarı atladı. Ayrı başlatılan iki işçili doğrulamada aynı yama 724 testi ve iki örneği 528,61 saniyede geçti. [Onarım, kontrollü kurtarma ve bulut ölçümleri](docs/experiments/timeout-retry.md).

### Teslim süresini geçmişten öğrenme

**16 GiB M1 Pro ile önceki deneme.** Auto Mode, LM Studio üzerinden Qwen2.5 Coder 1.5B ile önceki sürümde üç okuma ve arama hatasını düzeltti. Temiz kopyada 690 testin tamamı geçti. Sistem yükü nedeniyle tek işçi ve 900 saniye seçildi. Pytest aşaması 843,10 saniye sürdü. [Modelin ve MODAI’nin rolü, ölçümler ve sınırlar](docs/experiments/learned-delivery.md).

Temiz teslimin pytest süresini MODAI'nin belirlemesi için `MODAI_PYTEST_TIMEOUT` değişkenini tanımlama. Sistem proje dizini, gizlilik profili ve Python ortamına göre en fazla 12 süre ve zaman aşımı kaydı saklar. Aynı işçi sayısındaki ölçümlere öncelik verir. Zaman aşımını gereken sürenin alt sınırı olarak kullanır. Otomatik bütçe 600–900 saniyedir. Büyük paketlerde kaynak baskısı nedeniyle tek işçiye düşüldüğünde 900 saniye ayrılır. Açıkça verilen 1–900 saniyelik `MODAI_PYTEST_TIMEOUT` değeri tahmini geçersiz kılar. Görev için daha erken bir bitiş sınırı varsa o sınır korunur.

```bash
modai --performance
modai --inspect-run RUN_ID
```

Performans paneli son temiz teslimin süresini, sonucunu ve tekrarlanan geçmiş kontrol sayısını gösterir. Ayrıca son kaydedilen bütçeyi, başarılı örnek sürelerinin 90. yüzdelik değerini ve son zaman aşımlarının sayısını gösterir. Ayrıntılar için `delivery.pytest_budget`, `delivery.timings`, `delivery.recalled_diagnostics` ve adayın `pytest_impact` kontrolünü incele. Süre kayıtlarına kod veya test çıktısı yazılmaz.

### Tam test paketini koruyarak teslimi hızlandırma

16 GiB M1 Pro üzerinde aynı yama, tek işçi, 690 test ve üç ek kontrolle temiz teslim süresi bir karşılaştırmada **850,48 saniyeden 832,00 saniyeye** indi. Ölçülen fark %2,17. Sistem yükü iki koşuda değişti. [Ölçüm ayrıntıları](docs/experiments/verification-memory.md).

**16 GiB M1 Pro ile önceki 604 testlik ölçüm.** Aynı Git sürümünde aynı yamayı 604 testle tekrar doğrulamak tek işçiyle 428,20 saniye, iki işçiyle 294,87 saniye sürdü. Bu karşılaştırmada süre %31,1 kısaldı. [Ölçüm yöntemi, sınırlamalar ve otonom onarım sonuçları](docs/experiments/parallel-delivery.md).

Sonraki denemede değişken yük altında aynı yama iki işçiyle 265,69 saniye, dört işçiyle 286,09 saniye sürdü. Daha fazla işçi teslimi yavaşlatabilir. Desteklenen gruplarda üç bulgu artık tek bir tam test çalıştırmasını paylaşır. [Ölçümler ve sınırlar](docs/experiments/batched-delivery.md).

MODAI kendi deposunda `delivery_workers = adaptive` kullanır. Diğer projelerin varsayılan pytest komutu korunur. Bağımsız test dosyaları olan güvenilir bir depoda aynı yamayı farklı işçi sayılarıyla karşılaştırabilirsin. Paralel çalıştırma için MODAI'nin Python ortamında `pytest-xdist` gerekir.

```bash
MODAI_DELIVERY_WORKERS=adaptive modai --verify-delivery RUN_ID --trust-project-commands
MODAI_DELIVERY_WORKERS=2 modai --verify-delivery RUN_ID --trust-project-commands
MODAI_DELIVERY_WORKERS=1 modai --verify-delivery RUN_ID --trust-project-commands
```

**Zaman aşımı giderilemediyse** yalıtılmış kopyayı ve oturum dizinini sakla. `modai --inspect-run RUN_ID` ile sonucu incele. Bellek baskısı azaldığında aynı temiz proje dizininde yukarıdaki komutlardan birini çalıştır. İki işçiyi yalnızca birbirinden bağımsız test dosyalarında kullan. Elle doğrulama ilk kaydı koruduğu için yeni çıktıyı ayrıca sakla. [709 testin iki işçiyle geçtiği önceki deney](docs/experiments/delivery-709-recheck.json).

Kalıcı seçim için depodaki `pytest.ini` dosyasına `[modai]` bölümü altında `delivery_workers = 2` ekleyip kaydet ve commit et. Ortam değişkeni önceliklidir. Bağımsız testler için 2–4 işçi seçebilirsin. Dosyalar arasında ortak veritabanı, port, oturum kaynağı veya sıra bağımlılığı varsa 1 kullan. macOS bellek baskısı algıladığında, iç içe işçi çalıştırıldığında veya xdist kullanılamadığında MODAI ek paralellik açmaz.

Aynı POSIX hesabında eşzamanlı başlatılan `adaptive` teslimlerin pytest aşamaları sıraya girer. `delivery.timings.pytest_queue` bekleme süresini gösterir. macOS üzerinde `adaptive` kullanılabilir belleği, anlık takas etkinliğini, çekirdek sayısını ve sistem yükünü dikkate alır. Üst sınır 16 GiB bellekte üç, daha büyük sistemlerde dört işçidir. Ölçüm yoksa veya baskı yüksekse testler sırayla çalışır. Paralel çalışmalarda ve en az 40 korunan Python dosyası olan tek işçili çalışmalarda Python ve pytest için o teslime özel, kaynak özeti denetlenen bir bayt kodu önbelleği hazırlanabilir. Aynı komutun alt süreçleri bu önbelleği kullanabilir. `delivery.pytest_runtime` alanında `checked_hash` veya `cold` görünür. Proje kodu bu hazırlığa girmez. Hazırlık başarısızsa testler önbelleksiz çalışır. Temiz kopya kaldırıldığında önbellek de silinir. Raporda pytest özeti varsa `pytest_counts`, toplu onarımda `replayed_diagnostics` alanını görebilirsin.

Aynı dosyanın testleri birlikte çalışır. Hatanın ilk görüldüğü koşullarda tekrar testi, tam paket, korunan dosya kontrolleri ve kabul örnekleri korunur. İşçi veya test hatası teslimi durdurur. `modai --inspect-run RUN_ID` ile ilk koşunun `delivery.timings`, `pytest_workers` ve `pytest_mode` alanlarına bakabilirsin. Yeniden doğrulama kendi ölçümünü ekrana yazdırır ve ilk raporu korur.

**Doğrulanmış onarım** · Git projesindeki `prices.py:total` işlevi listedeki bütün tutarları toplamalıysa ve korunan pytest testleri varsa aşağıdaki örneği kullan. Proje komutlarına yalnızca güvendiğin depoda izin ver.

```bash
modai --auto-mode --allow-write --trust-project-commands --finish-on-pass \
  --low-memory --num-ctx 4096 --model lmstudio:google/gemma-4-e2b \
  --mode solo --max-hours 0.5 --cycles 2 --acceptance prices.py:total --oracle sum \
  "prices.py içinde indirimleri de toplama kat. Testleri koru."
```

Önce hatayı yeniden üretir. Yalnızca hedef dosya değişmişse proje testlerini, kabul örneklerini, üst görevlerin koşullarını ve test bütünlüğünü iki kez denetler. İki tur da geçince durur. Açık uçlu işlerde üç sözleşme seçeneğini çıkar. Model takılırsa önceki başarılı tek dosya yaması uygun koşullarda temiz kopyalarda yeniden denenir. `modai --inspect-run RUN_ID` içindeki `recovery` kaydı incelemeye hazır adayı gösterir. Asıl depoya kendiliğinden uygulanmaz.

**Ölçüm** · 16 GiB M1 Pro üzerinde 4.096 bağlamla tek sepet onarımı 62,3 saniyede tamamlandı. Aynı örnek Git projesinde birbirine bağlı dört ayrı görev toplam 270,2 saniye ve 22.472 yerel token kullandı. Birleşik yama temiz kopyada gizli girdileri de geçti. Bu işler için sekiz saat gerekmedi. [Deney kayıtları ve sınırlar](docs/experiments/completion.md).

### 16 GiB Apple Silicon ile ilk gece

Aşağıdaki adımlar kaynak koddan kurulum içindir. Hazır paketi kurduysan [hızlı kurulumdaki](#macos-için-hızlı-kurulum) model seçimiyle devam et. İki kurulum yöntemini birlikte çalıştırman gerekmez.

1. macOS'te Git ve Python 3.10+ hazır olsun. LM Studio'da `google/gemma-4-e2b` indir, yerel sunucuyu 1234 portunda başlat. Yönetilen yükleme için `lms` komutunun PATH üzerinde olduğundan emin ol.
2. İlk kurulumda bağımlılıklar ve Chromium indirilir. Mevcut kullanıcı ayarları korunur.

```bash
git clone https://github.com/WeAreTheArtMakers/modAI-local.git
cd modAI-local
./setup.sh --lmstudio
modai --list-models
modai --resources
modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 6144 doctor
```

3. Terminali kendi projenin temiz Git kökünde aç. Önce küçük bir görevle projenin testlerinin geçici kopyada çalışabildiğini doğrula. Örnek dosya ve beklentiyi kendi projene uyarla.

```bash
modai --auto-mode --allow-write --low-memory --num-ctx 6144 \
  --model lmstudio:google/gemma-4-e2b --max-hours 8 --cycles 8 \
  "prices.py içindeki toplam hatasını düzelt. Negatif indirimleri hesaba kat. Testleri koru."
```

`--auto-mode` görevi planlar, Git kopyasında çalışır, testleri korur, geçmişi düzenler ve kaynaklara göre çıktı bütçesini ayarlar. Modeli sen seçersin. Yerel karşılaştırma sonuçlarına göre seçim istersen `--model ...` yerine `--auto-model` kullan. `--mode auto` tek kodlayıcı veya orkestra seçimini yönetir. Ollama ile de `--low-memory` kullanabilirsin. Yalnızca kaynak izlemek için `--adaptive-resources` yeterli. Daha büyük makinelerde `--low-memory` zorunlu değildir. Seçtiğin modelin desteklediği `--num-ctx` ve kaynak profilini kullanabilirsin.

**Bilgisayarı uyanık, terminali açık tut.** macOS'te gerekirse komutun önüne `caffeinate -i` ekle. Varsayılan süre ayarlardan alınır. `--max-hours` aktif çalışma için üst sınırdır. Başlamış bir model isteği veya test bu süreyi aşabilir. `--cycles` ek devam bütçesidir ve 1–12 aralığındadır. Ajan, tur sınırına ulaşınca dosyalarda yeni ilerleme varsa devam eder. Bellek baskısında bekler. Aynı dosya durumuna tekrar dönerse, doğrulama sağlanamazsa veya bütçe biterse durabilir. Sabah her görevin tamamlanması garanti edilmez.

```bash
modai --live
modai --performance
modai --list-runs
modai --inspect-run RUN_ID
modai --auto-mode --allow-write --resume RUN_ID
```

`--resources` macOS üzerinde sistem belleğini, bellek baskısı göstergesini, takas kullanımını, gözlenen sayfa hareketini, süreç RSS ölçümlerini ve sistemin ısıl durumunu verir. RSS, Metal belleğini ve paylaşılan sayfaları kesin ölçmez. Desteklenmeyen ölçümler `null` kalır. Ciddi ısıl baskıda çıktı 768 token ile sınırlanır. Kritik durumda yeni çıkarım duraklatılır. Oturumlarda son 96 örnek saklanır.

**Canlı deneme.** [Gemma 4 E2B ile örnek gece görevinde](docs/experiments/README.md#canlı-gece-modu-denemesi) ajan 83,7 saniyede fiyat hatasını düzeltti. İki proje testi, altı kabul örneği ve temiz klon kontrolü geçti. Bu kısa doğrulama bütün gece süren bir yük testi değildir.

### Aynı dosyadaki başarılı düzeltmeleri birleştirme

```bash
modai --search-patches RUN_A RUN_B --granularity function --allow-write --trust-project-commands
modai --search-patches RUN_A RUN_B --granularity line --allow-write --trust-project-commands
```

Varsayılan `file` önceki davranışı korur. `function` Python fonksiyonlarının ve metotların sınırlarını AST ile bulur. `line` ayrı satırları aynı fonksiyon içinde de birleştirebilir. Birbirine bağlı ekleme ve silmeler blok olarak kalabilir. Çakışan veya derlenmeyen seçimler elenir. En fazla 24 grup ve 64 deneme desteklenir.

### Testten hata konumuna ve küçük aday yamaya

```bash
modai --locate --data-flow --trust-project-commands
modai --knowledge-graph prices.py
modai --panel
modai --repair-search --search-budget 12 --allow-write --trust-project-commands
```

Temiz bir Python deposunda pytest çalışırken satır izleri toplanır. Ochiai puanı, başarısız testlerin sık, başarılıların seyrek çalıştırdığı satırları öne çıkarır. Puan bir ipucudur. Ayrı süreçler ve yerel uzantılar izlenmeyebilir. Arama, ilgili satırlarda belirli aritmetik işleçleri, karşılaştırmaları ve küçük tamsayıları değiştirerek adaylar üretir. Her aday temiz kopyada sınanır. Sonunda yeniden geçenler için yama kaydedilir. Bu iki komut model gerektirmez. `--auto-mode --trust-project-commands` uygun Python projelerinde şüpheli konumları kodlayıcıya da aktarır.

**Yalnızca güvendiğin depolarda kullan.** Git kopyası çalışma ağacını ayırır. Proje testleri bilgisayarındaki normal yetkilerle çalışır ve kendi ağ isteklerini yapabilir. MODAI'nin yerel modu işletim sistemi düzeyinde bir sanal alan sağlamaz.

**Gemma 4 E2B ölçümü.** [17 projedeki 100 gerçek hata kaydında](docs/experiments/README.md#yüz-gerçek-hata-kaydında-kör-satır-tahmini) modele yalnızca test adı ipucu ve üç eski satır verildi. İlk değiştirilen satırı 45 kez doğru seçti. Her zaman ortayı seçmek 41 kez doğru sonuç veriyordu. Özgün ilk düzeltme satırıyla birlikte tam eşleşme 0/100 kaldı. Bu bir metin tahmini deneyidir. Proje testleriyle doğrulanmış bir çözüm için tek başına kullanma.

### Görev bağımlılığı ve bellek bakımı

```bash
modai --enqueue "prices.py içindeki indirim hesabını düzelt"
modai --enqueue --after JOB_ID "receipt.py içinde düzeltilmiş fiyatı kullan"
modai --queue
modai --auto-mode --queue-run 2 --allow-write --max-hours 8
modai --maintain-memory
```

İlk komuttaki `id` değerini `JOB_ID` yerine yaz. Bir iş daha önce eklenmiş tek bir üst işe bağlanır. Zincir oluşturabilirsin. Üst işin doğrulanmış yaması SHA-256 kontrolünden sonra alt işin izole kopyasına aktarılır. Son yama önceki değişiklikleri de içerir. Aynı zincirin tüm yamalarını üst üste uygulama. Üst iş başarısızsa veya Git sürümü değişirse işlem durur. Kuyruk yerel çalışır. Her alt görev en fazla 32 önceki kabul sözleşmesini yeniden sınar. Bir öncekini bozarsa teslim edilmez. `modai --decision istek "Timeout after 10 seconds"` ile kaydedilen karar `modai --recall-decision "Zaman aşımı"` ile bulunur. Eşleştirme güncel sürümler ve sınırlı bir Türkçe-İngilizce kavram sözlüğü kullanır.

`--maintain-memory` yinelenen metinleri, eski sürümleri ve aynı sürümde çelişen açık kayıtları normal aramadan çıkarır. Özgün oturumlar korunur. `--recall` ham kayıtları da gösterir. `--semantic --recall` doğrulanmış sonuçları kullanır. Örneğin `cart@2 timeout 30` ve `cart@2 timeout 60` arasındaki çelişkiyi `cart@3 timeout 45` gibi daha yeni bir açık kararla çöz. Serbest metin kararlarında otomatik hüküm verilmez.

### Birden fazla ajan ve bulut yazıcısı

`--advisors 4` mimari, test, uyumluluk ve güvenilirlik için dört kısa görüş alır. Dosyaları tek ajan düzenler. Güçlü makinelerde sunucu destekliyorsa görüşler eşzamanlı alınabilir. 16 GiB ve altındaki yerel sistemlerde veya dinamik yüklemede sırayla çalışırlar. Bulutta her ek danışman ücretli bir istek oluşturabilir.

```bash
modai --mode orchestra --advisors 4 --isolate --protect-tests \
  --allow-write --trust-project-commands "Fatura yuvarlama hatasını düzelt."
modai --cloud-coder --internet --allow-cloud --allow-write --advisors 3 \
  --trust-project-commands --cloud-token-budget 30000 "Fatura yuvarlama hatasını düzelt."
```

İkinci komut için önce `/cloud setup` ile sağlayıcıyı yapılandır. `--cloud-coder` görevle birlikte proje bağlamını, dosya bölümlerini ve araç çıktılarını seçtiğin API'ye iletir. Hassas projelerde yerel modu kullan. Bütçe denetimi yanıtlar geldikçe yapılır. Eşzamanlı istekler sınırı aşabilir. [API ayarları ve devam ettirme](#use-an-api-model-as-the-writer).

### ChatGPT ve Claude Code oturumlarını kontrol et

`modai --check-logins --language tr` komutunu çalıştır veya `modai --shell` içinde `/cloud logins` yaz. Komut, resmî istemcilerin oturum türünü boş bir klasörden sorgular. Model çağrısı yapmaz, hesap bilgilerini yazdırmaz ve bulut kullanımını açmaz. En az bir istemci `chatgpt` veya `claude.ai` bildirirse çıkış kodu 0 olur. Her satırı ayrı kontrol et. Oturum kapalıysa kendi terminalinde `codex login` veya `claude auth login` kullanıp yeniden dene.

İsteğe bağlı CLI karşılaştırması sabit bir görevle çalışır ve üyelik kotası tüketebilir. Ortam değişkenlerindeki API anahtarlarını istemciye aktarmaz. İstemci API anahtarı bildirirse, oturum kapalıysa veya türü doğrulanamazsa o deneme durur. `--cloud-coder` ayrı API kimlik bilgileri gerektirir. [Ölçümler ve sınırlar](docs/experiments/native-sessions.md)

### Bulut modellerinin kod kalitesini karşılaştır

MODAI kaynak dizininde aşağıdaki komutlardan birini kullan. İlki yapılandırılmış API anahtarlarıyla, ikincisi oturum açılmış Codex ve Claude komut satırı araçlarıyla çalışır. İkisi de kota harcayabilir. Tek sağlayıcı için `--provider openai` veya `--provider anthropic` ekle. Gerekiyorsa uyumlu Codex çalıştırılabilir dosyasını `MODAI_CODEX_CLI` ile seç.

```bash
python -m scripts.benchmark_cloud --transport api --allow-cloud
python -m scripts.benchmark_cloud --transport cli --allow-cloud
```

Karşılaştırma, proje dosyalarını eklemeden `gpt-6.3-astra` ve `claude-opus-5-5` için aynı iki işlevi ister. Üretilen kodu sınırlandırılmış bir alt süreçte çalıştırır. Geçici bir ortam kullan. İstek süresini, bildirilen token sayılarını, 38 işlevsel kontrolü, aynı kontrollerin yalnızca izin verilen yerleşik işlevlerle sonucunu ve üç ek geçersiz girdiyi karşılaştır. Sonucu modele atfetmeden önce `model_confirmed` alanını denetle. [Ölçülen sonuçlar ve sınırlar](docs/experiments/timeout-retry.md).

### İsteğe bağlı bulut desteği

`modai` içinde `/cloud setup` ile OpenAI, Anthropic, Google veya Groq ve sağlayıcı modelini seç. API anahtarını yalnızca gizli girişe yaz. macOS Keychain kullanılır. Sağlayıcı ücretleri ve hizmet sınırları geçerlidir. Anahtarı görev metnine, web sitesine veya Git'e ekleme.

```bash
modai --auto-mode --allow-write --trust-project-commands --mode orchestra --internet --allow-cloud \
  --cloud-token-budget 10000 --max-hours 4 \
  "Açık kaynak belgelerini araştır ve projedeki uyumluluk hatasını düzelt."
```

Bu örnekte yerel model dosyaları düzenler. Orkestra izin verilen araştırmaları bulut sağlayıcısına devredebilir. Bulut kullanımı her çağrıda zorunlu değildir. `--internet` bu çalıştırmada ağ araçlarını açar. `--allow-cloud` ayrıca izin verir. Gece modunda ücretli bütçe dolduğunda otomatik bütçe artırımı yapılmaz. `--low-memory`, yerel kuyruk ve çevrimdışı seçenekler bulut izniyle birlikte kullanılmamalıdır.

### Gemma ile depoyu denetleme

Güvendiğiniz temiz bir Git deposunda, LM Studio sunucusu çalışırken deneyin. Bu izinle proje kodu, testler ve üretilen girdilerle işlev çağrıları bilgisayarınızda çalışır. MODAI yamayı ayrı Git kopyasında tutar.

```bash
modai --auto-mode --allow-write --trust-project-commands --probe-inputs \
  --mode solo --low-memory --model lmstudio:google/gemma-4-e2b \
  --num-ctx 8192 --cycles 1 --max-hours 0.5 \
  "Tekrarlanabilir bir hata bul ve düzelt. Geçerli davranışı koru. Testleri değiştirme."
```

`--probe-inputs` yerel ve ön planda çalışan genel incelemelerde, Python testlerindeki metin örneklerinin sayısal alanlarını değiştirir. Hata tekrarlanırsa işlevin geçersiz girdi için `None` döndürmesi gerektiği varsayımını sınar. Bu davranışın projeye uygunluğunu ve yamayı `modai --inspect-run RUN_ID` ile gözden geçirin. Bilinen bir hedef için `--acceptance` kullanın.

Pytest için varsayılan süre 600 saniyedir. Temiz teslimde geçmiş süreler ve sistem yüküne göre bu sınır kendiliğinden 900 saniyeye çıkabilir. Süreyi elle belirlemek için komutun başına örneğin `MODAI_PYTEST_TIMEOUT=750` ekleyebilirsin. Korunan Python dosyası sayısı 12'yi aşınca otomatik satır izleme için test seçimi gerekir. `PYTEST_ADDOPTS="-k test_adi"` izleme ve aday aramayı aynı testlere sınırlar. Yayından önce seçimi kaldırıp tüm testleri çalıştırın. [Gerçek depo deneyinin ölçümlerini inceleyin.](docs/experiments/self-audit.md)

## MODAI Local · Yerel ajan orkestrasyonu

**[Kurulum](#quick-start-on-macos)** · [Düşük bellekle çalışma](#uzun-projeler-için-yerel-kullanım-kılavuzu) · [Deneyler ve sınırlar](docs/experiments/README.md)

### Önce sorunu daralt

Güvendiğin bir Git projesinin kökünde aşağıdaki sırayla başla. LM Studio sunucusunu aç ve Gemma'yı indir. İlk iki komut model üretimi başlatmaz. Görevi küçük tutmak için bir dosya, bir beklenen davranış ve değişmemesi gereken bir kural ver.

```bash
modai --model lmstudio:google/gemma-4-e2b --num-ctx 6144 --estimate "Fix billing.py total"
modai --patterns "billing.py"
modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 6144 \
  --isolate --protect-tests --allow-write --acceptance billing.py:total \
  $'Fix billing.py total. Include discounts. Leave tests unchanged.\ntotal([5, -2]) == 3'
modai --list-runs
modai --inspect-run RUN_ID
```

* **Görev tahmini** aynı model ve görev türündeki son 12 uygun testli yerel kaydın medyan süresini ve token sayısını verir. Aynı dilde en az iki kayıt varsa onları kullanır. Kayıt yoksa iki değer de `null` kalır. RAM planı, LM Studio model dosyasının GiB boyutuna 1 GiB ve 4.096 bağlam tokenı başına 1 GiB ekleyen kaba bir tahmindir. Gerçek tepe bellek kullanımı donanım ve modele göre değişir.
* **Hata örüntüleri** aynı hata ve dilde en az iki onarım gözlemi arar. Kaynak dosya özeti uyuşmayan veya doğrulanamayan önerileri eler. Uzun bellek açıkken en fazla iki örneği ajanla paylaşır. Geçmiş kod kendiliğinden uygulanmaz.
* **Araç kurtarma** yerel yazıcıda `--auto-mode`, `--low-memory` veya `--recover-tools` ile açılır. Kesilen çağrı veya bozuk JSON içeren çağrı grubu bütünüyle atılır. Süre ve bağlam yeterliyse her turda en fazla bir kez yeniden üretilir. İkinci çağrı da bozuksa deneme durur ve oturum kaydı saklanır. Bağlantı zaman aşımının ayrı bir deneme sınırı vardır. [Oturumu inceleyip sürdürme](#resume-after-an-interrupted-edit) · [Gemma ölçümleri](docs/experiments/self-audit.md)
* **Anlamsal arama** için `modai --semantic --recall "billing.py indirim"` kullan. SQLite ile eşleşen en çok 32 doğrulanmış alıntıdaki sürüm çelişkileri elenir. Yerel `text-embedding-nomic-embed-text-v1.5` ilk üç alıntıyı sıralar. Aramaya dosya veya modül adı ekle. Ek model yüklenemiyorsa sözcük sonuçları korunur. Ham `hits` alanında eksik oturumlar da olabilir.

### Kısmi yamaları testlerle birleştir

İki denemeden biri toplamı, diğeri vergiyi düzelttiyse adayları dosya bazında birleştirmeyi dene. Depo temiz olmalı. İki ile sekiz aday aynı çalışma dizini, Git sürümü, görev metni, korunan testler ve kabul örnekleriyle üretilmiş olmalı. `--alternatives 2` ile bu adayları sırayla üretebilirsin. Komut çıktısındaki gerçek oturum kimliklerini `RUN_A` ve `RUN_B` yerine yaz.

```bash
modai --low-memory --model lmstudio:google/gemma-4-e2b --num-ctx 6144 \
  --alternatives 2 --allow-write "Fix billing.py and tax.py. Preserve and run the tests."
modai --search-patches RUN_A RUN_B --search-budget 12 --allow-write --trust-project-commands
```

1. MODAI önce temiz kopyada pytest hatalarını kaydeder. Mevcut, Git tarafından izlenen Python kaynak dosyaları desteklenir. Aynı dosyadaki değişiklikler için `--granularity function` veya `--granularity line` seç.
2. Her deneme temiz kopyada çalışır. Önceden geçen testler korunmalı, test kimlikleri aynı kalmalı ve en az bir hata çözülmelidir. Tekli adaylardan sonra ikili kombinasyonlar denenir. Varsayılan bütçe 12, üst sınır 64 denemedir. Başlangıç ve son doğrulama bu sayıya dahil değildir.
3. Sonuç tekrar sınanır. Kısmi ilerleme `search.json` içinde kalır. Yalnızca tüm kontroller tekrar geçtiğinde `changes.patch` çıkar. Raporun verdiği yolu kullanarak `git apply --stat YAMA_YOLU` ve `git apply --check YAMA_YOLU` ile incele. Uygulama kararı sende kalır.

### Kabul hatasını kalıcı regresyon testine dönüştür

```bash
modai --regression-tests RUN_ID --allow-write --trust-project-commands
```

Yukarıdaki `--acceptance` örneği gibi başarılı, izole ve test korumalı bir oturumu seç. MODAI, başlangıçta başarısız olan en fazla 16 örneği çıkarır. Her test eski kodda başarısız olup yama uygulandığında geçerse oturum klasörüne `test_modai_regression.py` kaydeder. İnceleyip projenin köküne ekleyebilirsin. Proje komutları ve aday kodları bilgisayarında çalışır. Geçici Git kopyası dosya değişikliklerini ayırır, işletim sistemi düzeyinde güvenlik sağlamaz. Sadece güvendiğin kodla kullan.

### Son ölçümler

16 GiB Apple Silicon sistemde, LM Studio ve Gemma 4 E2B ile çalışıldı. 1.001.740 ve [10.001.833 tokenlık sentetik arşivlerde](docs/experiments/semantic-10m.json), mağaza adına göre daraltılmış aynı 100 sorunun tamamı 2.048 tokenlık bağlamda doğru yanıtlandı. İki gerçek açık kaynak hatasında serbest ilk yanıtlar 0/2, seçeneklerle yapılan ikinci deneme 2/2 sonuç verdi. Eski Gemma önerilerinin çevrimdışı tekrarında 100 iki dosyalı senaryonun 63'ü tamamen, 34'ü kısmen düzeldi. [Yöntem, örnek veriler ve yeniden çalıştırma komutları](docs/experiments/README.md) ölçümlerin kapsamını açıklar.

## Uzun projeler için yerel kullanım kılavuzu

Önce terminalde çalışacağın proje dizinine geç. Yeni bir görev için bir hata, beklenen davranış ve çalıştırılacak test belirt. Bir sonraki adıma geçmeden önce dosya farkını ve test sonucunu kontrol et.

### Sistem sağlık kontrolü

```bash
modai --list-models
modai doctor
```

İlk kurulumda LM Studio sunucusunu aç. Modeli **Model ve parametreler** menüsünden seç ve varsayılan olarak kaydet. Sağlık kontrolü gerçek bir yanıt ve araç çağrısı dener. Otomatik yükleme açıksa sunucu modeli belleğe alabilir. Bellek sınırında çalışan bir bilgisayarda aşağıdaki yönetilen denemeyi kullan.

```bash
modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 6144 doctor
```

### Akıllı model seçimi

MODAI son 250 oturum klasöründe aynı projeye ait kayıtları tarar. Her model ve kapsam için en fazla 12 sonuç kullanır. Model ağırlıklarını değiştirmeden proje deneyiminden öğrenir. Yerel ve bulut kayıtları ayrı değerlendirilir.

**Doğrulanmış proje deneyimi** görev türünü, dili, belirtilen hata sınıfını veya kabul kuralını, yerel bellek modunu ve bağlam boyutunu dikkate alır. Dosya, klasör, dil ve senaryo sırasıyla incelenir. Uygun modeller arasında aynı kapsamda en az iki gözlem ve bir başarı varsa `verified_experience` seçimi yapılabilir. Puan `(başarı + 1) / (deneme + 2)` formülüyle hesaplanır. Eşitlikte önce kanıt sayısına, sonra başarılı görevlerin temiz teslim dışında geçen ortanca süresine bakılır. Yeterli eşleşme yoksa genel proje sonuçları, ölçümler ve kalibrasyon kullanılır.

Aynı modelin aynı sürümde ürettiği aynı yama bir kez sayılır. MODAI yamanın SHA-256 değerini ve başlangıç sürümünü teslim kaydıyla karşılaştırır. Silinen veya değiştirilen yama puan kazandırmaz. Geri alınan bir düzenlemenin başarısız testi hatırlanabilir. Zaman aşımı ve birden fazla modelin birlikte ürettiği sonuç tek bir modele yazılmaz. Bulut anahtarı eksikse başka bir sağlayıcıya geçilmez. Auto Mode yalnızca sağlayıcının kimliğini doğruladığı bulut modeline başarı kaydeder.

Komutlarına güvendiğin bir Git deposunda önce seçimi incele. İkinci komut izole kopyada düzenleme ve test izni verir. Son komutta `RUN_ID` yerine oturum kimliğini yazarak `model_plan.experience` alanına bakabilirsin.

```bash
task="billing.py içindeki KeyError hatasını düzelt. Testleri koru."
modai --explain-model --auto-mode --allow-write --trust-project-commands \
  --low-memory --num-ctx 4096 "$task"
modai --auto-model --auto-mode --allow-write --trust-project-commands \
  --low-memory --num-ctx 4096 --local-first --no-internet "$task"
modai --inspect-run RUN_ID
```

[MODAI deposu deneyi ve sınırları](docs/experiments/project-experience.md) · [Ölçümler](docs/experiments/project-experience.json)

```bash
modai --explain-model "billing.py için testler yaz"
modai --explain-model --cloud-candidate openai:gpt-6.3-astra \
  --cloud-candidate anthropic:claude-opus-5-5 "billing.py için testler yaz"
```

İkinci komut API çağrısı yapmadan açıkça belirttiğin bulut adaylarını karşılaştırır. Veri yetersizse ilk aday seçilir. Gerçek bulut çalışması için [açık izin ve API ayarlarıyla örneği](#choose-a-writer-using-verified-results) incele. Seçilen API'ye proje içeriği iletilir ve ücret doğabilir. [Sürüm deneyleri](docs/experiments/macos-540.md)

```bash
modai --auto-model --allow-write "Projeyi incele ve hataları düzelt"
```

Bu komut dosya yazma izni verir. `--auto-model` kodlayıcıyı belirler. `--mode auto` ise görevin tek ajanla mı, orkestrayla mı çalışacağını seçer. İlk incelemeyi salt okunur yapmak ve sonra dar kapsamlı bir düzeltme istemek için aşağıdaki sırayı izle.

```bash
modai --no-internet --read-only "Sipariş toplamını hesaplayan fonksiyonu ve ilgili testleri bul."
modai --low-memory --num-ctx 6144 --model lmstudio:google/gemma-4-e2b \
  --auto-rollback --allow-write "pricing.py dosyasındaki yuvarlama hatasını düzelt. Testleri değiştirme ve doğrula."
```

### Proje belleği

```bash
modai --remember "Bu projede TypeScript ve React kullanıyoruz."
modai --memory
modai --graph
modai --graph pricing.py
modai --recall "yuvarlama"
```

**Kalıcı kararlar** için `--remember` kullan. **Uzun görev geçmişi** için görevi `--long-memory` ile başlat. `--low-memory` bu özelliği de açar. Kararları ve mimari özeti `--memory`, dizine alınmış geçmişten kısa alıntıları `--recall` gösterir. Aynı komutlar etkileşimli ekranda `/remember`, `/memory`, `/graph` ve `/recall` olarak da kullanılabilir.

### Performans paneli

```bash
modai --performance
modai --live
modai --list-runs
modai --inspect-run RUN_ID
```

İkinci terminali aynı proje klasöründe aç. `--live` önce çalışan görevi, yoksa son görevi seçer. `--live RUN_ID` ile belirli bir görevi izle. Panel aşamayı, modeli, turu, aracı, değişen dosyaları, doğrulamayı, bağlamı ve token tüketimini iki saniyede bir okur. Ctrl+C yalnızca izlemeyi kapatır. Çıktı dosyaya yönlendirilirse tek görüntü alınır. Panel model çağırmaz.

### 8.192 tokenlık pencereyle uzun süreli çalışma

| Kaynak | Nasıl kullanılır? |
| --- | --- |
| Aktif bağlam | Model tek istekte yalnızca kendi penceresine sığan içeriği görür. Düşük bellek modunda üst sınır 8.192, örnekte 6.144 token. |
| Oturum kaydı | Araç çıktıları ve görev adımları yerel JSONL dosyasına eklenir. Devam ederken son sıkıştırılmış bağlam ve sonraki adımlar okunur. |
| Aranabilir geçmiş | SQLite FTS5, yaklaşık 1.900 karakterlik ve 100 karakter örtüşen parçaları saklar. Yeni kayıtlar dosya konumundan başlayarak eklenir. Ek bir model veya harici veritabanı gerekmez. |
| Geri çağırma | Görev başında ve bağlam sıkıştırılınca anahtar sözcüklerle en fazla dört parça seçilir. Boş bütçeye göre en fazla 1.600 karakter aktarılır. Geçmişteki öneriler güncel dosya ve testlerle kontrol edilir. |
| Proje grafiği | Python tanımları ve yerel importlar ile JS/TS tanımları ve göreli importlar taranır. `used_by` değişiklikten etkilenebilecek dosyaları gösterir. Dinamik importlar ve özel takma adlar eksik kalabilir. Tarama en fazla 600 dosya ve 8 MB kaynakla sınırlıdır. |

Bir milyon tokenlık geçmişi **diskte aramak** mümkündür. Bu, modelin yerel bağlam sınırını büyütmez. `estimated_tokens` değeri karakter sayısının dörde bölünmesiyle tahmin edilir. Anahtar sözcük araması eş anlamlıları kaçırabilir. Uzun projelerde benzersiz özellik, dosya, fonksiyon ve hata adlarını kullan. Kritik kararları ayrıca kaydet.

Arşiv proje yolu ve gizlilik profiline göre ayrılır. Yeni görevler önceki başarılı oturumlardan yararlanır. `--recall` tamamlanmamış kayıtları da gösterir. Geçmişe yalnızca arşiv açıkken dizine alınan mesajlar eklenir. Kararlar ve arama dizini `~/.modai/projects/` altında, oturumlar ve geri alma kopyaları uygulamanın `memory/runs/` dizinindedir. Düz metin kayıtlar kod ve araç çıktılarını içerebilir. Hassas bilgi kaydetme. Ayrı projeler için ayrı dizinler kullan.

### Küçük modelle uzun bir projeyi yönetme

Örnekte bir sipariş hesabındaki hatayı ele alıyoruz. Terminali temiz bir Git deposunun kökünde aç. Örnek dosya adını ve beklenen davranışı kendi projene uyarla. Önce kararları kaydet ve planı model yüklemeden incele.

```bash
modai --remember-architecture "Para tutarları tam sayı kuruş olarak saklanır."
modai --remember-module prices.py "Ara toplam tüm kalemleri içerir. İndirimler negatif tutardır."
modai --knowledge "prices.py"
modai --plan "prices.py içindeki ara toplamı düzelt. Testleri değiştirme. Sonucu doğrula."
```

Düşük bellek için bir kodlayıcı ve tek görevle başla. Aşağıdaki komut güvenilen bir projenin testlerini çalıştırabilir. LM Studio sunucusunun açık, Gemma'nın indirilmiş ve diğer modellerin boşaltılmış olması gerekir.

```bash
modai --model lmstudio:google/gemma-4-e2b --mode solo --low-memory \
  --num-ctx 6144 --model-timeout 600 --autonomous --cycles 2 --max-hours 2 \
  --isolate --auto-rollback --allow-write \
  "prices.py içindeki ara toplamı düzelt. Üçüncü kalem de toplama katılmalı. Testleri değiştirme. Sonucu doğrula."
```

İkinci terminalde aynı proje dizininde ilerlemeyi ve sonuçları incele. `RUN_ID` yerine ekranda görünen görev kimliğini yaz.

```bash
modai --live
modai --inspect-run RUN_ID
modai --knowledge "prices.py"
modai --capabilities
```

#### Sekiz özellik nasıl birlikte çalışır?

1. **Hiyerarşik bellek.** `--remember` proje kararını, `--remember-architecture` mimari kuralı, `--remember-module` dosya veya klasör notunu kaydeder. `--knowledge` son 100 kayıtlı değişiklikten en fazla yedi günlük özeti ve ilgili modülleri gösterir. Dosya adıyla aramada eski bir eşleşme yeni ve ilgisiz kayıtlardan önce gelir. Proje kararları aynı proje yolunda paylaşılır. Modül ve mimari notları arşivin gizlilik profiline bağlıdır.
2. **Görev parçalama.** `--decompose`, `--low-memory` veya `--autonomous` ile inceleme, en çok 12 iş adımı ve son doğrulama izlenir. Türkçe ve İngilizce eylemlerle dosya adları ipucu olarak kullanılır. Açıkça oluşturulması istenen yeni dosya eksikse doğrulama başarısız olur. `changed` dosyada değişiklik olduğunu, `unconfirmed` adımın ayrıca incelenmesi gerektiğini gösterir. Doğal dildeki tüm koşulların sağlandığını anlamak için kabul testleri yaz.
3. **Başarısızlık belleği.** Uzun bellek son 500 hatalı metin eşleşmesini veya örtüşen düzenlemeyi hatırlar. Dosya içeriği ve düzenleme aynıysa tekrar engellenir. Dosya ya da istek değişince yeni deneme yapılabilir.
4. **Anlama göre arama.** LM Studio'da `text-embedding-nomic-embed-text-v1.5` indirilmişse `modai --semantic --knowledge "Oturum kaç dakika açık kalır?"` komutunu dene. Göreve de `--semantic` eklenebilir. En fazla 32 yakın tarihli karar ve onarım arasından üç aday sıralanır. Kodlayıcıya en iyi aday kısa bir ipucu olarak verilir. Arşivin tamamında kelime aramak için `--recall` kullan. Başka bir model açıksa ek model yüklenmez. Nomic yoksa normal yerel bellek kullanılır.
5. **Testlerden öğrenme.** Bir test başarısız olduğunda hata özeti ve sonraki kısa değişiklik kaydedilir. Aynı test takımı geçip görev tamamlanırsa `lessons` alanında görünür. Sonraki görevde ajan benzer örneği kontrol edebilir. Bu işlem model ağırlıklarını değiştirmez. Geçmiş bir onarımı otomatik uygulamaz.
6. **Ayrı Git kopyası.** `--isolate` temiz HEAD'in sığ yerel kopyasında çalışır. Git'in izlemediği bağımlılıklar, ortam dosyaları ve yerel ayarlar kopyalanmaz. Kaynak dizin olduğu gibi kalır. Bu bir işletim sistemi sanal alanı değildir. Testler makinenin izinleriyle çalışır. Başarılı doğrulamadan sonra ajan tarafından değiştirilen dosyalar için `changes.patch` üretilir. Kopya diskte saklanır. Testi olmayan bir projede PASS yalnızca mevcut denetimleri kapsar.
7. **Model yetenek tablosu.** `--capabilities` proje, dil ve görev türüne göre model başına en fazla 12 uygun sonucun başarı sayısını ve başarılı denemelerin medyan süresini gösterir. `--auto-model` aynı dil ve görev türünde en az iki sonuç varsa bu örneklemi genel proje geçmişine tercih eder. Yeterli ölçüm yoksa elle seçilmiş çalışan modeli korumak için `--model` kullan.
8. **Sınırlı otonom devam.** Uygulamanın internet ve bulut kullanımı kapatılır. Her tur sınırında değişmiş dosyaların içerik özeti karşılaştırılır. Yeni içerik veya geçici bellek baskısı varsa en çok `--cycles` kadar ek deneme yapılır (varsayılan 3, aralık 1–12). Baskıda MODAI kendi yüklediği modeli bırakıp 20 saniyeye kadar bekler. Süre bütçesi çağrı başına geçerlidir ve turlar arasında kontrol edilir. Devam eden model isteği veya test süre sınırını aşabilir. Yetki, model yükleme ya da tekrarlanan düzenleme hatasında sınırsız döngüye girilmez.

Etkileşimli ekranda `/plan GÖREV`, `/knowledge SORGU` ve `/capabilities` aynı bilgileri verir. Duraklamadan sonra `modai --autonomous --cycles 1 --low-memory --num-ctx 6144 --resume RUN_ID` ile kayıtlı kopyada devam edebilirsin. Başarılı görevde `--inspect-run` çıktısındaki `patch` yolunu kullan. Önce içeriği ve uygulanabilirliğini incele. Son komut özgün çalışma dizinini değiştirir.

```bash
PATCH="/tam/yol/changes.patch"
cat "$PATCH"
git apply --check "$PATCH"
git apply "$PATCH"
```

### Küçük modellerle uzun proje geçmişi ve değişiklik denetimi

#### Düşük bellekle ilk onarım

Temiz ve güvendiğin bir Git projesinde, önce ilgili dosyaları belirle. Örneğin sepet toplamı yanlış hesaplanıyorsa aşağıdaki komutlarla hangi modüllerin etkilenebileceğini, hangi testlerin bulunduğunu ve model seçimi için yeterli geçmiş olup olmadığını incele.

```bash
modai --simulate billing.py
modai --plan "Fix billing.py and receipt.py"
modai --explain-model "Fix billing.py"
```

`--simulate` yerel Python, JS ve TS içe aktarımlarını ters yönde izler. Doğrudan bağımlılar, dolaylı bağımlılar, ilgili olabilecek testler ve bulunamayan dosyalar ayrı gösterilir. Dinamik yüklemeleri, çalışma zamanı etkilerini ve tüm derleyici takma adlarını tespit edemez. `limited` tarama sınırına ulaşıldığını veya bazı dosyaların atlandığını belirtir. Tarama kaynak kodunu çalıştırmaz.

`--auto-model` aynı görev türünde ve dilde bir model için en az iki kabul sonucu varsa önce aynı `--oracle` kuralındaki son 12 sonucu kullanır. Bu kanıt yoksa önce ilgili dosyayı, sonra aynı alt dizini, ardından proje geçmişini dikkate alır. Her model için en az iki uygun dosya veya dizin gözlemi gerekir. Son 12 uygun sonuç kullanılır. `--explain-model` çıktısındaki `project_scope` kanıtın kaynağını, `project_results` başarı ve deneme sayısını gösterir. Bu seçim model ağırlıklarını değiştirmez. Elle belirtilen model önceliklidir.

```bash
modai --mode solo --model lmstudio:google/gemma-4-e2b \
  --low-memory --dynamic-context --num-ctx 4096 --model-timeout 720 \
  --allow-write --isolate --protect-tests --decompose \
  --acceptance billing.py:total --oracle sum \
  "billing.py içindeki total fonksiyonunu düzelt. İndirim dahil tüm kalemleri topla."
```

- **Dinamik bağlam.** `--dynamic-context` kısa salt okunur görevlerde 2.048, tek dosya onarımlarında 4.096, çok dosyalı veya yoğun görevlerde koşullar elverirse 8.192 token hedefler. Açık modelin bağlamı, kullanıcı sınırı ve bellek baskısı bu hedefi düşürebilir. 4.096 üst sınırıyla 8.192 seçilmez. Seçim görev veya devam girişiminde yenilenir. Araç çıktısı ve yanıt bütçesi her turda ayarlanır. MODAI, LM Studio'da zaten açık olan modeli farklı bir bellek boyutuyla yeniden yüklemez.
- **Hata küçültme.** Yerel kuralı olan başarısız bir kabul örneğinde listeden parçalar çıkarılır ve sayılar küçültülür. En fazla beş turda 80 aday denenir. Küçük örnek ayrı süreçte yeniden başarısız olursa girdi, beklenen sonuç, gerçek sonuç ve gözlenen son kaynak satırı kaydedilir. Bu satır hatanın kesin nedeni olmayabilir. En küçük olası örneğin bulunması garanti edilmez. Özgün kabul testleri korunur. Bu özellik proje fonksiyonunu ek kez çalıştırır. Yan etkisiz fonksiyonlarda kullan.
- **Kanıta dayalı plan.** `--decompose` ve `--low-memory` dosya hedefleri için değişiklik öncesi etki tahmini ve kontrol ölçütleri ekler. `modai --inspect-run RUN_ID` çıktısında `impact_preview`, `context_budget`, `reduced_failure` ve `work_plan` alanlarını incele. Doğrudan dosyaya bağlı kabul testi varsa ilgili adımın `evidence.status` alanı sonucu gösterir. Genel testlerin geçmesi her alt hedefin kanıtlandığı anlamına gelmez. `unconfirmed` kalan hedefleri yama üzerinde kontrol et.

#### Çelişkili proje kararları

```bash
modai --remember-module billing.py "timeout=15"
modai --remember-module billing.py "timeout=30"
modai --distill
modai --review-conflicts --model lmstudio:google/gemma-4-e2b --model-timeout 720
```

İnceleme ajanı en fazla altı açık çelişki için araç kullanmadan açıklama soruları üretir. Belleğe otomatik karar yazmaz. Örneğin 30 saniye geçerli değerse aşağıdaki sürümlü kararı kaydet.

```bash
modai --decision billing-timeout "timeout=30" --affects billing.py
modai --distill
```

Aynı kapsam ve alanda tek bir güncel karar değeriyle uyuşan çelişki `resolved` altında görünür. Eşleşmeyen notlar `conflicts` içinde kalır. Özgün kayıtlar silinmez. Geçmişten getirilen doğrulanmış kısa alıntılarda `billing@2 timeout=30` veya `billing revision 2 timeout 30` gibi açık kayıtlar bulunursa aynı anahtar ve alanın en yüksek sürümü seçilir. Aynı sürümde farklı değerler varsa ikisi de otomatik ipuçlarından çıkarılır. Bu kural arama sonuçlarıyla sınırlıdır. Kalıcı proje kararları için `--decision` kullan. `--recall` ham geçmişi de gösterir.

#### 1M token bellek dayanıklılık testi

MODAI kaynak dizininde çalıştır. Token sayımında isteğe bağlı `tokenizers` paketi ve yerel modelin `tokenizer.json` dosyası kullanılır. Yol, indirilen MLX varyantına göre değişebilir.

```bash
.venv/bin/python -m pip install 'tokenizers>=0.22,<0.24'
TOK="$HOME/.lmstudio/models/lmstudio-community/gemma-4-E2B-it-MLX-8bit/tokenizer.json"
.venv/bin/python scripts/benchmark_million.py --tokenizer "$TOK" --report /tmp/modai-raw.json
.venv/bin/python scripts/benchmark_million.py --tokenizer "$TOK" --resolved --report /tmp/modai-current.json
```

Deney geçici SQLite arşivinde 300 sentetik oturum oluşturur. Her modül için doğrulanmış iki sürüm ve doğrulanmamış bir taslak bulunur. Mesajlar özel başlangıç ve bitiş tokenları hariç tek tek sayılır. Arşiv yeniden açıldıktan sonra 100 sorgu çalıştırılır. Modele yalnızca ilgili kısa kayıtlar verilir. İlk komut iki sürümü de sunar. İkinci komut doğrulanmış sürümleri önceden ayıklar.

12 Aralık 2026 tarihli Gemma 4 E2B denemesinde 1.000.108 tokenlık arşivden 100 güncel kayıt bulundu. Sonuçlara doğrulanmamış taslak girmedi. Ham sonuçlarla model 55/100, sürüm ayıklamasıyla 100/100 doğru timeout değeri verdi. Bu ölçüm açık sürüm numaralı kayıtlar içindir. Modelin tek çağrıda bir milyon token okuyabildiğini veya serbest metindeki tüm kararları hatırlayacağını göstermez.

#### İki dosyalı depo onarım laboratuvarı

```bash
.venv/bin/python scripts/benchmark_repo.py --tasks 10 --report /tmp/modai-repairs.json
.venv/bin/python scripts/benchmark_repo.py --tasks 100 --retry --report /tmp/modai-repairs.json
```

Laboratuvar son Git sürümünden gerçek MODAI modüllerini geçici klasöre alır. Dört üretim dosyasında tanımlanan 20 kontrollü hata, 100 farklı iki dosyalı kombinasyon oluşturur. Önce hatasız kod ve her bozuk çift sınanır. Gemma verilen test ve kod satırına göre sınırlı bir sözlükten yeni değer seçer. İzin verilen değerler yerine konur ve 20 kontrol yeniden çalıştırılır. Modelin serbest metni çalıştırılmaz. Başarı için tüm kontroller geçmelidir.

`--retry` başarısız konumlardaki eski değeri gizler ve benzersiz her konum için bir kez daha öneri ister. Aynı konumun önerisi farklı çiftlerde yeniden kullanılır. İlk sonuçlar `results`, yeniden sınananlar `retested` altında tutulur. Bunlar birbirinden bağımsız 100 gerçek kullanıcı hatası değildir. Aynı raporla aynı Git sürümünde devam edebilirsin. Gerekirse güvendiğin sürümün tam SHA değerini `--revision` ile belirt. Yarım kalan yanıtlar için `--batch 2` kullan.

12 Aralık 2026 tarihinde `google/gemma-4-e2b` ve `659d515` kaynak sürümüyle yapılan bu kontrollü deneyde ilk geçişte 7/100 çift başarılı oldu. Model 200 yanıtın 170’inde hatalı değeri tekrarladı. İkinci geçişte, hatalı değer gizlendiğinde 20 konumdan 13’ü için doğru öneri geldi. İlk geçenler korunarak toplam 47/100 çift bütün kontrolleri geçti. 53 çift başarısız kaldı. Bu nedenle testten geçmeyen bir öneriyi projeye uygulama.

Mevcut dosyalardaki onarım görevlerinde keşif sınırına gelindiğinde ajan kısa bir `edit` işlemi için yönlendirilir. Eksik satırları görmek için `read` ve `grep` kullanılabilir. Salt okunur bir görev bu aşamada yazma moduna geçmez.

Yanıt uzunluk sınırında kesilirse, açıkça sayısal sabit düzenlemesi istenen görevler için ek bir kurtarma adımı vardır. Test koruması ve proje komutu izni açıkken en fazla üç Python dosyasında, dosya başına bir tam sayı değişikliği denenebilir. Model sadece satır konumu seçer. Kaynakta aranacak metni MODAI çıkarır ve yeni değerleri görevde verilen sayılarla sınırlar. Konumlar eşleşmezse düzenleme yapılmaz. Her hedefte değişiklik ve başarılı test gerekir.

Aşağıdaki örnek görevde ilk deneme çıktı sınırına takıldı. Kayıtlı oturum sürdürülürken Gemma iki konumu seçti. Üretilen yamayı temiz bir kopyaya uyguladığımızda test dosyası değişmeden 18/20 olan sonuç 20/20 oldu. Bu tek örnekte değerler görevde açıkça verildi. Bu ölçüm yukarıdaki 100 çiftlik deneyden ayrıdır.

Ajanın dosyaları kendisi okuyup yama üretmesini sınamak için ayrı bir örnek Git projesi oluştur. Hedef klasör yeni olmalı.

```bash
LAB="$(mktemp -d)/task"
.venv/bin/python scripts/benchmark_repo.py --fixture "$LAB"
cd "$LAB"
modai --low-memory --dynamic-context --mode solo --num-ctx 4096 \
  --model lmstudio:google/gemma-4-e2b --model-timeout 720 --model-max-output 512 \
  --allow-write --isolate --protect-tests \
  "Fix modai/core/budget.py and modai/core/reliability.py. The repair phase must target 1024 tokens. Each successful observation should add 10 points. Edit only the two constants, then verify. Do not change tests."
```

### Küçük modellerle hatayı kanıtlama ve kesilen işleri sürdürme

Örnek senaryoda `billing.py` içindeki `total(items)` iki kalemi doğru topluyor. Üçüncü kalem bir indirim olduğunda onu atlıyor. Var olan testler yalnızca iki kalem gönderdiği için hata gözden kaçıyor.

#### Karşı örnek üreten ajan ve otomatik kabul testleri

Güvendiğin temiz bir Git projesinde LM Studio sunucusunu aç. Makinede başka bir model çalışmıyorsa aşağıdaki komut Gemma'yı tek örnek olarak yükler.

```bash
modai --mode solo --model lmstudio:google/gemma-4-e2b \
  --low-memory --num-ctx 4096 --model-max-output 512 --model-timeout 720 \
  --isolate --allow-write --acceptance billing.py:total --oracle sum \
  --counterexamples "billing.py içindeki total fonksiyonu bütün kalemleri toplamalı. Testleri değiştirme."
```

1. MODAI seçtiğin kurala göre altı sınır örneği hazırlar. `--counterexamples` ayrı, araçsız bir yerel model çağrısıyla ek girdi ister. Modelin önerdiği sayı dizisinin biçimi denetlenir. Beklenen değeri yerel kural hesaplar.
2. Kod değişmeden önce örnekler çalışır. Koşu klasöründe `acceptance.json` saklanır. Başlangıçtaki FAIL onarılacak davranışı gösterir. Örneğin `[1, 2, 3, 4]` için sonuç 3 ise beklenen 10 değeri yazıcıya iletilir.
3. Sabit örnekler sonraki doğrulamalarda, görevi sürdürürken ve alternatif yamalar temiz kopyada sınanırken tekrar kullanılır. Yeni geçerli girdi üretilemezse işlem durur. `modai --resume RUN_ID` ile yeniden dene.
4. `modai --inspect-run RUN_ID` içindeki `initial_acceptance` ve son `verification.checks` sonuçlarını karşılaştır. `source` alanı görev örneği için `task`, yerel sınır örneği için `boundary`, model girdisi için `agent` olur.

| Kural | Beklenen Python davranışı |
| --- | --- |
| `sum` | Tek tam sayı listesinin toplamı |
| `gap` | İki tam sayı arasındaki mutlak fark |
| `sorted` | Artan sırada yeni liste |
| `reverse` | Ters sırada yeni liste |
| `unique` | İlk görülme sırasını koruyarak tekrarları kaldırma |

Daha az model çağrısı için `--counterexamples` seçeneğini çıkar. Kendi iş kuralın için `--oracle` yerine ayrı satırlarda açık girdi ve sonuçlar da verebilirsin.

```bash
modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 4096 \
  --isolate --allow-write --acceptance fees.py:fee \
  "fees.py içindeki ücret hesabını düzelt.
fee(0) == 0
fee(120) == 12"
```

Bu sürüm, dosyadan doğrudan içe aktarılabilen senkron Python fonksiyonlarını destekler. Açık örneklerde sabit sayılar (tam sayı), metin, mantıksal değer, None ve kısa listeler kullanılabilir. Projenin kendi kodu ayrı bir Python sürecinde 12 saniye zaman aşımıyla çalışır. Bu işlem işletim sistemi seviyesinde yalıtım sağlamaz. Güvenmediğin proje kodunu çalıştırma. Kabul örnekleri ek kontroldür, bütün olası girdileri kapsamaz.

#### Bellek güvenilirliği ve tekrarlayan hata bağlantıları

```bash
modai --trust-memory "billing.py"
modai --causes "billing.py"
modai --knowledge "billing.py"
```

Uzun bellek açıkken süit sonuçları, düzenlenen dosyaların içerik özetleri ve görevle ilişkilendirilen karar sürümleri kaydedilir. `--trust-memory` güncel kararları ve son 500 hata kaydından gelen ilgili onarımları sıralar. Güncel sürüm veya doğrulanabilen içerik eşleşmesi 35 puan, başarılı gözlem başına 10 puan (en çok 40), son doğrulamanın güncelliği en çok 25 puan getirir. Güncellik her hafta bir puan azalır. Puan sıralama içindir. Bir testin geçmesi, ilgili kararın doğruluğunu tek başına kanıtlamaz.

İçeriği değişmiş dosyanın eski onarımı en fazla 20 puan alır ve yapılandırılmış çözüm ipuçlarından çıkarılır. Ayrı kopyada çalışılmışsa yama uygulanana kadar özgün dosya farklı görünebilir. `valid: null` eski kayıt veya içerik özeti bütçesi nedeniyle eşleşmenin doğrulanamadığını belirtir. Ham oturum alıntıları yine geçmiş bilgiler içerebilir.

`--causes` benzer hata iletilerini gruplar. Koşu kimlikleri, dosyalar, geçmişte testten geçen onarımlar ve ortak kod bağımlılıkları üzerinden incelemeye nereden başlayacağını gösterir. Ortak bağımlılık yalnızca bir ipucudur. Gerçek nedeni yeniden üreterek doğrula.

#### Anlamsal kod haritası ve farklı çözüm arama

```bash
modai --code-map "tutar hesapla"
modai --semantic --code-map "calculate the shopping basket amount"
```

İlk komut isimler, açıklamalar, kısa kod parçaları ve Türkçe/İngilizce kavramlarla arama yapar. İkincisi LM Studio'daki Nomic modelini kullanarak en fazla 32 adayı anlam benzerliğine göre yeniden sıralar. Model kullanılamazsa yerel sözcük araması sürer. Sonuçta dosya, satır, sembol ve arama yöntemi görünür. Tarama Python, JS ve TS ailesiyle ve proje grafiğinin sınırlarıyla kısıtlıdır.

`--alternatives 2` veya `--alternatives 3` önceki adayların kullandığı yapıları sonraki yazıcıya bildirir. Python için yorum, biçim ve belge dizgesi farkları ayıklanarak sözdizimi ağacı karşılaştırılır. Diğer dosyalar bayt düzeyinde karşılaştırılır. Farklı yamalar aynı yapıyı tekrar ederse süre elverdiğince en çok bir ek deneme yapılır. Tıpatıp aynı iki yama ve düşük bellek modu ek deneme başlatmaz. Bu yüzden iki aday isteği üç çalıştırma gerektirebilir. `comparison.json` içinde `distinct_structures` ve varsa `duplicate_of` alanlarına bak. Farklı kod yapıları aynı algoritmayı kullanabilir.

#### Kalıcı görev kuyruğu

```bash
modai --enqueue --acceptance billing.py:total --oracle sum "billing.py toplam hesabını düzelt."
modai --enqueue --independent-review "receipt.py biçimlendirme hatasını düzelt."
modai --queue
modai --queue-run 1 --allow-write --low-memory --num-ctx 4096 \
  --model lmstudio:google/gemma-4-e2b --model-timeout 720
```

Görevler proje ve gizlilik profiline göre `~/.modai/projects/` altında saklanır. `--enqueue` model yüklemez. Kabul ve inceleme ayarlarını ekleme sırasında, model ve kaynak ayarlarını çalıştırma sırasında belirt. Görev metni diskte açık yazı olarak tutulur. Gizli bilgi ekleme.

Kuyruk tek bir ön plan çalışanıyla sırayla ilerler. Her görev kendi Git kopyasını ve yamasını üretir. Önceki yama sonraki göreve otomatik uygulanmaz. Birbirine bağlı işler için önce ilk yamayı incele, uygulayıp kaydet ve sonra yeni görevi ekle. Bilgisayar yeniden başlarsa aynı `--queue-run` komutunu çalıştır. Kayıtlı koşu varsa aynı kimlikle sürdürülür. Yazma yetkisi yeniden açıkça verilir. Sistem kendiliğinden başlamaz. Duraklama, doğrulama hatası veya değişmiş HEAD kuyruğu durdurur. `modai --queue-skip GÖREV_KİMLİĞİ` bir işi dosyalarını silmeden atlar.

Etkileşimli ekranda `/queue`, `/trust-memory`, `/causes` ve `/code-map` ile sonuçları görüntüleyebilirsin.

#### Gerçek modelle kademeli kodlama deneyi

MODAI kaynak deposunda LM Studio ve `lms` ile çalıştır.

```bash
.venv/bin/python scripts/benchmark_live.py --tasks 10 --report /tmp/modai-expressions.json
.venv/bin/python scripts/benchmark_live.py --tasks 100 --report /tmp/modai-expressions.json
```

10, 25, 50 ve 100 görev eşiklerinde birikimli sonuç alınır. Aynı rapor dosyasıyla son kaydedilen gruptan sürer. Tek bir Gemma 4 E2B örneği 4.096 bağlamla en fazla on küçük Python ifade görevini bir çağrıda yanıtlar. Her ifade altı farklı girdiyle, izin verilen işlemleri yorumlayan sınırlı bir değerlendiricide sınanır. Üretilen metin Python kodu olarak çalıştırılmaz. Bu deney kod üretme doğruluğunu ve yanıt sürelerini ölçer. Tam depo onarımını ölçmek için ayrıca gerçek proje testlerini ve izole yama akışını kullan.

### Kararları izleyerek hata düzeltme

Bir hesaplama kuralı değiştiğinde hangi dosyaları ve testleri incelemek gerekir? Aşağıdaki örnekte `test_billing.py`, `billing.py` dosyasını içe aktarıyor. Örnek komutları kendi projenin dosya adlarına uyarla.

#### 1. Karar bağımlılık grafiği

```bash
modai --decision currency "Parayı tam sayı kuruş olarak sakla."
modai --decision cart "İndirimleri negatif tutar olarak toplama kat." \
  --affects billing.py --depends-on currency
modai --impact currency
```

`currency → cart → billing.py → test_billing.py` zincirini incele. Güncellemek için aynı anahtarla tekrar `--decision` çalıştır. Belirtmediğin dosya ve üst karar bağlantıları korunur. Birden fazla yol veya üst karar için ilgili seçeneği tekrarla. Döngüsel bağlantılar reddedilir. `--impact` son beş eski sürümü, alt kararları, dosyaları ve olası testleri gösterir. `limited` alanı tarama sınırlarını bildirir. Python ile JS/TS içe aktarımları statik olarak çözümlenir. Dinamik bağlantılar eksik kalabilir.

Uzun bellek açıkken görevde geçen dosyaların içe aktardığı modüllere bağlı kararlar ve bunların üst kararları da aranır. Kodlayıcının kısa bellek bölümüne ilk üç eşleşme eklenir.

#### 2. Bağımsız doğrulama ajanı

Aşağıdaki düşük bellek ayarlarıyla güvenilir bir Git projesinde tek bir hatayla başla. LM Studio sunucusunu aç ve diğer modelleri boşalt. `--isolate` için temiz bir Git deposunun kökünde olmalısın.

```bash
modai --model lmstudio:google/gemma-4-e2b --mode solo --low-memory \
  --num-ctx 6144 --model-max-output 512 --model-timeout 720 \
  --isolate --protect-tests --independent-review --auto-rollback \
  --autonomous --cycles 1 --max-hours 1 --allow-write \
  "billing.py içindeki total fonksiyonunu düzelt. İki kalemden sonraki indirimler de toplama katılmalı. Testleri değiştirme ve doğrula."
```

Proje kontrolleri geçince aynı yerel model ayrı bir konuşmada görevi, ilgili kararları, değişen dosyaları ve kontrol sonuçlarını inceler. Bağımlılık grafiğinde bulunan en fazla iki ilgili testten ilk 1.200 baytı da bağlam elverdiğince görür. Böylece örnek girdileri ve beklenen sonuçları kontrol edebilir. Yazıcının konuşmasını veya başarı iddiasını görmez. Araç kullanamaz. İkinci bir model yüklemez. Aynı model iki aşamada da benzer hatalar yapabilir. Bu nedenle kabul testleri önemlidir.

Olumsuz, eksik veya okunamayan inceleme sonucu yama teslimini durdurur. İncelemeye sığmayan değişiklikleri daha küçük görevlere böl. İnceleme için değişen metin dosyalarının tamamı gönderilir. Toplam sınır bağlama göre en çok 10.000 bayttır. Kontrol sonuçlarını `modai --inspect-run RUN_ID` ile incele. Geri alma çalıştıysa sonuçlar `rollback.failed_checks` alanındadır.

#### 3. Otomatik bellek birleştirme

```bash
modai --remember-module billing.py "rounding=half_even"
modai --distill
```

Uzun bellek yeni bir görev hazırlarken tekrarları birleştirir, adlandırılmış kararların en güncel sürümünü seçer ve tekrarlanan başarılı onarımların sayısını çıkarır. Aynı kapsamda `alan=değer` veya `alan: değer` biçimindeki farklı değerler `conflicts` altında tutulur ve normal modül/mimari ipuçlarından çıkarılır. Serbest metinde her çelişkiyi algılayamaz. Ham kayıtlar silinmez. Sık değişen kurallar için sürümlü `--decision` kullan. Etkileşimli komutlar `/impact ANAHTAR` ve `/distill` ile aynı görünümleri açar.

#### 4. Dinamik bağlam bütçesi

`--low-memory` veya `--adaptive-resources` ile inceleme sırasında geçmişe ve araç çıktılarına daha fazla yer açılır. Uygulama sırasında üretim payı artabilir. Onarım sırasında geçerli hatalar önceliklidir. Kullanıcının yanıt sınırı korunur. `modai --live` görünümünde `output`, `history` ve `tool` alanları ilgili tur için hedeflenen token bütçelerini gösterir. Karakterlerden hesaplanan değerler yaklaşıktır.

#### 5. Test bütünlüğü koruması

`--protect-tests` başlangıçta tanınan testlerin ve yaygın proje yapılandırmalarının SHA-256 özetini alır. Ajanın dosya araçları bu dosyaları değiştiremez. Kontrollerden önce ve sonra, ayrıca bağımsız incelemenin ardından bütünlük yeniden denetlenir. Koruma mevcut dosyalarla sınırlıdır. Yeni testler eklenebilir. Özel test düzenlerini ve dış süreçlerin tüm etkilerini kapsamaz. Test betikleri makinenin izinleriyle çalıştığı için yalnızca güvendiğin projelerde kullan.

#### 6. İki veya üç çözümü karşılaştırma

```bash
modai --model lmstudio:google/gemma-4-e2b --low-memory --mode solo \
  --num-ctx 6144 --model-timeout 720 --alternatives 2 --allow-write \
  "billing.py içindeki indirim hesaplamasını düzelt. Mevcut API aynı kalsın."
```

Adaylar aynı temiz Git sürümünden ayrı kopyalarda sırayla üretilir. Her aday farklı bir yaklaşım önerisi alır. Aynı çözüm birden çok kez çıkabilir. Test koruması ve dosya izolasyonu otomatik açılır. Geçerli bir proje testi, kabul testi veya tarayıcı kontrolü bulunmalıdır. Başarılı her yama başka bir temiz kopyaya uygulanır ve kontroller tekrarlanır. Geçenler arasında değişen satır sayısı, dosya sayısı ve yama boyutu sırasıyla karşılaştırılır. Sonuçtaki `selected.patch` önerilen yamadır. Kendiliğinden uygulanmaz. Son adayın klasöründeki `comparison.json` tüm sonuçları içerir. Her aday ek zaman ve disk alanı gerektirir. İlk denemede tek çözüm tercih et.

#### 7. Uyarlanabilir kaynak yönetimi

Düşük bellek modunda bu özellik otomatik çalışır. Diğer yerel çalıştırmalarda `--adaptive-resources` ile açabilirsin. Yüklemeden önce ölçülen kullanılabilir bellek düşükse bağlam hedefi düşürülür. Turlar arasında bellek, etkin takas, bağlam doluluğu ve son yanıt süresi izlenir. 90 saniyeyi aşan yanıtın ardından sonraki üretim bütçesi en çok 1.024 tokendir. Otomatik ayar, açık bir modeli tur ortasında yeniden yüklemez. Sistem ölçümleri yoksa sabit sınırlardan yararlanır. Uzun işlerde önce `modai --live`, kesintiden sonra `modai --inspect-run RUN_ID` kullan.

#### 8. Uzun proje dayanıklılık deneyi

MODAI kaynak deposunda çalıştır:

```bash
.venv/bin/python scripts/benchmark_continuity.py --tasks 1000
```

Bu tekrar üretilebilir deney, geçici bir projede 1–1.000 görev yürütür. Her 25 görevde bir üst karar yenilenir. Güncel kararın gelişi, yinelenen hatanın engellenmesi, gerçek dosya düzenlemeleri, korunan başlangıç dosyası ve ilk kaydın arşivden geri gelmesi ölçülür. Model yanıtları betikle üretilir. Bellek ölçümü yalnızca Python sürecine aittir. Gerçek model başarısını değerlendirmek için yukarıdaki Gemma görevini ve kendi proje testlerini kullan.

### Az bellekle güvenilir çalışma

- `--low-memory` LM Studio için dinamik yüklemeyi ve uzun belleği açar, uygulamanın internet araştırmasını ve bulut kullanımını kapatır. Bir yanıta en fazla 2.048 token ayrılır. Proje betiklerinin ağ erişimi işletim sistemi düzeyinde engellenmez.
- `--dynamic-load` tek başına da kullanılabilir. Yerel LM Studio sunucusu, varsayılan 1234 portu ve terminalde çalışan `lms` komutu gerekir. Model önceden indirilmiş olmalıdır. Tüm seçili modeller LM Studio kimliği kullanmalıdır. Ollama için `--low-memory` tek başına yeterli.
- MODAI kendi yüklediği modele benzersiz kimlik ve bir işlem yuvası verir. Model değişirken ve görev biterken kendi örneğini boşaltır. Dışarıdan yüklenen aynı modeli mevcut ayarlarıyla kullanabilir. Başka bir model açıksa onu kapatmadan duraklar. Model geçişi için LM Studio'da gereksiz modelleri önceden boşalt.
- `--auto-rollback` açıkken ajan, yazma, ekleme ve düzenleme araçlarıyla değiştirdiği dosyaların önceki baytlarını saklar. Proje testi veya tarayıcı denetimi geçtiğinde yeni kontrol noktası oluşur. Son doğrulama başarısız olur ve görev müdahale gerektirirse henüz doğrulanmamış değişiklikler geri alınır. İlk başarılı kontrolden önce başlangıç durumu kullanılır. Dışarıdan değişmiş bir dosya algılanırsa geri alma durur. Duraklatma sırasında dosyalar korunur.
- Geri alma dosya başına atomiktir. Testlerin, kabuk komutlarının veya diğer süreçlerin yazdıkları ve yeni klasörler kapsam dışındadır. Önceden var olan 8 MB üzerindeki dosyalar bu modda değiştirilmez. Uzun çalışmalarda ayrıca Git kontrol noktaları oluştur.

### Sorun giderme

| Belirti | İlk adım |
| --- | --- |
| Model görünmüyor | `modai --list-models` ve `lms ps` ile sunucuyu ve tam kimliği kontrol et. `modai doctor` ile yanıt ve araç desteğini dene. |
| İlk yanıt çok yavaş | LM Studio'da model durumunu ve `modai --live` ekranını kontrol et. Yanıt süresi aşılırsa `modai --model-timeout 600 --resume RUN_ID` ile sürdür. |
| Yükleme sırasında motor kapanıyor veya mimari tanınmıyor | LM Studio çalışma zamanı ile model biçiminin uyumluluğunu kontrol et. Çalıştığı doğrulanmış bir modele geçmek için `modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 6144 --resume RUN_ID` kullan. |
| Bellek baskısı veya takas nedeniyle durakladı | Diğer ağır uygulamaları ve kullanmadığın modelleri kapat. `modai --low-memory --num-ctx 6144 --resume RUN_ID` ile aynı görevi sürdür. Baskı sürerse daha küçük model seç. |
| Bağlam doluyor | `modai --compact RUN_ID` komutunu duraklatılmış bir görev için çalıştır. Ardından `modai --long-memory --resume RUN_ID` kullan. Dosya ve işlev adlarını belirterek işi küçük adımlara böl. |
| Test çalışmadı | `modai --inspect-run RUN_ID` içindeki kontrolleri incele. Orkestrada proje komutlarına yalnızca betikleri inceledikten sonra `--trust-project-commands` ile izin ver. |
| Geri alma durdu | Dosya farkını `git diff` ile incele. `rollback` kaydındaki dosya ve hata bilgilerini kontrol et. Dışarıdan yapılan değişikliği koru. |

## Why MODAI

- Local-first: project files and model prompts go to the local Ollama endpoint by default.
- Persistent: one coding conversation survives read → edit → test → repair cycles.
- Productive: `auto` routes normal code, bug, test, and website work directly to one coder.
- Exact: a first-class atomic `edit` tool rejects missing, ambiguous, or overlapping replacements before touching disk.
- Verifiable: project-aware tests and a real Playwright browser gate run outside the model.
- Resumable: messages, tool calls, usage, events, and verification reports are appended to `session.jsonl`.
- Controllable: steering, follow-up, abort, manual compaction, read-only mode, and explicit orchestra mode.
- Cost-safe: local tokens are metered for visibility but never limited. A budget applies only to an explicitly enabled paid cloud provider.

## Quick start on macOS

For the [downloadable release](#install-modai-on-macos), use the instructions above. The developer setup below uses macOS, Python 3.10+, Ollama, and about 8 GB of free disk for the recommended M1 Pro model. For an LM Studio installation, use `./setup.sh --lmstudio` to skip Ollama setup and model downloads.

```bash
git clone https://github.com/WeAreTheArtMakers/modAI-local.git
cd modAI-local
./setup.sh
```

The installer creates the virtual environment, installs Chromium for visual tests, prepares the local model, and installs the `modai` command. Open any project directory and run:

```bash
cd /path/to/your/project
modai
```

Or start immediately with one prompt:

```bash
modai "Fix the failing tests, implement the smallest correct change, and verify it"
```

The current directory is the workspace unless `--workspace` is supplied. MODAI never needs to copy the project into its own repository.

## Use an LM Studio model

Start the local server in LM Studio and load your coding model. In any project directory, open `modai` and choose **Model ve parametreler** (Model and parameters). The picker shows the provider, whether an LM Studio model is loaded or downloaded, and the context length of each loaded instance. Use **Seçili modeli varsayılan yap** (Save selected model as default) to reuse the selection next time.

```bash
modai --list-models
modai --model 'lmstudio:YOUR_INSTANCE_ID' doctor
modai --model 'lmstudio:YOUR_INSTANCE_ID' --mode solo "Fix the failing test and verify the change"
```

Copy the full `lmstudio:…` identifier from the list. An instance can have a custom identifier. In the command screen, `/models` lists the same choices and `/model lmstudio:YOUR_INSTANCE_ID` switches the session. A downloaded model needs loading in LM Studio or just-in-time loading enabled on its server. Embedding models are excluded from the picker.

MODAI uses the local model catalog at `/api/v1/models` and chat at `/v1/chat/completions`. The default server is `http://127.0.0.1:1234`. To use a different loopback port, set `MODAI_LMSTUDIO_HOST` or `lmstudio_host` in config.json. For authenticated servers, set `LM_API_TOKEN` in the environment. Reasoning mode, load context and idle unloading are controlled by LM Studio. The coding harness caps its configured context at the reported size of a loaded instance. [LM Studio model catalog](https://lmstudio.ai/docs/developer/rest/list) · [Chat completions](https://lmstudio.ai/docs/developer/openai-compat/chat-completions)

## Yerel modelleri aynı kodlama görevinde karşılaştırma

Depo kökünde aşağıdaki komutu çalıştır. Model adlarını `modai --list-models` çıktısından al. Aynı komutta Ollama ve LM Studio kimlikleri kullanılabilir.

```bash
.venv/bin/python scripts/benchmark_models.py --python-repair \
  --model 'lmstudio:MODEL_A' --model 'lmstudio:MODEL_B' --repeat 3

# Gemma 4 E2B ile üç görevi sırayla çalıştır
modai --model lmstudio:google/gemma-4-e2b doctor
.venv/bin/python scripts/benchmark_models.py --scenario all --model lmstudio:google/gemma-4-e2b
```

Her deneme yeni bir geçici klasörde başlar. Tek görev için `--scenario repair`, `--scenario multi` veya `--scenario compat` kullan. Eski `--python-repair` seçeneği de ilk görevi çalıştırır.

| Görev | Bağımsız kabul ölçütü |
| --- | --- |
| Hata onarımı | Yalnızca kesişen aralıkları birleştirir, girdi listesini korur. |
| Çok dosyalı değişiklik | Fiş çıktısı toplamı ikinci modüldeki fonksiyondan alır. Kontrol, fonksiyonu farklı bir değer döndürecek şekilde değiştirerek bağlantıyı sınar. |
| Geriye uyumluluk | Yeni parametre yalnızca adıyla verilebilir. Eski çağrılar ve varsayılan sonuç korunur. |

Başarı için oturum tamamlanmalı, proje testleri ve bağımsız kontroller geçmeli, özgün test dosyası korunmalı ve kapsam dışında dosya eklenmemelidir. İnternet ve bulut kapalıdır. **Model ve parametreler** menüsünde modelin üzerine gel veya `modai --list-models` çalıştır. Her model kimliği ve görev için son grubun özeti `~/.modai/benchmarks/` altında saklanır. Başarı oranından sonraki sayılar başarılı denemelerin medyan süresi ve token tüketimidir.

Terminalde yolu gösterilen `summary.json` her model için başarı sayısını, toplam denemeyi ve başarılı denemelerin medyan süresini, ilk dosya değişikliğine kadar geçen süreyi ve yerel token kullanımını içerir. Modelleri seçerken önce kaç denemenin geçtiğine bak. Tek başarılı koşudan genel bir hız sıralaması çıkarmak için yeterli veri elde edilmez.

## Yerel ajan orkestrasyonu

Proje klasöründe `modai` yazıp **Model ve parametreler** menüsünü aç. Otomatik seçimi, yedek kodlayıcıyı ve bağımsız incelemeyi ayrı ayrı açabilirsin. **Seçili modeli varsayılan yap** bu tercihleri de yerel config.json dosyasına kaydeder. Önce tek modelle başlamak için aşağıdaki komutu kullan.

```bash
modai --model lmstudio:google/gemma-4-e2b --no-internet --allow-write "Hatalı toplam hesabını düzelt ve test et"
modai --remember "Fiyatlar kuruş cinsinden tam sayı tutulur."
modai --memory
modai --auto-model --no-internet --allow-write "pricing.py içindeki hesap hatasını düzelt"
modai --performance
```

### Kodlayıcı ve inceleme modeli

`--auto-model` görev metninden geriye uyumluluk, çok dosyalı değişiklik veya hata onarımı türünü tahmin eder. Aynı proje ve görev türünde model başına son 12 uygun sonucu kullanır. Başarılı proje testleri veya tarayıcı kontrolleri ve tamamlanma durumu birlikte değerlendirilir. Salt okunur, bulutlu, yedek modele geçmiş veya bağımsız incelemeli görevler tek model puanına katılmaz. Son karşılaştırma grubunun ağırlığı en fazla altı deneme, her proje sonucunun ağırlığı iki denemedir. Eşitlikte kanıt miktarı, ardından medyan süre kullanılır. Karşılaştırma başarısı bulunmayan bir model için en az iki proje sonucu ve en az bir başarı gerekir. Uygun başarılı ölçüm yoksa seçili modeli korur. Elle verilen `--model` önceliklidir. Ölçümler donanım veya yükleme ayarları değişince eskir. Karşılaştırmayı aynı koşullarda tekrarla.

Kalibrasyon dışındaki standart otomatik seçimde, Auto Mode kapalıyken ikinci başarılı model yedek olabilir. Elle de yedek belirleyebilirsin. Tekrarlanan boş veya hatalı araç yanıtları, geçici bağlantı denemelerinin tükenmesi ya da başarısız onarım sınırı sonrasında en fazla bir kez aynı oturumdan devam edilir. Dosyalar, izinler ve toplam token sayısı korunur. Bellek baskısında ölçülmüş daha küçük bir modele geçiş istisnası dışında, duraklatma veya proje komutu izninin eksikliği model değişimini tetiklemez. `modai --inspect-run RUN_ID` çıktısındaki `model_plan` alanında seçim ve geçiş nedeni görünür.

```bash
# MODEL_B ve MODEL_C yerine --list-models çıktısındaki farklı kimlikleri yaz.
modai --model lmstudio:google/gemma-4-e2b --fallback-model lmstudio:MODEL_B \
  --review-model lmstudio:MODEL_C --no-internet --allow-write --trust-project-commands \
  "Hesap hatasını düzelt, mevcut API'yi koru ve test et"
```

Yazma izni verilen görevlerde `--review-model` orkestrayı etkinleştirir. İnceleme için kodlayıcılardan farklı bir model kimliği gerekir. İnceleyici yalnızca değişen dosyalardan sınırlı alıntılar ve doğrulama özeti alır. Araç kullanamaz. Engelleyici bulgu varsa kodlayıcıya bir onarım hakkı verilir ve inceleme tekrarlanır. Proje testlerini orkestrada çalıştırmak için yalnızca güvendiğin projelerde `--trust-project-commands` kullan. Modeller sırayla çağrılır. Sunucu birden fazla modeli bellekte tutabilir. 16 GB makinelerde LM Studio yükleme ve boşaltma ayarlarını kontrol et.

### Bağlam, kalite ve performans

- **Proje belleği** klasörün tam yoluna göre ayrılır. `/remember` ile eklenen son 20 karar yerel `~/.modai/projects/` dizininde tutulur. Yeni görevlerde en yeni beş karar, ana dizinler, bağımlılık adları ve son üç doğrulanmış değişikliğin dosya adları sınırlı uzunlukta kullanılır. `/memory` bu bağlamı gösterir. Kararlara gizli bilgi yazma.
- **Bağlam yönetimi** dosya listesinde görevde geçen yolları öne alır. Uzun oturumlar sıkıştırılırken asıl görev, kabul ölçütleri, son yönlendirme ve son hata korunur.
- **Python denetimi** değişen ve en fazla 512.000 bayt olan Python dosyalarında sözdizimini ve aynı kapsamda yinelenen dekoratörsüz fonksiyonları denetler. Bunlar testler geçse bile onarım gerektirir. Olası kullanılmayan importlar, ulaşılamayan satırlar ve dosya kapsamı uyarıları tek başına teslimi engellemez.
- **Görsel denetim** statik site kontrolleri geçtikten sonra mobil ve masaüstü ekran görüntülerini görsel destekli yerel modele gönderir. Aynı görüntü için sonuç tekrar kullanılır. Değişen görüntüler en fazla iki kez incelenir. Somut kusurlar onarıma döner. Görsel model veya geçerli yanıt yoksa sonuç `UNAVAILABLE` olur. Bu durumda tarayıcı testleri kendi sonuçlarını korur.
- **Performans** menüden veya `/performance` ile açılır. En yeni 250 oturum dizininde bu projeye ait tamamlanan ve dikkat gerektiren görevler taranır. Başarı için hem tamamlanma hem doğrulama gerekir. Süre görev medyanı, token sayısı yerel toplamdır. RAM bilgisi sistemin o anki ölçümüdür. Yedek ve inceleme modelleri ayrı kombinasyonlar olarak gösterilir.

## The default working loop

```text
prompt → deterministic route → persistent Code Virtuoso
       → inspect → precise edit/write → focused test
       → project verification → exact repair feedback
       → PASS or resumable needs_attention
```

There is no planner call or debate round on the normal software path. If a model rereads without changing evidence, the no-progress guard asks for a concrete smallest edit. If a response is truncated while it contains tool calls, none of those calls are executed.

## Modes

```bash
modai --mode auto "task"       # default; strongly favors the solo coder
modai --mode solo "task"       # always one persistent coding session
modai --mode orchestra "task"  # staged Adaptive Orchestra
modai --full-orchestra "task"  # legacy 4.x planner/persona engine
```

`orchestra` runs **Research → Code → Verify → Review → one optional repair → Final Verify**. Research has bounded read-only project/public-source tools; Code Virtuoso is the sole workspace writer in its existing persistent session. Verification uses current deterministic tests and browser gates without an extra model call. The independent local reviewer gets bounded excerpts of changed files and actual check results, with no tools. An invalid reviewer response gets at most one local retry; two invalid responses yield `needs_attention`, never an invented PASS. A blocking finding returns to the same coder for at most one review-driven repair cycle. `--full-orchestra` preserves the older 4.x planner/persona workflow.

The staged pipeline schedules local generations sequentially (concurrency **1**). This does not control other Ollama clients or guarantee that a model fits in memory. Research and review use the selected model by default. An explicit reviewer or fallback can trigger server-side loading of another installed model. The local reviewer requests non-streaming JSON Schema output when Ollama supports it, then validates file references and findings; unsupported formatting gets only one bounded plain-JSON fallback. `auto` still prefers `solo` for simple work.

## Coding tools

The 5.x model-facing surface is intentionally small:

| Tool | Purpose | Safety |
|---|---|---|
| `read` | Read a targeted, numbered line range | Bounded output |
| `grep` | Search project text with ripgrep | Bounded matches |
| `find` | Find paths by glob | Workspace confined |
| `ls` | Show a shallow project tree | Ignores generated/vendor trees |
| `edit` | Apply exact replacements | Unique, non-overlapping, atomic |
| `write` | Create or replace a text file | Atomic replacement |
| `bash` | Run test/build/read commands | Argument array; no shell interpolation |
| `git` | Inspect status/diff/history | Mutating subcommands rejected |
| `web_search` | Search public evidence | Network toggle and bounded results |
| `fetch_url` | Read one public source | HTTP(S), SSRF protection, bounded text |
| `delegate` | Gather independent evidence | Explicit orchestra mode; read-only and bounded |

Full command output is written under the run’s `logs/` directory. The model sees a compact result so a verbose build cannot consume the whole context window.

## Sessions and control

Every 5.x run has a `state.json` summary and an append-only `session.jsonl` transcript under `memory/runs/<RUN_ID>/`.

Adaptive Orchestra additionally writes `tasks.sqlite3` in that run directory. The database stores six stable stage IDs, dependencies, role permissions, bounded summaries, artifact hashes and verification checkpoints; it does **not** copy complete conversations. `session.jsonl` remains authoritative, and the index can be rebuilt from completed stage records after an interruption. On resume, completed research and code stages are not blindly rerun. A changed output is reverified and rereviewed; a missing output yields `needs_attention`. When an explicitly referenced local README changes its supported acceptance requirements, the coder and reviewer receive the updated checklist. Even a previously completed run rechecks the final gate against current files. Both transcript and index are private run data—protect the workspace and backups accordingly.

```bash
modai --list-runs
modai --session RUN_ID
modai --resume RUN_ID
modai --compact RUN_ID
modai --inspect-run RUN_ID    # model, changed paths, usage and latest verification checks
```

Inside the command screen:

```text
/ask QUESTION            ask the local model; no files or tools
/web QUESTION            search the web; cited answer with checked numbers
/task TASK               run the request as a task even if it reads as a question
/forget                  clear the conversation memory
/keep [on|off]           remember this folder's conversation across sessions; owner-only file
/selftest [all]          test MODAI on this computer; all: test and rank every installed model
/unload [MODEL]          unload models and free memory; the conversation stays
/model [MODEL]           switch model (picker without MODEL); offers to unload the previous one
/undo [RUN_ID]           restore the files a run wrote; refuses if you edited them since
/network                 connections MODAI opened beyond this computer
/settings                arrow-key status and settings; Esc goes back
/connect                 check the LM Studio server or start it on 127.0.0.1
/new TASK                start a new persistent coding session
/session [RUN_ID]        show status, usage, files, and latest gates
/resume [RUN_ID]         continue the same conversation and repository state
/compact [RUN_ID]        preserve objective/recent tool pairs in a smaller context
/runs                    list recent sessions
```

The internal session API also supports FIFO `steer(...)`, FIFO `follow_up(...)`, and `abort()` controls. They are consumed only at safe model-turn boundaries—never halfway through a filesystem mutation.

## Command reference

### Task and workspace

```bash
modai "TASK"
modai --workspace /absolute/project/path "TASK"
modai --read-only "Review this repository and report defects"
modai --allow-write --resume RUN_ID
```

### Model and context

```bash
modai --list-models
modai --recommend-model
modai --model qwen3.5:9b "TASK"
modai --num-ctx 8192 "TASK"
modai --num-ctx 16384 "TASK"
```

On a 16 GB machine, start with a small model and one inference slot. Try 6,144 or 8,192 tokens with local history search. Increase context only after checking available memory and running the same verification task.

### Harness and repair

```bash
modai --mode auto "TASK"
modai --mode solo "TASK"
modai --mode orchestra "TASK"
modai --mode orchestra --resource-profile fast "TASK"
modai --mode orchestra --resource-profile balanced --num-ctx 16384 "TASK"
modai --mode orchestra --resource-profile extended "TASK"
modai --mode orchestra --trust-project-commands "TASK"
modai --repair-rounds 4 "TASK"
modai --invalid-tool-limit 2 "TASK"   # stop after repeated malformed mutation calls (1-5)
modai --max-tool-rounds 12 "TASK"       # legacy compatibility setting
modai --max-hours 24 "TASK"             # legacy engine active-time guard
```

Run these commands **inside your real project directory**, or add `--workspace "$PWD"` there. Paths such as `/path/to/project` in examples are placeholders, not directories MODAI creates for you. An explicit `--workspace` must already exist; an invalid path produces a short error without a Python traceback.

Malformed native tool arguments receive a bounded schema diagnostic; repeated invalid file mutations stop with `NEEDS_ATTENTION` and preserve the checkpoint. A noninteractive failed run exits nonzero. Model-written claims of success never override deterministic artifact and quality gates.

Adaptive Orchestra defaults to `balanced`: context stays at 8192 unless measured memory headroom supports the requested 16384. `fast` caps at 8192. `extended` may allow up to 32768 only with at least 24 GB total memory and measured headroom; it will **not** activate a larger context on an M1 Pro 16 GB. These are conservative context targets, not measured KV-cache allocations. When telemetry is unavailable MODAI stays at 8192. On macOS it pauses before a new model call below 12% reported free memory, or below 25% with at least 64 recent swap-out pages per second. Allocated swap alone is reported but does not trigger a pause. The TUI orchestration profile also exposes these settings.

In staged mode, discovered project test/build scripts are **not** run by default; that is a truthful failed verification gate, not a skipped PASS. Review scripts in a trusted workspace before enabling `--trust-project-commands` or `MODAI_TRUST_PROJECT_COMMANDS=true`. This permission flag is not OS isolation: use a separate account/container for untrusted code. SOLO/AUTO keep their pre-5.3 project-command behavior for compatibility.

### Network and cloud

```bash
modai --no-internet "TASK"
modai --allow-cloud "Public research task"
```

Cloud is off by default. Configure OpenAI, Anthropic, Google, or Groq interactively with `/cloud setup`, then opt in per task with `--allow-cloud` or `/hybrid TASK`. In orchestra mode, only the bounded read-only research delegate can use that cloud runtime; the coder and reviewer remain local. Internet must also be enabled. Cloud research receives the original user task and public-web-only tools, not project-file excerpts. Only opt in when that original task is safe to send. Groq uses its OpenAI-compatible chat-completions API; set `GROQ_API_KEY` in the environment or use the macOS Keychain setup. No provider is a paid fallback for a local failure. Prompts containing obvious secrets disable cloud routing. The cloud token budget is a paid-provider cost guard only:

```bash
modai --cloud-token-budget 1000000 --allow-cloud "TASK"
```

Local Ollama usage has no token ceiling. When a cloud budget is reached, MODAI asks whether to add more tokens or pause; it does not pretend the unfinished task completed.

Privacy profiles: `MODAI_PRIVACY_PROFILE=guarded` is the default and blocks common credential files (including `.env`, private keys, and cloud credential folders) in model-facing file tools. `strict` blocks additional hidden and secret-named paths. `legacy` is an explicit compatibility override. Direct user-controlled file operations are distinct from model tool calls. Auxiliary command logs are scrubbed and run/session files are private (`0700` directories, `0600` files on POSIX); canonical session transcripts retain content so resume works. Keep run directories private and encrypted at rest if necessary.

These controls are **not an OS sandbox**: model-initiated project scripts/tests may still read files or environment variables under your user account. Use a separate OS account/container and a sanitized workspace for untrusted repositories. A user prompt can itself contain private context; check that all content in scope can be shared before enabling cloud access. Cloud delegates get the original task rather than model-authored file excerpts, and their tools are restricted to public web research. The [explicit cloud writer](#use-an-api-model-as-the-writer) has a broader data scope and requires separate consent.

The new `ToolGateway` is a deny-by-default capability/approval boundary for future MCP adapters and has a mocked read-only test. It does **not** start external servers, implement MCP transport, or grant third-party account mutations in this release.

Optional `cloud_billing_tier` (`unknown`, `free`, `paid`) records your account classification; it is not inferred from provider name. `cloud_input_usd_per_million` and `cloud_output_usd_per_million` are separate user-supplied rates. Without both, estimated USD cost is **unknown**, never zero. `cloud_usd_limit` requires both prices; the current guard pauses after the recorded request reaches the limit, so one in-flight request can exceed it. Token budgets remain the primary bound. Rate limits are surfaced with a safe error category and `Retry-After` when available; MODAI does not automatically retry paid requests.

### Interface and diagnostics

```bash
modai --language tr
modai --language en
modai --verbose "TASK"
modai --no-color
modai --version
```

## Command-screen reference

```text
/help                    command help
/menu                    return to the arrow-key home screen
/model MODEL             select the local model
/workspace PATH          select the project directory
/internet on|off         toggle research network tools
/profile fast|balanced|deep|marathon
/set num_ctx 16384
/set temperature 0.2
/set repair_rounds 4
/set cloud_token_budget 1000000
/cloud setup|off
/hybrid TASK
/language tr|en
/agents                  show the legacy specialist catalog
/clear
/exit
```

Profiles mainly affect the legacy orchestra. The 5.x harness deliberately avoids manufacturing more work for a simple task.

## Quality gates

When a build task explicitly references a permitted local README.md, MODAI extracts a bounded acceptance checklist with the source of each supported requirement. For static pages, the separate requirement_coverage gate checks rendered DOM and mobile/desktop behavior: semantic landmarks, usable navigation targets, requested card count/layout, reachable CTA, embedded CSS, external asset restrictions and responsive overflow. A page that merely loads in Chromium cannot satisfy missing user-requested features. The checklist is task evidence, never executable README policy; unrelated minimal HTML tasks keep their existing gates. Visual design is reported as UNAVAILABLE unless a capable independent vision review actually runs. That status does not certify premium aesthetics or turn concrete requirement failures into PASS. For a human aesthetic check, inspect the optional mobile/landscape/tablet/desktop screenshots under the workspace's .modai/browser directory.

### 5.2 focused phases, direct verification and visual calibration

The persistent coder now has separately tested model recovery, bootstrap, tool-selection,
skill and verification phases. Empty static projects get a smaller initial tool surface
and a compact first-artifact target; existing repositories retain normal editing access.
First-artifact latency is recorded by model rather than hidden behind an agent count.

Project checks are derived directly from actual files: Python tests, Node package scripts
and package-manager lockfiles, Go modules and Rust manifests. A JS `tests/` directory
does not trigger pytest. The `verify` tool runs those checks directly and returns compact
repair evidence. Static-browser gates exercise anchor clicks and hidden navigation;
production landing tasks also check measurable solid-background text contrast.

```bash
# Real local coding benchmark (isolated temporary workspace)
.venv/bin/python tests/benchmark_local.py --model studiobrn/modHacker:latest --no-visual-review
# Deterministic visual examples + broken negative control, no model/network
.venv/bin/python scripts/benchmark_visual.py
# Inspect your own rendered page; report + four screenshots
.venv/bin/python scripts/benchmark_visual.py --workspace /path/to/site
# Compare installed local models, sequentially (no extra model memory pressure)
.venv/bin/python scripts/benchmark_models.py --model MODEL_A --model MODEL_B --repeat 3
```

Calibration distinguishes objective issues from subjective design. Gradients, images,
transparent text and unsupported color spaces may be unmeasured; a clean heuristic result
is not a full WCAG or premium-design certification. See [reviewed skill sources](docs/SKILL_SOURCES.md)
and [phase architecture](docs/HARNESS_ARCHITECTURE.md).

### Reliability and domain skills

The Code Virtuoso now loads up to two domain skills for obvious tasks without a planning request. A landing page uses `landing-page-design` and `frontend-engineering` in the same SOLO session. Nine curated skills cover frontend, Python, debugging, web research, Web3, finance, accessibility and security. See [Skills guide](docs/SKILLS.md).

```bash
modai doctor
modai --model studiobrn/modHacker:latest doctor
modai --skills
modai --skill repo-debugging "Fix the current failing test"
modai --trust-project-skills "Build this project"
```

`doctor` performs real streaming and native tool smoke tests; it does not merely check installed packages. It distinguishes runtime failures from harness failures and prints the actual Python environment. Explicit top-level `think=False` is preserved. Local templates that require a single initial system message receive normalized project/skill instructions.

The production CLI accepts a complete model write up to 16,000 characters. The low-level registry retains a configurable 4,000-character compatibility mode for staged workflows. An error or non-zero command exit is never displayed as successful execution. Actual changed files, tool paths/commands, failure details and visible generation progress are shown in the terminal; `d` toggles details without printing into the spinner line.

Timeout retries preserve the session and files. Empty visible responses get one reduced-context retry, and bounded truncated-write recovery remains available. Technical PASS never replaces the user's requested implementation. Resume preserves cumulative token counts and verification sequence. Cloud delegates cannot read local files or test logs.

Update an existing checkout without recreating your selected model:

```bash
git pull --ff-only
.venv/bin/python -m pip install -r requirements.txt
modai --version
modai doctor
```

The installed command points at `run.sh`, which selects its own virtual environment. A full `./setup.sh` is needed for a fresh installation; routine source updates do not require downloading/rebuilding the model.

Current measured local performance and known limitations are recorded in [Harness audit](docs/HARNESS_AUDIT.md). These are measured examples, not speed or design-quality guarantees.

MODAI extracts an artifact contract from explicit filenames in the prompt. A task naming `index.html`, `styles.css`, and `app.js` cannot complete while one is missing or empty.

For static sites it also runs:

- local asset reference checks;
- HTML structure, viewport, duplicate IDs, image `alt`, CSS brace, and JavaScript syntax checks;
- Playwright Chromium at mobile, landscape, tablet, and desktop sizes;
- horizontal overflow, visible content, broken anchors/local navigation, console errors, runtime exceptions, and menu-toggle checks;
- screenshots under the target site’s `.modai/browser/` directory.

For detected Python and Node projects, SOLO/AUTO run available pytest and package scripts (`test`, `lint`, `build`) with bounded logs. In Adaptive Orchestra these scripts require `--trust-project-commands` after inspection; otherwise verification reports an explicit failure. A failed gate is injected back into the same coding conversation as exact current evidence.

## Privacy and permissions

- The default endpoint is `127.0.0.1`; remote Ollama hosts are rejected by configuration validation.
- Paths are resolved inside the selected workspace.
- Shell strings are not evaluated. `bash` receives an argument array.
- Destructive commands and mutating Git operations are denied.
- Read-only sessions do not advertise `write` or `edit` schemas.
- Product, UX, project, operations, growth, and integrator roles are read-only in legacy mode; the coder is the default mutator.
- Paid cloud access requires provider setup and explicit per-task consent.

Review changes before committing them. MODAI intentionally does not commit or push the target project for the model.

## Configuration

`config.example.json` documents all supported values. Harness-focused defaults:

```json
{
  "model": "mod-agent:latest",
  "workspace": ".",
  "context_size": 8192,
  "temperature": 0.25,
  "harness_mode": "auto",
  "orchestra_resource_profile": "balanced",
  "trust_project_commands": false,
  "harness_max_turns": 80,
  "compaction_reserve_tokens": 2048,
  "repair_rounds": 4,
  "cloud_enabled": false,
  "max_total_tokens": 500000
}
```

Older keys remain readable. `max_total_tokens` is retained as the storage/CLI compatibility name for the **cloud-only** budget. See [Migration from Orchestrator](docs/MIGRATION_FROM_ORCHESTRATOR.md).

## Development and verification

```bash
./setup.sh
.venv/bin/python -m pytest -q
```

The deterministic suite uses a scripted fake runtime and covers the persistent loop, native tools, atomic edits, truncated responses, no-progress recovery, resume, compaction, queues, permissions, routing, latest validation evidence, a real landing-page browser E2E fixture, a repair fixture, and legacy orchestra regression. Version 5.3 adds staged-orchestra, one-writer, read-only review, JSONL index recovery, scheduler pressure/FIFO, mocked gateway and Chromium fixture tests. A short real-model smoke proves local Ollama transport and scheduling only; it is not a guarantee that every model/task will finish on 16 GB.

Pull requests run the same Python regression suite on GitHub Actions with Chromium installed. The workflow is a separate CI environment, not an Ollama or Apple Silicon benchmark; check the PR status before treating it as passed.

Run the optional local-model benchmark:

```bash
.venv/bin/python tests/benchmark_local.py \
  --task "Create a responsive static landing page and verify it"
```

Useful measurements are wall-clock time, model calls before first mutation, total calls, files changed, gate sequence, input/output tokens, and verified artifacts per 10k tokens.

## Architecture reference

The persistent loop and session boundaries were designed after studying the MIT-licensed [`earendil-works/pi`](https://github.com/earendil-works/pi) agent and coding-agent packages. MODAI is an independent Python/Ollama implementation, not a port. It adopts the architectural lessons—stable loop, safe steering boundaries, complete tool pairs, append-only sessions, bounded outputs—and preserves MODAI’s local-first, bilingual, terminal-native product identity.

## Credits

Built by We Are The Art Makers. [Project website](https://wearetheartmakers.com) · [Third-party notices](THIRD_PARTY_NOTICES.md)
