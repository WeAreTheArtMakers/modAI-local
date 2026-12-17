# A conversation that continues · Terminal trials for MODAI 6.8.0

MODAI 6.8.0 developer pilot, 17 December 2026. [Download the trial record](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.8.0/conversation-trials.json).

## What failed before

A user tried MODAI in a folder of lesson material: two Python build scripts, a narration script, Markdown notes and an HTML page. The model was Qwen2.5-Coder-1.5B-Instruct (Q4_K_M) in LM Studio, loaded with an 8,192-token context. MODAI's `num_ctx` was 32,768. These are the problems the user reported in the 6.7 terminal:

1. **A greeting and a question started a coding run.** "merhana sen kimsin seni nasıl kullanabilirim" ("helo, who are you, how can I use you") was routed as work. The model rewrote `index.html`, the quality gates failed and the repair exceeded its turn limit. A second question, "seni kim yarattı" ("who created you"), made Gemma 4 E2B write three new files over several minutes.
2. **The conversation stopped after one answer.** Every answer ended with "Enter / Esc ile geri dön" (Enter / Esc to go back), and the next question started without the context of the previous one.
3. **The model could not be unloaded or switched in the terminal.** Freeing memory or moving to another model meant leaving the terminal.
4. **A follow-up was read as a project question and then failed with a vague error.** After MODAI introduced itself, the user asked "bu verdiğim bilgileri modelden okumadın bunun sebebi ne" ("you did not read this from the model; why?"). The single word *bu* ("this") made it a project question. MODAI selected 24,000 characters of file excerpts, a budget sized for `num_ctx`, not for the loaded model. LM Studio rejected the request with `exceed_context_size_error` (10,073 prompt tokens > 8,192). The terminal only said "LM Studio yanıt akışı hata ile kesildi" (the LM Studio stream stopped with an error) and suggested `/connect`.

## What 6.8 changes

- **Routing.** Only a request that names work starts a coding run. Questions about MODAI get an answer from MODAI's own facts. Questions about current data go to named sources. Project questions get read-only answers. Everything else is a conversation. A demonstrative points at the project only together with something built, as in *bu uygulama* ("this app"). After an answer, *bunu özetle* ("summarise this") means that answer. A how-to question about tests is answered from the files instead of running them.
- **Continuity.** A question opens a conversation on the same screen. The recent turns accompany each request, within the model's window. A short follow-up to a live answer is rewritten and the rewrite is shown. `/unut` clears the conversation. `/boşalt` and the `/model` picker unload a model, and the next model continues the same conversation.
- **Provenance.** "Where did this answer come from?" is answered from MODAI's record of the previous turn. The record covers MODAI's own facts, the computer's clock, Open-Meteo, Frankfurter, the selected sources or the files the model read. No model is asked.
- **The window.** Every request is sized for the smaller of `num_ctx` and the context LM Studio actually loaded. Older turns are dropped first, then file excerpts are shortened. If the engine still rejects a request, MODAI shows the token counts and retries once with the window the engine reported. An answer cut at its length limit is shown, and `devam` ("continue") asks for the rest.
- **Memory across sessions, by consent.** `/hatırla aç` (`/keep on` in English) keeps that folder's conversation in one owner-only file (mode 0600 in a 0700 directory), with secrets redacted. The next session in that folder restores it and says so. Turns older than 30 days are not restored. `/hatırla kapat` deletes the file. The strict privacy profile never writes it.
- **Model fit.** After an answer, MODAI can name a clearly better installed LM Studio model for that kind of request, with its size, the usable memory and the exact `/model` command. Usable memory counts free memory plus the memory held by loaded models, since switching offers to unload them. MODAI never loads a model by itself, and never suggests a model whose name marks its safety training as removed.
- **The user's files.** A full write that would discard most of a substantial existing file is refused unless the task asks for a rewrite. The model receives the reason and can make a targeted edit instead. Files the run itself wrote may be rewritten.

## Terminal trials

**Setup:** a 16 GB M1 Pro under memory pressure, using 14–15 GB of swap. LM Studio served the same Qwen2.5-Coder-1.5B-Instruct at 8,192 tokens with four parallel slots. MODAI used `num_ctx` 32,768, a 2,048-token output limit and no internet.

**Method:** a script drove the real `modai` menu through a pseudo-terminal. The scratch folder had the shape of the reported one: three Python modules, a Markdown report and an HTML page, 44.7 KB of text. The trials did not use the user's files. Token counts and prompt timings are LM Studio's own log lines.

| Step | Input | Route | Model | Observed |
| --- | --- | --- | --- | --- |
| 1 | `merhana sen kimsin seni nasıl kullanabilirim` | about | none | MODAI's facts and a usage table, instantly. The conversation stayed open. |
| 2 | `bu verdiğim bilgileri modelden okumadın bunun sebebi ne` | provenance | none | The explanation said MODAI wrote the introduction itself and why. |
| 3 | `bu proje ne yapıyor?` | project, read-only | Qwen 1.5B | **4,568 prompt tokens**, prompt evaluated in 4.5 s and answered. The answer listed the five files it read. No files changed. |
| 4 | `bunu kısaca özetle` | conversation | Qwen 1.5B | The question was treated as a follow-up with two earlier questions in context. MODAI suggested Qwen3.5 9B (≈6.0 GB, usable memory ≈6.1 GB, marked as tight) and showed the `/hatırla aç` tip. |
| 5 | `şuan saat kaç?` | clock | none | Date and time from this computer. |
| 6 | `bu bilgi nereden geldi?` | provenance | none | "The time came from this computer's clock; no model or internet was used." |
| 7 | `/hatırla aç` | command | none | Six questions saved. The file was `-rw-------` in a `drwx------` directory. |
| 8 | New process: `peki bunu nasıl test ederim? tek cümle` | project, read-only | Qwen 1.5B | **Defect found:** *test* made it a request to run the checks. A read-only run started and the model listed the directory six times before the loop guard stopped it. |
| 9 | `/model`, then Esc | picker | none | **Defect found:** cancelling printed a usage warning. The suggested model was not visible until highlighted. |

We fixed steps 8 and 9 and repeated the restart in two new processes:

| Step | Input | Observed |
| --- | --- | --- |
| A–B | `Python'da liste nedir? tek cümle`, then `/hatırla aç` | Answered by Qwen. One question saved. |
| C | New process: `peki bunu nasıl test ederim? tek cümle` | "Earlier conversation restored · 1 question · last 1 min ago". Read-only answer from five files (4,589 prompt tokens). No run started. |
| D–E | `/model`, then Esc | "Model unchanged · lmstudio:qwen2.5-coder-1.5b-instruct" |
| F | `/hatırla kapat` | Saved conversation deleted. The folder no longer has a conversation file. |

Earlier trials during development used the same build of the conversation code:

- After a Kadıköy forecast, "peki Ankara?" ("what about Ankara?") fetched Ankara's forecast and showed "Önceki soruya göre: Ankara 3 günlük hava durumu" ("following the previous question: Ankara 3-day forecast").
- `/boşalt` reported "qwen2.5-coder-1.5b-instruct bellekten çıkarıldı · ≈1,1 GB boşaldı" (unloaded from memory, ≈1.1 GB freed).
- `/model` offered to unload Qwen before Gemma 4 E2B (8-bit MLX) took over, and Gemma continued with "Sohbet geçmişi … modeline aktarıldı · 1 soru bağlamda" (conversation handed over to the model, one question in context).
- One trial read "peki hangisi daha hızlı?" ("which is faster then?") as a place name and geocoded a village in Sumatra. That pattern is now a regression test.

## The write guard

A live check with the 1.5B model stopped before any write: the model returned a malformed tool call and the file stayed unchanged. The guard is therefore verified by a scripted harness run. The scripted model first replaces a 45-line page with `<h1>Merhaba</h1>`. The refusal reaches its next request, and its targeted edit goes through. The page keeps all 40 sections and gains the heading. See `tests/test_write_guard.py`.

## Limits

- Routing is rule-based for Turkish and English. An unusual wording can still land in the wrong place. `/görev` forces a task and `/ask` forces the model.
- Remembered conversations are redacted with MODAI's secret patterns, but they still contain what was said. Do not turn `/hatırla` on for a folder whose conversation should not be stored.
- The size estimate assumes 2.5 characters per token, measured on Turkish text. Code tokenizes more densely, so many requests use only about half of the window.
- Model suggestions depend on a memory snapshot. Free memory varied by several hundred MB between two consecutive checks during these trials.
- A 1.5B model's answers were often shallow or wrong in these trials, for example "Bu proje bir yerel kodlama asistanıdır" ("this project is a local coding assistant") for a lesson folder. MODAI controls where questions go and what reaches the model. It cannot make a small model knowledgeable.

The full regression suite passed at the release commit on this Mac and in GitHub Actions. Locally, two memory-pressure cases pass only without the extra test plug-in this machine uses.
