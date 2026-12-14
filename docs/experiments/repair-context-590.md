# MODAI 5.9.0 · Bir onarım hangi koşullarda güvenilir?

14 Aralık 2026 · M1 Pro · 16 GiB · macOS arm64 · Python 3.12

## Tek satır, iki farklı çözüm

Aşağıdaki küçük Git projesinde test, fonksiyon adı ve son satır iki sürümde aynı kaldı. Yalnızca girdinin hangi alandan okunduğu değişti.

```python
# calc.py
def compute(data):
    n = data["v0"]
    return n + 3
```

```python
# test_calc.py
from calc import compute

def test_delta():
    assert compute({"v0": 5, "v2": 3}) == 7
```

A sürümünde `v0` okunduğundan doğru ifade `n + 2`. B sürümünde `v2` okunduğundan doğru ifade `n + 4`. Her adımda dosya başına bir boş satır eklenip yeni commit oluşturuldu. Böylece satır numarası değişti ve önceki commit'e özgü retlerin atlanması karşılaştırmayı etkilemedi. 5.8.0 ve 5.9.0 ayrı dizinlerde, her biri kendi A ve B geçmişini koruyacak şekilde çalıştırıldı. Kaynak kodla yapılan deney, iki ayrı geçici macOS kurulumundaki gerçek `modai --repair-search` komutuyla aynı sonucu verdi.

| Koşul | 5.8.0 | 5.9.0 | 5.9.0 karar gerekçesi |
| --- | --- | --- | --- |
| A, en çok 8 deneme | 4 aday, geçti | 4 aday, geçti | `no_evidence` |
| B, en çok 8 deneme | 3 aday, geçti | 2 aday, geçti | `routine_changed` |
| A’ya dönüş, 1 deneme | Başarısız | İlk aday geçti | `exact` |
| B’ye dönüş, 1 deneme | Başarısız | İlk aday geçti | `exact` |

5.8.0 ikinci aşamada A için öğrendiği çözümü yanlış yerde öne aldı. 5.9.0 iki koşulu ayrı tuttu. Bu sonuç sınırlı bir regresyon örneğidir. Her başarılı adayın aynı testleri temiz kopyada tekrar geçmesi gerekti. Projenin kaynak dosyası çalışma sırasında değiştirilmedi.

```bash
modai --repair-search --trust-project-commands --allow-write --search-budget 8
# Önce A ve B sürümlerini ayrı commit'lerde çalıştır. Sonraki dönüşlerde tek aday dene.
modai --repair-search --trust-project-commands --allow-write --search-budget 1
```

## Karar ve saklama kuralları

- [Karar işlevi](../../modai/quality/repair_context.py) güncel Python sözdizimi ağacından dosya, fonksiyon ve kapsayan tanımlar için özetler çıkarır. Yorum ve konum bilgileri dikkate alınmaz. Korunan test ve yapılandırma özetleri de eşleşmelidir. Modül düzeyindeki düzenlemelerde daha geniş bir aktarım yapılmaz.
- `exact` aynı dosya yapısında eşleşen kanıtı kullanır. `transfer` için aynı fonksiyonda aynı çözümün en az iki farklı dosya yapısında doğrulanmış olması gerekir. Aynı kanıtın tekrarları ikinci bir dosya yapısı sayılmaz.
- Yetersiz örnek, birbiriyle çelişen başarılı çözümler veya seçeneği reddeden geçerli kanıt olduğunda olağan arama sürer. Bir önceki başarı yeni test sonucunu geçersiz kılamaz.
- Test güdümlü arama yalnızca geçerli, karşılaştırılabilir tekil adayların sonucunu kullanır. Öneri başarısızsa başka bir aday kazanmasa da geri çekilebilir. Yerel Auto Mode sırasında tekil öneri ancak tam beklenen düzenlemede aynı test, aynı satır ve aynı hata yeniden gözlenirse geri çekilir. Birden çok konumu değiştiren bir hata tek bir konuma yüklenmez. Zaman aşımı ve eksik test sonucu ret sayılmaz.
- [Yerel kayıtlar](../../modai/quality/solutions.py) için veritabanı başına 512 satır ve sıralamada 90 gün sınırı korunur. Eklenen iki sütun kod özetlerini içerir. Kaynak metni veya konuşma bu sütunlara yazılmaz. Önceki oturumların dosya ve yamaları ayrı tutulur. Korunmuş teslim geçmişinden koşullar yeniden doğrulanabiliyorsa eski kaydın süresi uzatılmadan güncellenebilir. `MODAI_REPAIR_LEARNING=0` ile yeni sıralama ve buna ait kayıt işlemleri kapatılabilir.
- `modai --inspect-run RUN_ID` içinde `repair_memory.conditions` her konumun gerekçesini gösterir. `solution_memory.reason` arama raporundaki karardır. `withdrawn` önceki öneri için yeni ret kaydedildiğini belirtir. Bu yaklaşım model ağırlıklarını değiştirmez ve başka dosyalardaki her bağımlılığın aynı kalacağını garanti etmez.

## MODAI kendi deposunda

Önceden onarılmış bir hatayı aynı koşullarda yeniden sınamak için [5.4.0 kaynaklarının](https://github.com/WeAreTheArtMakers/modAI-local/tree/81ecf4c583d903b10037db646a1f8cc85b56d0ab) temiz kopyası ve saklanan teslim geçmişi kullanıldı. Yeni 5.9.0 kodu üzerinde ayrıca sınırlı tarama ve tam testler çalıştırıldı. Hiçbir yazıcıya `--probe-inputs`, hedef dosya veya test seçicisi verilmedi.

```bash
MODAI_DELIVERY_WORKERS=2 MODAI_PYTEST_TIMEOUT=900 MODAI_HARNESS_MAX_TURNS=8 \
modai --auto-mode --local-first --resume-automatically \
  --model lmstudio:google/gemma-4-e2b --no-internet --allow-write \
  --trust-project-commands --mode solo --num-ctx 4096 --cycles 4 \
  --model-timeout 180 --model-max-output 512 --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

LM Studio ilk bağlantıda kapalıydı. Yerel sunucu başlatıldı. MODAI, `CodingTools.ls` ve `CodingTools.find` işlevlerine normal dosya verildiğinde yanlışlıkla boş sonuç döndüğünü doğruladı. İki konumda da `exact` kararı verildi. Gemma `NotADirectoryError` önerisini kabul etti. Üç süreçli ilk tam teslimde 809 test geçti ve bir test başarısız oldu. Yama dışa aktarılmadı.

İlk raporda pytest ilerleme çıktısı hata adını örtmüştü. Doğrulama geçmişi `test_failure_shrinks_and_reproduces_in_isolation` testini işaret etti. Dört varyantın tamamı tek başına 2,71 saniyede geçti. İlk hatanın kesin nedeni belirlenemedi. Son sürümde pytest hata özeti test adını parametreleri eklemeden saklıyor. Örnek küçültme sırasında alt süreç zaman aşımı doğrulanırsa kalan bütçe içinde bir ek deneme yapılabiliyor. Tarihsel deponun testleri değiştirilmedi.

Yeni oturumda aynı görev iki süreçle tekrarlandı. Gemma, 4.096 token bağlamında 364 giriş ve 11 çıkış tokenı kullandı. Toplam süre 305,74 saniyeydi. İki ayrı süreçte 393 ve 417 test çalıştı. Temiz teslim 259,903 saniyede **810/810** geçti. Test listesi önceki başarılı teslimle aynı özete sahipti. `adopted=true` ve `learned=false`, önceki tercihin uygulandığını ve aynı yamaya ek oy verilmediğini gösterdi. Bu tek tekrar, süreç sayısının tek başına ilk hataya neden olduğunu kanıtlamaz.

Ortak yamanın SHA-256 özeti `30d40b37f18d3abca7f90537e19bd89445d8af0c1790a6a8adb670d4449cfb8b`. Bu tarihsel onarım güncel kaynaklarda zaten yer alıyor.

### Bulut denemelerinin kapsamı

Her istemci için MODAI'nin `investigate` yordamı ayrı bir temiz kopyada vakayı aradı. `propose` yerel olarak doğrulanan seçenekleri oluşturdu. [Projenin CLI bağlantısı](../../scripts/benchmark_cloud.py) yalnızca halka açık kod kesitini, genel görev metnini ve izin verilen yanıt biçimini kullandı. Bir modelin önerisi diğerine verilmedi. Uygulanan iki düzenleme her iki bulut denemesinde de aynı yamayı üretti.

| İstemci | Kimlik | Model isteği | Keşif ve hedefli kontroller dahil |
| --- | --- | ---: | ---: |
| OpenAI CLI, `gpt-6.3-astra` istendi | Yanıtta doğrulanamadı | 6,498 sn | 20,797 sn |
| Claude CLI, `claude-opus-5-5` | Doğrulandı | 4,071 sn | 17,238 sn |

Python kalite kontrolü, etkilenen testler, ilgili pytest testi, davranış tekrarı ve test bütünlüğü geçti. Bulut sürelerinde tüm test paketi yok. Bu deney API anahtarlı `--cloud-coder` akışını ölçmedi. Normal bulut yazıcısına yerel proje belleği aktarılmaz.

### 5.9.0 sürümündeki kontrol

[5.9.0 kaynak kodunun](https://github.com/WeAreTheArtMakers/modAI-local/tree/65e5277c46789625c75682f4ecbadab30979e48e) temiz kopyasında MODAI'nin sınırlı incelemesi 5,201 saniye sürdü. `calibration.py`, `benchmark_continuity.py`, `evidence_memory.py` ve `scores.py` için seçilen dört kontrolde yeni hata yeniden üretilemedi. Bu tarama tüm olası davranışları kapsamıyor.

Ayrı bir kod okuma deneyinde aynı açık kaynak `decide` işlevi ve 12 sentetik geçmiş örneği üç istemciye verildi. Beklenen sonuçlar işlevin kendisi çalıştırılarak üretildi. Örnekler tam eşleşme, fonksiyon değişikliği, yetersiz çeşitlilik, aktarım, çelişki ve ret durumlarını kapsadı.

| İstemci | Doğru tercih veya çekimser kalma | İstemci süresi |
| --- | ---: | ---: |
| Gemma 4 E2B, yerel model etkinleştirme dahil | 6/12 | 23,352 sn |
| OpenAI CLI, model adı teyit edilmedi | 12/12 | 5,924 sn |
| Claude Opus 5.5 CLI | 12/12 | 5,263 sn |

Bu tek istemli ölçüm genel kod yazma başarısını göstermez. Uygulamada karar için model çağrılmaz. Python işlevi kanıtı doğrudan değerlendirir.

[Regresyon testleri](../../tests/test_repair_context.py) · [Oturum ve çözüm testleri](../../tests/test_solution_selection.py) · [Sürüm, son test sonuçları ve kurulum](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v5.9.0)
