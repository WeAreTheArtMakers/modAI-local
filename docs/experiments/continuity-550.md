# MODAI 5.5.0 · Kesilen görevi kurtarma ve bağımsız inceleme

14 Aralık 2026 · Apple M1 Pro · 16 GiB · macOS arm64 · Python 3.12 · LM Studio · 4.096 token

## Kendi deposundaki iki hata

İki temiz proje kopyası [5.4.0 kaynak ağacından](https://github.com/WeAreTheArtMakers/modAI-local/tree/81ecf4c583d903b10037db646a1f8cc85b56d0ab) başladı. Geliştirilmekte olan MODAI, hedef depoyu izole bir Git kopyasında düzenledi. İstemde dosya adı, satır, test seçicisi veya örnek girdi verilmedi. `--probe-inputs`, pytest filtresi ve test sayısı sınırı kullanılmadı.

> MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme.

[Denetleyici](../../modai/quality/review_relations.py) desteklediği Python kalıplarını mevcut testlerde arar. Bu sürümde dizin bekleyen listeleme yöntemleri için bir kontrol ekledik. Mevcut bir dosya verildiğinde hem `ls` hem `find` boş dizin sonucu üretiyordu. MODAI mevcut bir testi çalıştırdı, iki karşı örneği geçici dizinlerde üretti ve ayrı kopyalarda tekrarladı. Model, sınırlı seçenekler arasından uygun hatayı seçti. [Yama üreticisi](../../modai/core/relation_repair.py) aynı seçimi iki noktada ayrı ayrı doğrulayıp tek dosyaya uyguladı. Bu deney bilinen bir hata sınıfındaki iki konumu ölçüyor. Genel amaçlı, sınırsız hata keşfi başarısı buradan çıkarılamaz.

[İki yeni regresyon testi](../../tests/test_directory_inputs.py), ilk kaynakta 0,23 saniyede iki hata verdi. [Dört satırlık düzeltmeyle](https://github.com/WeAreTheArtMakers/modAI-local/commit/7483c97) 0,07 saniyede ikisi de geçti. Boş dizin, olmayan yol ve normal dosya ayrı ayrı kontrol edildi. Aynı yamanın [GitHub doğrulamasında](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49214942438) 810 test 253,53 saniyede geçti.

## Yerel sonuçlar

| Deney | Gözlem |
| --- | --- |
| Qwen2.5 Coder 1.5B, ilk çalışma | 43,25 sn, 707 token. İki karşı örnek doğrulandı. Öneri kabul edilmedi ve dosyaya uygulanmadı. |
| Qwen2.5 Coder 1.5B, yeni çalışma | Dosyanın zaten mevcut olduğunu ve eksik yol davranışının korunacağını açıkça belirttik. 337 girdi ve 17 çıktı tokenıyla tek çağrıda iki konum düzeldi. Toplam 555,98 sn. |
| Qwen ile temiz teslim | 516,51 sn, toplamın %92,9’u. İki işçiyle tam pytest 512,30 sn sürdü. 810 test geçti, iki karşı örnek tekrar doğrulandı. |
| Gemma 4 E2B, çevrimdışı | Aynı dört satırlık yama, 342 girdi ve 11 çıktı tokenı. Teslim kaydının ardından gerçek sürece SIGINT gönderildi. İlk süreç 137,09 sn sonunda 130 koduyla kapandı. Durum `paused/interrupted`, yama dışa aktarılmamıştı. |
| Gemma oturumunu sürdürme | Yeni süreç 499,29 sn sürdü. Temiz doğrulama 498,36 sn, pytest 495,65 sn. 810 test ve iki karşı örnek geçti. Kullanım 353 tokenda kaldı. Yeni model çağrısı olmadan aynı yama dışa aktarıldı. |

İki modelin aday yamasının SHA-256 değeri `30d40b37f18d3abca7f90537e19bd89445d8af0c1790a6a8adb670d4449cfb8b`. Qwen denemesinde canlı birincil kaynak araştırması, Gemma denemesinde çevrimdışı çalışma kullanıldı. Sistem yükü değişti. Süreler kontrollü bir model hız sıralaması oluşturmaz.

Her iki denemede `MODAI_DELIVERY_WORKERS=2` ve `MODAI_PYTEST_TIMEOUT=900` kullanıldı. Erken kontroller yanlış adayları eler. Başarılı bir aday için tüm testlerin maliyeti devam ediyor. Sekiz saatlik kesintisiz dayanıklılık veya koşulsuz hızlanma iddiası yok.

```bash
modai --auto-model --auto-mode --research --internet --allow-write \
  --trust-project-commands --mode solo --num-ctx 4096 --cycles 4 \
  --model-timeout 90 --model-max-output 384 --language en --verbose "$TASK"

modai --overnight --local-first --resume-automatically \
  --model lmstudio:google/gemma-4-e2b --no-internet --allow-write \
  --trust-project-commands --num-ctx 4096 --cycles 4 --max-hours 1 \
  --model-timeout 110 --model-max-output 512 --language en --verbose "$TASK"
```

İlk istemi `TASK` değişkenine ata. Her iki çalışmada `MODAI_HARNESS_MAX_TURNS=8` ayarı kullanıldı. Aynı koşulları yeniden üretmek için hedef olarak temiz 5.4.0 kopyası kullan. Güncel kaynakta bu iki hata giderildi. Kesintiden sonra ikinci komuttaki istem yerine `--resume RUN_ID` ver. [Kurtarma kodu](../../modai/quality/resume_delivery.py) taban commit ve yama özetini denetleyip yeni bir temiz kopyada testleri başlatır. Başarısız denemede önceki kaydı korur. Ücretli yazıcı isteklerinin yanıtı belirsiz kaldığında otomatik tekrar yapılmaz.

## Parametreli hata belleği

5.4.0 kaynak ağacına yalnız iki yeni regresyon testini ekleyerek önceki kırmızı pytest çıktısını aynı test dosyası ve kaynak yolu ile oturum kaydına yerleştirdik. İlk denemede `[ls-entries]` ve `[find-matches]` ekleri yüzünden öncelik listesi boştu. Yeni birim testi önce başarısız oldu. Düzeltme, parametre değerlerini komut satırına taşımadan ortak test fonksiyonunu bir kez seçiyor. Aynı hatalı kaynak ağacında tek ön kontrol 0,36 saniyede hatayı bildirdi. Bu bir erken ret ölçümüdür. Başarılı bir teslimin tam test süresi ile karşılaştırılamaz.

## Bulut karşılaştırması

Sağlayıcı API anahtarları ayarlı değildi. [Karşılaştırma aracının](../../scripts/benchmark_cloud.py) oturum açılmış komut satırı istemcilerini bir deney bağdaştırıcısıyla kullandık. Yalnız herkese açık iki yöntem ve daha sonra ilgili yamalar paylaşıldı. Bu modeller tüm depoda otonom yazıcı olarak çalıştırılmadı. Gerçek ücretli API gecikmesi veya dolar maliyeti ölçülmedi.

| İstenen model | Yöntemlerden aynı yamayı seçti | Yalnız kod ile son inceleme | Kod ve regresyon testleri ile |
| --- | --- | --- | --- |
| `gpt-6.3-astra` | Evet, 5,52 sn | Ret, 8,35 sn | Onay, 7,32 sn |
| `claude-opus-5-5` | Evet, 9,11 sn | Ret, 12,45 sn | Onay, 8,44 sn |

Claude istemcisi model kimliğini doğruladı. Codex istemcisi istenen modeli çıktı olaylarında doğrulamadı. İlk inceleme denemesinde Codex onay verdi. Claude’un ilk yanıtı geçersiz sayıldı. Ayrı bir tekrarda 887 karakterlik ret açıklamasının 600 karakter sınırına takıldığını gördük. [İnceleme politikasını](../../modai/orchestration/consult.py) güncelledik. Uzun itirazlar kısaltılarak ret kaydedilir. Eksik veya çok uzun onaylar kabul edilmez.

Güncel inceleme istemiyle iki model de ilk olarak regresyon testi istedi. İki yeni testi içeren, SHA-256 değeri `a4135dd6707b3fe429e38e8b1c8be9d162c334ace96d2bd017a378ad33e02579` olan farkı ikisi de onayladı. Bu onaylar yalnız ilgili değişiklikleri kapsar. API izin, harcama, geçersiz yanıt ve kullanım belirsizliği kuralları ayrıca kontrollü yanıtlarla test edildi.

## Proje belleği ve Studio

[Arşiv deneyinin](../../scripts/benchmark_million.py) `corpus` aşaması Gemma 4 E2B tokenizer dosyasıyla 1.000.108 token, 300 sentetik oturum ve 6.111.232 baytlık SQLite veritabanı üretti. 100 sorguda 100 güncel kayıt bulundu. Doğrulanmamış taslak sayısı sıfırdı. Arşiv oluşturma ve sorgulama 3,87 saniye sürdü. Bu ölçüm arşivden erişimi kapsıyor. 4.096 tokenlık modelin bağlamı değişmedi.

[Studio](../../modai/orchestration/studio.py) için Chromium'da 375, 820 ve 1360 piksel genişliklerde yatay taşma, kısa ömürlü erişim bağlantısı, proje ayrımı ve duraklatma işaretinin eklenip kaldırılması kontrol edildi. Görselde Qwen oturumunun kayıtlı sonucu var. Panel verisi görev metni, kod, API anahtarı ve ham hata çıktısı alanlarını içermez.

![MODAI Studio üzerinde tamamlanan Qwen denemesi](studio-550.png)


## Sürüm kapsamı

810 test, 5.4.0 hedef deposundaki onarım deneyine aittir. Yeni özelliklerle [ilk bütünleşik denemede](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49216673796) 837 test geçti. Uzun itiraz ve eksik görev korumalarını ekledikten sonra 22 odaklı kontrolü Mac üzerinde yeniden çalıştırdık. Tam sürüm doğrulaması [ana dalın Python iş akışında](https://github.com/WeAreTheArtMakers/modAI-local/actions/workflows/tests.yml?query=branch%3Amain) bulunur.
