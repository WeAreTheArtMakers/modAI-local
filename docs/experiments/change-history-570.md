# MODAI 5.7.0 · Hata geçmişinden öğrenen doğrulama

14 Aralık 2026 · macOS arm64 · M1 Pro · 16 GiB · Python 3.12

## Deneyin amacı

Aynı Python metodunu değiştiren ikinci bir hatalı yamada, ilk yamayı reddeden testi yeniden bulabiliyor muyuz? Test seçimi, kod değişikliğinin gerçekten doğru olduğunu tek başına göstermez. Başarılı adaylar temiz teslimde tüm testlerden geçmelidir.

## Kontrollü iki başarısız yama

Hedef, önceki karşılaştırmalardaki [MODAI 5.4.0](https://github.com/WeAreTheArtMakers/modAI-local/tree/81ecf4c583d903b10037db646a1f8cc85b56d0ab) sürümünün temiz bir kopyasıydı. Geçici kopyalarda yalnızca `CodingTools.ls` içindeki limit hesabı değiştirildi. Depoya hatalı yama gönderilmedi.

1. İlk adayda negatif bir limiti pozitif yapan `abs(limit)` kullanıldı. İlk gözlemi elde etmek için `tests/test_listing_budget.py` açıkça çalıştırıldı. Test 2,672 saniyede başarısız oldu. Parametreli alt örnekler tek bir test işlevi olarak kaydedildi.
2. Yeni kopyada sıfır limitini bire çıkaran `max(1, limit)` denendi. Bu kez test adı verilmedi. Statik çözümlemenin ilk dört önerisinde bulunmayan `tests/test_listing_budget.py::test_listing_limit`, geçmiş sayesinde ilk sıraya geldi. MODAI **1,323 saniyede** adayı reddetti. Pahalı tam paketi bu başarısız aday için başlatmadı.
3. İki ayrı kaynak sürümü iki gözlem olarak kaldı. Aynı yamanın tekrarları ayrı oy sayılmıyor. Yukarıdaki iki süre farklı girdilerle ölçüldü. Aralarındaki fark bir hızlanma oranı değildir.

## Gemma 4 E2B ile Auto Mode

Aynı proje geçmişi korunarak temiz hedefte LM Studio kullanıldı. Dosya, test adı veya örnek girdi verilmedi. `--probe-inputs`, pytest filtresi ve test sayısı sınırı kullanılmadı.

```bash
MODAI_DELIVERY_WORKERS=3 MODAI_PYTEST_TIMEOUT=900 MODAI_HARNESS_MAX_TURNS=8 \
modai --auto-mode --local-first --resume-automatically --mode solo \
  --model lmstudio:google/gemma-4-e2b --num-ctx 4096 --cycles 4 \
  --model-timeout 180 --model-max-output 512 --language en --verbose \
  --allow-write --trust-project-commands --no-internet \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

MODAI, `ls` ve `find` içine bir dosya yolu verildiğinde boş dizin gibi sonuç dönmesini yeniden üretti. Gemma’nın seçtiği strateji iki metoda uygulandı. Daha önceki deneylerden bilinen bu davranışın tekrarlanması, yeni sürümde keşfedilmiş yeni bir hata olarak sayılmadı.

| Ölçüm | Sonuç |
| --- | ---: |
| Bağlam sınırı | 4.096 token |
| Model kullanımı | 342 girdi + 11 çıktı |
| Toplam süre | 418,95 sn |
| Temiz teslim | 361,123 sn |
| Çalıştırılan testler | 316 + 324 + 170 = 810 |
| Geçen | 810 |
| Ön kontrolde ilk sıraya alınan test | `test_listing_limit` |
| Aynı testin geçmiş kayıt sayısı | 2 |

Hem adayın `pytest_impact.details.change_history` kaydı hem de `delivery.change_history` aynı testi gösterdi. Testlerin tamamı yeniden çalıştırıldı. Bu koşuda başka test işlemleri de açıktı. [Önceki teslim süreleriyle](distribution-560.md) aynı yükte ölçülmüş bir hız karşılaştırması yapılmadı.

## Bulut modeli denemeleri

Doğrudan sağlayıcı API anahtarı kullanılmadı. MODAI’nin karşılaştırma aracı, oturum açılmış CLI istemcilerine yalnızca herkese açık kaynak parçalarını, hata tarifini ve izin verilen stratejileri gönderdi. İki modelin bağımsız olarak projeyi taradığı bir deney yapılmadı. Yerel koşunun iki hata konumu kullanıldı.

İlk denemede geçici deney betiği `review.replay` çağrısına fazladan argüman verdi. Betiği düzelttikten sonra iki istek ve denetimler yeniden çalıştırıldı. Her sağlayıcının yanıtı MODAI’nin düzenleme doğrulamasından geçti. Ayrı Git kopyalarında öğrenilmiş ön test, hedef pytest, iki karşı örnek ve korumalı test bütünlüğü kontrol edildi.

| Kontrol | OpenAI CLI | Claude CLI |
| --- | ---: | ---: |
| İstenen model | gpt-6.3-astra | claude-opus-5-5 |
| Kimlik yanıtta doğrulandı | Hayır | Evet |
| Onarım isteği | 7,058 sn | 3,639 sn |
| Öneri ve hedefli kontroller | 15,482 sn | 16,217 sn |
| Ek iki işlevlik kodlama deneyi | 38/38 | 38/38 |
| Ek geçersiz zaman girdileri | 0/3 | 3/3 |

Üç yamanın SHA-256 özeti `30d40b37f18d3abca7f90537e19bd89445d8af0c1790a6a8adb670d4449cfb8b` oldu. Aynı yama için 810 testlik tam paket yerel çalışmada bir kez yürütüldü. Bulut sürelerine bu doğrulama dahil değildir. Kodlama deneyini tekrarlamak için `python -m scripts.benchmark_cloud --transport cli --allow-cloud` kullanılabilir.

## Sıralama ve sınırlar

- Aynı proje yolu, gizlilik profili, dosya, sınıf ve işlev için farklı başarısız kaynak sürümleri birer oy oluşturur. Birlikte değişen işlevler oyu paylaşır. Ağırlık yedi günde yarıya iner, 30 günü aşan kayıtlar dikkate alınmaz.
- Yeni yerel dizin en fazla 256 ilişki saklar. Anahtarlar ve test kimlikleri özetlenir. Test seçicileri korunan dosyalardaki mevcut Python tanımlarından yeniden oluşturulur. Test dosyası veya korunan yapılandırma değişince eski ilişki eşleşmez.
- Bu özellik POSIX sistemlerde en fazla sekiz kaynak dosyası ve sekiz belirlenebilir Python işlevi içeren değişiklikler için tasarlandı. Zaman aşımı, toplama hatası, güvenilmeyen proje ve okunamayan çıktı yeni bir başarısız test ilişkisi oluşturmaz.
- En fazla üç öğrenilmiş test, dört testlik erken kontrolün başına alınır. Bağımsız süreçlerdeki temiz teslimde aynı öncelik dosya düzeyinde kullanılır. Tüm başarılı teslimlerde tam paket şartı korunur.
- `MODAI_TEST_LEARNING=0` yeni dizini devreden çıkarır. Geçmiş oturumlar, süre bilgileri ve doğrulanmış sınır kontrolleri kendi kurallarıyla çalışmaya devam eder.

## Yeni sürümün puanlama deneyi

[5.7.0 sıralama kodundaki](https://github.com/WeAreTheArtMakers/modAI-local/blob/4584e1fccd6d58d1a7b8a34297a3d0c949e94a6a/modai/quality/change_history.py) `rank_score` işlevinin kaynak metni ile 12 ikili karşılaştırmayı üç modele verdik. Her örnekte A'nın puanı B'den kesin olarak yüksekse 1, diğer durumlarda 0 istendi. Beklenen diziyi işlevi Python ile çalıştırarak hesapladık. Bu deney, modelin aritmetik ve kod okuma başarısını ölçer. Gerçek sıralamada model çağrısı yapılmaz.

| İstemci | Doğru | Gözlem |
| --- | ---: | --- |
| LM Studio Gemma 4 E2B | 9/12 | 41,233 sn, model yükleme ve boşaltma dahil |
| OpenAI CLI | 12/12 | 7,648 sn |
| Claude CLI | 12/12 | İlk çıktı geçerli JSON değildi. Değişmeyen istemle ikinci çağrı 4,921 sn sürdü. |

Aynı girdilerle karşılaştırmayı yeniden üretmek için proje kökünde aşağıdaki Python kodunu çalıştırabilirsin. Her ikili gün cinsinden yaşı ve birlikte değişen işlev sayısını gösterir.

```python
from modai.quality.change_history import rank_score

pairs = [
    ([(0, 1)], [(0, 2)]), ([(7, 1)], [(0, 2)]),
    ([(0, 4)], [(0, 1)]), ([(7, 1), (7, 1)], [(0, 1)]),
    ([(14, 1), (0, 1)], [(0, 1)]), ([(0, 4), (0, 4)], [(7, 1)]),
    ([(14, 2)], [(7, 2)]), ([(0, 2), (7, 1)], [(14, 1)]),
    ([(0, 4)], [(0, 2), (14, 2)]), ([(7, 4)], [(21, 1)]),
    ([(14, 1), (7, 1)], [(0, 1)]), ([(0, 1), (7, 2)], [(0, 1), (14, 2)]),
]
assert [int(rank_score(a) > rank_score(b)) for a, b in pairs] == [
    1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1
]
```
