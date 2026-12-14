# MODAI 5.8.0 · Başarılı onarımlardan öğrenen çözüm seçimi

14 Aralık 2026 · M1 Pro · 16 GiB · macOS arm64 · Python 3.12

## Hangi değişiklik işe yaradı?

5.7.0 ile kaydedilmiş gerçek bir oturumda `CodingTools.ls` ve `CodingTools.find` için iki yeni kontrol ekleyen yama 810 testi geçti. Önceki onarım belleği satır sayısı değiştiğinde stratejiyi çıkaramıyordu. `repair_memory.learned` alanı bu yüzden `false` kaldı. 5.8.0 aynı oturumu okuyup iki yöntem için de `NotADirectoryError` seçimini birer kez kaydetti.

Yerel Auto Mode, önceden tanımlanmış Python davranış kontrollerinde doğrulanmış bir çözümü önerebilir. Dosyanın, tanının, sınıfın, metodun, kaynak satırının, ilgili testin ve korunan yapılandırmanın kaydı eşleşmelidir. Kullanılabilecek seçenekler mevcut kaynakta yeniden doğrulanır. Birden fazla yeri değiştiren yamada tüm düzenlemelerin birleşimi tam olarak teslim edilen dosyayı vermelidir. Çakışan, eksik, birden fazla biçimde açıklanabilen ya da fazladan değişiklik içeren bir adaydan tercih öğrenilmez. Kesilen teslim, sonradan başarıyla kurtarılırsa aynı kayıt denetimlerinden geçer.

Eski kayıtta oturum, temiz teslim, test sonuçları, izole Git kopyası ve yama hâlâ mevcut olmalıdır. Proje ya da gizlilik profili değişirse kayıt aktarılmaz. Öneri metni güncel seçeneklerden oluşturulur. Kaydedilen bir yama otomatik uygulanmaz. `modai --inspect-run RUN_ID` çıktısında `repair_memory.selection`, `recalled`, `adopted` ve `learned` ayrı alanlardır. Önceden kaydedilmiş bir önerinin tekrar kullanılması `adopted=true`, `learned=false` üretebilir.

## Karşılaştırma için küçük bir proje

Temiz bir Python deposunda `calc.py` içindeki `plus_two(n)` fonksiyonu yanlışlıkla `return n + 3` döndürüyordu. `test_calc.py` dosyası `plus_two(5) == 7` koşulunu denetledi. İlk çalışmadan sonra dosyanın başına tek boş satır eklenip ayrı bir commit oluşturuldu. Doğru düzenleme ikinci satırdan üçüncü satıra taşındı. İkinci sürüm hem aynı geçmişle hem boş bir kayıt diziniyle sınandı.

| Sürüm ve bellek | Denenen aday | Bilinen ret nedeniyle atlanan | Toplam süre | Temiz tekrar |
| --- | ---: | ---: | ---: | --- |
| İlk sürüm, boş | 4 | 0 | 17,719 sn | Geçti |
| İkinci sürüm, geçmiş korundu | 1 | 0 | 8,204 sn | Geçti |
| İkinci sürüm, boş | 4 | 0 | 10,849 sn | Geçti |

Bu üç ölçümde MODAI'nin `diagnose` ve `evaluate` yordamları kullanıldı. Aynı ikinci sürümde aday sayısı dört yerine bir oldu. Başlangıç ve tekrar testleri aday sayısına dahil değil. Bu koşullarda hiç aday atlanmadı. Süreler sistem yükünden etkilenir ve tek ölçüm başka projeler için hız garantisi vermez.

Kurulumdan sonra aynı komut ikinci sürümde iki kez daha çalıştırıldı.

```bash
modai --repair-search --search-budget 6 --allow-write --trust-project-commands
```

İlkinde dört, ikincisinde bir aday denendi. Aynı commit üzerinde üç bilinen başarısızlık da atlandı. Tekrar aynı yama için yeni oy eklenmedi. Kısıtlı bütçe testinde korunan test değişince eski tercih eşleşmedi.

## MODAI kendi deposunu onarırken

Bilinen hatayı karşılaştırabilmek için [5.4.0 kaynak kodunun](https://github.com/WeAreTheArtMakers/modAI-local/tree/81ecf4c583d903b10037db646a1f8cc85b56d0ab) temiz kopyası kullanıldı. Mevcut test değiştirilmedi. Dosya, fonksiyon, örnek girdi, pytest filtresi veya `--probe-inputs` verilmedi.

```bash
MODAI_DELIVERY_WORKERS=3 MODAI_PYTEST_TIMEOUT=900 MODAI_HARNESS_MAX_TURNS=8 \
modai --auto-mode --local-first --resume-automatically \
  --model lmstudio:google/gemma-4-e2b --no-internet --allow-write \
  --trust-project-commands --mode solo --num-ctx 4096 --cycles 4 \
  --model-timeout 180 --model-max-output 512 --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

Önce kontrol testi geçti. MODAI, bir dosyayı dizin gibi listelemeyi deneyince iki metodun da sessizce boş sonuç verdiğini saptadı ve ayrı kopyalarda tekrar üretti. Modelin seçimi iki konum için ayrı ayrı doğrulandı ve tek dosyada birlikte uygulandı. Yama, var olmayan yolların davranışını koruyarak mevcut bir dosyada `NotADirectoryError` üretiyor.

- Geliştirme sırasında ilk denemede geçersiz seçenek reddedildi. Bellek baskısı altında ikinci çağrıdan önce oturum 68,97 saniyede durakladı. İzole Git kopyası temiz kaldı. Bu kayıt korunarak sonraki deneme yeni bir oturumda başlatıldı.
- Öneri bulunduğunda modelin hem açıklamadaki hem yanıt şemasındaki seçenekleri mevcut kodun doğrulayıcısından geçirildi. Çekimser kalma korundu. İlk başarılı deneme 298,75 saniye sürdü. Temiz teslim 249,314 saniyede 810 testi geçti. Geliştirme sırasında yazılan sürüm bu denemenin sonunda bir bellek uyarısı verdi. İki kayıt da disk üzerinde doğrulandı.
- [Çözüm seçiminin sabitlendiği sürümde](https://github.com/WeAreTheArtMakers/modAI-local/commit/004800bdf8a2122bea27ca58fd0d40d96f2e8230) yeni oturumda bellek uyarısı tekrarlanmadı. Tek model çağrısında 364 giriş ve 11 çıkış tokenı kullanıldı. Toplam 390,08 saniyenin 274,643 saniyesi temiz teslimde geçti. Üç ayrı süreç 188, 306 ve 316 test çalıştırdı. 810 testin tümü geçti. Test listesi özeti önceki çalışmayla eşleşti. `verified=1`, `adopted=true` ve `learned=false` aynı yamanın yeniden sayılmadığını gösterdi.

Yamanın SHA-256 özeti `30d40b37f18d3abca7f90537e19bd89445d8af0c1790a6a8adb670d4449cfb8b`. Bu tarihsel düzeltme zaten güncel depoda bulunduğundan ana dala ikinci kez uygulanmadı.

## Bulut istemcileriyle karşılaştırma

Her sağlayıcı için ayrı, temiz bir kopyada MODAI'nin `investigate` yordamı vakayı buldu. `propose` aynı herkese açık kaynak kesitini ve geçerli seçenekleri kullandı. Model yanıtlarını almak için projenin `scripts/benchmark_cloud.py` CLI bağlantısı kullanıldı. Özel dosya, konuşma, hesap ayarı veya proje arşivi gönderilmedi. İki modelin de seçimi yerelde denetlendi, iki konuma uygulandı ve üretilen yamalar Gemma yamasıyla bayt düzeyinde aynı çıktı.

| İstemci | Model kimliği | İstek | Keşif, istek ve hedefli kontroller |
| --- | --- | ---: | ---: |
| OpenAI CLI, `gpt-6.3-astra` istendi | Yanıtta doğrulanamadı | 6,003 sn | 16,846 sn |
| Claude CLI, `claude-opus-5-5` | Doğrulandı | 4,007 sn | 14,840 sn |

İki istemcide de Python kalite kontrolü, etkilenen testler, ilgili pytest vakası, davranış tekrarı ve test bütünlüğü geçti. Tam 810 test ortak yamada yerel Auto Mode ile çalıştırıldı. Bulut süreleri tam teslimi kapsamıyor. Bunlar sınırlı seçeneklerle yapılan CLI deneyleridir. API anahtarlı `--cloud-coder` akışının uçtan uca ölçümü veya serbest kod üretimi karşılaştırması olarak değerlendirilmemelidir.

## Karar mantığı ve kapsam

Seçim puanı, farklı doğrulanmış başarıların sayısından ilgili retlerin çıkarılmasıyla hesaplanır. Yalnızca pozitif puanlı tek lider öne alınır. Test güdümlü arama, bütün testleri geçen ve temiz tekrarda aynı sonucu veren tekil düzenlemeyi öğrenir. Başarılı birleşimin parçalarına ayrı başarı yazmaz. Sonucu doğrulanamayan bir denemeyi başarısızlık olarak saymaz. Bilinen hatalı bir aday öne alınarak tekrar çalıştırılamaz.

Yerel veritabanlarındaki `solution_choices` tabloları özetler, sonuç ve zaman tutar. Aynı kapsam, seçenek ve yama üçlüsü tek oy alır. Veritabanı başına sınır 512 kayıt ve sıralamaya dahil olma süresi 90 gündür. Oturum günlükleri ile dışa aktarılan yamalar ayrı dosyalardır. `MODAI_REPAIR_LEARNING=0` yeni sıralamayı ve kayıt işlemini devre dışı bırakır.

[Seçim işlevinin](../../modai/quality/solutions.py) kaynak kodu ayrıca iki bulut istemcisine 12 sentetik girdiyle verildi. Her dörtlü ilk seçeneğin başarı ve ret sayılarını, sonra ikinci seçeneğin başarı ve ret sayılarını gösterir. Sıfır tercih olmadığı anlamında kullanıldı.

```text
[1,0,0,0] [0,0,1,0] [1,0,1,0] [2,2,1,1] [4,3,2,0] [5,1,3,0]
[3,2,5,4] [0,3,2,4] [2,1,0,2] [3,3,3,2] [4,3,6,5] [5,2,8,6]
```

Yerel SQLite karşılaştırmasının verdiği sıra `1, 2, 0, 0, 2, 1, 0, 0, 1, 2, 0, 1` oldu. OpenAI CLI 7,779 saniyede ve Claude CLI 11,382 saniyede 12 sonucu da doğru tahmin etti. Bu, küçük bir kod okuma deneyi. Uygulama bu puanı Python ile hesaplar ve seçim için model çağırmaz.

## Güncel sürüm

[Güncel kaynakta](https://github.com/WeAreTheArtMakers/modAI-local/commit/bf963f88daff186195a83b3d4de3cfe42aa9eb3a) da `--probe-inputs` olmadan sınırlı araştırma yapıldı. İlk tarama dört adaydan üçünü dosya yollarındaki `/` operatöründen seçmişti. Bir kontrol sonuçsuz kaldı. Yeni regresyon testi, sayısal işlem sanılan iki yol ifadesini önce kırmızı olarak yakaladı. Yol türü ve kullanımına dair işaretler varsa artık bu satırlar daha düşük öncelik alıyor. İç içe yol işlemleri ve aynı fonksiyondaki gerçek bölme, tam bölme ve kalan işlemleri ayrı olarak sınandı.

İlk tarama 39,444 saniye, son tarama 12,265 saniye sürdü. Son dört aday gerçek sayısal işlemlerdi ve mevcut testlerle hiçbirinde hata yeniden üretilemedi. Bu aşama sınırlı bir ön incelemedir. Adaylar değiştiği için sürelerin oranı genel hızlanma olarak kullanılamaz.

Temiz kurulum, boşluk içeren bir dizinde `modai` ve `modai --shell` açılışı, proje notları, Studio ve kurulu arama komutu denendi. Paket Apple Silicon üzerinde sınandı. [Sürüm kaydı, son test sayıları ve macOS indirmeleri](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v5.8.0).
