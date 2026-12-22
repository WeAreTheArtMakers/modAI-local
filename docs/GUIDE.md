# MODAI guide

[README](../README.md) · [Changes by version](RELEASES.md) · [Türkçe kılavuz](KILAVUZ.md)

## Install MODAI on macOS

[Download MODAI for Mac](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/modai-macos.zip) · [Releases and SHA-256 checksums](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest) · [Türkçe kurulum](KILAVUZ.md#macos-için-hızlı-kurulum)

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

[![MODAI video guide](../site/cover-en.jpg)](https://wearetheartmakers.github.io/modAI-local/#video)

### Update MODAI

```bash
modai --version
modai --check-update
modai --update
```

The installed interactive menu checks GitHub for stable releases at most once per day while internet access is enabled. No project files, task text or model data go into this check. Set `MODAI_UPDATE_CHECK=0` or launch with `--no-internet` to skip the notice. Only `--update` installs a newer release. It verifies the GitHub asset digest, prepares a separate version and switches after a startup check. Configuration and sessions live under `~/.local/share/modai/data`, project notes under `~/.modai`. The previous release remains under `~/.local/share/modai/previous`.

### Resume safely on a busy Mac

Auto Mode checks sustained system load before starting a checkout, at adaptive inference checks and before clean delivery. If the CLI shows `delivery_pending`, wait for load to fall, review the project commands and run `modai --recover-delivery RUN_ID --trust-project-commands`. MODAI checks the saved patch and replays it without another model call. A paused candidate is never counted as a success. [Load thresholds and local replay](experiments/native-sessions.md)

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

With too few matches, the broader ranking gives project results double weight and caps older benchmark batches at six observations. Without usable evidence it falls back to calibration or the configured model. [Repository experiment and limitations](experiments/project-experience.md) · [Measurements](experiments/project-experience.json)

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

Only the named writers compete. Insufficient evidence selects the first listed writer. The tool does not switch providers after an error. Local and cloud histories stay separate. To resume, configure the original provider and model and follow the [cloud writer instructions](#use-an-api-model-as-the-writer) without a new candidate pool. [Measured release results](experiments/macos-540.md).

## Studio 6.0 verification and reports

Run `modai studio --studio-diff` for a read-only **Changes / Before / After** view of verified patch hunks. The default view omits source code. [Private phone control](STUDIO_6.md#private-phone-control) requires a trusted LAN and TLS. Enable `--studio-tasks` separately for new queued instructions or to guide a paused offline Auto Mode session.

From your project folder, choose a saved session in `modai studio`. Check its discovery progress, delivery time, and patch fingerprint, then preview and save the report. For the same report in a terminal, replace `RUN_ID` with the session ID.

```bash
modai --studio-report RUN_ID > modai-evidence.md
```

The report reads saved evidence without invoking a model or executing project commands. It omits the project name, paths, prompts, code and model identifier. Review it before sharing. A **Verified patch** describes a saved isolated run and its matching exported patch. It does not certify the current checkout. [Evidence rules, limitations and release plan](STUDIO_6.md)

## Cross-file repair memory in 5.10.0

Suppose `calc.py` imports `KEY` from `fields.py`, which gets the value from `settings.py`. Changing just `settings.py` can make yesterday's edit wrong. Local Auto Mode and `--repair-search` now group verified Python edits by the local modules they import, including indirect imports. In a four-commit example the two versions needed opposite edits. On each return visit the first candidate passed clean replay.

```bash
# Use a clean, trusted Python repository with a reproducible failure.
modai --repair-search --trust-project-commands --allow-write --search-budget 8
# Inspect a saved Auto Mode run.
modai --inspect-run RUN_ID
```

Look for `dependency_changed` in `solution_memory.reason` or `repair_memory.conditions`. It means the current function matches but no verified import snapshot matches. Old evidence without an import snapshot cannot rank an edit on its own. `exact` still requires verification. Set `MODAI_REPAIR_LEARNING=0` to opt out.

MODAI parses static Python imports in the project root and `src/` without loading project modules. It stores a digest. If the scan encounters a linked, unreadable or oversized dependency or exceeds its limits, normal search continues without that recommendation. Runtime imports, environment variables and installed package versions can still change behavior. [Measurements, limits and reproduction steps](experiments/dependency-memory-5100.md).

[Support MODAI on GitHub Sponsors](https://github.com/sponsors/WeAreTheArtMakers)

## When MODAI can reuse a repair in 5.9.0

The same line can need different fixes when an earlier statement changes. In a small Python project, the same failing test needed `n + 2` in one version and `n + 4` in another. With a one-candidate budget, 5.9.0 selected the correct edit on both return visits. [Read the experiment and its limits](experiments/repair-context-590.md).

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

In a small controlled project, a moved line took **one candidate instead of four** on the same revision. MODAI also reproduced an older two-method regression in its own repository without `--probe-inputs`. [See the measurements, model constraints and reproduction steps](experiments/solution-selection-580.md).

## Learn which tests to run first in 5.7.0

A fix to one Python method can break a test that calls it indirectly. MODAI now remembers that relationship even when the writer later repairs the mistake in the same session. In a controlled MODAI checkout, the relevant parameterized test was missing from the first four static suggestions. The next bad change reached that test first and stopped after **1.32 seconds**. [Read the experiment and its limits](experiments/change-history-570.md).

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

On a 16 GiB M1 Pro, three workers rechecked the same patch against all 810 tests in **233.25 seconds** with file timings, down from **279.72 seconds** with three workers on 5.5.0. The first isolated run took 247.82 seconds. These are individual runs under varying load. [See the controls, Gemma run and cloud checks](experiments/distribution-560.md).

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

**Small contexts.** The local archive, project decisions, relevant failures and digest-checked examples share a bounded extract. At 4,096 context tokens the extract has a 2,048-byte ceiling. This keeps the active prompt small even with a million-token history. Changed functions, previously reproduced cases and matching failed tests inform a short early check. A clean delivery still runs the full detected test suite. [Read the Mac measurements and limitations](experiments/continuity-550.md).

### Optional second opinion with one local writer

Add `--local-first` to a trusted local task to keep one writer. Run live research separately from this mode. To enable a read-only cloud opinion, configure a provider and model with `/cloud setup`, supply the [provider credential](#optional-cloud-assistance) and set the current positive input and output rates in `MODAI_CLOUD_INPUT_USD_PER_MILLION` and `MODAI_CLOUD_OUTPUT_USD_PER_MILLION`. Select the guarded privacy profile. The model used for writing stays local.

```bash
modai --intelligent --local-first --allow-write --trust-project-commands \
  --internet --allow-cloud --cloud-budget-usd 2 --cloud-review \
  "Fix the failing invoice test and verify the result"
```

A repeated eligible failure can request one suggestion for the next local attempt. With `--cloud-review`, a separate approval of the exact patch is mandatory before clean delivery. Without the flag, a successful local run needs no cloud call. The opinion includes up to 420 task characters, selected check names and a text diff of at most 3,200 bytes across six paths. An oversized task cannot be approved from a partial description. Sensitive paths and obvious secrets are screened. Only enable this for code you may send to that provider.

The USD limit uses the configured rates and a reservation before each request. Provider billing can differ. Unknown usage prevents another opinion. A rejection, missing response, oversized review or insufficient budget blocks a required approval. Inspect the saved attempt before starting a revised task. For a cloud writer or parallel local advisers, use the [other execution modes](#choose-who-writes-the-code) separately.

[View the Studio dashboard](experiments/studio-550.png)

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

On a 16 GiB M1 Pro at 4,096 tokens, Gemma 4 E2B passed the tool protocol. Qwen2.5-Coder 1.5B passed with structured assistance. Both produced the same verified patch for one synthetic missing-key bug. [Pilot, commands, failed attempts and limitations](experiments/preflight-pilot.md) · [Measurements](experiments/preflight-pilot.json)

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

On MODAI's own repository, Gemma 4 E2B and Qwen2.5-Coder 1.5B each produced a patch that passed all 932 tests on the benchmark revision. The first Qwen attempt failed and rolled back. In a separate two-test pilot, we deliberately cut two Qwen responses short. MODAI discarded both, rechecked memory and transferred the clean task to Gemma. Both tests passed in a 68.6-second run. [Reproduction, timings and limitations](experiments/adaptive-routing.md) · [Run data](experiments/adaptive-routing.json)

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

[Measured on a 16 GiB M1 Pro](experiments/local-calibration.md) · [Measurement record](experiments/local-calibration.json)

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

- The brief matches up to three topics locally, or you can repeat `--research-topic NAME`. It uses a curated [catalog](../modai/core/research.py) including Python algorithms, React hooks, library documentation and release notes. For supported packages it reads [PyPI release metadata](https://docs.pypi.org/api/json/) and shows simple version constraints from the project's `requirements.txt`. Check the installed runtime and lockfile before adopting newer APIs.
- If no topic matches the request, MODAI can choose one reference topic from the project root. It checks `pytest.ini` or `conftest.py`, recognized entries in `requirements.txt`, `tsconfig.json`, then `package.json`, in that order. The CLI marks this choice with `project →`. Check its relevance with `--research-only` or override it with `--research-topic NAME`.
- Only fixed public addresses leave the reference collector. It does not send a prompt, project code or credentials as a search query. Local research alone grants no cloud access. Existing cloud authorization, general browsing outside this mode and project script permissions are separate. Test scripts can access the network.
- The writer gets a bounded excerpt as untrusted reference data. The CLI prints the selected URLs. `modai --inspect-run RUN_ID` includes source status, fetch time, excerpt and digest. A source can be unavailable. If no usable reference is found, the research task stops before editing. A successful fetch does not establish applicability.
- After a successful patch and independent delivery replay, live excerpts become eligible for reuse in the same project for 24 hours. `--research` without `--internet` reads only this cache, including with `--low-memory`. The standalone preview never trains a model or populates the delivery cache. Old run records preserve their original evidence.
- Use vendor release information to plan supported updates and run regression tests. No dependency upgrade or installation takes place during research.

[Live documentation and offline reuse experiment](experiments/local-calibration.md#live-reference-and-offline-reuse)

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

These diagnostics use calls already made by protected pytest tests. They repeat a directory listing with different limits and compare equivalent regular expressions in ripgrep searches. A missing observation cannot pass. No `--probe-inputs` flag, target file or new test in the reviewed checkout is needed. The harness supplies these checks and narrows the edit choices. This is limited to supported API shapes. [Read the self-review and timing report](experiments/batched-delivery.md).

**Which tests run first?** In a trusted Python repair with protected tests, MODAI reads the changed functions from the Git diff. It follows imports and callers for up to three hops and runs up to four connected pytest cases with `-x`. If one fails, the writer gets the failure before running a more expensive check. If an identifier cannot be collected, the normal suite runs. Missing graph data, explicit pytest filters and a discovery cap disable this extra selection. A passing priority check cannot replace full clean delivery.

**How can passing tests reveal a new bug?** MODAI can replay an existing read with slightly smaller, exact and slightly larger character budgets. For a small temporary search fixture, it can compare an exact match count with a one-row reduction. These checks detected a missing final line, a clipped line reported as complete and a search limit that hid omitted results. The model chooses among predefined edit strategies or abstains. Later deliveries can replay up to six relevant checks from verified runs when the implementation changes again and the protected test still matches. This needs no `--probe-inputs`. [Read the method, measurements and limits](experiments/learned-delivery.md).

**How MODAI decides what to repair.** For a new, untargeted local solo review, MODAI connects Python functions to existing tests through imports and calls. It checks up to four hypotheses, with up to three related tests each. The first pass looks for locale-dependent reads of structured text, variable divisors and input conversions. It has a shared 45-second budget. Static matches only set priorities.

A test must fail consistently in separate clean checkouts before the model gets an edit request. If a normal control passes, MODAI can run the same tests with Python's `EncodingWarning` treated as an error only at the selected parser input lines. This checks a portability risk that a normal run may miss. MODAI replays the group after each edit, follows the same failure across up to three lines and runs the full suite for clean delivery. It skips the priority pass on resume, with a pytest selector or with `MODAI_REVIEW_MAX_TESTS` set.

If no candidate is confirmed, the resumable scan below continues. Repeated searches are skipped. A model claiming success without a reproduced failure cannot complete an open-ended repair. Use `modai --inspect-run RUN_ID` and look at `review_evidence` for the last 32 steps, including the hypothesis, test IDs, result and next action. An example sequence is `control → strict_encoding → clean_replay → candidate_verification → clean_delivery`.

On a 16 GiB M1 Pro, three separate reviews of MODAI produced five verified UTF-8 edits across the supervisor, report reader and Python repair code. Auto selection used Qwen2.5-Coder 1.5B in LM Studio. The first attempt missed a restart branch, which led to grouped replay. [Measurements and limits of the experiment](experiments/evidence-review.md)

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

On a 16 GiB M1 Pro, MODAI reached all 638 tests after two timeouts without `--probe-inputs`. It found no reproducible application failure and left the checkout unchanged. Rebuilding the graph of 185 unchanged files took a median 34.01 ms with the index, down from 394.04 ms. [Test conditions, results and the separate Qwen-to-Gemma repair](experiments/review-continuity.md)

**Optional input generation.** For a Python lookup that folds case and returns a list of labels, `--probe-inputs` can compare a tested string with a word from the root README. It checks the original and uppercase controls, then repeats a missing-label result separately. The writer can suggest a narrow character replacement. Review that assumption for your project's language with `modai --inspect-run RUN_ID`. A confirmed input failure skips the optional tracing pass. The isolated delivery check still runs the full discovered suite.

**Independent follow-up.** With no file, error, test or generated input supplied, Auto Mode found a new failure while copying source code containing Turkish characters. Qwen2.5-Coder 1.5B chose a one-line UTF-8 fix using 197 local tokens. Clean delivery passed in 276.10 seconds out of 475.96 seconds total. [Attempts, developer changes and measurements](experiments/parallel-delivery.md).

If a trusted, untargeted review keeps reading the same unchanged lines, MODAI asks for a search. If that search yields nothing useful or the inspection budget runs out without a confirmed failure, it stops for review. A follow-up scan of the fixed repository found no second reproducible defect within the time limit. This is an inconclusive result.

**Measured on MODAI itself.** With no generated inputs, file hints or test selection, the harness reproduced a queue failure. Qwen2.5-Coder 1.5B in LM Studio chose two UTF-8 edits over two turns using 411 local tokens. The clean delivery check took 543.29 of 653.24 seconds. [Results and limits](experiments/independent-review.md).

**Previous experiment with generated inputs.** On a 16 GiB M1 Pro, automatic selection chose Qwen2.5-Coder 1.5B in LM Studio. The general request alone did not produce a patch. After adding a targeted check for documented spellings, MODAI repaired a Turkish lookup in one line with 389 local tokens. Independent verification took 384.11 of 403.32 seconds. [Read the experiment and its limitations](experiments/repository-self-review.md).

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

For one failing Python function whose specification is known, use the [reproducible cart example](experiments/gguf-delivery.md). With `--mode solo --isolate --allow-write --trust-project-commands --acceptance prices.py:total --oracle sum --finish-on-pass`, a single edit passed both verification rounds and independent replay in **31.34 seconds** on a 16 GiB M1 Pro. The prompt supplied the exact fix. The original Gemma E4B Auto Mode trials paused under active swap pressure. The [later local comparison](experiments/local-calibration.md) uses smaller weights.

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

Use `modai --inspect-run RUN_ID` to see `pytest_impact` → `details.remembered` when tests were recalled and `delivery.recalled_diagnostics` when earlier checks were replayed. [Reproduction and timing report](experiments/verification-memory.md).

### One automatic retry after a pytest timeout

In a trusted, isolated Auto Mode run, MODAI saves the first timeout before checking macOS memory, swap activity, CPU load and the remaining task time. If pytest is the only project command and its process timeout is the only failure, MODAI can run the same patch **once more** in a fresh Git copy. It checks the original commit, patch hash and protected tests, then runs the entire suite without another model call. An assertion failure, a worker crash or a timeout message printed by a test cannot trigger this retry.

The task deadline stays fixed. Adaptive retries use at most two workers. Missing telemetry, sustained pressure or too little time leaves the candidate for inspection. Set `MODAI_DELIVERY_RETRY=0` to turn this off. Use `modai --inspect-run RUN_ID` to check `delivery.first_attempt`, `recovered_from_timeout`, `total_seconds` or `retry_skipped`. Only a complete pass allows export.

**Self-review without `--probe-inputs`.** A new check reproduced two errors in `read` and `grep`. Embedded form feeds and Unicode separators could change line numbers or clip a match. The harness generated the examples and applied the local model's choice of line handling. Under pressure, Auto Mode skipped the retry. A separate two-worker recheck of the same patch passed 724 tests and both examples in 528.61 seconds. [Self-review, controlled recovery and cloud comparison](experiments/timeout-retry.md).

### How MODAI learns a delivery timeout

**Earlier self-review on a 16 GiB M1 Pro.** With LM Studio and Qwen2.5 Coder 1.5B, Auto Mode repaired three read and search bugs on the previous revision. The full 690-test suite passed in a clean copy. System load led to one worker and a 900-second budget. The pytest stage took 843.10 seconds. [See what the model and harness each did](experiments/learned-delivery.md).

Leave `MODAI_PYTEST_TIMEOUT` unset to use the learned budget for a full clean pytest run. MODAI keeps up to 12 recent durations and timeout observations per workspace, privacy profile and Python environment. It favors runs with the same worker count. A timeout gives a lower bound on the time needed. The automatic budget ranges from 600 to 900 seconds, subject to any earlier task deadline. A large suite forced to run serially by resource pressure gets 900 seconds. An explicit `MODAI_PYTEST_TIMEOUT` of 1–900 seconds overrides the estimate.

```bash
modai --performance
modai --inspect-run RUN_ID
```

The performance panel shows the latest clean delivery with runtime data, including its duration, result and number of earlier checks replayed. It also shows the last saved budget, the 90th percentile of successful sample times and recent timeouts. Inspect `delivery.pytest_budget`, `delivery.timings`, `delivery.recalled_diagnostics` and the candidate's `pytest_impact` check for details. Stored durations contain no code or test output.

### Faster clean delivery for independent pytest modules

In one repeat on a 16 GiB M1 Pro, the same patch, one worker, 690 tests and three extra checks took **832.00 s** for clean delivery, down from **850.48 s**. The observed difference was 2.17%. System load varied. [Measurement details](experiments/verification-memory.md).

**Earlier 604-test measurement on a 16 GiB M1 Pro.** Rechecking the same patch on the same commit with all 604 tests took 428.20 seconds with one worker and 294.87 seconds with two. That is 31.1% less wall time in one comparison. [Method, limitations and self-review results](experiments/parallel-delivery.md).

In a later run, two workers took 265.69 s and four took 286.09 s for the same patch under changing load. More workers can slow delivery. For supported groups, three findings now share one complete suite run. [Measurements and limitations](experiments/batched-delivery.md).

MODAI's own `pytest.ini` opts into `delivery_workers = adaptive`. Other projects keep their usual pytest command by default. To try parallel delivery for a saved patch, use a trusted checkout with independent test files and `pytest-xdist` installed in MODAI's Python environment.

```bash
MODAI_DELIVERY_WORKERS=adaptive modai --verify-delivery RUN_ID --trust-project-commands
MODAI_DELIVERY_WORKERS=2 modai --verify-delivery RUN_ID --trust-project-commands
MODAI_DELIVERY_WORKERS=1 modai --verify-delivery RUN_ID --trust-project-commands
```

**If the timeout remains unresolved**, keep the original isolated checkout and run directory. Inspect `modai --inspect-run RUN_ID`. Once memory pressure eases, run one of the commands above from the same clean repository. Use two workers only for independent test modules. The manual recheck preserves the original report, so save the new output separately. [Earlier two-worker recovery of 709 tests](experiments/delivery-709-recheck.json).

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

In [three controlled Gemma trials](experiments/self-audit.md), two repairs passed their tests. In the third, a repeated cut left the second file unchanged and its test correctly stayed red. Before applying a patch, review the diff and rerun the unfiltered suite in a clean copy.

### Audit a Python repository with Gemma

Start LM Studio's local server and install the model. Run this in a clean Git checkout whose code and tests you trust. The command allows local execution, including imports and calls with generated arguments. Use a disposable environment for projects that can touch external services or real data.

```bash
modai --auto-mode --allow-write --trust-project-commands --probe-inputs \
  --mode solo --low-memory --model lmstudio:google/gemma-4-e2b \
  --num-ctx 8192 --cycles 1 --max-hours 0.5 \
  "Find and fix one reproducible bug. Preserve valid behavior and leave tests unchanged."
```

`--probe-inputs` is an optional local foreground check for open-ended tasks. It looks for direct Python assertions that pass literal strings to an imported function with both successful and `None` results. It perturbs numeric fields, replays a crash separately and treats returning `None` as a **hypothesis** to review. The low-memory writer can propose up to eight replacement lines at the observed location. A failing example stops that candidate before the expensive suite. A passing example still requires normal verification. If neither a crash nor a spelling mismatch is reproducible, ordinary inspection continues. For a known target use `--acceptance` instead.

Use `modai --inspect-run RUN_ID` to review the isolated changes. Check the [self-audit measurements](experiments/self-audit.md) for the difference between model discovery and automated input testing.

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

On a 16 GiB M1 Pro, Gemma 4 E2B finished the background cart case in **62.281 seconds** with **5,170 local tokens**. In a separate four-step Git fixture it delivered one cumulative patch in **270.234 seconds** of summed task time, with **22,472 local tokens** and **zero cloud tokens**. The final replay passed all four tests and hidden integration checks. [Evidence, real-repository trials and scope](experiments/completion.md).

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

[Measured repairs, retrieval and limitations](experiments/autonomous.md) · [Git history queries](experiments/git-history.json)

**Türkçe kısa kullanım** · Temiz ve güvendiğiniz proje klasöründe yukarıdaki komutu çalıştırın. Görevi Türkçe yazabilirsiniz. Terminali kapattıktan sonra aynı klasörde `modai --jobs` ile durumu kontrol edin. `modai --inspect-run RUN_ID` ile test kanıtlarını inceleyin. Başarısız yamalar tekrar denenmeden önce geçmiş sonuçlar kontrol edilir. Mac oturumunu açık tutun. Önce 30 dakikalık bir sınır ve iki ek deneme kullanın. Süreyi yalnızca ilerleme varsa uzatın.

### What ran overnight

[Eight-hour results](experiments/soak-8h.json) · [Method and limitations](experiments/replay.md) · [Live panel run](experiments/panel-smoke.json)

On a 16 GiB M1 Pro, LM Studio and Gemma 4 E2B completed **48/48** scheduled cart repairs over eight hours. Each ran in a fresh Git copy at a 6,144-token context. All 48 patches passed hidden-input replay and applied cleanly in dry runs. The originals stayed clean. Median trial time was 75 seconds. Local usage totaled 501,655 tokens across requests, with zero cloud tokens.

The clock included idle time between ten-minute starts. Active trial time totaled about 79 minutes. These were variations of one fault with a known sum oracle. The soak used the frozen [starting revision](https://github.com/WeAreTheArtMakers/modAI-local/commit/fe9fae602b6adb5627132143ba92a7e6845688f9). The new controls and recovery paths were tested separately. One continuous eight-hour coding task and a million-token native context remain untested here.

[Repository results](experiments/repository-replay.json) show that 98 of 100 historical faults reproduced with their upstream fixes. In a separate ten-case experiment with the faulty line identified, Gemma’s free-form proposals passed 0/10. Bounded edit search passed 3/10 on repeat testing. Two had only one candidate. The model ranked the passing option first in the third.

[Run the 100-case repository lab and eight-hour soak](experiments/replay.md). These optional experiments require additional disk space and time. The repository lab uses Docker.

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

The optional CLI benchmark below checks the session first and excludes environment API keys. It stops on an API-key, signed-out or unknown status. It uses a fixed prompt and can consume plan quota. `--cloud-coder` continues to require separate API credentials. MODAI does not import subscription tokens. [Measurements and limits](experiments/native-sessions.md)

### Compare cloud coding quality

Run either command from the MODAI source directory. The first uses configured API keys. The second uses signed-in Codex and Claude CLIs. Both can consume quota. Use `--provider openai` or `--provider anthropic` for one model. Use an absolute path outside the project for `MODAI_CODEX_CLI` or `MODAI_CLAUDE_CLI` if needed.

```bash
python -m scripts.benchmark_cloud --transport api --allow-cloud
python -m scripts.benchmark_cloud --transport cli --allow-cloud
```

The benchmark sends a fixed two-function prompt for `gpt-6.3-astra` and `claude-opus-5-5` without attaching your project. It checks generated code in a limited child process. Run it in a disposable environment. Compare request time, reported tokens, 38 functional checks, the same checks with only the allowed builtins and three extra invalid inputs. Check `model_confirmed` before attributing results to a model. [Measured CLI results and limits](experiments/timeout-retry.md).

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
is not a full WCAG or premium-design certification. See [reviewed skill sources](SKILL_SOURCES.md)
and [phase architecture](HARNESS_ARCHITECTURE.md).

### Reliability and domain skills

The Code Virtuoso now loads up to two domain skills for obvious tasks without a planning request. A landing page uses `landing-page-design` and `frontend-engineering` in the same SOLO session. Nine curated skills cover frontend, Python, debugging, web research, Web3, finance, accessibility and security. See [Skills guide](SKILLS.md).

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

Current measured local performance and known limitations are recorded in [Harness audit](HARNESS_AUDIT.md). These are measured examples, not speed or design-quality guarantees.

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

Older keys remain readable. `max_total_tokens` is retained as the storage/CLI compatibility name for the **cloud-only** budget. See [Migration from Orchestrator](MIGRATION_FROM_ORCHESTRATOR.md).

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

Built by We Are The Art Makers. [Project website](https://wearetheartmakers.com) · [Third-party notices](../THIRD_PARTY_NOTICES.md)
