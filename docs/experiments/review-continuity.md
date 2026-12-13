# Test keşfine devam etme ve doğrulanmış onarımlardan öğrenme

14 Aralık 2026 · MacBook Pro, Apple M1 Pro, 16 GiB · Python 3.12.11 · pytest 9.2.0 · LM Studio · 4.096 token bağlam

**Sonuç.** MODAI kendi deposunda iki gerçek zaman aşımından sonra 638 testin sonuna ulaştı. Model sekiz tur içinde yeni bir uygulama hatasını doğrulayamadı. Yama çıkmadı. Ayrı bir küçük Git projesinde iki model aynı hatayı giderdi ve iki yama da bağımsız teslim kontrolünden geçti.

## Kendi deposunda ipucu vermeden inceleme

Geliştirilmekte olan Python sürümünü, [dd306a3](https://github.com/WeAreTheArtMakers/modAI-local/commit/dd306a323f6a080cf0f1333d60be8ea3a3ae0f75) sürümünün temiz bir kopyasında çalıştırdık. İlk komut test, dosya, örnek girdi veya hata türü belirtmedi. Test filtresi kullanmadık. İlk duraklamayı denetlemek için yalnızca ilk komutta 60 test sınırı koyduk. Araştırma aracı projenin pytest yapılandırmasına göre pytest belgelerine ve PyPI üst verisine erişti.

```bash
unset PYTEST_ADDOPTS
export MODAI_HARNESS_MAX_TURNS=8
MODAI_REVIEW_MAX_TESTS=60 modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 \
  --cycles 1 --model-timeout 90 --model-max-output 384 --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen bir hatayı bul, yeniden üret, en küçük doğru düzeltmeyi yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

İlk ölçümde devam özelliğini tek tek sınamak için aynı oturumu üç kez aşağıdaki komutla açtık. Araştırma seçenekleri yalnızca yeni görevde kullanıldı. Otomatik ek turu daha sonra ayrı ölçtük.

```bash
modai --auto-model --auto-mode --allow-write --trust-project-commands \
  --mode solo --num-ctx 4096 --cycles 1 --model-timeout 90 \
  --model-max-output 384 --language en --verbose --resume RUN_ID
```

| Keşif konumu | Komutun toplam süresi | Sonuç |
| --- | ---: | --- |
| 0 → 60 | 34,25 sn | Elle belirlenen sınıra ulaşıldı |
| 60 → 300 | 181,44 sn | Keşif süreci 180 saniyede kesildi |
| 300 → 561 | 181,99 sn | Keşif süreci 180 saniyede kesildi |
| 561 → 638 | 160,57 sn | Kalan testler tarandı ve model sekiz tur inceleme yaptı |

Dört komut toplam 558,25 saniye sürdü. Bu süre komutlar arasındaki beklemeleri dışarıda bırakır. İlk üç bölümde model çağrılmadı. Son bölümde otomatik seçilen Qwen2.5-Coder 1.5B toplam 33.206 yerel token kullandı. Bulut token sayısı sıfırdı. Model, genel komut aracıyla üç kez aynı `python3 -m pytest` çağrısını yaptı. Üçü de modelin seçtiği 10 saniyelik süreyi aştı. Kaynak depo ve çalışma kopyası temiz kaldı. Oturum `needs_attention` durumunda bitti.

Bu gözlemden sonra hedef belirtilmeyen incelemede, ilk düzenlemeden önce zaman aşımına uğramış özdeş komutlar aynı denemede tekrar çalıştırılmıyor. Modele kapsamı daraltması öneriliyor. [Kayıtlı çağrılara dayalı regresyon testi](../../tests/test_review_continuity.py) üç aynı istek ve bir tekil test isteği gönderiyor. Yalnızca ilk komut ve tekil test çalışıyor. Bu kontrol test veya teslim süre sınırını artırmıyor.

**638/638 keşif sayacıdır.** Keşif, `LC_ALL=C` ve `PYTHONUTF8=0` altında uygulama koduna kadar izlenebilen istisnaları arar. Örneğin yalnızca testteki bir beklentinin sağlanmaması otomatik onarım hedefi seçilmez. Yama üretilmediği için bu depoda teslim kontrolü tetiklenmedi. Geliştirilen sürümün normal ortamda çalıştırılan regresyon paketi ayrı bir ölçümdür.

### Geliştirilen Python sürümünün doğrulaması

Mac üzerinde test seçimi olmadan **653 testin tamamı 223,07 saniyede geçti**. Önceki 638 teste 15 regresyon testi eklendi. Değişen Python dosyalarında Ruff ve Git boşluk denetimleri de geçti. Bu süreye bağımsız model denemeleri dahil değildir.

```bash
unset PYTEST_ADDOPTS MODAI_DELIVERY_WORKERS MODAI_REVIEW_MAX_TESTS
python -m pytest -q --tb=short -n 2 --dist=loadfile --max-worker-restart=0 --durations=5
```

### Otomatik ek tur ve kesinti sınırları

Ayrı bir kopyada `MODAI_REVIEW_MAX_TESTS=4` ve `--cycles 1` kullandık. İlk denemede 4. testten sonra eşzamanlı bir LM Studio oturumunda modelin geçici adla görünmesi, katalog sorgusunun modeli bulamamasına yol açtı. Model boşalınca aynı kopyada 4 → 8 → 12 geçişi 7,66 saniyede tamamlandı. Dinamik yüklemede başka bir MODAI oturumunun geçici model adını kullanmadan keşfi sürdürecek şekilde sorguyu düzelttik. Model çağrısı gerektiğinde kilit ve katalog denetimleri korunuyor. Bu durumu [sahte katalogla](../../tests/test_lmstudio.py) sınadık.

Düzeltmeden sonra aynı oturumu `--resume` ile açınca 12 → 16 → 20 geçişi 7,57 saniye sürdü. Her iki komut da bir kez otomatik devam etti ve ek tur hakkı bitince `paused` durumunda çıktı. Yerel ve bulut token sayıları sıfırdı. Bu iki koşuda başka bir modele ait kilit tutulmuyordu.

Son olarak gerçek LM Studio sunucusunda ayrı bir MODAI oturumu Qwen'i 4.096 token bağlamla yükledi ve kilidi tuttu. İkinci oturumda `MODAI_REVIEW_MAX_TESTS=1` ile 20 → 21 → 22 geçişi 6,70 saniye sürdü. İkinci oturum model çağrısı yapmadı. İlk oturumun modeli hâlâ yüklüydü ve deneme sonunda sahibi tarafından kapatıldı.

- Zaman aşımına uğrayan test sonraki turda yeniden çalışır. Bir test tek başına tur sınırını aşıyorsa, ilerleme olmadığı için otomatik döngü durur. Ayrı olarak o testi ve bağımlılıklarını inceleyin.
- Başka bir Git sürümü, korunan test içeriği, gizlilik profili, Python veya pytest sürümü, test seçimi ya da toplanan test sırası konumu geçersiz kılar. Bozuk kayıt ve tamamlanmış tarama yeni incelemede baştan başlar.
- Konum, proje ve gizlilik profili için yerel olarak tutulur. Aynı projede eşzamanlı birden fazla keşif son kaydı değiştirebilir. İlerleme bilgisi teslimde test atlama yetkisi vermez.

## Artımlı proje dizini

Aynı sürümün ayrı kopyasında `project_graph(root, "", limit=600, full_edges=True)` çağrısını yedi kez dizini silerek, yedi kez dizini koruyarak ölçtük. Süreler Python süreci içindeki çağrıya aittir. Her çağrıda sembol ve bağımlılık sonuçlarını karşılaştırdık.

| Durum | Yeniden çözümlenen | Dizinden okunan | Süre |
| --- | ---: | ---: | ---: |
| Boş dizin, 7 ölçümün ortancası | 185 | 0 | 394,04 ms |
| İçerik aynı, 7 ölçümün ortancası | 0 | 185 | 34,01 ms |
| Tek dosyaya satır sonu ekleme, 1 ölçüm | 1 | 184 | 33,63 ms |

Değişmeyen projede grafik oluşturma süresi %91,4 kısaldı. Bu oran model üretimi, test veya tüm görev süresine genellenemez. Deneme dosyasını önceki haline döndürdük. Dizin dosya özetlerini, sembolleri ve içe aktarma adlarını saklar. Aynı boyutta ve aynı zaman damgasında bile içerik değişirse dosya yeniden çözümlenir. Dosya eklenip silindiğinde bağımlılıklar tekrar hesaplanır.

## Qwen ile öğrenilen yöntemi Gemma ile deneme

İki dosyalı ayrı bir Git projesinde tek pytest örneği UTF-8 kodlamalı Türkçe bir JSON belgesi oluşturdu. Okuyucu `json.loads(path.read_text())` çağırıyordu. İki model de aynı değişmemiş Git sürümünde başladı. Bu kontrollü denemede hata baştan biliniyordu. Modellere yalnızca genel görev verildi.

İlk iki Qwen denemesi 11,55 ve 8,72 saniyede `pytest_replay` aşamasında başarısız oldu. MODAI değişiklikleri geri aldı. Üst dizindeki pytest ayarları iç içe çalışma kopyalarında test kimliğini değiştiriyordu. Keşif ve tekrar çalıştırma artık incelenen projenin kökünü kullanıyor. [İç içe kopya regresyon testi](../../tests/test_review_continuity.py) bu durumu yeniden oluşturuyor.

| Model | Bellek | Yerel token | Teslim | Toplam |
| --- | --- | ---: | ---: | ---: |
| Qwen2.5-Coder 1.5B | Onarım yöntemi kaydedildi | 183 | 2,11 sn | 12,70 sn |
| Gemma 4 E2B | Aynı yöntem önerildi | 182 | 3,29 sn | 110,38 sn |

İki model de `path.read_text(encoding='utf-8')` yazdı. Yama özetleri aynıydı. İkinci kez kayıt eklenmedi. Her iki koşuda Python kalite denetimi, pytest, özgün hatanın tekrar sınanması, test bütünlüğü ve temiz teslim geçti. Aktarımın hız veya başarı oranına etkisini ölçmek için tek örnek yeterli değildir.

Yöntem tablosunda yamanın özeti, hata ve ifade yapısının özeti ve öneri türü saklanır. Bu örnekte ipucu hangi parametrenin kontrol edileceğiydi. Değeri model seçti. Kaynak satırları ve sabit değerler bu tabloya yazılmaz. Olağan oturum kayıtları ayrı tutulur. Geçmiş yöntemler çelişirse öneri verilmez. Proje ve gizlilik profili başına en fazla 500 kayıt tutulur.

[Keşif ve bellek regresyon testleri](../../tests/test_review_continuity.py) · [Kullanım](../../README.md)
