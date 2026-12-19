# MODAI 6.12.0 · A small integrity CLI through llama.cpp

We used a single local `llama-3-8b-instruct.Q4_K_M.gguf` file (4,920,734,528 bytes) on a 16 GiB Apple M1 Pro. MODAI ran llama.cpp with 1,024 context tokens and a private Unix socket. No LM Studio, Ollama or cloud model participated. The source Git project started with a tracked contract, a 14-case test program, its pytest wrapper and no implementation. The initial pytest run failed in 0.35 seconds. The [fixture](metal-fixture/) contains the same cases, with formatting and import cleanup.

[Final release results](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.12.0) · [All run summaries](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.12.0/metal-auto.json)

## First seven development runs

The table includes development iterations. Timing includes resource waits and may include cooldowns. The parser, prompts and pressure management changed between runs. These results cover a single task and do not estimate a general success rate. [Machine-readable runs with local paths removed](metal-auto.json).

| Run | Elapsed | Observed result |
| --- | ---: | --- |
| Standalone calibration | 240 s wait limit | No quiet window. No model loaded. |
| 1 | 336.366 s | After a 325.349 s wait, three high paging readings stopped startup. |
| 2 | 21.944 s | Server resumed after a 4.85 s cooldown. GPU offload confirmed. First probe failed the one-assignment check. |
| 3 | 59.449 s | Both probes passed with a separate calibration instruction. The first candidate could not be parsed. Resource guard interrupted retry. |
| 4 | 59.010 s | Cached calibration. The model stopped normally, but its Markdown wrapper was incomplete. No candidate applied. |
| 5 | 67.135 s | Removing only the opening fence after normal EOS allowed independent evaluation. 12 of 20 passed. Eight cases involving the reference digest failed. No export. |
| 6 | 35.287 s | Recalled one rejected candidate. Resource pressure at startup prevented inference. |
| 7 | 360.515 s | No two quiet samples. No server started. |

**Metal evidence.** The server reported 33 of 33 layers offloaded. The 1,024-token configuration showed a 128 MiB KV buffer. In run 3, startup took 21.388 s including a 7.446 s cooldown. The first and second probe took 0.615 s and 0.403 s respectively, with 51 input and 7 generated tokens each. The candidate then used the same child. Memory pressure and model generation time are recorded separately where available. A 4.92 GB file size alone does not describe the memory needed by the Mac, queued work, buffers and running applications.

**Recovery.** The parser accepts one Python program. It strips an opening Markdown fence alone only after an explicit normal model stop. It does not synthesize missing Python lines. Length-limited or interrupted responses cannot be applied. The optional-digest failure led to a targeted instruction about keeping the expected and calculated hashes separate. The run record makes reuse visible. The model saw a natural-language protocol derived from the contract. It received no legacy program, test source, expected randomly generated hashes or shell tools.

**Independent replay control.** We separately replayed a saved 6.11 response from the same Llama model after removing the CLI's end-of-text indicator. The source matched the earlier program. All 20 generated cases passed, followed by 20 new cases and the previous 14 checks in a clean checkout. Clean delivery took 5.237 s. This control measured the verifier only and involved no new generation.

For each digest check pass, MODAI builds fresh binary files outside the writer checkout. Cases include 65,535, 65,536 and 65,537 bytes, empty input, Unicode and spaces in paths, incorrect digests, a one-byte change and symlinks. A second pass has new data. The two passes cover the same behaviors and some cases overlap the 14 project checks. Test counts are reported separately.

## Reproduce the test

Use a native Apple Silicon terminal with Git, Python, MODAI 6.12 and a llama.cpp build that provides `llama-server` with Unix sockets. Supply a local GGUF. The installer contains no weights. Start from the root of the MODAI repository. Copy only the input fixtures into a **new** Git project. Alternatively, extract [metal-fixture.zip](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.12.0/metal-fixture.zip), open a terminal in its folder and skip the three lines from `DEMO=` through `cd`. Inspect all test files before authorizing their execution.

```bash
MODEL="$HOME/Downloads/llama-3-8b-instruct.Q4_K_M.gguf"
unset MODAI_LLAMA_GPU_LAYERS
DEMO="$(mktemp -d)"
cp -R docs/experiments/metal-fixture/. "$DEMO/"
cd "$DEMO"
git init -q
git add .
git -c user.name=Demo -c user.email=demo@example.invalid commit -qm "Integrity checks before implementation"
python3 -I kabul_testi.py  # expected failure, dosya_kontrol.py is absent

modai --auto-mode --cli-contract contract.json --metal --gguf "$MODEL" \
  --num-ctx 1024 --allow-write --trust-project-commands --no-internet \
  --low-memory --cycles 3 --max-hours 0.2 --no-color
```

On success, review the printed `changes.patch` before applying it. If a guard pauses a run, let the Mac settle and repeat the Auto Mode command in the same clean directory. A new run can recall classified failures. It starts a new process. A stopped job never silently switches providers.

```bash
PATCH="/absolute/path/from-the-delivery-line/changes.patch"
cat "$PATCH"
git apply --check "$PATCH" && git apply "$PATCH"
python3 -I kabul_testi.py
python3 -I dosya_kontrol.py contract.json
```

The digest tool accepts a file and an optional trusted hexadecimal digest. With no reference it prints the calculated digest. A match prints `DOGRU` (0), a mismatch `FARKLI` (1), invalid input `HATA` (2). Use a trusted reference and stable local files. This is a small integrity demo. It does not establish who published a file or scan it for malware.

### Boundaries

* `modai --calibrate --metal --gguf "$MODEL" --num-ctx 1024 --no-internet` forces a fresh measurement. Auto Mode can measure in the generation process on the first run. The cache expires after seven days. Its key covers the GGUF and server file metadata, architecture, OS release, CPU count, requested context and GPU layers. Each launch still checks offload. Probe timings measure two short assignment replies. They do not rank coding ability.
* The Metal path supports 1024, 2048 and 4096 context tokens, one sequence, two CPU threads and a private Unix socket. It checks capacity for up to six minutes, bounded by the job deadline. Two quiet samples are required. Sustained paging allows at most two short cooldowns of the managed child. A failed recovery or critical pressure ends inference. The process exits before the full project suite and fresh replay.
* `--cli-contract` creates **one new top-level Python CLI** from a tracked JSON file. The file-digest protocol supports sha256, sha384 and sha512. The alternative `argv` protocol takes a short task and 2–32 distinct example inputs. For example, use the following contract in a project with relevant checks.

  ```json
  {"kind":"argv","target":"upper.py","task":"Print the first argument in uppercase.",
   "examples":[{"args":["abc"],"exit":0,"output":"ABC"},{"args":["hi"],"exit":0,"output":"HI"}]}
  ```
* A rejected script's hash and hashed case identifiers live in local SQLite for up to seven days of active use. The last 64 entries in the same project, revision, contract, runtime and model profile can guide retries. `--no-project-memory` disables cross-run reuse. A run receipt and its isolated checkout remain on disk. This does not update model weights.
* The generated CLI is checked with fresh fixtures, isolated Python and macOS restrictions on networking, writes and child processes. Project commands run with the caller's privileges in a disposable checkout. Authorize only reviewed projects. A Git copy alone provides no operating-system sandbox. The offline option governs MODAI model calls. It cannot guarantee that arbitrary project tests will never use the network.

## Türkçe özet

Tek modelle yürüttüğümüz deneyde görev, güvenilir bir SHA-256 özetiyle yerel bir dosyayı karşılaştıran küçük bir Python aracı yazmaktı. İlk yedi denemede yük altında başlatma, kalibrasyon yanıtı ve Markdown ayrıştırma sorunlarını ayırdık. Koşu 5’te dosya özetini hesaplayan program beklenen özet girildiğinde sekiz kontrolü geçemedi. MODAI yamayı teslim etmedi. Koşu 6’da bu hata kaydı yeniden bulundu. Bellek baskısı yeni yanıt üretilmesini engelledi. Aynı modelin 6.11’den saklanan çıktısının doğrulanması ayrı bir kontrol deneyidir.

Yukarıdaki örnek komutlarda kendi GGUF dosyanızı gösterin. İndirdiğiniz örnek klasörde çalışıyorsanız `DEMO=` ile başlayan satırdan `cd` satırına kadar olan üç satırı atlayın. İlk test, uygulama henüz yazılmadığı için başarısız olmalıdır. Yalnızca temiz kopyada tekrar doğrulanan yama dışa aktarılır. Uygulamadan önce içeriğini inceleyin. `DOGRU` eşleşme, `FARKLI` farklı içerik, `HATA` ise geçersiz girdi anlamına gelir.
