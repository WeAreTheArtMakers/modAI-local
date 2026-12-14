# MODAI 5.6.0 · Temiz teslimin bağımsız süreçlerde ölçümü

14 Aralık 2026 · Apple M1 Pro · 16 GiB · macOS arm64 · Python 3.12

## Aynı onarım, aynı test paketi

[Önceki çalışmada](continuity-550.md) Qwen görevinin 555,98 saniyesinden 516,51 saniyesi (%92,9) teslimde geçmişti. Aynı makinede mevcut yükle 5.5.0 yeniden ölçüldü. Aşağıdaki dört koşuda hedef [MODAI 5.4.0](https://github.com/WeAreTheArtMakers/modAI-local/tree/81ecf4c583d903b10037db646a1f8cc85b56d0ab) ve yama aynıydı. Seçici, test sayısı sınırı ve `--probe-inputs` kullanılmadı. Pytest için üst sınır 900 saniyeydi. Süreler temiz teslimin duvar saati süresidir.

| Koşu sırası | Sürüm ve düzen | Süreç | Pytest aşaması (sn) | Teslim (sn) | Geçen |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | 5.5.0, ortak kopya | 2 | 307,721 | 311,440 | 810 |
| 2 | 5.6 geliştirme sürümü, ayrı kopyalar, ilk koşu | 3 | 245,343 | 247,817 | 810 |
| 3 | 5.6 geliştirme sürümü, 57 dosyanın süreleriyle | 3 | 230,976 | 233,254 | 810 |
| 4 | 5.5.0, ortak kopya | 3 | 277,832 | 279,720 | 810 |

Üç süreçli eski sürüme göre ilk koşu %11,4, süre geçmişiyle tekrarlanan koşu %16,6 daha kısa sürdü. İki süreçli eski sürüme göre son fark %25,1. Bu ikinci karşılaştırma süreç sayısındaki değişikliği de içerir. Her satır tek bir gözlem. Arka plan yükü değişti, ölçümler sırasında video oluşturma ve tarayıcı denemeleri de yapıldı. Sabit hızlanma oranı veya eski %92,9 ile doğrudan karşılaştırma çıkarılamaz.

| Ayrı kopyalarda dağılım | Süreç 1 | Süreç 2 | Süreç 3 | Kopya hazırlama |
| --- | ---: | ---: | ---: | ---: |
| İlk koşu | 380 test / 235,786 sn | 183 / 220,945 sn | 247 / 224,396 sn | 0,776 sn |
| Süre geçmişiyle | 211 test / 224,034 sn | 354 / 223,862 sn | 245 / 223,886 sn | 0,729 sn |

Süreç süreleri testlerin başlangıç, çalıştırma ve kapanış sürelerinin toplamıdır. Paralel çalıştıkları için bu değerler duvar saati süresiyle aynı anlama gelmez. Süre geçmişiyle en erken ve en geç iş yükü arasındaki fark 0,172 saniyeydi.

- Yamanın SHA-256 özeti `30d40b37f18d3abca7f90537e19bd89445d8af0c1790a6a8adb670d4449cfb8b`
- İki ayrı kopya koşusunda da sıralanmış test kimliklerinin SHA-256 özeti `e74dd448ff0075e599379944cbef860f4809d924a5f952500d7c46ea12f4a219`

## LM Studio ve Gemma 4 E2B

Temiz hedefte aşağıdaki komut kullanıldı. Önceki ölçümde bilinen bir hata sınıfının yeniden üretilebilirliği ölçüldü. Modelin son sürümde yeni bir hata keşfettiği sonucuna varılamaz.

```bash
MODAI_DELIVERY_WORKERS=3 MODAI_PYTEST_TIMEOUT=900 MODAI_HARNESS_MAX_TURNS=8 \
modai --auto-mode --local-first --resume-automatically --mode solo \
  --model lmstudio:google/gemma-4-e2b --num-ctx 4096 --cycles 4 \
  --model-timeout 180 --model-max-output 512 --language en --verbose \
  --allow-write --trust-project-commands --no-internet \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

MODAI, normal dosya yolunu boş dizin gibi gösteren `ls` ve `find` davranışlarını iki kez temiz kopyada kontrol etti. Gemma tek düzenlemede iki noktayı düzeltti. Toplam 353 yerel token ve 377,44 saniye kullanıldı. Bunun 247,817 saniyesi (%65,7) temiz teslimdi. Yama önceki çalışmayla bayt düzeyinde aynıydı. Diğer satırlarda aynı kayıtlı yama tekrar doğrulandı. Kaynak depoya eski bir onarım tekrar uygulanmadı.

## Güvenilirlik

Her süreç tüm testleri keşfeder. Denetleyici listelerin aynı sırayla geldiğini, her dosyanın tek sürece atandığını, testlerin kurulum ve kapanış kayıtlarını ve çalışma ya da kurulumda atlama durumunu karşılaştırır. Her kopyanın Git sürümü, hazırlanan ağaç, izlenen dosyalar ve korumalı testler yeniden kontrol edilir. Süre bilgisi sadece sırayı etkiler. Test sonucu önbellekten alınmaz.

Ayrı klasörler portları, veritabanlarını veya kullanıcının hesabını ayırmaz. Ortak durum kullanan testler için seri çalıştırma önerilir. Proje komutlarına yalnızca güvenilen depolarda izin verilmelidir.

## Bulut ve yerel model karşılaştırması

İki sağlayıcıya oturum açılmış CLI üzerinden erişildi. OpenAI tarafında istenen kimlik `gpt-6.3-astra` idi. CLI tam model kimliğini yanıtta teyit etmedi. Anthropic tarafı `claude-opus-5-5` kimliğini teyit etti. Ücretli API uçlarında doğrudan yazıcı çalışması ölçülmedi. Modellerin görüşleri teslim kararını değiştirmedi.

| Kontrol | OpenAI CLI | Claude CLI |
| --- | ---: | ---: |
| Aynı yayımlanmış dizin onarımını ve testini salt okunur inceleme | Onay, 10,19 sn | Onay, 11,74 sn |
| İki işlevin kodlanması, 24 fiziksel satır ve 14 işçi sayısı örneği | 38/38, 10,641 sn | 38/38, 8,096 sn |
| Ek üç geçersiz zaman değeri | 0/3 | 3/3 |
| 5.6 doğrulama işlevinin davranışını tahmin etme | 12/12, 5,917 sn | 12/12, 6,264 sn |

Kodlama satırında süre model isteğini ölçer. Bu karşılaştırmayı oturum açılmış istemcilerle çalıştırmak için `python -m scripts.benchmark_cloud --transport cli --allow-cloud` kullanılır. Bu komut buluta sabit bir görev gönderir.

Son satırda [yayımlanan valid_proof işlevi](https://github.com/WeAreTheArtMakers/modAI-local/blob/4d07db06a111e45da02eb5a0b2def017bddbcebf/modai/quality/worker_pool.py) ve aynı 12 girdi açıklaması verildi. İki işçi, dört test ve geçerli bir rapordan başlanarak her seferinde tek koşul değiştirildi. Test toplamı, mantıksal değerler, boş zamanlar, özet biçimi, sıfır iş yükü, beklenmeyen alanlar, negatif süre ve kesirli tür kontrol edildi. Beklenen sonuçları Python üretti. Bu alıştırma fonksiyon davranışını okuma becerisini ölçer. Proje genelinde hatasız kod yazılacağına dair garanti vermez.

Aynı işlevi ve 12 örneği LM Studio üzerinden Gemma 4 E2B’ye 4.096 token bağlamda verdik. Yerel sonuç 9/12, yükleme ve boşaltma dahil 31,462 saniyeydi. Gemma sıfır saniyelik bir ölçümü, bir sürecin sıfır test almasını ve 64 sıfırdan oluşan biçimsel olarak geçerli özeti reddetti. Bunlar yanlış retlerdi. Bu nedenle modellerin tahminleri kabul ölçütü olarak kullanılmıyor. Test listelerinin eşitliğini ve özeti gerçek denetleyici hesaplar. İşlevin tek başına kontrol ettiği konu rapor biçimidir.

## Sürüm denetimi

5.6 kaynak kodu [4d07db0](https://github.com/WeAreTheArtMakers/modAI-local/commit/4d07db06a111e45da02eb5a0b2def017bddbcebf) üzerinde Mac’te üç temiz kopyada **849 test geçti**. Dağılım 394 + 205 + 250 idi. Pytest 248,86 saniye, kopyalama ve rapor doğrulamasıyla toplam 253,572 saniye sürdü. Bu sayı önceki sürümün 810 testlik karşılaştırma paketinden ayrıdır.

Yeni macOS arşivi geçici bir kullanıcı dizinine kuruldu. Boşluk içeren proje yolunda menü, kabuk, proje belleği ve Studio kontrol edildi. Sekiz bölümlük [rehber](https://wearetheartmakers.github.io/modAI-local/#video) 127,8 saniye, 1600 × 900 piksel, H.264 ve AAC biçimindedir. İngilizce ses Kokoro ile yerel olarak sentezlendi. [Türkçe sayfa](https://wearetheartmakers.github.io/modAI-local/tr.html#video) aynı videoyu 28 Türkçe altyazı kaydıyla açar. Chrome’da 390, 820 ve 1440 piksel genişliklerde dil değiştirme ve oynatma konumu sınandı.
