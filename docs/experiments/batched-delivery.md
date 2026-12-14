# MODAI kendi arama araçlarını nasıl onardı?

14 Aralık 2026 · Apple M1 Pro · 16 GiB · Python 3.12.11 · pytest 9.2.0 · LM Studio · 4.096 token bağlam

## Sonuç

MODAI, kendi deposunun [d6743e2 sürümündeki](https://github.com/WeAreTheArtMakers/modAI-local/tree/d6743e21489e7c809197be6867934e67c240d8e7) mevcut testlerden iki tür hata için üç bulgu çıkardı. Kullanıcı görevinde dosya, işlev, test adı, örnek girdi veya çözüm yoktu. Kaynak kopyada yapay hata oluşturulmadı. `--probe-inputs`, pytest filtresi ve test sayısı sınırı kullanılmadı. Otomatik seçim LM Studio üzerinde Qwen2.5-Coder 1.5B Instruct modelini seçti. Araştırma modu pytest belgelerine ve PyPI kayıtlarına bağlandı. Model çıkarımı yereldi.

| Araç | Gözlenen davranış | Düzeltme |
| --- | --- | --- |
| `ls` | Tam iki kayıt varken iki kayıt istenince `truncated` doğru dönüyordu. | Bir sonraki görünür kayda bakıp yalnızca istenen sayıda satır döndürüyor. |
| `find` | Sonuçlar önce kesildiği için tam dolu liste ile daha uzun liste ayırt edilemiyordu. | Bir fazla kaydı hesaba katıp sınırı dönüşte uyguluyor. |
| `grep` | `--auto-model` gibi aramalar ripgrep seçeneği olarak yorumlanıyordu. | Arama ifadesinden önce `--` ile seçenekleri sonlandırıyor. |

Üç düzeltme de [aynı dosyada](../../modai/tools/coding.py). Geliştirici tarafından eklenen üç regresyon testi yamasız sürümde kırıldı ve birleşik yamayla geçti. Bunlar inceleme sırasında hedef depoda yoktu.

## Deneyin sınırları

Bu çalışma, sınırlı bir otomatik inceleme deneyi. İnceleme altyapısına iki genel davranış kontrolü ve bunlar için dar kapsamlı düzenleme kuralları ekledik. MODAI proje grafiğinden ilgili testleri seçti. Her adayı önce normal koşullarda çalıştırdı. Sonra iki yalıtılmış kopyada aynı davranış farkını aradı.

- Liste denetimi, mevcut testten dönen kayıt sayısını kullanır. Sınırı bir azaltır, tam sayıya getirir ve bir artırır. Görünür satırları, sıralarını ve kesilme bilgisini karşılaştırır.
- Arama denetimi, testin mevcut ifadesinin önüne sıfır karakter tüketen iki eşdeğer önek ekler. Öneklerden biri tireyle başlar. Normal aramanın gerçekten sonuç verdiğini de doğrular.
- Model uygun koşulu veya seçenek ayıracını seçer. Altyapı seçimi sınırlar, düzenlemeyi oluşturur ve çakışmaları yazmadan önce denetler. Model tek başına yeni tanı kuralları türetmedi. Desteklenmeyen bir yapı veya gözlenemeyen çağrı, başarı kanıtı sayılmaz.

İlk iki tekil denemede modelin liste koşulu önerileri doğrulanamadı. İki denemede de kaynak değiştirilmedi. Sonraki sürüm koşulları eksik, tam dolu ve taşan liste örnekleriyle önceden eledi. Üçüncü denemede `ls` için aday oluştu. Ayrı bir temiz kopyadaki çoklu görevde model toplam **1.161 yerel token** kullandı. Bunun 1.120'si girdi ve 41'i çıktıydı. Bulut modeli kullanılmadı.

## Tekrar üretme

Güvendiğin temiz bir Git deposunda güncel MODAI kurulumu ile çalıştır. `--internet` çevrimiçi kaynak erişimine, `--trust-project-commands` yerel proje komutlarına izin verir. Aynı onarımları tekrar gözlemek için hedef deponun eski sürümü gerekir. Yeni sürümde bu üç hata giderildi.

```bash
unset PYTEST_ADDOPTS MODAI_REVIEW_MAX_TESTS
modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 \
  --cycles 4 --model-timeout 90 --model-max-output 384 --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

Canlı denemede en fazla sekiz ajan turu ayarlandı. O sırada geliştirme aşamasındaki uyarlamalı zamanlayıcı iki pytest işçisi seçti. `modai --inspect-run RUN_ID` içinde `review_evidence`, `review_case.related`, `delivery.replayed_diagnostics` ve `delivery.timings` alanlarından kontroller izlenebilir. Sonuçlar model seçimi ve makine yüküyle değişebilir.

## Teslim maliyeti

[Önceki çalışmadaki yaklaşık %95](repository-self-review.md) bir görevin süresi içindeki teslim payıydı. Aynı Git sürümü ve yama ile yeni ölçümde 265,69 saniyelik teslimin 264,13 saniyesi pytest'e gitti. Hedef kontrol, temiz kopya, korunan testler ve diğer bütünlük denetimleri her iki ölçümde de çalıştı.

| Aynı sürüm ve yama | pytest | Temiz teslim | Sonuç |
| --- | ---: | ---: | --- |
| Önceki yapı, 2 işçi | 264,13 sn | 265,69 sn | Geçti |
| İlk deney, 4 işçi ve geçici bayt kodu önbelleği | 283,74 sn | 286,09 sn | Geçti |

Bu iki çalıştırmada kaynak `468b1858ec113694f6ecd57fa71cc8aca5dc16c9`, yama SHA-256 özeti `28906e1db49440cc0816741a3d3cb1f6bbafc3a499a7d5d06fcba98a2711544e` idi. Dört işçili deneme %7,7 daha uzun sürdü. Sistem yükü ve takas etkinliği değiştiğinden bu farkı tek bir değişikliğe bağlayamayız. Tek yama için doğrulanmış hız artışı yok.

**Üç bulgu için tam paket tek kez çalışıyor.** Desteklenen üç bulgu için üç ayrı teslim yerine tek birleşik yama doğrulanır. Her bulgu ayrı ayrı yeniden sınanır. Bir tanesi bile doğrulanamazsa teslim engellenir. Tam test çalıştırması sayısındaki üçten bire düşüş, geçen sürede aynı oranda azalma garantisi vermez.

Son sürümde `adaptive` 16 GiB sistemde en çok üç işçi seçer. CPU yükünü, serbest bellek oranını ve anlık takas etkinliğini gözetir. Aynı hesaptaki uyarlamalı pytest teslimleri sırayla çalışır. Bekleme ve çalışma süreleri ayrı raporlanır. Paralel komutun geçici dizinindeki Python ve pytest bayt kodu, kaynak içeriğiyle doğrulanır. Proje dosyaları önceden derlenmez ve eski test sonuçları kullanılmaz.

## Zaman aşımı ve yeniden doğrulama

İlk iki teslim kısmen eşzamanlıydı. Tekil `ls` adayında teslim 603,78 saniyede, üçlü adayda 609,12 saniyede başarısız oldu. İkisinde de pytest'in 600 saniyelik bütçesi doldu. Üçlü adayda üç tanı, Python denetimi ve korunan testlerin bütünlüğü geçmişti. Otomatik yama dışa aktarımı yapılmadı.

Tekil aday ayrıca yayımlanmadı. Üçlü adayın SHA-256 özeti `2eed4f72ccb282ce944ef3691744b2d9e73ce6d18be20e6ed4072698be94805a`. Yeniden doğrulama bu özeti, korunan testleri ve kaynak sürümünü kontrol eder. Tam paketi baştan çalıştırır. İlk başarısız kaydı korur. Bu örnekte işçi sayısı ve süre yalnızca bu komut için ayarlandı.

```bash
MODAI_DELIVERY_WORKERS=2 MODAI_PYTEST_TIMEOUT=900 \
  modai --verify-delivery RUN_ID --trust-project-commands
```

**Kurtarma başarılı oldu.** Kayıtlı üçlü adayın özeti yeniden oluşturulan yamayla eşleşti. İlk başarısız oturum kaydı korundu. Temiz bir kopyada model çağrısı yapılmadan doğrulanan sonuçlar aşağıda.

| Denetim | Sonuç |
| --- | --- |
| Kaynak sürümü, yama özeti ve hazırlık | Geçti · 3,24 sn |
| Üç davranış kontrolünün yeniden çalıştırılması | 3/3 geçti · 4,52 sn |
| Orijinal deponun filtresiz pytest paketi | 671/671 geçti · 609,50 sn |
| Python kalite kontrolü ve korunan dosyalar | Geçti |
| Toplam temiz teslim | **Geçti · 618,11 sn** |

Bu koşuda pytest tek başına ilk 600 saniyelik sınırı 9,50 saniye aştı. Ölçüm bir önceki 653 testlik hız deneyiyle farklı kod ve sistem yükü altında yapıldı. Süreleri doğrudan karşılaştırmak yanıltıcı olur. Yoğun bir Mac'te ikinci bir tam teslim başlatmadan önce mevcut çalışmanın bitmesini beklemek ve gerektiğinde tek seferlik 900 saniye kullanmak uygun.

## Yeni sürüm

[GitHub Actions üzerinde Ubuntu ve Python 3.13](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49187059610) ile geliştirme dalındaki **690 test 253,22 saniyede geçti**. Bu sayı, yamanın uygulandığı tarihsel sürümdeki 671 teste eklenen 19 regresyon testini kapsar. Mac üzerinde 24 hedefli test de geçti. Bunlar arasında eksik grup, geçersiz öneri, sahte başarıya yol açabilecek eski bayt kodu, işçi çökmesi, zaman aşımı ve değiştirilmiş aday kontrolleri var. Değişen Python dosyaları Ruff denetiminden geçti.

[README](../../README.md) · [Önceki inceleme](evidence-review.md)
