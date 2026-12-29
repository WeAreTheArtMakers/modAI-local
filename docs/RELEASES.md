# What changed in each version

[README](../README.md) · [Guide](GUIDE.md) · [Türkçe kılavuz](KILAVUZ.md)

## MODAI 6.48 · Project tasks with a model from the SSD

- **Eight times more room for project tasks.** With Qwen4 35B from the SSD, MODAI used a window of 2,048 tokens, which many real tasks filled before the first step. The window is now 16,384 tokens. `--num-ctx 32768` doubles it again. In a test with 28,000 tokens, the model found all nine hidden facts. Other SSD models keep the old limits.
- **Long prompts are read faster.** In our tests on a 16 GiB M1 Pro, Qwen4 35B read 7,779 tokens in a third to almost half less time: 34 instead of 55 seconds with the 2-bit model and normal settings, 43 instead of 78 seconds with the 4-bit model and two threads. Together with the larger window, the worker needs about 0.5 GB more memory.
- **The matching code is shown at the start.** MODAI picks the parts of the project that fit the words of the task and shows them with line numbers. On 41 past commits of this repository, a changed place was among them in 66% of the cases, before in 29%. `MODAI_NO_SNIPPETS=1` turns this off.
- **Files are read in larger pieces.** In the larger window MODAI still cut files into pieces of about 2,000 characters, and a model could read the same files for 60 turns without a change. The pieces are now up to twice as large. MODAI gives a hint when unchanged lines are read for the third time and ends the attempt at the sixth. We have not shown yet that this solves more tasks.
- **Questions get answers, work gets a run.** MODAI now treats every message as talk first. It starts a task only when the message names something in the project or something to build, or continues the work of the previous turn. Problems with the computer, installers and other programs always stay in the conversation. After an unclear request, `do it` starts it in the project. On 60 unseen messages the right route rose from 36 to 55, and unwanted runs fell from 15 to 1.
- **Install a model from the menus.** `Install a model` in the main menu, or `/install` at the prompt, lists the GGUF models in Downloads and other folders. You can also browse folders, type a path or drag a file into the window. Then you choose where the model lives: where it is, the MODAI folder, an attached disk or any other folder. MODAI compares the whole copy with the source and deletes the original only if you choose to move it. Every model gets a short name: `/model @SHORT_NAME` or `modai --model @SHORT_NAME`.
- **An honest number for free memory.** macOS counts the memory of running programs as free. MODAI now says before a start how much is left without them, and warns when the model needs more. It does not block the start.

We also tested an uncensored 80B, a coding patch and a cache-aware expert choice. None was better than the plain Qwen4 35B. On a Mac whose memory is already full, starting the 4-bit model can still push other programs into swap. [Which model to use, with all results](MODELS.md) · [All measurements](experiments/ssd648.md)

## MODAI 6.47 · A check before the download and fewer dead ends

- **Repeated code is written faster.** A correction often repeats most of the old function. MODAI now copies those parts from the prompt and the model checks them in one pass. In one test the 2-bit Qwen4 35B wrote a correction at 25 instead of 7 to 9 tokens per second, with the same text. It does not help when the model writes new code. In four complete builds of one app, two with 6.46 and two with 6.47, we saw no clear difference in time.
- **Know before you download.** `modai ssd check owner/name` reads only the headers of a Hugging Face model and says whether it suits your Mac: disk space, memory that stays occupied and data read per token.
- **More model files work.** MODAI now accepts files that store their expert sizes in another form. It also notices when a file announces a drafting block that it does not contain. The worker used to stop with an error.
- **It notices a reshuffled answer.** When MODAI asks a stuck model for another method, it now compares the structure of the code. If only names, numbers or layout changed, it asks once more at once. `modai ssd stats` counts how often this helped. We have not proved yet that hiding the old code works better than showing it.
- **Typed text that becomes markup is found.** MODAI repeats the steps of a finished page with a tag in every text field. If the tag turns into a real element, the page goes back to the model.
- **Exact numbers for a drawing that is cut off.** MODAI now tells the model how many rows a grid has and how many pixels fit per row. In one recorded page this corrected the drawing in 9 of 12 tries instead of 2.
- **Tool calls shown as text are asked for again.** Small models often write a sentence and then show the call in a code block. MODAI now notices this and asks for a real call. It still never runs a call that is only shown.
- **No model is left behind.** If you close the terminal window or end MODAI with `kill`, the model process now ends too. Before, it could stay in memory.
- **MLX without LM Studio, experimental.** `modai mlx setup` installs a separate MLX runtime, and `modai mlx` lists the MLX models on your Mac. The whole model must fit in free memory. Our 7B test model started in 1.7 seconds and wrote about 33 tokens per second, but fixed a small bug in none of three tries. On a full 16 GB Mac it also pushed other programs into swap.

We also tried larger models, DeepSeek Flash, fewer active experts and early reads. Most did not help on a 16 GB Mac. [Which model to use, with all results](MODELS.md) · [All measurements](experiments/ssd647.md)

## MODAI 6.46 · Web apps from a model larger than RAM

`modai ssd web` lets a 23.4 GB Qwen4 35B build a single-file web app on a 16 GiB Mac. You describe the page and the browser steps that must work. MODAI saves every stage, tries the page in an offline Chromium and sends failures back to the model.

```bash
modai ssd setup      # download the checked worker and the test browser once
modai ssd web        # build the page described in web.json
```

On a busy 16 GiB M1 Pro, a designed observatory page passed 6 of 6 checks after 64 minutes and a second run of the same command. A habit tracker passed 7 of 7 in 38 minutes. Earlier runs on a less busy Mac took 25 and 9.5 minutes, but those pages had faults that MODAI now finds.

- **Cache sized from free memory.** A new worker uses up to 2 GB for experts when the Mac has room and 128 MiB when it does not. The cache of a running model now shrinks and grows too, in about 0.1 to 0.2 s and without loading the model again. [How this compares with Magnitude](experiments/magnitude646.md)
- **Faster writing with Qwen4.** The model guesses two tokens ahead and checks them in one pass. In our runs this gave 11 to 50% more tokens per second, without more SSD reads per token.
- **Work continues on a busy Mac.** When other programs make macOS swap, MODAI freezes the model and continues when the wave has passed. Before, it closed and loaded the model again. `modai ssd` names the program that fills the memory.
- **Shorter waits before the start.** `modai ssd web` used to wait until macOS stopped swapping, which took 15 to 24 minutes on our busy Mac. After 45 seconds, a short quiet moment is now enough, also on a slightly warm Mac. The required free memory has not changed.
- **Better first answers.** On 12 small command line tasks that we wrote, the first DeepSeek answer passed 11 times instead of 4.
- **Correct what you see.** `modai ssd web --change "make the title larger"` changes a finished page and runs every check again. `--undo` brings the previous version back. If a CSS correction changes nothing on the screen, MODAI asks the model again and does not call it PASS.
- **A way out when the model is stuck.** If the same check fails again, MODAI hides the failed code, gives the measured values and asks for another method. A drawing that had failed 25 repairs passed after 4.
- **More faults found before you see the page.** Shifted sections, cut names, squeezed or hidden drawings, and drawings that disappear when the window changes its size.
- **Prebuilt worker.** The download is compared with a fixed SHA-256. It has no Apple signature. See the [Apple and Sentinel notes](GUIDE.md#install-modai-on-macos) if macOS blocks it, or use `modai ssd setup --build`.
- **In the main menu.** Start `modai` and choose *Run a large model from the SSD*.

The checks are the ones you write. A page can pass them and still have other faults. [Task format, measurements and limits](experiments/ssd646.md)

## MODAI 6.45 · One short command for SSD models

Running a model from the SSD used to need about 15 options. Now MODAI checks the setup, starts the task, shows live progress and continues after an interruption.

```bash
modai ssd            # what is ready, what is missing, and the next step
modai ssd setup      # install the Apple Silicon worker once, after you confirm
modai ssd new        # describe a program by answering a few questions
modai ssd run        # start the task described in task.json
modai ssd apply      # show the verified patch and apply it after you confirm
modai ssd resume     # continue the last paused task of this project
```

- **Faster prompts.** Later prompts in the same worker, such as a second attempt, are read about four times faster than with 6.44. An 18-token prompt takes about 2 s instead of 12 s or more. This needs the new worker. `modai ssd setup` installs it.
- **Project tests first.** MODAI tries the project tests in a clean copy before it loads the model. If they already fail, it names them and stops, so no weights are read for a task that cannot be delivered. Tests for the program that is about to be written may fail at this point.
- **Clear endings.** `modai ssd apply` checks that the patch is the verified one, shows it and asks before it changes your project. A failed one names the test. After Ctrl-C or memory pressure, `modai ssd resume` finds the run by itself.
- **Your consent stays explicit.** MODAI asks before it runs project tests or downloads build files. Scripts add `--trust-project-commands` or `--yes`.

`run` and `resume` use the same offline options as the [measured command](#modai-642--keep-verified-work-across-git-commits), which still works. The model is the last one that delivered, or your only SSD alias. Otherwise choose it with `--model @NAME`. [Details and limits](experiments/ssd645.md)

## MODAI 6.44 · Faster answers from the SSD

[Download 6.44 for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.44.0) · [Method and limits](experiments/direct644.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.44.0/results.json)

A 10.4 GB DeepSeek model now generates a token in about 0.28 s instead of 0.95 s on a 16 GiB M1 Pro with a 128 MiB expert cache. The optional worker writes weights from the SSD directly into the memory that the GPU uses. Two extra copies are gone.

| Same task, same Mac, two runs each | 6.42 worker | 6.44 worker |
| --- | ---: | ---: |
| toolz, complete delivery | 56.7 and 58.7 s | **33.4 and 28.7 s** |
| more-itertools, complete delivery | 95.1 and 93.0 s | **45.8 and 41.6 s** |

All eight runs passed the project tests and produced the same patch for each project. The amount read from the SSD did not change. This release also stops recording locally repaired answers as failures, which had led later runs to a worse prompt.

The speedup needs the 6.44 worker. Extract the [worker kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.44.0/predictive-ssd-kit.zip) and run `bash scripts/predictive/build.sh` once. The [command](#modai-642--keep-verified-work-across-git-commits) stays the same.

## MODAI 6.43 · Continue an interrupted model call

[Download 6.43 for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.43.0) · [Method and limits](experiments/journal643.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.43.0/results.json)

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

[Download 6.42 for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.42.0) · [Setup and benchmark method](experiments/dependencies642.md) · [DeepSeek measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.42.0/results.json)

If a change is unrelated to a previously verified command-line program, MODAI can recheck the program on the new revision without starting the model. The first supported workflow is **offline Python argv contracts** in a clean Git repository. The original program must have passed independent delivery in the last seven days.

- **Dependency-Aware Inference Reuse** checks the Git ancestry, protected tests, changed paths and Python import graph. It compares individual function bodies for simple named imports from function-only modules. MODAI rebuilds and retests the patch on a clean copy.
- **Hierarchical Expert Cache** can keep recurring ranges of quantized weights in a small host cache when the lossless compression probe selects bypass. Four readers can use 12 MiB of staging and up to 4 MiB of host payload. The worker still needs RAM for model computation.
- **Adaptive Inference Economy** records process reads, model calls, tokens, elapsed time and passed tests. It can learn which request format works better in a given project. A reused delivery is counted separately. Two consecutive rejections can suggest reviewing the contract or model. No unrequested cloud fallback is enabled.

Build the [optional 6.42 Apple Silicon worker](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.42.0/predictive-ssd-kit.zip) with `bash scripts/predictive/build.sh` in the extracted kit. Pin your GGUF once with `modai storage pin "/path/to/model.gguf" --as deepseek-agent`. Run this command in a **trusted** project with a tracked [task.json and tests](experiments/dependencies642.md#reproduce-on-an-apple-silicon-mac). It authorizes project test execution.

```bash
modai --auto-mode --cli-contract task.json --gguf @deepseek-agent \
  --metal --ssd --predictive-cache --expert-cache-mib auto --expert-trace \
  --io-budget-gib 256 --num-ctx 1024 --low-memory --allow-write \
  --trust-project-commands --no-internet --model-timeout 600 --cycles 2
modai --expert-history argv
```

In a disposable lab repository, leave the exported patch unapplied, commit an unrelated README edit and repeat the command. Inspect `verified_reuse.match`, `metal.starts` and the new delivery tests. Add `--fresh-inference` to force generation. The read budget is a sampled threshold per worker and can be exceeded between samples. See the [release report](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.42.0) for the 6.41 comparison, including the cost of interrupted work.

## MODAI 6.41 · Recheck a working program without loading the model again

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.41.0) · [Setup and experiment](experiments/graph641.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/results.json) · [Example programs](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/deepseek-examples.zip)

For offline Python CLI contracts on Apple Silicon, **Verified Inference Reuse** can retrieve a program that passed independent delivery in the last seven days. The project, Git revision, task, tests, Python, local model and engine must match. A new checkout still has to pass acceptance, pytest and integrity checks before MODAI exports a patch. Changing the expert cache size alone no longer invalidates the program.

The optional [6.41 native worker](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/predictive-ssd-kit.zip) adds two policies. **Predictive Expert Graph** learns which experts tend to follow one another and uses that signal in cache eviction. **Adaptive Expert Compression** samples required reads and switches off when lossless compression saves too little. On the DeepSeek Agent Q4_K_M model, the sample saved about 2% with zlib. The worker bypassed compression.

Build the worker with `bash scripts/predictive/build.sh` from the kit root. Register your GGUF once with `modai storage pin "/path/to/model.gguf" --as deepseek-agent`. From a **trusted, clean Git project** with a tracked [task.json and tests](experiments/graph641.md#try-the-workflow), run the following command twice. It authorizes execution of repository tests.

```bash
modai --auto-mode --cli-contract task.json --gguf @deepseek-agent \
  --metal --ssd --predictive-cache --expert-cache-mib auto --expert-trace \
  --io-budget-gib 256 --num-ctx 1024 --low-memory --allow-write \
  --trust-project-commands --no-internet --model-timeout 600 --cycles 2
```

Add `--fresh-inference` to measure a new generation. To disable project memory, remove `--expert-trace` and add `--no-project-memory`. A 256 GiB threshold is a sampled allowance for cumulative reads in one model process. It does not reserve disk space. The model still needs RAM for active weights and attention.

**Measured on a 16 GiB M1 Pro.** DeepSeek completed two small CLI features on local copies of toolz and more-itertools. Both passed on the first response. Repeating the tasks with automatic cache sizing produced identical patches in 4.23 and 15.25 seconds with no additional model calls. Completed generation calls read 271.90 GB combined, down from 340.25 GB in 6.40. Almost all the difference came from a shorter toolz answer. [See the pressure stop, the extra development calibration and the full comparison](experiments/graph641.md#live-results-on-the-m1-pro).

## MODAI 6.40 · Control how much a local coding task reads

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.40.0) · [Reproduce the experiment](experiments/io640.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/results.json) · [Türkçe](KILAVUZ.md#640--disk-okumalarını-yönetme)

Measure reads per **verified delivery**. A smaller cache can save memory and still leave the drive doing more work. MODAI now reports the storage profile, sampled worker reads and pauses alongside acceptance checks. Two offline trials use pinned exports of `toolz` and `more-itertools` with independent library comparisons.

- **Adaptive I/O Governor** pauses the worker under sustained reads with swap pressure. An optional `--io-budget-gib` threshold includes startup, calibration and retries in that process. Sampling can overshoot. A manual resume starts a new budget.
- **Expert Locality Learning** keeps a rolling 16-pass history per expert and gives more weight to the last four passes. Replay compares the new policy with 6.39 using the same recorded routes.
- **Storage-Aware Inference** uses a short latency sample and available volume information to choose two, four or eight readers. The 6.40 worker avoids speculative file hints on slower media or tight expert budgets.

```bash
modai storage pin "/path/to/your/model.gguf" --as deepseek-agent
modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto
```

For a **trusted** Python project with a tracked [CLI contract](experiments/io640.md), build the optional [6.40 native kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/predictive-ssd-kit.zip) first. Run from the project folder.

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

[Download the macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.39.0) · [Method and setup](experiments/expert639.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/results.json) · [Türkçe](KILAVUZ.md#639--ssd-ve-uzman-önbelleği)

Use a model in place, inspect its GGUF table of contents and check the estimated SSD profile before loading it. The index reader now skips unneeded tokenizer arrays using a 64 KiB window. The alias below is an example. Weights are a separate download.

```bash
modai storage pin "/path/to/deepseek-coder-v2-lite-agent-Q4_K_M.gguf" --as deepseek-agent
modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto
```

For a trusted offline Python CLI project, build the optional [6.39 worker](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/predictive-ssd-kit.zip) and create the [sample project](experiments/expert639.md). From the project folder run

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

SSD offload still needs RAM. The 10.37 GB Agent Q4_K_M is a community derivative of DeepSeek Coder V2 Lite. The [experiment](experiments/expert639.md) separates measured live generation from cache simulation.

On a 16 GiB M1 Pro, one offline task went from 537 s in 6.38 to 230 s in 6.39 with identical verified code. The generation process read 27.5% more bytes. Both versions needed a missing import repaired. [Try the two verified programs](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/deepseek-examples.zip) and run `python3 verify.py` in the extracted folder.

## MODAI 6.38 · Resume local coding with a saved prompt

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.38.0) · [Setup, measurements and limitations](experiments/residency638.md) · [Türkçe](KILAVUZ.md#638--model-kitaplığı-ve-görev-kurtarma)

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
- **Persistent Inference Recovery** is opt-in for offline, single-file CLI contracts. Add `--persist-kv` to the [full command](experiments/residency638.md) and repeat it with `--resume RUN_ID` after interruption. It can save the cost of evaluating an unchanged prompt. A partial answer is discarded. A changed prompt starts cold. Local KV files may contain sensitive context.

### MODAI contributions on GitHub

[<img src="../site/modai.png" width="28" height="28" alt="MODAI logo"> **MODAI Harness**](https://github.com/WeAreTheArtMakers/modAI-local/graphs/contributors) · [Example co-authored commit](https://github.com/WeAreTheArtMakers/modAI-local/commit/34391930eb312078389522fd3b3ef1d5237cc1ed)

Run `modai github contributors --repo OWNER/REPO` with GitHub CLI to check the graph data for the official bot ID. GitHub updates its graph and sidebar independently. This read-only check does not create commits. Use [the GitHub publishing commands](#credit-modai-on-github) for work you chose to attribute to MODAI.

## MODAI 6.37 · Recover a local coding task

[macOS build](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.37.0) · [DeepSeek trial and limits](experiments/expert-learning.md) · [Türkçe](KILAVUZ.md#637--yerel-göreve-devam)

**Recover an offline Python CLI job.** Add `--resume RUN_ID` to the original `--auto-mode --cli-contract` command. MODAI checks the project, base commit, model path and contract in a fresh isolated checkout. It discards interrupted model output. A saved program that passed acceptance is checked again before independent replay. `--resume-automatically` permits up to two resource-pressure retries within the same deadline. It does not install a background service.

**Learn from a rejected program.** For argument-based CLI jobs, MODAI remembers failed checks across interrupted replies. It uses up to four failing examples, flags input and output mistakes, and asks for a different implementation when the same approach fails. A known rejected program is skipped before running the tests again. [Download the trial receipts](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/results.json).

**Choose a local writer from project experience.** For equally successful writers with equal evidence, Auto Mode considers observed swap spikes, peak memory, reads and duration. Missing measurements do not count as zero. Explicit model choices still win.

**Expert Access Learning** uses a separately built llama.cpp worker. It learns which experts tend to recur together, checks its guesses and can issue a bounded disk read hint. The native table lives only for that worker's lifetime. The local receipt retains aggregate counts. The [setup guide](experiments/expert-learning.md) includes the build and full command. SSD inference still needs working RAM.

[DiskPlan sample](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/diskplan.zip) · On a 16 GiB M1 Pro, a DeepSeek Coder V2 Lite response failed all seven examples because of an import scoped to a function. On replay MODAI added one missing module-level import. All 21 inputs passed. The [report](experiments/expert-learning.md) separates generation, automated repair and verification.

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

[Research, test scope and measurements](experiments/deepseek-memory.md) · [Türkçe kullanım](KILAVUZ.md#636-geliştirme-sürümü)

**Check a model before loading it.** `modai storage scan` identifies folders with companion files but no usable base. `modai storage inspect FILE` reads the GGUF index and reports routed weights, other weights and token tables. A multi-part GGUF can keep its expert geometry in the first shard alone. A recognized layout still needs a compatible runtime and sufficient working memory.

**Reconnect without copying.** Use `modai storage scan "/Volumes/My SSD/Models"` or Models → Model library. When a saved path disappears, MODAI can suggest the same files in a new location. Confirm the suggestion with `modai storage reconnect OLD NEW`. Matching requires all parts and the same stored file identities, sizes, timestamps and volume UUID where available. For a copy to another disk, explicitly verify and pin the new file. A relink updates the model reference only. Re-register a moved folder separately.

**Run fewer model calls.** In a trusted Git checkout with failing Python tests and a registered Compact lab, try the following commands. The second one allows an optional local GGUF of at most 3 GiB to suggest a repair family. Only test results can accept a change.

```bash
modai lab repair --library --allow-write --trust-project-commands
modai lab repair --library --small-gguf "/path/to/small.gguf" --allow-write --trust-project-commands
```

On ten fixed cases the automatic route produced the same ten patches as the previous forced Qwen4 ranking run. The deterministic search required zero model calls. The result measures test-driven repairs, not model coding ability. The Compact governor also reduces cache growth as the reclaimable margin shrinks. Rebuild the [native worker](../scripts/compact/README.md) to use the new C++ policy. The published 6.35 installer predates these changes.

**DeepSeek on a 16 GiB M1 Pro.** Coder V2 Lite Q2_K opened with direct SSD reads in three trials. Paging interrupted all three before a complete program reached acceptance tests. The revised startup check reserves space for cold expert reads. Run `modai --ssd-plan FILE --num-ctx 1024 --expert-cache-mib 128` to see the estimate. V4.1 Flash was inspected from its file headers only.

## MODAI 6.35 · Find local models from any project

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.35.0) · [Test protocol](experiments/model-library.md) · [Measurement data](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.35.0/results.json)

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
- **For repository repair**, [build the separate Compact v3 Metal worker](../scripts/compact/README.md). Its converted weights consume additional disk space. Register only a worker you trust. Project tests execute as your user. Review the exported patch before applying it.

```bash
modai storage compact "$RUN"
modai lab repair --library --learn --require-model --allow-write --trust-project-commands
```

Adaptive Expert Residency shares staging slots across layers and shrinks the working set under pressure. Persistent Inference Session can restore the public readiness prompt, then checks a new live reply. `modai lab batch --help` explains optional in-process reuse. Verified Program Synthesis rechecks small integer helper recipes against current examples and tests. All three features are experimental. SSD streaming still requires RAM and may pause during paging.


**Measured on one 16 GiB M1 Pro.** The downloaded two-shard Qwen4 35B responded to a short check via llama.cpp in 47.9 seconds including admission and startup. The separate Strata experiment passed 10/10 independent repairs. CPU-only search produced the same ten patch hashes. Compared with the 6.34 recordings, sampled worker reads fell 15.0% and median time fell 6.5%, while total time rose 23.5%. See [measurements and limitations](experiments/model-library.md#observed-results). For these small reproducible defects, start with `modai lab repair --allow-write --trust-project-commands` in a trusted project.

## MODAI 6.34 · Choose when to start a model

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.34.0) · [Ten-project benchmark](../scripts/lab/benchmark634/README.md) · [Measurement guide](experiments/router-benchmark.md) · [Results JSON](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.34.0/results.json)

**Start in a trusted, clean Python checkout with one to five reproducible pytest failures.** The shortest command uses the CPU and works without a model. The prompt is optional. Tests run with your account permissions. MODAI works in a separate Git copy and exports a patch for review.

```bash
modai lab repair --allow-write --trust-project-commands
```

To use a local Qwen4 35B worker, first build the [6.34 Strata Compact v3 Metal kit](../scripts/compact/README.md). Set `RUN` to the trusted lab's absolute path and export `MODAI_STRATA_CONTROL` as documented in the kit. The installer does not include weights or the worker.

```bash
modai lab repair --allow-write --trust-project-commands --learn \
  --strata-lab "$RUN" --checkpoint "$(mktemp -d)/image" --inference-budget 900
```

- **Adaptive Intelligence Router** rechecks relevant verified history, tries inexpensive candidates locally and can ask Qwen to rank edits when needed. Pressure or an insufficient inference budget favors CPU search. `--inference-budget 0` disables ranking. The budget applies to inference only. Add `--require-model` to request a live ranking for a controlled experiment. This local repair preset never sends the task to the cloud.
- **Self-Optimizing Weight Streaming** adapts one pending read between 1 and 4 MiB. It can back off after misses or slow completions. It reads the remaining bytes before Metal sees the tensor. Large models still need RAM for active weights, buffers and context. This experimental route can pause or stop under memory pressure.
- **Autonomous Software Engineering Benchmark** separates deterministic edits, model rankings and other model-assisted deliveries. `modai lab benchmark --help` explains the inputs. Each case gets three fresh copies for the baseline, project checks and external acceptance tests.

**Limit unnecessary SSD reads.** Add `--ssd-read-budget-gib 8` to the automatic lab command above. If forecast worker reads exceed 8 GiB, MODAI keeps the model closed and searches locally. This is a startup decision. It cannot cap physical I/O or system swap. Use `modai lab insights` to compare forecast and observed worker counters.

On a 16 GiB M1 Pro both routes passed 1,103 project and 228 external checks across the ten final deliveries. One earlier Semver run stopped without a patch. Median time was 210.990 seconds with live Qwen ranking and 8.104 seconds with a one-second inference allowance that kept the model closed. Both routes produced identical patches in all ten cases.

Only `--learn` enables local evidence reuse in this preset. Add `--share-repair-strategies` on both projects to share strategy preferences. Use `modai lab insights --state "$STATE"` to inspect routing and streaming counters. The [benchmark](../scripts/lab/benchmark634/README.md) distinguishes four historical replays from six injected faults, and three complete snapshots from seven focused slices. The model selects edit families in this pilot. MODAI generates and tests the edits.


## MODAI 6.33 · Predictive Weight Streaming and repair across projects

[macOS download](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.33.0) · [Try Toolz and Funcy](../scripts/lab/repair633/README.md) · [Measured results](experiments/predictive-streaming.md)

Start with a clean Python Git checkout and a failing pytest suite. Only authorize trusted project code. Tests run with your account permissions. MODAI tests the edits in copies and exports a patch for review.

```bash
modai --auto-mode --mode solo --repair-repo --adaptive-solver cpu \
  --low-memory --no-internet --allow-write --trust-project-commands \
  --compact-learn --share-repair-strategies \
  "Find and fix the failing behavior in this repository. Preserve public APIs and tests."
```

- **Predictive Weight Streaming** overlaps a bounded read of up to 4 MiB with Metal work on a preceding group. Use `--compact-ssd` with the rebuilt [Qwen4 Compact v3 kit](../scripts/compact/README.md). Add `--compact-sync-reads` for a control without the asynchronous read.
- **Neural Memory Engine** can use an edit-family preference from another verified local project. Both runs must opt in with `--compact-learn --share-repair-strategies`. Omit the sharing flag for project-only recall. Run `modai lab insights --state "$STATE"` to inspect decisions, transfer votes and read counts.
- **Adaptive Code Generation** adds multi-line guards for observed empty inputs. It can also synthesize small missing integer helpers across existing modules from protected examples. Package-local pytest suites now run at the final repair gate.

On a 16 GiB M1 Pro, Qwen4 35B assisted two historical repairs without target names in the request. Toolz passed 193 project and 20 external tests. Funcy passed 216 and 33. The model selected an edit family. MODAI generated and verified the changes. CPU alone produced the same patches in 11.58 s and 7.43 s. The Metal path remains experimental.

## MODAI 6.32 · Find a regression without naming a file

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.32.0) · [Reproduce the Boltons experiment](../scripts/lab/boltons632/README.md) · [Evidence and limits](experiments/repository-repair.md)

In a clean, trusted Python repository with failing pytest tests, start with the CPU route. This makes a local Git copy, observes the failures, tests small source edits and exports a patch for review. Your original checkout stays unchanged.

```bash
modai --auto-mode --mode solo --repair-repo --adaptive-solver cpu \
  --low-memory --no-internet --allow-write --trust-project-commands --compact-learn \
  "Find and fix the failing behavior in this repository. Preserve public APIs and tests."
```

**Only authorize tests you trust.** A clone isolates edits. Test code still runs with your account permissions. This pilot targets one to five failing Python test cases and four edit families. It stops on skipped tests, collection errors or incomplete evidence.

- **Autonomous Repository Repair** traces the failing and passing tests, ranks executed statements and checks candidates in disposable copies. The current suite and a clean delivery replay must pass.
- **Neural Memory Engine** matches source, local imports, manifests and protected tests. It rechecks the previously successful candidates and deprioritizes failed ones. Use `--no-project-memory` instead of `--compact-learn` to disable reuse. Run `modai lab insights --state "$STATE"` with the state file next to the patch to inspect the evidence.
- **Adaptive SSD Residency** lets the optional [Compact Metal lab](../scripts/compact/README.md) carry up to 64 dense block priorities between verified runs. The memory governor can shrink the cache to zero. Rebuild the native worker for this feature.

On a 16 GiB M1 Pro we replayed two historical failures in Boltons. The prompt contained no filenames, function names or solution. All five final runs passed 446 project tests and 33 independent checks each. CPU took 18.42 s, Auto with verified history took 18.02 s and the two model-assisted runs took 177.60 s and 126.19 s. Qwen4 35B ranked edit families. MODAI generated and tested the edits. This is a bounded repair experiment.

## MODAI 6.31 · Budget inference, reuse functions, verify the delivery

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.31.0) · [NDJSON exercise](../scripts/lab/ndjson/README.md) · [Measurements and limitations](experiments/inference-budget.md)

**Adaptive Inference Budget** estimates time, tokens, worker memory and read volume before opening the Compact Metal worker. In a single-candidate ranking task, combine `--adaptive-solver auto --compact-quality adaptive --inference-budget 300` with the [lab options](../scripts/lab/ndjson/README.md). The limit is in seconds. A zero budget allows verified skills and CPU search while keeping the model closed. For machines without the optional lab, choose `--adaptive-solver cpu`. Project verification runs independently of the model allowance.

**Neural Memory Engine · Skill Graph** can now resolve functions declared out of order, share operations between new modules in a Python package and revalidate their dependencies. On the pinned NDJSON exercise, MODAI built three APIs for stable JSON records, multiline cleanup and first-occurrence deduplication. In the final run on a 16 GiB M1 Pro, Qwen4 35B assistance took 249.39 seconds. CPU search took 5.16 seconds and produced the same patch. Qwen ranked operations and MODAI synthesized the Python. Each delivery is checked against 11 project tests and 99 separately held acceptance cases.

**Autonomous Project Laboratory** adds an independent command for checking a delivered Python patch. Keep the acceptance file outside the agent workspace and save its SHA-256 before generation. Review the project and patch before granting permission to run code.

```bash
modai lab verify --project "$PWD" --state "$STATE" \
  --holdout "$ACCEPTANCE" --sha256 "$SEAL" --trust-project-commands
```

`STATE` points to the run's `state.json` next to its exported patch. Use `--python /absolute/path/to/venv/bin/python` for project dependencies. The three disposable clones separate the failing baseline, project tests and independent checks. Test processes run with your permissions.

## MODAI 6.30 · Adaptive Model Readiness and Verified Skills

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.30.0) · [Reproduce the experiment](experiments/verified-skills.md) · [Download the starting project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.30.0/skills-replay.zip)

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

[Watch the 2:13 SSD field guide](https://wearetheartmakers.github.io/modAI-local/#ssd) · [Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.29.0) · [Results and limitations](experiments/adaptive-solver.md)

[![Inside MODAI on a 16 GB Mac. English audio with English and Turkish captions.](../site/ssd-cover.jpg)](https://wearetheartmakers.github.io/modAI-local/#ssd)

Try the actual Compact toolkit task **without downloading a model**. Unzip the [starter kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.29.0/solver-replay.zip) in a new folder, inspect its tests, and commit the files to a local Git repository. From that folder run

```bash
modai --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --adaptive-solver cpu --compact-learn \
  "Complete the disk planner. Count storage blocks, reserve simultaneous copies and report remaining space."
```

Use trusted projects only. The command runs project tests with your permissions. It exports a patch for review. With the [optional Metal lab](../scripts/compact/README.md), `--adaptive-solver auto` tries verified functions and CPU search before loading Qwen. `model` requests inference. Each route checks the result in a clean copy.

On one 16 GiB M1 Pro, the Qwen-assisted run took 557.59 seconds. A CPU repeat took 5.21 seconds. Auto with verified expressions took 5.15 seconds. The task was narrow enough for CPU search alone. All three missing modules came from protected integer examples and bounded expression search. Each exported patch passed 4,758 additional boundary checks. The model's advisory Python challenge failed. Read the [experiment](experiments/adaptive-solver.md) before interpreting the timings.

## MODAI 6.28 · Build several Python modules from protected examples

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.28.0) · [Run the experiment](experiments/dynamic-functions.md) · [Tests only](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.28.0/functions-replay.zip)

The optional Qwen4 Compact Metal lab now accepts `--compact-functions --compact-grammar --compact-candidates 2`. Start with a trusted Git repository that contains pytest examples for two to five missing Python modules. MODAI requests a direct implementation first. If that fails, Qwen ranks arithmetic operations and MODAI searches for small expressions that fit the examples. Each function must compile and match its examples before another function can call it. MODAI checks the entire patch again in a clean checkout.

On a 16 GiB M1 Pro, the first offline Auto Mode run delivered a three-module parcel quote library in **391.98 seconds**. The advisory Python challenge failed and the direct response was rejected at the first decision. Qwen supplied three operation choices. MODAI synthesized the source. The patch passed all 36 assertions and **37,448 additional checks** in a separate copy. This lab supports a bounded set of integer functions. General multi-file development and Swift synthesis remain outside this experiment.

## MODAI 6.27 · Faster model preparation for local coding

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.27.0) · [Measurements and commands](experiments/readiness-memory.md) · [Test-only projects](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.27.0/cli-replay.zip) · [Optional Metal setup](../scripts/compact/README.md#neural-memory-engine-readiness)

Upgrade an existing installation with `modai --update`. The optional Qwen4 Compact lab adds three ways to control preparation.

- **Reuse an advisory measurement** with `--compact-learn --compact-quality report` and one writer. The Neural Memory Engine retains a successful coding probe for up to six hours or a failure for one hour. Every run still checks system pressure and asks the live model for a complete response.
- **Refresh the measurement** with `--compact-refresh`. Choose `--compact-quality strict` instead to require a fresh passing probe every time.
- **Try source, then ranked operations** with `--compact-candidates 2 --compact-grammar --compact-synthesize`. This adds a bounded fallback for small Python and Swift text CLIs. Every patch still requires clean delivery. See the full command and prerequisites in the report.

On one 16 GiB M1 Pro, Python readiness went from 129.81 to 39.61 seconds and Swift from 189.91 to 27.68 seconds. A third Swift startup took 80.71 seconds. Both advisory challenges failed. Auto Mode used the model's ranked choices, built-in code generation and protected tests to deliver a Python word inventory and a Swift sensor peak tool. All 17 original tests passed across the two projects. Direct generation alone did not deliver either app. These supervised trials describe readiness on a busy machine, with no general speed or correctness guarantee.

## MODAI 6.26 · Repair a line and verify the result

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.26.0) · [Reproduce the experiment](experiments/compiler-synthesis.md) · [Optional Metal lab](../scripts/compact/README.md#compiler-repair-and-operation-search) · [Tests only](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.26.0/quickcount-replay.zip)

Run `modai --update` to upgrade. The optional Compact lab adds three controls for a clean, trusted project with protected pytest checks.

- `--compact-repair` asks for one replacement line when the parser or compiler can locate an error in Python, Swift or AppleScript. The whole file must pass fresh checks.
- `--compact-synthesize --compact-grammar` reserves the last candidate for a small AppleScript text language. Set `--compact-candidates 2` to try source first or `1` to measure operation selection alone.
- `--compact-learn` can use verified operations to rank alternatives in a matching project. A new delivery still needs a passing patch in a clean checkout.

**QuickCount on a 16 GiB M1 Pro.** Qwen4 35B selected word counting but missed the dialogs. MODAI tested a second combination and generated a four-line app in 302.83 seconds overall. Three protected tests and eight separate counting examples passed. The coding probe failed and the UI check timed out. This supervised experiment measures a constrained compiler-assisted workflow. General autonomous coding remains unproven.

## MODAI 6.25 · Verify inference and stop repeated drafts

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.25.0) · [Experiment and limits](experiments/independent-inference.md) · [Build the optional Metal lab](../scripts/compact/README.md#independent-inference-checks) · [QuickCount tests](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.25.0/quickcount-replay.zip)

Update an existing installation with `modai --update`. The standard package keeps existing providers and excludes the experimental Metal engine and model weights.

**Neural Memory Engine** can stop short loops and task echoes during guided Qwen4 decoding. It remembers failed fingerprints and can rank strategies using verified deliveries for the same project revision, language, tests and writer. **Adaptive Model Orchestra** can release the large model before a separately calibrated local GGUF drafts a solution. This requires explicit opt-in with `--compact-orchestra /absolute/path/to/writer.gguf`. See the [offline workflow](../scripts/compact/README.md#sequential-local-writers) for required flags.

With the separate 6.25 kit and trusted control package, check the CPU and Metal output projections.

```bash
export MODAI_STRATA_CONTROL="$CORE"
modai --strata-lab "$RUN" --compact-independent --compact-ssd --no-internet
```

**Measured on a 16 GiB M1 Pro.** The CPU matched all three winning tokens across 744,960 scores. This checks the output layer only. Qwen4 needed 57 ranked decisions to reject three loops versus 227 in the last 6.24 run. Neither Qwen4 alone nor the sequential writer delivered a verified QuickCount app. Keep this lab supervised.

## MODAI 6.24 · Check a Compact model before coding

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.24.0) · [Model checks and QuickCount results](experiments/conversion-integrity.md) · [Build the Metal lab](../scripts/compact/README.md#model-conversion-integrity) · [Test-only project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.24.0/quickcount-replay.zip)

**Model Conversion Integrity** checks the pinned Qwen4 35B Compact v3 inputs, tokenizer, chat template, expert offsets, router rankings and selected converted weights. With a trusted staged lab on Apple Silicon, run the audit locally. Set `CORE` to the Strata control directory and `RUN` to the staged lab. Add `--compact-rebuilt-gguf /absolute/path/to/rebuild.gguf` to compare against a separate full conversion.

```bash
export MODAI_STRATA_CONTROL="$CORE"
modai --strata-lab "$RUN" --compact-integrity --no-internet
```

In the [offline Auto Mode example](../scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor), `--compact-grammar` filters ranked tokens for small AppleScript, Python and Swift files. `--compact-ssd` favors recurring dense blocks and requests bounded read-ahead when pressure allows. A separate calibrated GGUF writer needs explicit opt-in. Build the 6.24 engine separately. The installer excludes model weights and the Metal engine.

**Experimental on 16 GiB.** The rebuilt GGUF matched byte for byte and all 744,960 measured scores matched the stored paged reference. Qwen alone delivered **0 verified QuickCount patches in 4 sessions**. No generated file was applied. Use `--compact-quality strict` to stop early when the language check fails. The lab still needs supervision.

## MODAI 6.23 · Verify a Qwen4 restart and test candidates before writing

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.23.0) · [Measurements and limitations](experiments/compact-fidelity.md) · [Build the Metal lab](../scripts/compact/README.md#numerical-parity-and-cold-replay) · [QuickCount tests only](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.23.0/quickcount-replay.zip)

On one 16 GiB M1 Pro, three next-token distributions matched a separately paged Strata reference across all **744,960 scores**. A fresh process reproduced the same **eight-token prefix** with 0 ms resumed prefill. The unmodified reference stopped under swap pressure. The SSD path took 172.745 s compared with 71.670 s for the adapted reference. This small experiment does not establish a speed advantage or general numerical equivalence.

**QuickCount result.** QuickCount produced no verified patch in either three-candidate session. The original prompt yielded three format rejections. The shorter task produced two compiler failures and one format rejection. No candidate reached application pytest or UI testing. The original project stayed clean. Use this model configuration only under supervision.

The ordinary installer excludes the custom engine and model. With both trusted builds from the lab guide and absolute paths set, run these checks one at a time.

```bash
modai --strata-lab "$RUN" --compact-parity "$REF/build/window_probe" --no-internet
modai --strata-lab "$RUN" --compact-replay --no-internet
```

[Run a supervised offline trial](../scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor) in a clean Git project with trusted pytest checks. Choose `--compact-quality strict` to stop before sending the task if a small language check fails, or `report` to observe the result. `--compact-candidates 3` can test up to three proposals in disposable copies. Only a complete passing proposal can reach the normal write and independent delivery checks. `--compact-learn` uses scoped fingerprints and outcomes to rank strategies and avoid repeating failed work. Choose `--no-project-memory` instead for an isolated run. Keep unencrypted checkpoints outside the project and remove them after testing.

## MODAI 6.22 · Resume Qwen4 from an SSD checkpoint

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.22.0) · [Metal lab setup](../scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor) · [QuickCount results](experiments/compact-checkpoint.md) · [Test-only project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.22.0/quickcount-replay.zip)

**Keep progress across a private Metal process restart.** With the separately built 6.22 lab, add `--compact-checkpoint "$HOME/.modai-quickcount-622"` to a new offline solo `--compact-create` job. After an interruption, run the same command in the same clean project. MODAI checks the image, model files, engine, prompt, commit and tests. It compares the restored state byte for byte using SHA-256 before continuing the unfinished response. Only a complete answer can reach the protected tests and clean delivery check.

Use a private, empty directory outside the project. Treat it as sensitive, unencrypted data and remove it after verification. To exercise the restart, add `--compact-restart-after 4` on the first run. Omit this test flag for ordinary use. The standard installer excludes the model weights and custom Metal build. This option applies only to one new AppleScript, Swift or Python file with a 2,048-token context and up to 256 output tokens.

**16 GiB M1 Pro result · supervised preview.** Eight real process restarts restored matching images. One response ended before restart. **QuickCount delivered 0 verified patches in 9 development runs.** Use this setup to test recovery under supervision. Keep it out of unattended coding workflows.

## MODAI 6.21 · Adaptive Memory Governor

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.21.0) · [QuickCount experiment](experiments/adaptive-governor.md) · [Metal build instructions](../scripts/compact/README.md)

**One writer, one new file, protected tests.** The optional Apple Silicon lab can start its own Qwen4 35B Compact v3 process and talk to it over private pipes. It checks memory and temperature before loading, selects a cache ceiling and requests a pause when paging rises. After two quiet samples it resumes the same generation. The time limit stays in effect. No changes to Docker, shared model servers or cloud settings are needed.

Try the [test-only QuickCount fixture](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.21.0/quickcount-replay.zip) in a new Git repository. Review the checks before authorizing project commands. First build the separate Metal lab and set the absolute paths `RUN` and `MODAI_STRATA_CONTROL` as described in its instructions. The standard installer does not include Strata or the model weights.

```bash
modai --model strata:qwen4-35b-a3b-compact --auto-mode --mode solo \
  --low-memory --no-internet --no-project-memory --allow-write \
  --trust-project-commands --model-timeout 1200 --max-hours 0.75 \
  --strata-lab "$RUN" --compact-create QuickCount.applescript \
  "Create a macOS AppleScript app. Ask for text in a dialog, then show only its word count in a second dialog. Use built-ins. At most four lines."
```

This experimental path is limited to a new top-level AppleScript, Swift or Python file. It requires a complete model reply, protected pytest checks and a clean delivery replay. A partial response cannot create a file. An interrupted attempt leaves a session record. Rerun the original command to start a fresh private engine. See [the measured outcome](experiments/adaptive-governor.md) before choosing this setup for a 16 GiB Mac.

**M1 Pro, 16 GiB, internal SSD.** Qwen4 35B passed readiness and entered the writing turn. QuickCount timed out after 11 native decode steps. Both checkouts stayed clean. This experiment verifies pressure recovery and rejection of partial output. Independent delivery of QuickCount remains unproven.

## MODAI 6.20 · Reuse dense weights on Apple Silicon

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.20.0) · [Trial and limits](experiments/dense-weights.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.20.0/results.json)

**Adaptive dense weight cache.** The [optional Strata Compact v3 lab](../scripts/compact/README.md) can reuse dense weight blocks between passes. It borrows unused Metal staging space first. macOS can reclaim additional pages. The allowance shrinks as paging increases. The standard installer adds a local report command and leaves existing engines alone.

Set `RUN` to the directory you created with the lab's preparation script. Use this after a run to see reads, avoided bytes, discarded blocks and peak slots expressed in bytes.

```bash
modai --strata-cache-report "$RUN/native.log"
```

Use `--dense-cache-mib 512` when staging the lab to set the maximum allowance, or `0` for a control. On a 16 GiB M1 Pro a five-pass comparison over a 16 MiB Qwen4 range requested 48 MiB with reuse and 80 MiB without it. All 40 block comparisons matched. These figures describe a controlled slice of the weights. See the report for the separate 35B Auto Mode test.

## MODAI 6.19 · Choose a local writer from verified project results

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.19.0) · [Experiment and limitations](experiments/adaptive-prefill.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.19.0/results.json)

**Auto Mode** can avoid a repeated memory stall. Start Strata on a free loopback port, install llama.cpp with `llama-server`, and substitute your actual model identifiers, port and Python task below. Only allow project commands in a repository you trust.

```bash
export MODAI_STRATA_PORT=18089
MOD_AGENT_MODEL=strata:qwen4-35b-a3b-compact modai --auto-model --auto-mode \
  --mode solo --low-memory --no-internet --num-ctx 2048 --long-memory \
  --fallback-model "llamacpp:/absolute/path/to/writer.gguf" --cycles 2 \
  --allow-write --trust-project-commands "Fix the input bounds in rate.py"
```

With `--auto-model`, two comparable pressure events in 24 hours and a verified handoff to the same local GGUF can select it immediately. See the decision by adding `--explain-model`. Explicit `--model` keeps your chosen starting model. Omit `--fallback-model` to keep the whole task on one writer. `--no-project-memory` disables history-based selection.

**Adaptive Prefill** in the [optional Strata Metal lab](../scripts/compact/README.md) adapts prompt chunks to memory pressure and read speed. The normal Mac installer leaves your inference engine unchanged. **Neural Memory Engine v6** can suggest an input validation strategy for up to four connected Python modules when project and test fingerprints still match. Every proposed edit still needs fresh verification.

**16 GiB M1 Pro trial.** Qwen4 35B processed 169 prompt rows in one pass on the internal SSD. Paging interrupted its response after 51 tokens. Qwen2.5 Coder 1.5B completed the task using verified repair memory. All 14 tests passed in a clean checkout. The full run took 263.29 s. An earlier repeat that selected the small writer directly took 9.28 s on the same known problem.

## MODAI 6.18 · Keep a local repair moving under memory pressure

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.18.0) · [Trial and limits](experiments/persistent-experts.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.18.0/results.json)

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

**Persistent Expert Cache** is an [optional Metal experiment](../scripts/compact/README.md) for Strata Compact v3. It keeps hot expert rows within the existing buffer while the model is loaded. Standard installations keep using the existing HTTP server.

On a 16 GiB M1 Pro the 35B writer stopped under pressure. The authorized 1.5B writer delivered the directed fix in the same run. **14/14 tests passed in a clean copy, 53.706 s overall.**

## MODAI 6.17 · Check a local writer before it reads the task

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.17.0) · [Reproduce the tests](experiments/inference-readiness.md) · [Measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.17.0/results.json)

**Inference Readiness Gate** asks a loaded Strata model for a short, tool-free answer before Auto Mode sends the project prompt. On macOS it also samples memory, paging and thermal pressure. Start your local Strata server first and replace the example ID with one shown by the first command.

```bash
modai --strata-models
modai --readiness --model strata:qwen4-35b-a3b-compact
modai --memory-trace "modai/models/experience.py"
```

**Neural Memory Engine v4** links a test failure to a later verified repair. On a directed Python task, Qwen2.5 Coder 1.5B initially passed 13/14 tests. A retry passed 14/14. On the next attempt MODAI rebuilt the previously verified condition from the new proposal, matched the file digest and ran all checks again. The repeat used one model call and passed 14/14 in a clean copy.

**16 GB Mac recommendation** — use a small writer for project work. Our [Adaptive Expert Streaming lab](../scripts/compact/README.md) ran Qwen4 35B Compact v3 from the internal SSD. The short check passed in 43.21 seconds. The coding request paused under active swap pressure before producing a patch. The optional engine experiment is distributed as source only. MODAI leaves existing Strata, llama.cpp, Ollama and LM Studio installations in place.

## MODAI 6.16 · Stop repeating a failed Python patch

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.16.0) · [Reproduce the experiment](experiments/failed-patch-memory.md) · [Run data](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.16.0/results.json)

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

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.15.1) · [Native build, measurements and limitations](experiments/predictive-rotation.md)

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

- **Predictive Expert Cache** is opt-in with `--predictive-cache` and the [separate native build](experiments/predictive-rotation.md). It learns frequent expert transitions, adjusts eviction priority and bounds SSD read-ahead. Check the native activation receipt. Stock llama.cpp continues with its ordinary cache.
- **Neural Memory Engine v3** links verified repairs to their imports and tests. Use `modai --memory-trace "src/cart.py"` to inspect relevant evidence. Leave project memory enabled to learn across runs.
- **Measured routing** compares successful deliveries and resource observations for comparable local writers. Use `modai --auto-model --explain-model --no-internet "Fix src/cart.py"`. Explicit models remain pinned.

## MODAI 6.14.0 · Adaptive Expert Cache and Neural Memory Engine v2

[Download for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.14.0) · [Design, evidence and limits](experiments/adaptive-ssd.md)

### Run a local model from an external SSD

Install the [matching llama.cpp tools](experiments/ssd-magnitude.md#reproduce-locally). Register your model directory once using `modai storage add "/Volumes/My Drive/Models"`. Use the first GGUF shard. In a trusted Git project, inspect the plan first.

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

[macOS release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.13.0) · [SSD experiment and limits](experiments/ssd-magnitude.md)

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

**Experimental Qwen4 Auto Mode on Apple Silicon.** Install the matching [llama.cpp binaries](experiments/ssd-magnitude.md#reproduce-locally) and check `ssd_profile_available` first. Only authorize commands in a project you trust. The Metal estimate excludes other active RAM. The optional automatic resume flag keeps waiting for a quiet admission window within the task deadline.

With automatic resume and a 512 MiB expert cache, MODAI uses a single CPU thread and small Metal batches. It checks memory pressure again after loading. If the system stays busy, follow the saved session's resume command. A successful load alone does not mean a patch passed its tests.

```bash
# From the trusted Git project, with MODEL set above
modai --metal --ssd --gguf "$MODEL" --num-ctx 4096 --expert-cache-mib 512 \
  --auto-mode --resume-automatically --max-hours 1 --allow-write \
  --trust-project-commands --no-internet "Reproduce the failing test and fix the bug"
```

For a separately running Magnitude service, `modai --magnitude-models` lists its local IDs. [Transport details and measured results](experiments/ssd-magnitude.md#optional-magnitude-transport).

## MODAI 6.12.0 · Build a local Python CLI on Apple Silicon

[Download the macOS pilot](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.12.0) · [Reproduce the experiment](experiments/metal-auto.md) · [Download the starter project](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.12.0/metal-fixture.zip) · [Review the 14 checks](experiments/metal-fixture/)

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

[Download the macOS developer pilot](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.11.0) · [Watch the terminal walkthrough](https://wearetheartmakers.github.io/modAI-local/#repair) · [Results, retries and limitations](experiments/independent-lab.md)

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

Choose a fresh output directory for each run. The original checkout stays untouched. Tests execute with your local account privileges. The lab supports two pinned Python projects, Inflection and Boltons. For your own project, use [Auto Mode](experiments/independent-lab.md#your-own-repository).

**On a busy Mac** the optional `--warm-file` reads a GGUF gradually and records the setup time. The OS can reclaim these pages. If the model still cannot load, let the host settle. The video shows a measured Qwen2.5-Coder 1.5B run. The file name above illustrates how to supply your own local model.

**Manage a small machine.** A verified edit can be rebuilt from current code when its inputs still match. Every check runs again. On Python projects, documentation-only commits can also retain learned strategy rankings. `--trial-token-budget 6000` sets a local launch estimate for staged discovery or alternative comparisons. Allow for tokenizer variance and the cost of the first alternative. Mandatory verification stays enabled.

## MODAI 6.10.0 · Verified repair trials and design continuity

[Coding results and technical map](experiments/strategy-trials.md) · [Five website trials](experiments/design-continuity.md)

**Try it in a project.** Run `modai` in its folder. Press Esc to leave a settings screen without filling in every field. In `modai --shell`, type `/a` to see matching commands. Use `/ask` for a question without file tools. The model menu shows the context limit reported by LM Studio.

**Compare two repairs.** Use a clean Git checkout with a failing pytest test. Review the project's test commands before granting permission. Substitute your own model ID, file and requirement.

```bash
modai --alternatives 2 --allow-write --long-memory --trust-project-commands \
  --model lmstudio:qwen2.5-coder-1.5b-instruct --num-ctx 8192 \
  "Fix billing.py. Change only the return expression so it includes every item."
```

MODAI tests candidates in isolated copies and replays each eligible patch on a fresh copy. Inspect `selected` in `comparison.json` before applying a patch. If nothing qualifies, selection stays empty. With a fixed model, verified results from other tasks can change the strategy order. Every candidate still has to pass. [Reproduce the exact benchmark](experiments/strategy-trials.md#reproduce-the-coding-comparison).

On one 16 GB M1 Pro fixture, Qwen2.5-Coder 1.5B produced the same verified patch in three consecutive release runs. Median wall time was **24.70 seconds** and median local usage was **12,087 tokens** across four calls. Intermediate runs also failed. These figures cover one small repair.

**Continue a design.** MODAI saves the owner's answers, asks for missing items, checks heading styles, and catches dropped facts and mismatched prices in common HTML cards. The browser checks include narrow screens. [See results and limitations](experiments/design-continuity.md).

### Claude designs the website, a local model continues it

[Original design trials in 6.9](experiments/design-intelligence.md)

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

[Terminal trials and limits for 6.8](experiments/conversation.md)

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

[Reproduce the 6.7 Boltons and Inflection experiments](experiments/project-replay.md)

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

[Earlier two-file experiment](experiments/task-discovery.md)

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

[Reproduce the 6.5 two-file repair and memory tests](experiments/staged-repair.md)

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

Start with a trusted Python Git repository and a completed, isolated Auto Mode run that changed one source file and passed clean pytest delivery. **Before applying its patch**, review the diff and choose a regression test. Use the run ID shown by MODAI. The example names below refer to the [controlled version-ordering regression](experiments/model-transfer.md). The current MODAI release already passes this test and correctly refuses to learn it as a new failure.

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

[Read the real Codex and Claude transfers to Qwen and Gemma](experiments/model-transfer.md) · [macOS install](GUIDE.md#install-modai-on-macos)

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

[Read the pilot measurements, interruptions and limits](experiments/decision-pilot.md). These runs cannot establish a general speedup or guarantee unattended overnight completion, error-free code or billion-token recall.

## MODAI 6.1.1

Try a small local repair before pointing MODAI at your project. From an installed terminal run `modai demo --auto-model` with a local writer available. If you have a GGUF or a specific server model, use the [explicit examples](#first-local-repair). Model selection never authorizes cloud access. A model-backed demo saves its project under `~/.modai/demos/`. Each new demo creates a different folder. If your terminal closes or the Mac restarts, run the following from any directory.

```bash
modai demo --list-runs
```

This read-only command lists up to ten recent saved demos with a Studio command. For an unfinished demo, check that the old process has stopped and the folder is still trusted, then run the printed continuation command. The terminal needs the same user and MODAI installation data. A managed upgrade keeps these records. Avoid putting HOME or the data directory in temporary storage. Earlier temporary projects can only be listed while the original files are present.

In a 4,096-token local cart exercise on a 16 GiB M1 Pro, the 6.1.1 candidate resumed a Qwen2.5-Coder 1.5B session, discarded a displayed tool example and requested a new schema-constrained call from llama.cpp. The patch passed two tests and six acceptance checks, then clean replay. The successful attempt took 81.83 s including 2.16 s of clean verification. Gemma 4 E2B also passed after preloading and a quiet interval. On macOS, low-memory Auto Mode now checks for stable memory after it loads an LM Studio model. See the measurement notes for earlier interruptions, preload time and code review findings.

Studio keeps desktop actions on the Mac. In 6.1.1, a paired phone that sends a standard JSON note to the desktop-only endpoint receives a 404 response reliably, even when the request body arrives separately. No note is saved.

[**Watch the 1:06 phone walkthrough**](https://wearetheartmakers.github.io/modAI-local/#mobile) · [Türkçe altyazılı izle](https://wearetheartmakers.github.io/modAI-local/tr.html#mobile) · [6.1 measurements and limitations](experiments/neural-memory.md)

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

[MIT license](../LICENSE) · Copyright © 2026 Baran Güleşen · [Studio guide](STUDIO_6.md)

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

For phone monitoring on a trusted LAN, configure your phone-trusted TLS certificate once using the [pairing guide](STUDIO_6.md#private-phone-control). Launch `modai remote`, scan the two-minute QR code, compare six digits and approve on the Mac. To allow task messages, add `--studio-tasks`. To share eligible code previews, add `--studio-diff`. You can revoke a paired phone at any time.

**Resource protection.** Local Auto Mode monitors model calls while they are in flight. On macOS the guard checks active swapping, free memory, CPU load and thermal state. A wall-clock limit also covers streaming responses. A stopped call cannot apply a late tool edit. Check the saved session before resuming. [Thresholds and limitations](STUDIO_6.md#continuous-resource-protection)

### First local repair

Auto Mode now uses task-specific calibration, live tool behaviour and verified project results when choosing eligible writers. It can pause under sustained Mac load. Run `modai --check-logins` to inspect native client sign-in status. This check does not grant cloud access. [Studio 6](STUDIO_6.md) adds optional verified diff review and private LAN task control.

Try a disposable exercise with Git, llama.cpp's `llama-server` and your own local model. Replace the path before running.

```bash
modai --list-models
modai demo --gguf "$HOME/Models/coder.gguf"
```

With a running local model server, use `modai demo --model lmstudio:google/gemma-4-e2b` or your local Ollama model ID. `modai demo` alone prepares an example without running a model. Each invocation makes a fresh Git project with a discount bug. The preparation-only example uses a temporary directory. The model variant authorizes local edits and tests in an isolated copy with a 4,096-token context and an explicit sum check. The terminal prints a Studio command for the demo project. Review the saved diff before reusing the approach on real code.

[Report a reproducible problem](https://github.com/WeAreTheArtMakers/modAI-local/issues/new/choose) · [Share a local model result](https://github.com/WeAreTheArtMakers/modAI-local/discussions) · [Copyright © 2026 Baran Güleşen](../COPYRIGHT)
