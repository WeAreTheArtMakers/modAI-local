# MODAI kendi deposunda kanıta dayalı onarım

14 Aralık 2026 · 16 GiB Apple M1 Pro · Python 3.12.11 · LM Studio · 4.096 token bağlam

**Sonuç.** Otomatik seçim Qwen2.5-Coder 1.5B'yi kullandı. Üç ayrı görevde model, üç dosyadaki beş okuma noktasına açık UTF-8 kodlaması ekledi. Her yama kendi temiz teslim denetimini geçti. Üç bulgu da aynı taşınabilirlik sorunuyla ilgiliydi. Bu deney farklı hata sınıflarındaki başarı oranını ölçmüyor.

## Deney düzeni

Geliştirilmekte olan Python sürümünü önce [468b185](https://github.com/WeAreTheArtMakers/modAI-local/commit/468b1858ec113694f6ecd57fa71cc8aca5dc16c9) sürümünün temiz kopyasında, ardından önceki onarımları içeren yerel kopyalarda çalıştırdık. Testlere hata eklemedik. Her koşuda aynı genel istek kullanıldı. Komutta dosya, hata türü, test, kabul örneği ya da `--probe-inputs` bulunmuyordu.

```bash
unset PYTEST_ADDOPTS MODAI_REVIEW_MAX_TESTS
MODAI_HARNESS_MAX_TURNS=8 modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 \
  --cycles 4 --model-timeout 90 --model-max-output 384 --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen bir hatayı bul, yeniden üret, en küçük doğru düzeltmeyi yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

Yalnızca güvendiğiniz temiz bir Git deposunda çalıştırın. Bu komut yerel proje kodunu çalıştırır ve dış kaynaklara erişir. Bu koşularda araştırma adımı pytest belgelerine ve PyPI bilgilerine ulaştı. Model çağrıları yerel kaldı. Güncel sürüm yayımlanan yamaları içerdiğinden aynı hataların tekrar bulunması beklenmez.

## Nasıl karar verildi?

1. [Planlayıcı](../../modai/quality/review_plan.py) kaynak dosyalarıyla korunan testleri, yerel içe aktarmalarla ve işlev çağrılarıyla eşleştirdi. Yapılandırılmış metin okuma, değişken bölen ve girdi dönüşümü için en fazla dört aday seçebiliyor. Her adayda en fazla üç ilişkili testi beraber çalıştırıyor. Ön incelemenin ortak süresi 45 saniye. Açık bir pytest seçimi, test sayısı sınırı veya devam eden bir tarama bu adımı atlıyor.
2. [Keşif ve tekrar çalıştırma](../../modai/quality/review.py) mevcut testleri ayrı Git kopyalarında, `LC_ALL=C` ve `PYTHONUTF8=0` ile çalıştırdı. Kontrol geçtiğinde yalnızca belirlenen okuma satırlarında `-X warn_default_encoding` ve pytest uyarı filtresiyle `EncodingWarning` hataya dönüştürüldü. Bu ek koşul, sıradan testte görünmeyen sistem kodlaması bağımlılığını ortaya çıkardı.
3. İkinci temiz kopyada aynı hata, test ve kaynak konumu doğrulanmadan düzenleme istenmedi. Dosya ve test seçimini Python kodu yaptı. Yerel model, sınırlandırılmış bir JSON yanıtıyla parametre ve değer önerdi. Bu kodlama tanısında doğrulayıcı yalnızca UTF-8 yazımlarını kabul ediyor. Modelin boş yanıtla vazgeçmesi mümkün.
4. Her düzenleme sonrasında test grubu aynı koşullarda çalıştı. Hata başka bir satıra geçtiğinde sonraki düzenleme yeni bulguyu kullandı. Aynı dosyada en fazla üç farklı satıra izin veriliyor. Temiz teslimde grup yeniden çalıştı, normal ortamda tüm test paketi ve test bütünlüğü denetlendi. Keşif konumu teslimde kullanılmadı.
5. `modai --inspect-run RUN_ID` içinde `review_evidence` son 32 adımı gösterir. `hypothesis`, `node` veya `nodes`, `path`, `line`, `outcome` ve `next_step` alanları ilgili aşamalarda doldurulur. Ayrı teslim kaydında yamanın SHA-256 özeti bulunur.

Eşleştirme sezgiseldir. Ön inceleme özellikle doğrudan çağrıları, üst düzey Python işlevlerini ve süsleyicisiz pytest işlevlerini kapsar. İlk adaylar kanıtlanamazsa mevcut, kaldığı yerden devam edebilen test taraması devreye girer. Genel incelemede aynı sonuç için ısrar eden aramalar elenir. Tek başına modelin başarı beyanı veya kaynak kodda görülen bir örüntü teslim için yeterli değildir.

## Nerede yanıldı, ne değişti?

İlk denemede tek bir test, durdurma dosyası yolunu kapsadı. Model iki okuma noktasını değiştirdi. 669 yerel token harcandı. Temiz teslim 270,08 saniyede geçti, toplam süre 283,86 saniyeydi. Ayrı bir kontrolde çalışan süreç kapandığında Türkçe karakter içeren raporun üçüncü kez okunması hâlâ `UnicodeDecodeError` verdi. İlk yama yayımlanmadı.

Planlayıcıya aynı işlevi kullanan testleri gruplama özelliği eklendi. Aynı temiz sürümden tekrar başlayan MODAI, durdurma ve kesintiden kurtarma testlerini birlikte seçti. İlk düzenleme sonrası hata 266. satırdan 273'e geçti. İkinci düzenlemeden sonra diğer test 282. satırı gösterdi. Üçüncü düzenleme iki kontrolü de geçirdi.

## Yayımlanan model düzenlemeleri

| Değişen dosya | Düzenleme | Yerel token | Temiz teslim | Toplam |
| --- | ---: | ---: | ---: | ---: |
| [Gözetici raporu](../../scripts/endurance.py) | 3 | 992 | 288,88 sn | 304,65 sn |
| [Deney raporuna devam](../../scripts/field_lab.py) | 1 | 283 | 319,63 sn | 333,53 sn |
| [Python ifade onarımı](../../modai/core/expression_repair.py) | 1 | 306 | 328,63 sn | 343,51 sn |

Üç nihai koşuda toplam **1.581 yerel token ve 0 bulut token** kullanıldı. İlk, eksik deneme dahil dört koşunun toplamı 2.250 yerel tokendı. Bazı test süreçleri eşzamanlı çalıştı. Süreleri toplayarak tek bir oturum süresi veya hızlanma oranı hesaplamak doğru olmaz. Her nihai koşunun %94,8–95,8'u temiz teslim kontrolünde geçti.

Her komut bir onarım hedefiyle sınırlıydı. Ayrı denemeleri geliştirme sırasında biz başlattık. Son denemede kullanılan kopya, önceki rapor okuma yamasının teslimi sürerken onun aday sürümünden oluşturuldu. Teslim sonrasında dosyaların bayt düzeyinde aynı olduğu kontrol edildi. Doğrulanan yamalar ayrı ayrı ana geliştirme dalına uygulandı. MODAI kendi kendine GitHub'a yazmadı.

## Kullanıcıya etkisinin bağımsız kontrolü

Aşağıdaki kontroller, model düzenlemelerini tamamladıktan sonra ayrı olarak yapıldı. JSON'un varsayılan olarak Unicode karakterleri kaçış dizileriyle sakladığı durumlarda sorun görünmeyebilir. Kontrollerde kaçış dizisi yerine doğrudan UTF-8 harf içeren geçerli belgeler kullanıldı.

| Kontrol | Önce | Sonra |
| --- | --- | --- |
| Türkçe model adı içeren rapor ve durdurma dosyası | UnicodeDecodeError | Geçti |
| Süreç kaybı sonrası aynı rapordan yeniden başlatma | İlk adayda da UnicodeDecodeError | Geçti |
| Türkçe etiketli deney raporunu açma | UnicodeDecodeError | Alanlar korundu |
| Türkçe yorum içeren Python işlevi | Düzenleme önerisi yok | Beklenen ifade üretildi |

Bu son kontrollerde süreç kaybı ve ifade üreten model yanıtı denetimli olarak canlandırıldı. Gerçek modelle yapılan dört Auto Mode çalışması ayrı ölçümlerdir. [Regresyon kodu](../../tests/test_evidence_review.py) her iki durumu da sınar.

## Ek geliştirici düzeltmeleri

- Sabit ve satır düzeltme araçlarında, bağımlılık dosyası araştırmasında, arama çıktısında ve dayanıklılık işinin oturum JSON'unda UTF-8 açıkça belirtildi. Bunlar yukarıdaki beş model düzenlemesinden ayrı değişikliklerdir.
- MODAI kendi kurulumunu dizine alırken eski çalışma ve doğrulama kopyalarını atlıyor. Ölçülen çalışma alanında yalnızca eski doğrulama kopyaları 581 girdi kaplıyordu. Başka projelerin aynı adlı dizinleri korunuyor.
- Devam eden oturumu okuyan döngüde yerel ad çakışması giderildi. Önceden oluşan hata, kaldığı yerden devam regresyonuyla yeniden sınandı.
- İlk sınırlı ASCII denemesi, 14 test hatasında durdu. İlgili testlerin metin okuma ve yazma kodlamaları düzeltildi. Sonraki tam denemede 661 test geçti ve dört ek testte oturum JSON'u, README ve Türkçe altyazı okuması düzeltildi. Mevcut testlerin beklentileri korundu.

## Sonuçların doğrulanması

18 yeni testle toplam 671 test oldu. Aynı Python kaynakları ve testleriyle iki ayrı dizinde, ikişer pytest işçisiyle eşzamanlı çalıştırdık. Normal macOS ortamında 671 test 267,34 saniyede, ASCII ortamında 671 test 269,06 saniyede geçti. Değişen Python dosyalarında Ruff ve Git boşluk denetimleri de geçti.

```bash
unset PYTEST_ADDOPTS MODAI_DELIVERY_WORKERS MODAI_REVIEW_MAX_TESTS
python -m pytest -q --tb=short -n 2 --dist=loadfile --max-worker-restart=0
LC_ALL=C PYTHONCOERCECLOCALE=0 PYTHONIOENCODING=utf-8 PYTHONUTF8=0 \
  python -B -X utf8=0 -m pytest -q --tb=short -n 2 --dist=loadfile --max-worker-restart=0
```

[README](../../README.md) · [Önceki test keşfi deneyi](review-continuity.md)
