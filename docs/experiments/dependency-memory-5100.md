# MODAI 5.10.0 · Dosyalar arası onarım belleği

14 Aralık 2026 · M1 Pro · 16 GiB · macOS arm64 · Python 3.12

## Bir bağımlılık değişirse önceki çözüm hâlâ geçerli mi?

[5.9.0 deneyinde](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v5.9.0) düzenlenen dosya sabit kalırken başka bir dosyadaki seçim değiştiğinde eski öneri önce denendi, ardından başarısız olduğu görüldü. 5.10.0 için bir ara dosya daha ekledik. Bu kez onarım sırası belirlenirken değişikliği fark etmek istedik.

```python
# settings.py
KEY = "v0"  # B sürümünde "v2"

# fields.py
from settings import KEY

# calc.py
from fields import KEY

def compute(data):
    n = data[KEY]
    return n + 3

# test_calc.py
from calc import compute

def test_delta():
    assert compute({"v0": 5, "v2": 3}) == 7
```

Aynı Git deposunda A, B, A ve B sırasıyla dört commit oluşturuldu. Satır numarasına bağlı eşleşmeyi dışlamak için her adımda `calc.py` başına bir boş satır eklendi. Önerilen yamalar çalışma dizinine uygulanmadı. [Otomatik regresyon testi](../../tests/test_solution_selection.py) ve geçici kullanıcı dizinine kurulmuş macOS paketindeki komut aynı örneği çalıştırdı.

```bash
modai --repair-search --trust-project-commands --allow-write --search-budget 8
# İki sürümü de denedikten sonra her dönüşte tek aday
modai --repair-search --trust-project-commands --allow-write --search-budget 1
```

| Sürüm | Doğru ifade | Denenen aday | Bellek | Temiz tekrar |
|---|---|---:|---|---|
| A | `n + 2` | 4 | `no_evidence` | Geçti |
| B | `n + 4` | 2 | `dependency_changed` | Geçti |
| A tekrar | `n + 2` | 1 | `exact` | Geçti |
| B tekrar | `n + 4` | 1 | `exact` | Geçti |

Bu sayıların kapsamı tek bir küçük Python örneğidir. İlk B denemesinde geçmişteki A çözümü öne alınmadı. Her iki dönüşte de tek deneme yeterli oldu. Projenin Git durumu temiz kaldı.

## Hangi bilgi tutuluyor?

[Bağımlılık taraması](../../modai/quality/repair_dependencies.py), proje kökünde ve `src/` altında Python içe aktarmalarını izler. Göreli yollar, takma adlar, paket başlatıcıları ve döngüsel bağımlılıklar kapsamdadır. Dosyaları çalıştırmadan sözdizimi ağaçlarını özetler. Yeni SQLite alanında birleşik bir özet tutulur. Aynı yama farklı bağımlılıklarda ayrı değerlendirilebilir.

- Bir taramada en çok 96 yerel dosya, toplam 2.000.000 bayt ve 2.048 içe aktarma adımı incelenir. Tek dosya üst sınırı 512.000 bayttır. Eksik analizde öneriye öncelik verilmez.
- Eski satırlar tek başına güven kanıtı sayılmaz. Yerel Auto Mode, daha önce korunmuş ve teslim edilmiş bir yamadan gerekli koşulları tekrar doğrulayabilirse kaydın ilk tarihini kullanır. Kayıtlar 90 günle ve veritabanı başına 512 satırla sınırlıdır.
- Bir bağımlılık dosyasındaki işlevsel değişim ilgili olmayan bir fonksiyonda olsa bile öneri geri plana düşebilir. Dinamik yükleyiciler, kurulu üçüncü taraf paketler, ağ servisleri ve ortam değişkenleri izlenmez. Test sonuçları önceliklidir.
- [Yeni birim testleri](../../tests/test_repair_dependencies.py) aynı yamanın çelişkili sonuçlarını, eski kayıtları, döngüleri, bağlantıları ve sınırları kapsar. [Geliştirme dalındaki tam test](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49255016568) 894 testte 343,13 saniye sürdü.

## Gerçek depo, yerel model ve bulut

Güncel [5.10.0 kodunda](https://github.com/WeAreTheArtMakers/modAI-local/tree/4adb1e6db35cf752d8de2721dd35d215631282d9) sınırlı inceleme 17,136 saniyede dört adayı kontrol etti. `calibration.py`, `benchmark_continuity.py`, `evidence_memory.py` ve `scores.py` için incelenen davranışlarda yeni hata yeniden üretilemedi.

Yama üretimini ölçmek için MODAI'nin [daha önce hata veren gerçek sürümünü](https://github.com/WeAreTheArtMakers/modAI-local/tree/81ecf4c583d903b10037db646a1f8cc85b56d0ab) kullandık. Her çalışmada MODAI'nin `investigate` yordamı temiz kopyada örneği kendisi aradı. `--probe-inputs`, dosya adı veya test seçicisi verilmedi. İki konumun bulunması deneyin sonuç kontrolüydü. `propose` aşamasında her iki konumda da doğrulanmış yerel geçmiş eşleşti. İstemciye açık kod kesiti ve sınırlı yanıt biçimi verildi. Yerel geçmişin kendisi gönderilmedi. Bu, standart API anahtarlı bulut yazıcısından ayrı bir deneydir.

| Model | İstemci süresi | Keşif ve hedefli kontroller dahil | Sonuç |
|---|---:|---:|---|
| Qwen2.5 Coder 1.5B, llama.cpp, CPU, 4.096 bağlam | 15,071 sn | 42,654 sn | Geçti |
| Claude Opus 5.5, CLI | 9,494 sn | 88,225 sn | Geçti |

Her iki model `CodingTools.ls` ve `CodingTools.find` için normal dosya verildiğinde `NotADirectoryError` seçti. Yama SHA-256 özeti iki denemede de `30d40b37f18d3abca7f90537e19bd89445d8af0c1790a6a8adb670d4449cfb8b` oldu. Python kalite kontrolü, etkilenen testler, ilgili pytest testi, davranış tekrarı ve test bütünlüğü geçti. Her model için 810 tarihsel testin tamamı tekrar çalıştırılmadı. Farklı sistem yükleriyle alınan tekil süreler bir hız sıralaması vermez.

## Tamamlanamayan denemeler

İlk denemelerde Git kopyası 90 saniyeyi aştı. Bağımsız ölçümde 320 dosyanın kopyalanması 108,32 saniye sürdü. İzole kopya için ayrı bir 420 saniye üst sınırı tanımlandı. Diğer Git komutları için sınır 90 saniye kaldı. Kaynak commit kontrolü korundu.

Gemma 4 E2B için başlatılan Auto Mode oturumunda keşif 200/810 noktasında 1.027,59 saniye sonra durakladı. Düzenleme uygulanmadı. Bu sayı bir test geçiş oranı değildir. Ayrı denemede LM Studio modeli zamanında yükleyemedi. Ollama'daki küçük modelin karar denemesi de süreyi aştı. OpenAI CLI, istenen `gpt-6.3-astra` modelini bu hesapta kabul etmedi. Bunlar başarılı model çalışması olarak sayılmadı. [Paket ve son kontroller](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v5.10.0).
