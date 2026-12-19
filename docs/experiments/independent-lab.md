# MODAI 6.11 · Independent Python repair lab

19 December 2026 · [Watch the 96-second terminal replay](https://wearetheartmakers.github.io/modAI-local/#repair) · [Download the trial data](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.11.0/project-lab.json) · [Türkçe](#türkçe)

## What this measures

Can Auto Mode locate a small regression from a symptom, fix it and repeat the work after a documentation change? Will a second checkout accept the exact patch? The lab has two pinned historical cases. Both are narrow Python expression repairs. MODAI restricts the model to candidate edits derived from the current function and tests. A correct answer here cannot establish success on unrestricted coding tasks.

| Project and upstream revision | Historical behaviour | Reconstructed baseline | Upstream repair check |
| --- | --- | --- | --- |
| [Inflection](https://github.com/jpvanhal/inflection/commit/f06593039c0675f8c44b7981ffe0d707062e29ae) | Lower camel case raises on empty input | 469 passed, 1 failed | 470 passed + 7 external examples |
| [Boltons](https://github.com/mahmoud/boltons/commit/5df26592c29b9561d122640868ba0522cbc1e20d) | Joining arguments ignores a custom separator | 470 passed, 1 failed | 471 passed + 7 external examples |

The last column checks the fixtures using the upstream fixes. Model results follow separately. An upstream commit is required together with its parent. Tests and the rest of the tree come from the pinned revision. Only the historical edit is reversed. The command checks a known Git tree ID and creates a one-commit copy with no remote. It never edits the supplied repository.

## Reproduce it

Install MODAI, Git and llama.cpp. Verify `modai --version` and `command -v llama-server`. Select a compatible GGUF you are permitted to use. Review the projects first. Granting command trust executes tests with your account's permissions. A Git copy protects the original checkout but provides no OS sandbox. MODAI uses offline mode, an empty home directory and a private llama.cpp socket. The initial Git clone requires network access unless you already have the repository.

```bash
git clone https://github.com/jpvanhal/inflection.git
git clone https://github.com/mahmoud/boltons.git
export MODAI_LLAMA_GPU_LAYERS=0
MODEL="$HOME/Downloads/llama-3-8b-instruct.Q4_K_M.gguf"
modai lab --case inflection --repo inflection --out trial --num-ctx 2048 \
  --gguf "$MODEL" --control --trust-project-commands
cat trial/report.json
```

On macOS, `--warm-file` requests GGUF pages in 64 MiB steps before learning. This can take minutes. It uses read-only access, checks host load, thermal state and active swap, and leaves the normal model guards enabled. It may stop before inference. The operating system controls cache residency. The report separates this preparation from the actual repair. For an already cached small model you can omit it.

Run the second case with `--case boltons --repo boltons --out trial-2`. Use a new directory for each model. The output root contains a disposable project, per-phase logs, the project-local run stores and the report. Keep these files private. The assets on GitHub exclude absolute paths, user settings, credentials, model weights and run directories.

1. **Learn.** The input is a symptom with no file name, function name or `--probe-inputs`. Auto Mode identifies a failing pytest witness and attempts a bounded correction. It must pass cumulative checks and an isolated delivery.
2. **Transfer.** Add a documentation-only commit to the still-broken lab project. Try the same task. A recorded edit is eligible only when the original verified receipt and current inputs agree. Reconstruct the edit locally and retest. Inspect `cross_revision` and `calls` separately. A fresh generation can solve the task even if recall missed.
3. **Control.** With `--control`, run the same second revision and task with a new store and `--no-project-memory`. The model may still benefit from the operating system's disk cache.
4. **Independent check after each phase.** Verify the offline receipt, base commit and patch digest. Apply the patch to a new copy, require the expected source file, run the full upstream pytest suite and run seven additional examples outside the writer's checkout. Skips, unexpected counts, failed examples or changed evidence prevent acceptance. The examples are public in the lab source and withheld from the prompt and project tree.

To inspect a verified run and try the change only in the disposable copy, use a separate Python environment with pytest for the final manual step.

```bash
cd trial
PATCH=$(ls learning/runs/*/changes.patch | head -1)
cat "$PATCH"
cd project
git apply --check "../$PATCH" && git apply "../$PATCH"
git diff
python3 -m pytest -q
```

## Results on one Mac

Apple M1 Pro, 16 GB unified memory, 2,048 tokens, CPU-only llama.cpp with one local writer at a time. Local GGUF files were used directly. The table reports one complete Inflection sequence with Qwen2.5-Coder 1.5B Instruct Q4_K_M. Time in the capacity queue and the external replay are separate from Auto Mode. The learning run includes one automatic recovery after resource pressure.

| Phase | Queue | Auto Mode | External replay | Model turns started | Local tokens | Tests + extra examples |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Learn | 50.018 s | 30.504 s | 0.969 s | 2 | 401 | 470 + 7 |
| Transfer | 0 s | 5.291 s | 0.880 s | 0 | 0 | 470 + 7 |
| Memory off | 0 s | 13.686 s | 0.849 s | 1 | 404 | 470 + 7 |

All three patches have SHA-256 `2bc0008ecd620175a6b11b2f5fa4400d4cf6eadd0b1c41c4e5337bcaacd402d1`. On the shared second revision the warm run took 6.171 s including replay, compared with 14.535 s for the control. The order is fixed and the sample is small. Treat the difference as one observation. `calls` describes the final harness invocation. `turns_started` also counts interrupted attempts.

**Resource limits.** Early attempts with Gemma 4 E2B Q4_0 and Llama 3 8B Instruct Q4_K_M stopped at the host-load or active-swap guard. A phase stopped before generation has no model-quality verdict. The release JSON includes failed, blocked and completed lab attempts. The lab waits up to 180 seconds for capacity per phase. If the machine remains busy, check the last log, leave background work undisturbed and retry later in a fresh output directory.

### Boltons with Qwen2.5-Coder 1.5B

After a 20.014 s file warm-up the first repair took 14.173 s, two generation attempts and 973 local tokens. Independent verification took 2.634 s. All 471 upstream tests and seven extra examples passed. We stopped this comparison while waiting for the next phase to give the larger model priority. This row covers the initial repair only.

### Gemma 4 E2B on the same Inflection case

Gemma 4 E2B Q4_0 produced the same patch digest. A separate measured setup step spent 267.7 s waiting for host capacity and reading file-backed pages gradually. This development trial used a read-only cache preparation script. The release offers an optional, monitored `--warm-file` mode.

| Phase | Auto Mode | Independent replay | Local tokens | Outcome |
| --- | ---: | ---: | ---: | --- |
| Learn | 29.808 s | 0.831 s | 449 | 470 + 7 passed |
| Transfer | 4.406 s | 0.809 s | 0 | 470 + 7 passed without a model call |
| Memory off | 29.124 s before pause | 0.859 s after recovery | 449 | 470 + 7 passed after a 1.311 s delivery retry |

The control hit system pressure after generating the patch and passing its first gates. Its original receipt stays marked paused. We called the delivery recovery helper separately on that pinned checkout once host capacity returned. It checked the saved digest and ran clean delivery without another model call. The elapsed times above exclude the operator delay. The lab now makes one bounded recovery attempt automatically for this specific interruption.

## Your own repository

In a clean, trusted Git project with a reproducible failing Python test, substitute a precise symptom. Use a model file that fits your machine.

```bash
modai --gguf "$MODEL" --auto-mode --discover --allow-write --trust-project-commands \
  --no-internet --local-first --low-memory --mode solo --num-ctx 2048 \
  --trial-token-budget 6000 "Keep an empty label empty when formatting a display name."
```

**Memory.** A discovery hit depends on the project, Python runtime, source and test inputs, local import closure, recorded configuration, baseline and accepted earlier stages. Conflicting hashes or missing receipts cannot grant a hit. The edit must be derivable from current code. Dynamic imports and external state can escape static detection, so all verification runs again.

For fixed-model `--alternatives`, Python strategy votes may survive changes to ordinary root README and CHANGELOG Markdown and documentation under `docs/`. The scope retains agent instruction files, code, tests, dependency files, Git modes, model and execution settings. Unknown languages and unsupported trees retain exact-revision matching. Version 6.10 votes are read on their original base and deduplicated by task. The current task cannot vote for itself. Two distinct supporting tasks and a clear leader are required to reorder strategies.

**Budget.** The planner limits output for finite expression choices. It uses recent input sizes and elapsed generation times to reserve room before the next staged call. `--trial-token-budget` is optional and predictive. For `--alternatives` the first candidate establishes a cost estimate. The next candidate uses the largest observed token amount and a 10% time margin. A budget decision can skip a comparison or pause a stage. It cannot turn an unverified change into a success. Read `stage_budget` in the run state or `budget.forecasts` in `comparison.json`.

## Türkçe

[Terminal videosunu Türkçe altyazıyla izle](https://wearetheartmakers.github.io/modAI-local/tr.html#repair). İki gerçek Python deposunda geçmiş birer hatayı yeniden oluşturduk. İlk tabloda projelerin kendi düzeltmeleriyle yapılan kontroller, ikinci tabloda Qwen ile ölçülen koşular yer alıyor. Videoda gerçek kayıtlardan derlenmiş kısa bir terminal tekrarı kullanılıyor.

Aynı ikinci Git sürümünde bellek açıkken bağımsız kontrol dahil 6,171 saniye, kapalıyken 14,535 saniye ölçtük. Bellek açıkken model çağrısı gerekmedi. Her iki durumda da 470 test ve yedi ek örnek tekrar geçti. Bu tek görevden genel hız veya başarı oranı çıkarmak için veri yetersiz.

`--trust-project-commands` testleri kendi hesabınızla çalıştırır. İncelediğiniz depoları kullanın. Bellek baskısı veya sistem yükü nedeniyle duran deneme doğrulanmış onarım sayılmaz. Deneme kaydındaki `verified`, `cross_revision`, `turns_started` ve `tokens` alanlarını birlikte inceleyin.
