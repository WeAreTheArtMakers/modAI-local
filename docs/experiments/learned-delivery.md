# MODAI’nin kendi deposunda sınır hatalarını bulması ve teslim süresi

14 Aralık 2026 · Apple M1 Pro, 16 GiB · Python 3.12.11 · LM Studio · Qwen2.5 Coder 1.5B Instruct · 4.096 token bağlam

## Deney düzeni

Hedef, [77a6115](https://github.com/WeAreTheArtMakers/modAI-local/tree/77a6115301c75e8b3fa7772a6658edde1c49aa8f) sürümünün temiz bir Git kopyasıydı. Yeni inceleme kuralları hedefin dışında çalışan MODAI kurulumundaydı. Hedefe hata eklenmedi. Görevde dosya, işlev, hata türü veya test adı verilmedi. `--probe-inputs`, pytest filtresi, keşif sınırı ve elle ayarlanmış işçi sayısı veya zaman aşımı kullanılmadı.

Aşağıdaki komutu yalnızca proje komutlarına güvendiğin temiz bir depoda çalıştır. `--internet` çevrimiçi kaynaklara erişim açar. Bu denemede MODAI, pytest belgelerine ve PyPI kayıtlarına başvurdu. Model yerelde çalıştı. Yeni sürüm zaten bu düzeltmeleri içerir. Aynı hataları gözlemek için eski hedef sürüm gerekir.

```bash
unset PYTEST_ADDOPTS MODAI_DELIVERY_WORKERS MODAI_REVIEW_MAX_TESTS MODAI_PYTEST_TIMEOUT
export MODAI_HARNESS_MAX_TURNS=8
modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 \
  --cycles 4 --model-timeout 90 --model-max-output 384 --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

## Üç yeni hata

MODAI iki mevcut testteki başarılı çağrıları gözledi. Bunlar `test_real_search_handles_option_shaped_patterns` ve `test_exact_numbered_edit_from_small_model` idi. Sınırları değiştirerek elde ettiği her tutarsızlığı ikinci bir temiz kopyada da doğruladı. Model üç düzenleme stratejisi seçti. Altyapı bunları [tek dosyada](../../modai/tools/coding.py) birleştirdi.

| İşlem | Gözlenen sorun | Düzeltilen davranış |
| --- | --- | --- |
| `grep` | ripgrep her dosyaya ayrı sınır koyuyordu. Toplam sonuç sayısı sınırı aşabiliyor ve atlanan sonuçlar görünmüyordu. | Bir ek eşleşme aranır, toplam çıktı istenen satır sayısında kesilir ve atlanan içerik bildirilir. |
| `read` | Satır ayracı iki kez sayıldığı için tam sığan son satır kayboluyordu. | Satır ayracı bir kez sayılır. |
| `read` | Tek uzun satırın sonu kesilse bile çıktı tam görünüyordu. | Karakter sınırında kesilen satır için `truncated` değeri doğru döner. |

**Otonominin kapsamı.** [Sınır kuralları ve düzenleme şablonları](../../modai/quality/counterexamples.py) çalışmadan önce yazıldı. Kontroller belirli Python metotlarını ve dönüş alanlarını tanır. Model, her bulgu için sınırlı seçenekler arasından seçim yapabilir veya düzenlemeden vazgeçebilir. Bu sonuç, modelin bilinmeyen bir API için kendi başına yeni bir doğrulama kuralı veya serbest biçimli yama üretebildiğini göstermez.

## Teslim kararı

- [Zamanlayıcı](../../modai/quality/delivery_history.py) son 12 ölçümü proje, profil ve Python ortamına göre yerelde tutar. Aynı işçi sayısıyla alınmış süreleri tercih eder. Başarılı sürelerin 90. yüzdelik değerine %30 ve 5 saniye ekler. Son üç gözlemdeki en uzun zaman aşımının 1,5 katını da dikkate alır. Kuyruk beklemesi ve sıradan test hataları süre örneği olarak kaydedilmez.
- Otomatik sınır 600–900 saniyedir. En az 40 korunan Python dosyası bulunan bir projede kaynak baskısı çalışmayı tek işçiye indirirse bütçe 900 saniye olur. Kullanıcı `MODAI_PYTEST_TIMEOUT` ile 1–900 saniye seçebilir. Daha kısa görev süresi her durumda korunur.
- [Etki sıralaması](../../modai/quality/impact.py) Git farkındaki değişen işlevleri çağıran kodu ve testleri en çok üç bağlantı boyunca izler. Aday için en fazla dört ek testi ilk hatada durarak çalıştırır. Geçersiz bir test seçimi normal denetime geri döner. Teslim aşamasında temiz kopyada tam paket çalıştırılır.
- [Karşı örnek belleği](../../modai/quality/regression_memory.py) aynı projedeki doğrulanmış teslimlerden en fazla altı ilgili kontrolü yeniden kurar. Profil, yama özeti, değişen dosya, metodun varlığı ve korunan testin içeriği denetlenir. Eski çıktı başarı kanıtı olarak kullanılmaz. Tekrarlanan bir kontrol başarısızsa veya gözlenemiyorsa teslim durur.

## Ölçümler

Önceki bir gerçek çalışmada iki işçiyle 599,841 saniyede zaman aşımı yaşanmıştı. Bu kayıt yeni zamanlayıcıya verildiğinde bütçe 900 saniye oldu. Bu, geçmiş veriyle hesaplanan bir tahmindir. Yeni deneyin hedef dizini boş bir süre geçmişiyle başladı.

[Üç ek regresyon testi](../../tests/test_discovered_boundaries.py) hedef incelemesi sırasında mevcut değildi. Ayrı kontrolde üçü de yamasız sürümde başarısız oldu (0,28 sn), ardından aynı yama ile geçti (1,15 sn). Bellek testinde normal kontrolün kaçırdığı eski bir hatayı geri getiren yama, kaydedilmiş karşı örneğin yeniden çalıştırılmasıyla reddedildi.

| Aşama | Ölçülen sonuç |
| --- | --- |
| Yerel model | 893 girdi ve 43 çıktı, toplam 936 yerel token. Bulut modeline 0 token |
| Aday doğrulama | Etki grafiğinin seçtiği 4 ek test 1,09 sn içinde geçti. Hedef test, üç karşı örnek ve test bütünlüğü de geçti. |
| Temiz kopyada karşı örnekler | 3/3 geçti, 5,537 sn |
| Temiz kopyada pytest | 690/690 geçti. Tek işçi, 843,098 sn, kuyrukta 0,006 sn |
| Temiz teslimin tamamı | 850,475 sn, sonuç `PASS` |
| Komutun uçtan uca süresi | 906,95 sn, çıkış kodu 0 |
| [Geliştirme dalında GitHub Actions](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49192508071) | Ubuntu 24.04 ve Python 3.13 ile yeni 19 test dahil 709/709 geçti, pytest süresi 314,37 sn |

Yerel çalışmada sistem yükü nedeniyle tek işçi seçildi. İlk çalışmada `delivery.pytest_budget.reason` değeri `limited_resources` oldu. 900 saniye sınırı yalnızca pytest çalışmasına uygulanır. Ölçülen süre, eski 600 saniyelik sınırı aştı. Zamanlayıcı doğrudan komut süresini (841,441 sn) kaydetti. İşçi seçimi gibi ek işlemler dahil pytest aşaması biraz daha uzundur. Aynı proje ve tek işçi için makine yükü koşulunu kaldırıp bütçeyi yeniden hesapladığımızda bu kez `history` gerekçesiyle 900 saniye çıktı. Tek örnekten elde edilen yüzdelik değer henüz tipik süreyi göstermez.

**Bu koşuda kazanım erken kesilmeyi önlemekti.** Temiz teslim komutun geçen süresinin yaklaşık %94'ünü aldı. İki makinedeki test sayısı, donanım ve sistem yükü farklıydı. Bu ölçümlerden hızlanma yüzdesi çıkarılamaz. Öncelikli testler başarısız bir adayı daha erken reddedebilir. Başarılı adayda ek kontrol maliyeti vardır.

### Belleği gerçek oturumla yeniden sınama

Dışa aktarılan yamanın SHA-256 özeti `2225bc7f5c70c84be24a942ab87c6b24fc1daad9e0a4cd1cf63b42a3d9abf482` idi. Yama ile elde edilen dosya, [327f972](https://github.com/WeAreTheArtMakers/modAI-local/commit/327f972c87925776af29b4385addfd5648c7ef81) sürümündeki dosyayla bayt düzeyinde eşleşti. Hedef Git dizini temiz kaldı.

Teslimden sonra aynı oturumun kayıtlarından `search_rows`, `exact_width` ve `partial_row` kontrollerini geri çağırdık. İki temiz kopyada model çağırmadan yeniden çalıştırdık. Üçü de eski sürümde özgün hatayı yeniden üretti, üçü de yeni sürümde geçti. Aynı denetimler mevcut görevin etkin bulguları arasındaysa ikinci kez seçilmedi.

Kendi ölçümünü görmek için proje dizininde `modai --performance` ve `modai --inspect-run RUN_ID` kullan. İlk çalışmada geçmiş örnek yoksa panelde `p90 —` görünebilir. Son bütçe, seçildiği andaki verileri yansıtır.
