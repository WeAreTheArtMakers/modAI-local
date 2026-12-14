# Zaman aşımından sonra doğrulama ve iki kodlama deneyi

14 Aralık 2026 · Apple M1 Pro · 16 GiB · macOS

Üç ayrı soruyu ölçtük. İlk deneyde bir zaman aşımından sonra aynı yamanın korunmasını, ikincisinde MODAI’nin kendi kodunu incelemesini, üçüncüsünde iki bulut modelinin sabit bir programlama görevindeki sonuçlarını sınadık.

## 1. Otomatik tekrar ne zaman güvenilir?

[Otomatik tekrar](../../modai/quality/delivery_retry.py) için oturum yalıtılmış olmalı, Auto Mode açık olmalı ve kullanıcı proje komutlarına izin vermeli. Temiz teslimde tek komut pytest olmalı. Gerçek süreç zaman aşımı kaydedilmeli, korunan testler değişmemiş olmalı ve başka bir hata bulunmamalı. Testin yazdırdığı metin bu kararı veremez. Eski kayıtlar için elle doğrulamada önceki biçim de okunur.

İlk sonuç oturum dosyasına yazılır. MODAI sırasıyla 1, 5 ve 15 saniye bekleyerek en fazla üç kez ölçüm yapar. macOS'un bildirdiği boş bellek en az %25, saniyedeki takas yazımı 512 sayfadan az ve bir dakikalık yük ortalaması mantıksal işlemci sayısının en fazla iki katı olmalıdır. Ölçüm eksikse veya kalan süre yetersizse otomatik tekrar atlanır. Görev süresi sıfırlanmaz. Kuyrukta beklemenin ardından çalıştırma koşulları yeniden denetlenir.

Kaynaklar uygunsa MODAI aynı yamanın SHA-256 özetini ve ilk Git sürümünü doğrular. Yeni bir temiz kopyada tüm denetimleri çalıştırır. Uyarlamalı tekrarda en fazla iki işçi kullanılır. Açık işçi ayarları normal kaynak sınırlarına tabidir. Kısmi test sonucu önbellekten geçer sayılmaz. İkinci bir zaman aşımı otomatik döngü başlatmaz. [Regresyon testleri](../../tests/test_auto_delivery_retry.py) ilk ve ikinci kopyanın farklı olduğunu, korunan testleri, süreyi, kuyrukta geri gelen yükü, değişen kaynağı ve hata mesajlarını denetliyor.

**Kontrollü deney.** Küçük bir Git projesinde yanlış toplam döndüren bir işlev düzeltildi. İki ayrı test dosyası kullanıldı. İlk çalıştırmada testin biri uzun süre uyudu. Süre sınırı, pytest süreçleri, Git kopyaları ve yama dışa aktarma gerçekti. Ölçüm girdileri kontrollüydü. İlk işçi seçiminde 1.200 sayfa/sn takas yazımı, tekrar sırasında %40 boş bellek, sıfır takas yazımı ve düşük işlemci yükü verildi. Üst süreçteki `PYTEST_ADDOPTS=-k absent` ayarının temiz teslimi filtrelemediği de denetlendi.

| Pytest bütçesi | İlk deneme | Otomatik tekrar | Toplam | Sonuç |
| --- | --- | --- | ---: | --- |
| 19 sn | Tek işçi, zaman aşımı | İki işçi, yine zaman aşımı | 60,71 sn | FAIL |
| 75 sn | Tek işçi, zaman aşımı | İki işçi, 2/2 geçti | 128,49 sn | PASS |
| 75 sn, son kod | Tek işçi, zaman aşımı | İki işçi, 2/2 geçti | 86,77 sn | PASS |

İlk deneyde ikinci pytest süreci hazırlanırken bütçeden yalnızca 13 saniye kaldı. Süreyi sonraki deneyler için elle artırdık. Her deneyde tek otomatik tekrar yapıldı. Başarılı deneylerde ilk raporun, yeniden doğrulanan yamanın ve dışa aktarılan dosyanın özetleri eşleşti. Kaynak depo temiz kaldı. Son iki koşuda sistem yükü değişti. Süre farkı tek başına hızlanma kanıtı sayılmaz. [Üç koşunun ölçüm verileri](timeout-fixtures.json)

## 2. MODAI’nin kendi deposunu incelemesi

Hedef, [45c83ce](https://github.com/WeAreTheArtMakers/modAI-local/commit/45c83ce45ba0c189f683a306769f3bdd2e0bca3a) sürümünün temiz kopyasıydı. Aşağıdaki komutta hedef dosya, test adı veya örnek girdi yoktu. Hedefe hata eklenmedi.

```bash
MODAI_HARNESS_MAX_TURNS=8 modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 --cycles 4 \
  --model-timeout 90 --model-max-output 384 --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

MODAI, LM Studio üzerinde Qwen2.5 Coder 1.5B Instruct seçti. Oturum 668 girdi ve 30 çıktı tokeni kullandı. Bulut yazıcısı kullanılmadı. Araştırma sırasında pytest belgeleri ve PyPI verisi alındı. İlk kontrol iki mevcut testte gözlenen çağrılardan yola çıktı. [Satır denetimi](../../modai/quality/line_boundaries.py) geçici dosyaya önce normal boşluk, ardından özel karakterler koydu. İki hata ayrı temiz kopyada doğrulandı.

- `read` bir satırın içindeki sayfa sonu, dikey sekme ve bazı Unicode karakterlerini yeni satır sayıyordu. Sonraki satırın numarası kayıyor, numaralı düzenleme bozulabiliyordu. Dosya artık metin akışı üzerinden satır satır okunuyor.
- `grep` aynı karakterlerin bulunduğu tek bir ripgrep eşleşmesini birkaç parça sayıyordu. Tek sonuç sınırında satır yarıda kesilebiliyordu. Araç artık satır sonları normalleştirilmiş çıktıyı fiziksel kayıtlara göre ayırıyor.

**Modelin rolü.** Bu deneyden önce MODAI’ye bu hata ailesini tanıyan bir denetim eklendi. Küçük model, sınırlı seçenekler içinden fiziksel satır kuralını seçti. Kod düzenlemelerini MODAI iki tanınan ifade için üretti. Bu ölçüm, bir modelin her tür hatayı yönlendirmesiz bulabileceğini göstermez.

[Eklenen testlerde](../../tests/test_line_boundaries.py) eski kodla 10 hata ve 1 başarı görüldü. Aynı yamayla yeni testler ve ilgili mevcut testlerin tamamı geçti (14/14, 1,61 sn). Temiz teslimde iki hata örneği de düzeldi. İlk tam paket tek işçiyle 900 saniyelik bütçeye takıldı. İlk temiz teslim 906,34 sn, bütün oturum 975,23 sn sürdü. Zaman aşımından kısa süre önce %35 boş bellek, 7.416 sayfa/sn takas yazımı ve 10 mantıksal işlemcide 29,66 yük ortalaması ölçüldü. MODAI `retry_skipped=resources` kaydetti. Oturum `needs_attention` durumunda kaldı.

Aynı yama için ayrı doğrulama komutu aşağıdadır. Bu komut modeli kullanmaz, ilk kaydı korur ve aynı temiz depo ile özgün oturum dizinini gerektirir.

```bash
MODAI_DELIVERY_WORKERS=2 modai --verify-delivery RUN_ID --trust-project-commands
```

**[Elle başlatılan doğrulama geçti](delivery-724-recheck.json).** Hazırlık 1,74 sn, iki özel hata örneği 2,75 sn, iki işçili pytest 523,18 sn sürdü. Hedef sürümün 724 testi de geçti. Temiz teslim 528,61 sn, komutun toplam süresi 530,27 sn oldu. Bu sonuç ilk oturumun süre aşımı kaydını değiştirmedi. İlk deneme tamamlanmadığı ve yük değiştiği için buradan bir hızlanma yüzdesi hesaplanamaz.

Yamanın SHA-256 özeti `75e71b8280cff8a846bd6d68771888067ba0ab6c5cd4a8b3cb60ec16670cfe51`. Oturumun yalıtılmış kopyasındaki `modai/tools/coding.py` ile yayıma hazırlanan dosya ve Git farkı bayt bayt karşılaştırıldı.

**Yeni sürümün tam paketi.** Yeni testlerin de bulunduğu [881cf32 sürümü GitHub Actions üzerinde 768 testi geçti](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49206476696). Ubuntu 24.04 ve Python 3.13 üzerinde pytest süresi 270,42 sn oldu. Bu ölçüm ile Mac'teki 724 testlik hedef sürümün koşulları farklıdır.

## 3. Bulut modelleriyle aynı iki işlev

[Karşılaştırma aracı](../../scripts/benchmark_cloud.py) sabit bir istemle satır ayırma ve yeniden denemede işçi sayısı hesabı istedi. Hedef deponun içeriği isteme eklenmedi. Doğrudan API anahtarları bulunmadığından oturum açılmış Codex ve Claude komut satırı araçları kullanıldı. API istek biçimleri [benzetilmiş yanıtlarla](../../tests/test_cloud_comparison.py) denetlendi. Yeni Anthropic modellerinde kabul edilmeyen örnekleme parametresi istekten çıkarıldı. [Anthropic geçiş belgesi](https://platform.claude.com/docs/en/models/opus-5-5/migration-guide)

| İstenen model | Yanıt kimliği doğrulandı mı? | İstek | Çıktı tokeni | İşlevsel | İstemdeki işlevlerle | Geçersiz süreler |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `gpt-6.3-astra` | Hayır | 8,397 sn | 149 | 38/38 | 38/38 | 0/3 |
| `claude-opus-5-5` | Evet | 10,012 sn | 591 | 38/38 | 14/38 | 3/3 |

- Codex CLI, model adını komutta aldı fakat JSON yanıtında bağımsız bir model kimliği döndürmedi. Eski CLI sürümü bu isteği reddetti. Eşleştirilmiş ölçümde uyumlu sürüm kullanıldı. Claude kimliği `modelUsage` alanında görüldü.
- İşlevsel çalıştırma `str` ve `float` tiplerine de izin verdi. İstemdeki listeye tam uyum ayrıca ölçüldü. Claude'un satır işlevi izin listesi dışındaki `str` tipini kullandığından bu aşamada 24 örnek geçemedi.
- İstemden bağımsız üç ek kontrolde kalan süre yerine `None`, `"60"` ve `[]` verildi. Güvenli sonuç sıfır işçi olarak tanımlandı. OpenAI yanıtı karşılaştırma hatası verdi. Claude bu girdileri reddetti. Bu üç kontrol 38 örnekten ayrı raporlanır.
- İlk değerlendirme aracı olağan döngü ve liste işlemlerini gereksiz yere sınırlıyordu. Düzelttikten sonra kaydedilen aynı iki yanıtı değerlendirdik. 38 örneği 250 kez çalıştıran üç yerel ölçümün ortancası sırasıyla 6,91 ve 12,57 ms oldu. Bu süre Python test döngüsünü de içerir.
- Her satır tek bir eşleştirilmiş üretimden geliyor. İstek süresine istemci açılışı dahildir. Sağlayıcıların sistem istemleri, önbellekleri ve token sayımı farklıdır. Sonuçlardan genel hız, maliyet veya büyük depolarda onarım üstünlüğü çıkarılamaz. [İstem ve kod özetleriyle ölçüm verisi](cloud-writer-comparison.json)

```bash
python -m scripts.benchmark_cloud --transport cli --allow-cloud
```

İşlevsel veya kısıtlı çalışma başarısız olursa araç sıfırdan farklı çıkış kodu döndürür. Üç ek girdi bilgi amaçlıdır. Sadece model adının gönderilmiş olması kimliğin doğrulandığı anlamına gelmez.
