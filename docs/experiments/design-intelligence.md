# Claude designs, a local model continues · Website trials for MODAI 6.9.0

MODAI 6.9.0 developer pilot, 18 December 2026. [Download the trial record](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.9.0/design-trials.json).

## What failed before

The same request was used throughout: a one-page website for a fictional bakery, Sunrise Bakery. Earlier in the 6.9 cycle, a recorded walkthrough built it with Gemma 4 E2B. The page worked, but it looked like a template. We repeated the task with stronger models:

| Writer | How | Result |
| --- | --- | --- |
| Qwen3.5 9B (LM Studio, 16,384 context) | Long task text, one run | 540 s. Only `index.html` was written; `styles.css` was cut off when the reply ended. The Mac had about 110 MB of free memory during the run. NEEDS ATTENTION. |
| Qwen2.5-Coder 7B Instruct (MLX 4-bit, 4.3 GB) | Same task, three runs | 194 s, 174 s and 141 s. Run 1 wrote a skeleton. Run 2 wrote both files with text contrast of 1.79:1. Run 3 left three sections that only said "… will be added here". MODAI's new check caught it. All three NEEDS ATTENTION. |
| Claude Sonnet 5.5 through `/model claude` | Same task | Correct and checked, but plain: a clean template with no point of view. |

A small local model could not design the site, and Claude without direction made a generic one. That gave us the 6.9 split: a cloud model makes the design decisions, and the local model continues within them.

## What 6.9 changes

- **Brand interview.** A request to create or redesign a website asks three questions first: what you sell, how it should feel, and where and when. Enter skips a question. The answers become facts the page must use, and only skipped facts may be sample copy.
- **Art direction from a dated trends reference.** Opus 5.5 gets `resources/skills/landing-page-design/references/trends.md`, dated and sourced, and proposes three strongly different directions. Each has a palette, fonts, a layout signature and one signature moment. You pick one in a menu. `/design trends` rewrites the reference from current sources into `~/.modai/design/trends.md`.
- **A handoff a small model can follow.** The builder puts every colour, font, spacing step and radius in `:root` tokens. It also writes `DESIGN.md` with an "Adding a section" skeleton.
- **A jury that separates defects from taste.** Opus reviews the mobile and desktop screenshots. A defect is breakage a visitor would notice: clipping, overlap, unreadable contrast or sideways scrolling. Defects always block delivery. An elevation is a matter of taste and earns at most two polish rounds. Past its review limit, a cloud-built page whose deterministic checks pass is delivered with the jury's notes.
- **Checks that keep later edits on the system.**
  - `design_system` refuses colours and fonts outside `DESIGN.md`.
  - `style_drift` compares the computed styles of existing elements with the baseline stored after the last run that passed. New elements are allowed.
  - Crude placeholders fail the page: "Placeholder:", "00" figures, "00:00" hours, "… goes here" and a repeated "Sample content" note. Only text the run introduced is counted.
- **Scaffolding for local edits.** For an "add …" task on a page, the local model receives:
  - the page;
  - one exact anchor line to insert before;
  - the page's own section skeleton;
  - a reminder not to repeat the "Sample content" note.

  An insertion that is already in the file is refused. A task that only prints code is asked once to edit the file. A closing note that reads like a plan is replaced by MODAI's own summary.
- **Limits by model location.** MODAI's limits that keep this computer responsive apply to local models only: the context window, write-chunk size, memory guards and the repair-turn cap. A Claude run gets 160,000 tokens of context, 60,000-character writes, eight repair turns and four jury reviews. A local run keeps three repair turns and two reviews.

## Trials with Claude as the designer

**Setup:** a 16 GB M1 Pro, Claude through the Claude Code subscription (Opus 5.5 and Sonnet 5.5), LM Studio for the local model. A script drove the real `modai` terminal in an empty scratch folder. The request was "make me a website for my bakery, Sunrise Bakery". Times and tokens are from each run's `state.json`.

| Run | Direction | Writer | Time | Cloud tokens | Outcome |
| --- | --- | --- | --- | --- | --- |
| 1 | Crust Pop Maximal | Sonnet | 48 s | 6,314 | Stopped by a rate limit after the first file. Rate-limit and transient errors now retry twice. |
| 2 | Dopamine Crumb | Sonnet | 263 s | 172,852 | Jury 6/10 twice, mostly "unbalanced bento" comments. The run hit the old three-turn repair limit. |
| 3 | Dopamine Crumb ("BAKE LOUD") | Sonnet | 394 s | 381,116 | The strongest page of these runs, but the jury gave it 6/10 four times. It was not delivered. |
| 4 | Dopamine Bento Bakehouse | Sonnet | 361 s | 205,934 | Delivered. An earlier review scored it 4/10. The last jury reply did not match the schema, so the final review counted as unavailable. The page still said "Map goes here", which is now a failing placeholder. |
| 5 | Morning Paper, after the brand interview | Sonnet writes, Opus directs and reviews | 335 s build + 175 s directions | 243,985 | An editorial broadsheet: a huge Fraunces masthead, the owner's six prices with dotted leaders, the Moda/Kadıköy address and real opening hours. It has no placeholders. The jury scored 4, then 6, and failed it under the old rule. |

Run 5's answers to the interview were:

- products with prices;
- "warm, a little cheeky, early-morning light, proudly local";
- an address in Moda, Kadıköy, with Tuesday to Sunday hours and an email.

After run 5, the jury rules changed to the defect and elevation split above. Run 5 was not rebuilt under the new rule. Its baseline was approved by calling the same function a passing run now calls on completion.

## Trials with the local model continuing

The task in both trials was "add a This week's specials section to index.html with three seasonal bakes, following DESIGN.md". It ran with Qwen2.5-Coder 7B in LM Studio, no internet and no vision model. The visual review was therefore unavailable, and the deterministic checks decided.

**On run 3's page.** The first four attempts exposed the gaps this release closes:

1. The model printed the section in its reply and changed nothing. It was still marked completed.
2. It reprinted the whole page and ran out of reply tokens.
3. It was blamed for placeholders the page already had.
4. It inserted the same section 16 times.

After the fixes, the fifth attempt took 182 s, five turns and 73,060 local tokens. It added the section once, using the page's own cards and icons. Every check passed, including `design_system`.

**On run 5's page.** The attempt took 165 s, four turns and 40,016 local tokens. The model copied the section skeleton:

- the site's `section__title` heading;
- the margin note;
- the dotted-leader price list.

`design_system` passed, and `style_drift` found no existing element whose look had changed. The three products and their prices were invented by the model, because the task asked for "three seasonal bakes" without naming them.

## Limits

- Five cloud runs and two local continuations on one kind of site are not a benchmark. Design quality is judged by a model and by us.
- Jury scores varied between runs of similar pages. The jury now blocks only defects, so its taste mostly adds notes.
- Run 5 was not repeated under the final jury rule. Its baseline was approved by hand with the completion function.
- A local model still invents facts when a task does not give them. The local heading also left out the italic accent the masthead uses.
- A design run with Opus as director and jury used 244,000 tokens. On a Claude Code subscription this counts against its usage limits, and on an API key it costs money.
- The trends reference is only as current as its last refresh. `/design trends` needs the internet and a cloud model.

The full regression suite passed at the release commit on this Mac (1,589 tests) and in GitHub Actions. Locally, two memory-pressure cases pass only without the extra test plug-in this machine uses.
