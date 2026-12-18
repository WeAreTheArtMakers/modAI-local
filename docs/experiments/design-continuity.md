# Claude designs, a local model continues · Five businesses for MODAI 6.10.0

MODAI 6.10.0, 18 December 2026. [Download the benchmark record](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.10.0/design-bench.json).

## What 6.9 left open

In the 6.9 trials, a local model added a section to a site Claude had designed. Two things went wrong:

- It invented the three products and their prices, because the task asked for "three seasonal bakes" without naming them.
- Its heading used the site's class, but not the italic accent every other heading had.

There were open questions too. Did the flow work for businesses other than a bakery? How much of a design run's cost was the jury? Could a local run get a visual check at all?

## What 6.10 changes

- **The owner's facts stay with the site.** MODAI saves the interview answers in `.modai/design/facts.json`, and later edits receive them.
- **Missing facts are asked for.** If a change task asks for things it does not name, MODAI asks one question first: which ones, with prices? Enter writes sample items without prices, and Esc cancels.
- **Invented facts fail the page.** On a site MODAI designed, a run that adds prices, clock times or phone numbers the owner never gave fails. A "Sample content" note that labels them lets the page pass.
- **New headings follow the page's pattern.** That means the class every section heading shares and the accent they all use. The local model is told the pattern before it writes, and `design_system` checks it afterwards.
- **Components to copy.** `DESIGN.md` holds copyable HTML for each component.
- **A safer recipe for adding a section.** It now names the section ids already in use and any existing section like the requested one. A hero without a heading no longer lends the next section's heading to the pattern.
- **A visual preview of the directions.** The three art directions open as one preview page, each a small hero in its own palette and fonts.
- **A fresh trends reference.** If the reference is more than 30 days old, MODAI offers to refresh it first.
- **A visual check without a vision model.** The browser check finds text cut off by a box that hides overflow, text pushed past the left edge of the window, and blocks of text lying on each other. Tickers, carousels, flip cards and positioned stickers are left alone. A local vision model of about 6 GB would not fit next to the 4.3 GB writer on a 16 GB Mac.
- **Less cloud cost.** A cloud request no longer resends the full text of files written before the last three model turns; the files are on disk, and the session record keeps everything. Only the first jury review uses Opus. A polish round that leaves the screenshots unchanged, or that uses up its turns, is delivered with the jury's notes after the checks run again.

## Where the cost of a design run went

The 6.9 "Morning Paper" run used 228,000 input tokens. Each model turn resent the whole conversation, and the input grew by 15,000 to 23,000 tokens a turn. Most of that growth was the page and stylesheet written in the first turns. The four jury reviews took about 27,000 tokens, around 12% of the run. Cutting old file bodies therefore saves more than a cheaper jury does.

## The benchmark

`scripts/design_bench.py` drives the real `modai` terminal through the whole flow for five kinds of business:

1. Switch to `/model claude`, make the request, answer the three interview questions and take the first art direction. Claude builds the site.
2. Start a new process on the local model. Ask for a section with unnamed items, such as "add a Treatments section to index.html with three treatments, following DESIGN.md", answer MODAI's question about them, and let the local model add the section.

Setup: a 16 GB M1 Pro, Claude through the Claude Code subscription, and Qwen2.5-Coder 7B Instruct (MLX 4-bit) loaded in LM Studio with a 16,384-token context. Every number comes from MODAI's own run records.

### First pass: what it found in MODAI

The first pass ran while the changes above were still being finished, and it failed for reasons inside MODAI:

| Business | Direction | Claude build | Local continuation |
| --- | --- | --- | --- |
| Bakery | Morning Paper | NEEDS ATTENTION after 14 turns: menu clicks failed on mobile | completed, owner's prices used |
| Dental clinic | Calm Harbour Editorial | NEEDS ATTENTION: jury 5, 6, 6, 7 | NEEDS ATTENTION after 13 turns: duplicate ids |
| Illustration studio | Ink Riot | NEEDS ATTENTION after 18 turns: clicks on #work and #top failed | completed |
| Bookkeeping app | Ruled Ledger Editorial | completed: jury 6, 6, 6, 6, delivered with notes | completed, the owner's quotes used |
| Seafood restaurant | Long Lunch Edition | NEEDS ATTENTION: one polish request, turns used up | completed |

The causes, all fixed and covered by regression tests:

1. **The skip link blocked the menu.** The browser check clicked the visually hidden "Skip to content" link first. Once focused, the link grew over the menu, so the next clicks on "Menu" and "Moda" timed out. A visitor tapping the menu never has that link focused. Focus is now released after every click, and hidden skip links are not clicked. That covers 1-pixel links and links parked above the page (`top:-6rem`, as on the illustration site).
2. **The jury called taste a defect.** Later reviews returned "defects" that were the elevations word for word ("the right third is empty: make the hero a 12-column grid …"). A defect must now name breakage a visitor sees; anything else becomes an elevation. On the last review a cloud run may have, a page whose deterministic checks pass is delivered with the notes.
3. **The recipe led to a duplicate section.** The dental page already had "Treatments & prices" with `id="treatments"`. The local model copied that section, ids and all, and spent thirteen turns on the duplicate. The recipe now names the ids in use and points to the existing section.
4. **Trimming read results caused a reading loop.** The first version of the token cut also removed old read results. MODAI's read cache answers a repeated read with "reuse the previous result", which no longer existed, so Claude read the same two files for eight turns. Only write bodies are cut now.
5. **A spent subscription allowance looked transient.** When the allowance ran out during a later run, MODAI reported it as a transient error and retried each request twice. The CLI's wordings ("hit your limit · resets 11am") and plain-text errors are now classified as `usage_limit`, which is not retried.

The first take of the video recording found two more problems, both fixed:

- **A "malformed" tool call ended a healthy Claude run, twice.** In both takes, the reply after a jury defect was rejected as malformed JSON, and the run ended. The likely causes are two complete calls sent one after another, or a tool this phase does not grant; MODAI did not keep the rejected text, so the record does not show which. MODAI had asked again only when a reply looked like a wrapped call. Now a reply with several complete calls is run in order. A call to a tool that is not granted is answered with the tools that are. Any other malformed call gets up to two corrections that name the problem.
- **The overflow hint missed the rotation.** A rotated "stamp" stayed 26 pixels wider than the phone through three repairs that set `max-width` and `box-sizing`. A transform widens the drawn box, not the layout box, and the overflow hint now says so.

### Second pass: final code

The second pass ran the five businesses again with the fixes above:

| Business | Direction | Claude build | Jury | Build time · cloud tokens | Local continuation |
| --- | --- | --- | --- | --- | --- |
| Bakery | Morning Edition | completed | 6, 8, 8 | 257 s · 183,462 | completed in 304 s with the owner's three prices |
| Dental clinic | Harbour Morning Editorial | completed | 7, 6, 8 | 191 s · 131,602 | see below |
| Illustration studio | Riso Print Shop | NEEDS ATTENTION | 6, 5, 7 | 244 s · 205,525 | see below |
| Bookkeeping app | Ruled Paper Ledger | completed | 7, 8 | 226 s · 163,667 | completed in 139 s with the owner's quotes |
| Seafood restaurant | Whitewash Table | completed | 6, 6, 7, 7 | 207 s · 192,206 | NEEDS ATTENTION after 550 s |

- **Four of five Claude builds were delivered.** In the first pass, one was. The builds averaged 175,000 cloud tokens, against 196,000 in the first pass and 244,000 for the 6.9 "Morning Paper" run.
- **The illustration studio was held for a real reason.** Its risograph-style red and blue offset shadows made the section headings hard to read, and the illustration covered the hero title. The jury found both, and Claude did not fix them within its turns.
- **The restaurant's new section broke the layout.** The section the local model added was 20 to 36 pixels wider than the screen on phone and tablet. Its CSS fixes did not match the file, and MODAI held the page instead of calling it done.
- **The dental clinic needed three tries.** Its page already had a "Treatments" section, and the task asked for one.
  - In the first try, the model wrote only the new section five times. Each write was refused because it would have replaced the page, and nothing changed. The refusal now shows the edit call to use, and the same part sent again is inserted before `</main>`.
  - In the second try, the model added the section and then removed it again. A line break was all that changed, and the run counted as done. An add task whose page is unchanged apart from spacing now fails.
  - In the third try, the run completed in 276 s. The model added the owner's three treatments with their prices, but it also repeated the page's existing three in a second "Treatments" section.

- **The illustration studio's continuation copied instead of adding.** On the first try, the run counted as done in 263 s. The new "Recent projects" section, however, copied the page's existing project cards and ignored the three projects the owner named. The owner's facts given in a task must now appear in the part the run adds. Run again, the local model could not place them, and MODAI held it after 422 s.

In each continuation, MODAI asked which items the task meant. In the continuations that added the owner's items, every price, quote and name came from that answer. No page added a colour or font outside `DESIGN.md`, and every local run that completed passed `design_system`.

## Limits

- One run per business is not a quality benchmark; it shows whether the flow holds. Design quality is still judged by a model.
- The invented-figure check looks at prices, clock times and phone numbers only. A made-up product name without a price still passes.
- The layout check covers clipping and overlap of text. It does not judge images, balance or taste; that stays the cloud jury's job.
- A design run uses a large share of a subscription's allowance. During this benchmark, the allowance ran out once in the middle of the second pass, and that pass was started again.
