# MODAI 5.4.0 · Model seçimi ve macOS dağıtımı

14 Aralık 2026 · Apple M1 Pro, 16 GiB RAM

## Ölçülen model seçimi

Bir genel hız sıralaması farklı kodlama işlerinde yanlış yönlendirebilir. [Görev sınıflandırıcısı](../../modai/models/scores.py) önce uyumluluğu ve çok dosyalı işleri, ardından onarım, yeniden düzenleme, performans, test ve yeni özellik isteklerini ayırt eder. Tanıyamadığı istekleri ayrı tutar. Kural tabanlı sınıflandırmadır. Birden fazla amaç içeren komutları `--explain-model` ile kontrol etmek yararlı olur.

[Proje geçmişi](../../modai/models/capabilities.py) aynı çalışma dizininde en yeni 250 oturum dizinini tarar. Yazıcı ve kapsam başına en fazla 12 testli sonuç seçilir. İki örnek olduğunda önce kabul kuralı, ardından dosya, klasör, dil ve proje sırası kullanılır. Teslim zaman aşımı, yarım kalan veya değişen yazıcılar ve test kanıtı olmayan sonuçlar dışlanır. Yerel yazıcı geçmişi ile açıkça izin verilmiş bulut yazıcısı geçmişi ayrı tutulur.

Her proje sonucu iki oy değerindedir. Yerel kıyaslamalardan en fazla altı oy eklenir. Küçük örneklerin etkisini dengelemek için puan, ağırlıklı başarı sayısının bir fazlasının ağırlıklı deneme sayısının iki fazlasına bölümüdür. Eşitlikte önce örnek ağırlığı, ardından aynı kapsamdaki başarılı sürelerin ortancası dikkate alınır. Kayıtlı bir yerel kıyaslama yoksa sıralamaya girmek için en az iki testli sonuç ve bir başarı gerekir. Ölçüm yoksa uygun donanım kalibrasyonu veya yapılandırılmış yerel model kullanılır. Bulut havuzunda yeterli örnek yoksa ilk izinli aday seçilir.

[Seçim testleri](../../tests/test_measured_selection.py) denetlenebilir geçmiş kayıtlarıyla puan sırasını, proje yalıtımını, açık bulut iznini, çevrimdışı önizlemeyi ve seçilen yazıcının çalıştırma katmanına ulaşmasını doğrular. Bu testlerin sıralaması sentetik kayıtlarla sınandı. Canlı yerel denemede yeni bir proje kopyası kullanıldığı için seçim nedeni `calibration` oldu. CLI üzerinden yapılan aşağıdaki kısa kıyaslamalar gerçek proje başarısı olarak hafızaya yazılmadı.

## Kendi deposunda yeni iki hata

Hedef [5acba08](https://github.com/WeAreTheArtMakers/modAI-local/commit/5acba08093dc486146b9547b9cd4721c30380264) sürümünün temiz kopyasıydı. Testler değiştirilmedi, hata eklenmedi. İstemde hedef dosya, yöntem veya örnek girdi yoktu.

```bash
MODAI_DELIVERY_WORKERS=2 MODAI_HARNESS_MAX_TURNS=8 modai \
  --auto-model --auto-mode --research --internet --allow-write --trust-project-commands \
  --mode solo --num-ctx 4096 --cycles 4 --model-timeout 90 --model-max-output 384 \
  --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

- `ls` boş klasörde negatif sonuç sınırıyla hiç dosya olmadığı halde sonuçların kesildiğini bildiriyordu.
- `find` aynı yanlış uyarıya ek olarak altı dosya varken `limit=-2` için üç dosya döndürüyordu. Python negatif dilimleri listenin sonundan sayıyordu.

Bu deney için [inceleme katmanına](../../modai/quality/review_relations.py) listeleme bütçesi denetimi eklendi. Gerçek bir korunan testteki çağrılar geçici, önce boş sonra altı dosyalı bir klasörde yeniden çalıştırıldı. Küçük model doğrulanmış birkaç seçenek arasından bir işlem seçti. Araç o işlemi tanıdığı iki yönteme ayrı ayrı denetleyerek uyguladı. Bu deney belirli bir hata ailesini kapsıyor. Genel amaçlı bağımsız hata keşfi ölçümü olarak yorumlanmamalı.

| LM Studio · Qwen2.5 Coder 1.5B | Token | Sonuç |
| --- | ---: | --- |
| İlk deneme | 746 | Öneri doğrulanamadı. Dosya değişmedi. 26,70 sn. |
| İkinci deneme | 350 | 332 girdi, 18 çıktı. İki satırlık yama ön kontrolleri geçti. |

İlk başarısızlıktan sonra pozitif değerleri değiştiren ve negatif değerleri pozitife dönüştüren adaylar karşı örneklerle elendi. Aynı sınıftaki ikinci yöntemde ilk ifade yeniden denetlendi. İki yöntem artık negatif sonuç sayısını sıfır kabul ediyor. [17 yeni kontrolden](../../tests/test_listing_budget.py) 5'i yamadan önce başarısız oldu. Yama sonrasında 17'si de geçti.

Mac üzerinde iki işçiyle tam doğrulamada pytest 600 saniyelik bütçesini tüketti. Temiz teslim 603,76 sn, tüm oturum 662,65 sn sürdü. MODAI `retry_skipped=resources` kaydetti ve oturumu `needs_attention` durumunda korudu. Aynı oturumun geçerli yerel teslim sonucu olarak başarı bildirilmedi. İki ayrı 93 testlik yerel grup geçti. Grupların bazı testleri ortaktır.

[İki satırlık yama](https://github.com/WeAreTheArtMakers/modAI-local/commit/b5c90a89ec6c467b1f11ce4f1084ba3eadab3710) ile yayıma alınan `modai/tools/coding.py` farkının SHA-256 özeti aynıdır. `78dcaaad486859078fb26825430d22f5f84f42d7ad118462408f018bce4c5158`

GitHub Actions üzerinde iki ayrı tam doğrulama yapıldı. Testler filtrelenmedi.

| Ubuntu 24.04 · Python 3.13 | Pytest sonucu | Süre |
| --- | ---: | ---: |
| [Eski sürüm ve yalnızca MODAI'nin iki satırlık yaması](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49210649667) | 768/768 | 339,80 sn |
| [Kurucu, güncelleme, seçim ve yeni regresyon testleriyle 5.4.0 sürüm adayı](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49210404186) | 810/810 | 334,87 sn |

## Bulut modeli denemeleri

Sabit iki işlev deneyi [karşılaştırma aracı](../../scripts/benchmark_cloud.py) ile çalıştı. Ayrıca her istemciye herkese açık hedef sürümün sadece iki yöntemi ve gözlenen hata davranışları verildi. Öneriler sözdizimi ve izin verilen işlem açısından denetlendi. Kabul edilen ifadeler iki bağımsız kopyada 16 listeleme ve 13 mevcut kontrolle sınandı. Modelden gelen serbest kod çalıştırılmadı.

| İstenen model | İstek süresi | İşlevsel / kısıtlı | Geçersiz süre | Depo örneği |
| --- | ---: | ---: | ---: | --- |
| `gpt-6.3-astra` | 10,392 sn | 38/38 ve 38/38 | 0/3 | İlk yanıt 6,854 sn, 29/29 geçti |
| `claude-opus-5-5` | 7,874 sn | 38/38 ve 38/38 | 3/3 | İlk öneri kabul edilmedi (10,120 sn). İfade kısıtı belirtilen ikinci deneme 3,196 sn, 29/29 geçti |

Doğrudan API anahtarları bulunmadığından erişim, oturum açılmış Codex ve Claude CLI üzerinden sağlandı. Claude model kimliği doğrulandı. Codex'in JSON çıktısı istenen modelin kimliğini ayrıca bildirmedi. OpenAI yanıtı ile yerel yama bayt bayt aynıydı. İkinci Claude yanıtı `max(limit, 0)` kullandı. İstemlerin kapsamı ve deneme sayısı farklı olduğundan buradan genel bir model sıralaması çıkarılamaz. [Ölçümler](cloud-540.json)

## macOS paketi

[Kurucu](../../packaging/macos/Install.command) yönetici izni istemeden ayrı bir Python ortamı kurar. M1 Pro üzerindeki ilk deneme, yolu boşluk içeren geçici bir kullanıcı dizininde 30,33 sn sürdü. Kullanıcının var olan geliştirici bağlantısı değiştirilmedi. İkinci denemede sürüm bilgisi ve indirme yanıtı kontrollü olarak sağlandı. Önce hatalı SHA-256 özeti reddedildi, sonra gerçek 5.4.0 ZIP'i açılarak kurulum gerçekleştirildi. Önceki sürüm bağlantısı, dil, bağlam ayarı, proje notu ve PATH kaydı korundu. Deneme bir eski kurulumdan yükseltme benzetimiydi. Apple imzası ve noter onayı yoktur. Intel indirme yolu hazırlandı ancak fiziksel Intel Mac denenmedi.

`modai` menüsü ve `modai --shell` boşluk içeren proje klasöründe açıldı. İngilizce ve Türkçe sitede 390, 768 ve 1.440 piksel genişliklerde indirme bağlantısı, kurulum komutu, güncelleme sekmesi ve yatay taşma kontrol edildi. [Paket ve güncelleme testleri](../../tests/test_macos_distribution.py)
