# MODAI 6.10.0 · Choosing a repair with evidence

19 December 2026 · [Download all 14 runs](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.10.0/strategy-trials.json) · [Türkçe teknik yol haritası](#teknik-yol-haritası)

## What changed since the recent releases

| Revision | What the user can do | What still needed work |
| --- | --- | --- |
| [6.8](conversation.md) | Continue a conversation, see where answers came from, switch models and fit requests to the loaded context | A model can repeat a successful edit and lose its first usable answer. |
| [6.9](design-intelligence.md) | Ask Claude for an art direction, then continue with a local model | A page can look consistent while missing the owner's products or prices. |
| [6.10 design work](design-continuity.md) | Give facts once, carry them into new sections and check browser behaviour | Two valid prices can still be attached to the wrong products. |
| 6.10 release checks | Check names and prices together in list items, articles and table rows. Compare isolated coding strategies against executable checks | A passing finite suite can miss a wrong requirement. Inspect the selected patch before applying it. |

The December 18 design runs used Claude and Qwen 7B. The coding experiment below used a different, smaller model. The new price checks were exercised on the saved HTML from all five businesses. Four showed the requested items. The illustration page was still flagged for its three missing projects. The check matches words and digits within common HTML containers. Free-form prose, translations and multiple products in a single block still need human review.

## Reproduce the coding comparison

Use a clean disposable Git repository with Python, pytest and a loaded LM Studio model. The example creates a new repository under the system temporary directory. Review project scripts before granting command permission in any other project.

```bash
demo=$(mktemp -d)
cd "$demo" || exit 1
git init -q
printf 'def total(items):\n    return sum(items[:2])\n' > billing.py
printf 'from billing import total\ndef test_all_items():\n    assert total([2, 4, 8]) == 14\n' > test_billing.py
git add billing.py test_billing.py
git -c user.name=Demo -c user.email=demo@example.invalid commit -qm baseline

modai --alternatives 2 --allow-write --long-memory \
  --model lmstudio:qwen2.5-coder-1.5b-instruct --num-ctx 8192 \
  --model-max-output 768 --max-hours 0.1 --trust-project-commands \
  --recover-tools --no-color \
  "Fix billing.py. Change only the return expression of total so it sums all items, including the third and later items. Preserve tests."
git status --short
```

The source repository stays clean. Read `comparison.json` at the reported location. Check `selected`, the patch path, its SHA-256, the test suites and `budget`. A null selection means no candidate qualified. A completed run in isolation alone is insufficient.

## Results on one Apple M1 Pro with 16 GB

LM Studio, Qwen2.5-Coder 1.5B Instruct, 8,192-token window. No cloud calls, external oracle or supplied probe inputs. Each comparison used the same Git baseline and two sequential candidates. The local history persisted across runs. Some regression tests ran concurrently. Wall time includes CLI startup. Token totals include repeated input across calls and can exceed the context window.

| Version of the repair loop | Eligible candidates | Calls | Local tokens | Wall seconds |
| --- | ---: | ---: | ---: | ---: |
| Before changes | 0/2 | 47 | 198,427 | 126.66 |
| Release run 1 | 2/2 | 4 | 12,090 | 23.48 |
| Release run 2 | 2/2 | 4 | 12,086 | 25.45 |
| Release run 3 | 2/2 | 4 | 12,087 | 24.70 |

All six final candidates produced the same patch, changing the expression to `sum(items)`. In a separate Git clone the unique patch passed pytest and five additional inputs, namely `[]`, `[0]`, `[5, -12]`, `[-7, 3, 0, 8]` and `list(range(300))`. The original checkout was unchanged. This demonstrates repeatability on one known fixture. The runs do not establish a population success rate, a general speedup, or a benefit from strategy memory across tasks.

### Separate installation check

We installed the macOS archive into a fresh home directory and opened a new zsh session. A second task changed `in_stock(count)` so zero and negative stock are unavailable. Two isolated Qwen candidates passed the original two tests. The 40.13-second comparison used 29,903 local tokens. Its smallest diff added a new return above the old one. Even 201 extra inputs from −100 to 100 passed, while the old line remained unreachable.

The final package adds an AST comparison for changed Python files up to 512,000 bytes. It rejects newly unreachable statements after direct exits within a block and accounts for pre-existing unreachable statements. We installed this package over the first one in the temporary home and replayed both patches. Only the clean replacement qualified. In another clone it passed both tests and all 201 additional inputs. We also replayed the six billing candidates with this final selector. All six still qualified. These replays reused saved patches without more model calls. The timings above cover generation and selection before this last static check.

### Failure log and corrections

1. A correct first edit was repeatedly overwritten. A first attempt to run tests proactively still allowed redundant shell work. For a narrow local comparison MODAI now reproduces the original pytest failure and offers file tools while the harness runs the checks.
2. Both edited copies passed, yet the selector required the name of the optional impact preflight. A full replay now requires pytest itself. An impact-only result cannot qualify.
3. The model sometimes summed only the trailing items. After adding immediate feedback, three comparisons selected the right patch but two of six candidates failed. The next series, with a replay count check, selected a patch in only one of three comparisons. Repeating the same unsuccessful write now stops the candidate. A different correction gets one more immediate check.
4. The release passes a bounded comparison from the existing failing pytest assertion to the local coder before the first edit. The extractor skips literal strings, messages and surrounding output. The added post-run cases were kept out of the model prompt.
5. Regression tests reproduced two false approvals, a failing acceptance check appended after an overall pass and a tracked file changed during replay. Either now disqualifies a patch.

## How the decision works

- The first-edit shortcut requires an isolated, trusted local comparison, a focused repair naming one Python file with an explicit scope word such as “only” or “sadece”, protected tests, one discovered pytest suite and a reproducible failure. Auto Mode, cloud coding, explicit probes and filtered pytest runs do not use this shortcut. Broader tasks retain the regular coding loop.
- [Comparison](../../modai/orchestration/alternatives.py) checks the base commit, paths, protected files, recorded delivery when present, fresh project checks and any acceptance cases. A focused trial must pass the full original test count. The Git tree, tracked worktree and patch digest are checked again. Eligible patches are ranked by changed lines, files and bytes. Identical patches do not trigger another model call.
- With `--long-memory` and a fixed model, [strategy memory](../../modai/core/strategy_memory.py) stores hashed task and scope keys, a strategy name and timestamp in the project's existing SQLite database. Standard run records remain separate. Scope includes the Git revision, task family, programming language, configured model and context, mode, resource profile and test settings. Disabling project memory or using automatic model selection disables this ranking.
- The 24 most recent other tasks in scope may vote. Two different normalized prompts and a clear lead are required to reorder the fixed strategies. Repeat prompts get one vote, and the current prompt is excluded. A distinct, smaller verified patch or a verified win over a concrete failing check can count. Equivalent syntax trees, missing evidence and outages alone earn no vote. At most 512 records are retained per database. Losing memory access falls back to the default order. These preferences cannot approve a patch or grant permissions.

## Teknik yol haritası

Google Research [Harness²](https://github.com/google-research/harness2/tree/6868817518876de8fd170c6a8354daca273b6191) deposunda görev çözen modelin çevresindeki çalışma düzeni de deney konusu. Kaynak kodu incelemesi aşağıdaki eşleştirmeye temel oldu. MODAI kendi Python uygulamasını kullanıyor. Google deneyleri çalıştırılmadı ve sonuçları MODAI'ye aktarılmadı.

| İncelenen işlev | MODAI 6.10 karşılığı | Sonraki adım ve kabul ölçütü |
| --- | --- | --- |
| [run_sequential ve run_parallel](https://github.com/google-research/harness2/blob/6868817518876de8fd170c6a8354daca273b6191/harness2/core/recursion.py#L354) | 16 GB makinede aynı Git tabanında sırayla iki veya üç yaklaşım deneniyor. Önceki başarısızlık sonraki yaklaşımı yönlendiriyor. | Eşit token bütçesiyle aynı yaklaşımı düzeltmek ve farklı yaklaşımları denemek karşılaştırılmalı. Öncelik bağımsız testlerden geçen görev sayısı. |
| [selection_pool ve reflect_adoption](https://github.com/google-research/harness2/blob/6868817518876de8fd170c6a8354daca273b6191/harness2/core/selection.py#L93) | Seçim yalnızca temiz kopyada geçen yamalardan yapılıyor. Hiçbiri geçmezse sonuç boş kalıyor. | Eşit adaylara gizli sınır örnekleri uygulanmalı. Yazıcı modele bu örneklerin ulaşmadığı otomatik testle gösterilmeli. |
| [Library.retain ve add](https://github.com/google-research/harness2/blob/6868817518876de8fd170c6a8354daca273b6191/harness2/core/library.py#L101) | Aynı görevin tekrarları oyları çoğaltamıyor. Proje geçmişi yalnızca yaklaşım sırasını etkiliyor. | Dosya ve bağımlılık özetleri aynıysa sürümler arası aktarım denenmeli. Değişen bağımlılık eski oyu geçersiz kılmalı. |
| [assert_no_grader_verdicts](https://github.com/google-research/harness2/blob/6868817518876de8fd170c6a8354daca273b6191/harness2/core/context.py#L454) ve [validate](https://github.com/google-research/harness2/blob/6868817518876de8fd170c6a8354daca273b6191/harness2/core/tree.py#L336) | Strateji adları ve yetkiler programda sabit. Başarısızlık ipucu sabit metinden üretiliyor. Model çalışma izinlerini değiştiremiyor. | Ayrı değerlendirme verilerinin geçmişe, araç yanıtlarına ve özetlere sızmadığı sınanmalı. |
| [expected_rollouts ve expected_sessions](https://github.com/google-research/harness2/blob/6868817518876de8fd170c6a8354daca273b6191/harness2/core/ledger.py#L26) | Google araştırma bütçesinde 4k koşu ve 3k öneri oturumu var. MODAI daha küçük bir deneyde aday, süre, çağrı ve token maliyetini raporluyor. | Sonraki adayın beklenen maliyeti kalan bütçeyi aşıyorsa eldeki doğrulanmış yamayı koruyarak durma denenmeli. |
| [BenchmarkAdapter](https://github.com/google-research/harness2/blob/6868817518876de8fd170c6a8354daca273b6191/harness2/core/spec.py#L201) ve [run_sweep](https://github.com/google-research/harness2/blob/6868817518876de8fd170c6a8354daca273b6191/harness2/core/schedule.py#L848) | Bu sürümde tek kod görevi ve ayrı beş işletme kaydı var. | İlk öncelik farklı depolarda öğrenme ve değerlendirme görevlerini ayıran çevrimdışı bir deney seti. Aynı model, Git sürümü ve bütçeyle bellek açık ve kapalı karşılaştırılmalı. |

Yayın kararında öncelik yanlış kabul sayısıdır. Sonra bağımsız olarak geçen görev sayısı, görev başına token ve bekleme süresi gelir. Bu sırayla ölçmek, küçük modelin aynı örneği ezberleyerek iyi görünmesini önlemeye yardımcı olur.
