# MODAI kılavuzu

[README](README.tr.md) · [English guide](GUIDE.md) · [Changes by version](RELEASES.md)

## Gece modu ve yerel kodlama

[**MODAI’nin hikâyesini YouTube’da izle (6:10)**](https://www.youtube.com/watch?v=yj7Tk1TapjE&cc_load_policy=1&cc_lang_pref=tr) · İngilizce anlatım, Türkçe ve İngilizce altyazı. Video ilk fikirden 6.6’ya kadar geçen 93 günü anlatıyor. [6.7’de eklenen proje belleğini](experiments/project-replay.md), [6.8’deki süren sohbeti](experiments/conversation.md) ve [6.9’da yerel modelin sürdürebildiği web tasarımını incele](experiments/design-intelligence.md) veya [macOS kurulumuna geç](#macos-için-hızlı-kurulum).

### Yoğun bir Mac’te çalışmayı sürdürme

Auto Mode, yalıtılmış kopyayı hazırlamadan önce, modelin kaynak kontrollerinde ve temiz teslimden önce sistem yükünü değerlendirir. `delivery_pending` durumunda yükün düşmesini bekle. Proje komutlarını inceledikten sonra `modai --recover-delivery RUN_ID --trust-project-commands` çalıştır. Kaydedilen yama yeniden model çağırmadan temiz bir kopyada sınanır. Duraklatılmış deneme başarı sayılmaz. [Kaynak eşikleri ve yerel deney](experiments/native-sessions.md)

### 6.48 · SSD’deki modelle proje görevleri

- **Proje görevlerine sekiz kat yer.** SSD’den çalışan Qwen4 35B için pencere 2.048 token’dı ve birçok gerçek görev bunu daha ilk adımda dolduruyordu. Pencere artık 16.384 token. `--num-ctx 32768` bunu iki katına çıkarır. 28.000 token’lık denemede model, gizlediğimiz dokuz bilginin hepsini buldu. SSD’den çalışan diğer modellerde eski sınırlar geçerli.
- **Uzun metin daha hızlı okunuyor.** 16 GiB’lik bir M1 Pro’daki denemelerimizde Qwen4 35B’nin 7.779 token’ı okuma süresi üçte bir ile yarıya yakın arasında kısaldı: 2 bitlik modelde normal ayarla 55 yerine 34 saniye, 4 bitlik modelde iki iş parçacığıyla 78 yerine 43 saniye. Büyüyen pencereyle birlikte worker yaklaşık 0,5 GB fazla bellek istiyor.
- **Göreve uyan kod baştan gösteriliyor.** MODAI, projenin görevdeki sözcüklere uyan bölümlerini seçip satır numaralarıyla gösteriyor. Bu deponun 41 eski commit’inde değişen bir yer, gösterilen bölümlerin içinde %66 oranında çıktı. Bu oran önceden %29’du. `MODAI_NO_SNIPPETS=1` bunu kapatır.
- **Dosyalar daha büyük parçalarla okunuyor.** MODAI büyük pencerede de dosyaları yaklaşık 2.000 karakterlik parçalara bölüyordu ve bir model hiçbir şeyi değiştirmeden 60 tur aynı dosyaları okuyabiliyordu. Parçalar artık iki katına kadar büyük. Değişmeyen satırlar üçüncü kez okunursa MODAI modeli uyarıyor, altıncıda denemeyi bitiriyor. Bunun daha çok görev çözdürdüğünü henüz göstermedik.
- **Soruya yanıt, işe proje.** MODAI artık her mesajı önce sohbet sayar. Bir göreve ancak mesaj projedeki ya da yapılacak bir şeyi adıyla isterse veya süren işin devamıysa başlar. Bilgisayar, kurulum ve başka program sorunları her zaman sohbette kalır. Belirsiz isteklerde yanıtın altında çıkan `yap`, işi projede başlatır. Görmediğimiz 60 mesajlık sınavda doğru yönlendirme 36’dan 55’e çıktı, istenmeden başlayan görev 15’ten 1’e indi.
- **Bilgisayardaki modeli menüden yükle.** Ana menüde `Model yükle` veya komut ekranında `/yükle`, Downloads’taki ve diğer klasörlerdeki GGUF modellerini listeler. Klasörlerde gezebilir, yolu yazabilir veya dosyayı pencereye sürükleyebilirsin. Sonra modelin yerini seçersin: olduğu yer, MODAI klasörü, bağlı bir disk veya başka bir klasör. MODAI kopyayı baştan sona karşılaştırır, asıl dosyayı ancak taşımayı seçersen siler. Her model bir kısa ad alır: `/model @KISA_AD` veya `modai --model @KISA_AD`.
- **Boş bellek için dürüst bir sayı.** macOS, çalışan programların belleğini de boş sayıyor. MODAI artık başlamadan önce programlara dokunmadan ne kadar yer olduğunu söylüyor ve model daha fazlasını istiyorsa uyarıyor. Başlatmayı engellemiyor.

Sansürsüz bir 80B’yi, bir kod yamasını ve önbelleğe göre uzman seçimini de denedik. Hiçbiri düz Qwen4 35B’den iyi çıkmadı. Belleği zaten dolu olan bir Mac’te 4 bitlik modeli açmak diğer programları yine takasa itebilir. [Hangi model, bütün sonuçlarla](MODELLER.md) · [Bütün ölçümler](experiments/ssd648.md)

### 6.47 · İndirmeden önce denetim ve daha az çıkmaz

- **Yinelenen kod daha hızlı yazılıyor.** Bir düzeltme çoğu zaman eski işlevin büyük bölümünü tekrar eder. MODAI bu bölümleri istemden kopyalar, model hepsini tek geçişte denetler. Bir denemede 2 bitlik Qwen4 35B bir düzeltmeyi saniyede 7–9 yerine 25 token hızla, aynı metinle yazdı. Model yeni kod yazarken bunun yararı olmaz. Aynı uygulamayı ikişer kez 6.46 ve 6.47 ile baştan yaptırdığımızda sürede belirgin bir fark görmedik.
- **İndirmeden önce öğren.** `modai ssd check sahip/ad`, bir Hugging Face modelinin yalnızca dosya başlıklarını okur ve Mac’ine uyup uymadığını söyler: disk, sürekli dolu kalan bellek ve token başına okunan veri.
- **Daha çok model dosyası çalışır.** MODAI, uzman boyutlarını başka biçimde yazan dosyaları da kabul eder. Bir dosya içinde olmayan bir taslak bloğundan söz ediyorsa bunu fark eder. Eskiden worker hata verip kapanıyordu.
- **Yalnızca karıştırılmış yanıtı fark eder.** MODAI takılan modelden başka bir yöntem istediğinde artık kodun yapısını karşılaştırır. Yalnızca adlar, sayılar ya da biçim değiştiyse hemen bir kez daha ister. `modai ssd stats` bunun kaç kez işe yaradığını sayar. Eski kodu gizlemenin göstermekten iyi olduğunu henüz kanıtlamadık.
- **HTML’e dönüşen metni bulur.** MODAI bitmiş sayfanın adımlarını her metin alanına bir etiket yazarak tekrarlar. Etiket gerçek bir öğeye dönüşürse sayfa modele geri gider.
- **Taşan çizim için tam ölçü verir.** MODAI artık modele ızgarada kaç satır olduğunu ve satır başına kaç piksel sığdığını söylüyor. Kaydedilmiş bir sayfada çizim 12 denemenin 2'si yerine 9'unda düzeldi.
- **Metin olarak gösterilen araç çağrısını yeniden ister.** Küçük modeller çoğu zaman bir cümle yazıp çağrıyı kod bloğunda gösterir. MODAI bunu artık fark eder ve gerçek bir çağrı ister. Yalnızca gösterilen bir çağrıyı yine hiçbir zaman çalıştırmaz.
- **Arkada model kalmaz.** Terminal penceresini kapatırsan ya da MODAI’yi `kill` ile durdurursan model işlemi de kapanır. Eskiden bellekte kalabiliyordu.
- **LM Studio’suz MLX, deneysel.** `modai mlx setup` ayrı bir MLX ortamı kurar, `modai mlx` Mac’indeki MLX modellerini listeler. Modelin tamamı boş belleğe sığmalıdır. Denediğimiz 7B model 1,7 saniyede açıldı ve saniyede yaklaşık 33 token yazdı, ama küçük bir hatayı üç denemenin hiçbirinde düzeltemedi. Dolu bir 16 GB Mac’te diğer programları da takasa itti.

Daha büyük modelleri, DeepSeek Flash’ı, daha az etkin uzmanı ve erken okumayı da denedik. 16 GB’lık bir Mac’te çoğu işe yaramadı. [Hangi model, bütün sonuçlarla](MODELLER.md) · [Bütün ölçümler](experiments/ssd647.md)

### 6.46 · RAM’e sığmayan modelle web uygulaması

`modai ssd web`, 23,4 GB’lık Qwen4 35B modeline 16 GiB’lik bir Mac’te tek dosyalık web uygulaması yazdırır. Sayfayı ve tarayıcıda çalışması gereken adımları sen tarif edersin. MODAI her aşamayı kaydeder, sayfayı internetsiz Chromium’da dener ve hataları modele geri gönderir.

```bash
modai ssd setup      # denetlenen worker’ı ve deneme tarayıcısını bir kez indir
modai ssd web        # web.json dosyasındaki sayfayı üret
```

Başka işlerle meşgul 16 GB’lık bir M1 Pro’da tasarımlı bir gözlemevi sayfası, aynı komut iki kez çalıştırılarak toplam 64 dakikada 6 denetimin 6’sından geçti. Bir alışkanlık takipçisi 38 dakikada 7 denetimin 7’sinden geçti. Mac daha az meşgulken önceki denemeler 25 ve 9,5 dakika sürdü; ama o sayfalarda MODAI’nin artık bulduğu kusurlar vardı.

- **Boş belleğe göre önbellek.** Yeni worker, Mac’te yer varsa uzmanlar için 2 GB’a kadar, yoksa 128 MiB kullanır. Çalışan modelin önbelleği de artık yaklaşık 0,1–0,2 saniyede küçülüp büyür, model yeniden yüklenmez.
- **Yoğun Mac’te iş sürer.** Başka programlar macOS’u takasa zorladığında MODAI modeli dondurur, dalga geçince sürdürür. Eskiden modeli kapatıp yeniden yüklüyordu. `modai ssd` belleği dolduran programın adını yazar.
- **Daha kısa başlangıç beklemesi.** `modai ssd web` eskiden macOS takası tamamen bırakana kadar bekliyordu; yoğun Mac’imizde bu 15–24 dakika sürdü. Artık 45 saniyeden sonra kısa bir sakin an yetiyor, Mac hafif ılıkken de başlıyor. Gereken boş bellek aynı.
- **Daha iyi ilk yanıt.** Bizim yazdığımız 12 küçük komut satırı görevinde DeepSeek’in ilk yanıtı 4 yerine 11 kez geçti.
- **Qwen4 daha hızlı yazar.** Model iki token ilerisini tahmin eder ve hepsini tek geçişte denetler. Ölçümlerimizde saniyedeki token sayısı %11 ile %50 arasında arttı. `MODAI_SSD_DRAFTS=0` bunu kapatır.
- **Model takılınca çıkış yolu.** Aynı denetim yeniden başarısız olursa MODAI bozuk kodu gizler, ölçülen değerleri verir ve başka bir yöntem ister. 25 onarımda düzelmeyen bir çizim 4 onarımda geçti.
- **Sen görmeden bulunan kusurlar.** Kaymış bölümler, kesik adlar, sıkışmış ya da örtülmüş çizimler ve pencere boyutu değişince kaybolan çizimler.
- **Gördüğün kusuru düzelt.** `modai ssd web --change "başlığı büyüt"` bitmiş sayfayı değiştirir ve bütün denetimleri yeniden çalıştırır. `--undo` önceki sürümü geri getirir. Bir CSS düzeltmesi ekranda hiçbir şeyi değiştirmezse MODAI modelden yeniden ister ve sonuca PASS demez.
- **Hazır worker.** İndirilen dosya sabit bir SHA-256 değeriyle karşılaştırılır. Apple imzası yoktur. macOS engellerse [Apple ve Sentinel notlarına](#macos-için-hızlı-kurulum) bak veya `modai ssd setup --build` kullan.
- **Ana menüde.** `modai` yaz ve *Büyük modeli SSD'den çalıştır* seçeneğini aç.

Denetimleri sen yazarsın. Bir sayfa bunları geçse de başka hataları olabilir. [Görev biçimi, ölçümler ve sınırlar](experiments/ssd646.md)

### 6.45 · SSD modelleri için tek kısa komut

Modeli SSD’den çalıştırmak eskiden yaklaşık 15 seçenek istiyordu. Artık MODAI kurulumu denetliyor, görevi başlatıyor, canlı ilerleme gösteriyor ve kesintiden sonra sürdürüyor.

```bash
modai ssd            # hazır olan, eksik olan ve sıradaki adım
modai ssd setup      # Apple Silicon çalıştırıcısını onayınla bir kez kur
modai ssd new        # birkaç soruyla programı tarif et
modai ssd run        # task.json dosyasındaki görevi başlat
modai ssd apply      # doğrulanmış yamayı gör, onaylayınca uygula
modai ssd resume     # bu projede duraklayan son görevi sürdür
```

- **Daha hızlı istem.** Aynı çalıştırıcıdaki sonraki istemler, örneğin ikinci deneme, 6.44’e göre yaklaşık dört kat hızlı okunuyor. 18 tokenlık istem en az 12 sn yerine yaklaşık 2 sn sürüyor. Bunun için yeni çalıştırıcı gerekir. `modai ssd setup` kurar.
- **Önce proje testleri.** MODAI modeli yüklemeden önce proje testlerini temiz bir kopyada dener. Zaten başarısızlarsa adlarını yazar ve durur. Yazılacak programın kendi testleri bu aşamada başarısız olabilir.
- **Anlaşılır sonuç.** `modai ssd apply` yamanın doğrulanan yama olduğunu denetler, gösterir ve projeyi değiştirmeden önce sorar. Başarısız görev testin adını yazar. Ctrl-C veya bellek baskısından sonra `modai ssd resume` görevi kendisi bulur.
- **Onay sende.** Proje testlerini çalıştırmadan ve derleme dosyalarını indirmeden önce sorar. Betiklerde `--trust-project-commands` veya `--yes` ekle.

Model olarak son başarılı teslimdeki veya tek SSD takma adı kullanılır. Diğer durumda `--model @AD` ile seç. [Ayrıntılar ve sınırlar](experiments/ssd645.md)

### 6.44 · SSD’den daha hızlı yanıt

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.44.0) · [Yöntem ve sınırlar](experiments/direct644.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.44.0/results.json)

10,4 GB’lık DeepSeek modeli, 16 GiB M1 Pro üzerinde 128 MiB uzman önbelleğiyle artık bir tokenı 0,95 sn yerine yaklaşık 0,28 sn’de üretiyor. İsteğe bağlı çalıştırıcı SSD’den okunan ağırlıkları doğrudan GPU’nun kullandığı belleğe yazıyor. Aradaki iki gereksiz kopya kalktı.

| Aynı görev, aynı Mac, ikişer koşu | 6.42 çalıştırıcısı | 6.44 çalıştırıcısı |
| --- | ---: | ---: |
| toolz, tam teslim | 56,7 ve 58,7 sn | **33,4 ve 28,7 sn** |
| more-itertools, tam teslim | 95,1 ve 93,0 sn | **45,8 ve 41,6 sn** |

Sekiz koşunun tamamı proje testlerini geçti ve her projede aynı yamayı üretti. SSD’den okunan miktar değişmedi. Bu sürüm ayrıca yerelde onarılan yanıtları başarısızlık olarak kaydetmeyi bırakıyor. Eski davranış sonraki koşuları daha kötü bir isteme yönlendiriyordu.

Hızlanma için 6.44 çalıştırıcısı gerekir. [Çalıştırıcı paketini](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.44.0/predictive-ssd-kit.zip) aç ve bir kez `bash scripts/predictive/build.sh` çalıştır. Komut aynı kalır.

### 6.43 · Yarıda kesilen model çağrısını sürdürme

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.43.0) · [Yöntem ve sınırlar](experiments/journal643.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.43.0/results.json)

Bellek baskısı yerel bir DeepSeek görevini durdurduğunda MODAI aynı yanıta son kaydedilen tokenlardan devam edebilir. İstem de artık tek tek tokenlarla değil, ağırlıklar üzerinde tek geçişte işlenir.

6.42’de yarım kalan iki DeepSeek görevi aynı 16 GiB M1 Pro üzerinde teslim edildi. Biri 33 token üretildikten sonra bellek baskısıyla durdu, yeni bir süreçte 33. tokendan sürdü ve 197 proje testini geçti. Diğeri kesintisiz tamamlandı ve 785 testi geçti.

| Aynı iki görevin yeni üretimi | 6.41 | 6.42 | 6.43 |
| --- | ---: | ---: | ---: |
| Teslim | 2/2 | 0/2 | **2/2** |
| Kalibrasyon sonrası okuma | 276,87 GB | karşılaştırılamaz | **114,27 GB** |
| İki kalibrasyon istemi | 54,50 GB | 54,46 GB | **20,24 GB** |

Bu koşular **toplamda daha hızlı değildi**. Mac 6.41 ölçümüne göre daha yüklüydü ve üretilen her token hâlâ yaklaşık 0,87 GB okuyor. Kazanç istem işlemeden geliyor. 6.43 yanıtları toplamda 17 token daha kısaydı.

- **Persistent Prefill Checkpoints** dikkat durumunu her 128 tokenlık istem bloğundan ve üretilen her dört tokendan sonra kaydeder. `--resume KOŞU_KİMLİĞİ` buradan sürdürür. Kayıt yalnızca aynı model, çalıştırıcı, commit, sözleşme ve istemle eşleşir. En fazla 24 saat Mac’inde kalır, istemi ve yarım kodu içerir.
- **Swap-Aware Streaming** Mac yoğun takas yaparken pencereler arasında yeni ağırlık okuması istemez. Baskı sürerse model kapanır, kaydedilen ilerleme korunur.
- **Inference Cost Predictor** üretimden önce okuma tahminini yazar ve token başına maliyeti önceki koşulardan öğrenir. Kalan `--io-budget-gib` sınırını açıkça aşacak çağrıyı başlatmaz.

Komut ve isteğe bağlı çalıştırıcı 6.42 ile aynıdır. Ortak ağırlıklar, etkin uzmanlar ve dikkat durumu için yine de RAM gerekir.

### 6.42 · Git geçmişi değişse de doğrulanmış kodu yeniden kullanma

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.42.0) · [Kurulum ve deney](experiments/dependencies642.md) · [6.41 ile ölçüm karşılaştırması](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.42.0/results.json)

- **Dependency-Aware Inference Reuse** çevrimdışı Python CLI görevlerinde daha önce doğrulanmış programın yeni Git sürümünde kullanılabilirliğini inceler. İlgisiz bir README değişikliği veya bağımsız bir fonksiyon güncellemesi sonrasında aynı programı modeli açmadan tekrar sınayabilir. Yeni testler, değişen bağımlılıklar ve belirsiz durumlarda yeniden üretime döner.
- **Hierarchical Expert Cache** dört okuyucu için 16 MiB’lik tampon alanının en fazla 4 MiB’sini sık kullanılan ağırlık aralıklarına ayırabilir. Sıkıştırmanın etkisiz kaldığı modellerde devreye girer. SSD kullanımı için yine de RAM gerekir.
- **Adaptive Inference Economy** model çağrılarını, okuma miktarını, süreyi, tokenları ve geçen testleri kaydeder. İki doğrulanmış teslimden sonra benzer işlerde hangi yanıt biçiminin daha uygun olduğunu ölçümlere göre seçebilir. Kullanıcının seçtiği modeli değiştirmez.

Güvendiğin bir Git projesinde [6.42 komutunu](RELEASES.md#modai-642--keep-verified-work-across-git-commits) çalıştır. Önceki teslim yedi günden eskiyse veya doğrulama kanıtları eksikse MODAI yeniden üretim yapar. Değişiklikleri almadan önce yama ve test sonuçlarını incele. Yeni üretim için `--fresh-inference` kullan. Proje belleğini kapatmak için `--expert-trace` seçeneğini kaldırıp `--no-project-memory` ekle.

### 6.41 · Doğrulanmış kodu modeli tekrar açmadan sınama

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.41.0) · [Kurulum ve ölçüm yöntemi](experiments/graph641.md) · [Örnek uygulamalar](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/deepseek-examples.zip)

- **Verified Inference Reuse** aynı proje, Git sürümü, görev, test, Python, model ve motor için son yedi gün içinde doğrulanmış CLI programını yeniden kullanabilir. Önbellek boyutu değişse de önceki kod yeniden sınanabilir. Her teslimde temiz kopya, kabul örnekleri, proje testleri ve bütünlük kontrolleri yeniden çalışır.
- **Predictive Expert Graph** bir sonraki katmanda gerekebilecek uzmanları geçmiş erişimlerden öğrenir. Düşük doğrulukta tahminlerin önbellek kararına etkisini kapatır.
- **Adaptive Expert Compression** LZ4 ve zlib ile örnekleme yapar. Kazanç %12,5’in altındaysa ek sıkıştırmayı kapatır. DeepSeek Agent Q4_K_M ile bu koruma devreye girdi.

Apple Silicon için [6.41 motorunu](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.41.0/predictive-ssd-kit.zip) açıp paket kökünde `bash scripts/predictive/build.sh` çalıştır. Model dosyası pakete dahil değildir. Güvendiğin temiz bir Git projesinde, testler ve kayıtlı CLI görev tanımı ile [yukarıdaki komutu](RELEASES.md#modai-641--recheck-a-working-program-without-loading-the-model-again) tekrarla. Yeni üretimi zorlamak için `--fresh-inference` ekle. Proje belleğini kapatmak için `--expert-trace` seçeneğini kaldırıp `--no-project-memory` ekle.

**16 GiB M1 Pro ölçümü** — DeepSeek iki yerel depo kopyasına küçük birer komut satırı aracı ekledi. İlk yanıtta toolz için 197 test geçti, bir sürüm testi atlandı. more-itertools için 785 test geçti. Otomatik önbellek ayarıyla tekrarlandığında aynı yamalar sırasıyla 4,23 ve 15,25 saniyede model açılmadan yeniden doğrulandı. Tamamlanan üretim çağrılarının toplam okuması 340,25 GB’tan 271,90 GB’a indi. Farkın neredeyse tamamı toolz yanıtının kısalmasından geldi. [Duraklatılan denemeler ve karşılaştırma](experiments/graph641.md#live-results-on-the-m1-pro).

### 6.40 · Disk okumalarını yönetme

[macOS paketi](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.40.0) · [Deney ve kullanım](experiments/io640.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/results.json)

- `modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto` ile diskin gecikme örneğini, önerilen okuma sayısını ve bellek tahminini incele. Ağırlıklar yerinde kalır.
- Yeni [6.40 çalışma motorunu](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/predictive-ssd-kit.zip) açıp `bash scripts/predictive/build.sh` ile derle. Motor son 16 geçişte hangi uzmanların tekrar kullanıldığını öğrenir. Yavaş depolamada eşzamanlı okumaları azaltır.
- Çevrimdışı Metal CLI görevinde `--io-budget-gib 256` ile işçi başına okuma eşiği koyabilirsin. Açılış, kalibrasyon ve tekrarlar bu sayaca dahildir. Örnekleme sırasında eşik aşılabilir. Duraklatılan görevi aynı komuta `--resume KOŞU_ID` ekleyerek yeni bütçeyle sürdür.
- `modai --expert-history argv` son görevlerdeki okuma maliyetini ve duraklamaları gösterir. `--expert-trace` ile kaydettiğin özel izleri `modai --replay-experts KOŞU_ID` ile modeli yüklemeden karşılaştırabilirsin.

`toolz` görevinde elle yazılan JSON çıktısı Unicode testinde kaldı. MODAI kayıtlı kodun biçimlendirmesini modeli yeniden çağırmadan düzeltti. 197 test geçti, bir sürüm testi atlandı. `more-itertools` görevi bellek baskısında durduktan sonra dört okuyucuyla devam etti ve 785 testi geçti. [İki örneği indirip](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.40.0/deepseek-examples.zip) açtığın klasörde `python3 verify.py` ile 20 kontrolü tekrarlayabilirsin.

Ölçümler 16 GiB M1 Pro ve dahili SSD üzerinde iki küçük Python aracıyla yapıldı. Fiziksel SD kart ve harici disk performansı ölçülmedi. Süreç okuma sayacı SSD aşınmasını göstermez.

### 6.39 · SSD ve uzman önbelleği

16 GiB M1 Pro ve dahili SSD ile yaptığımız tek karşılaştırmada doğrulanmış teslim 537 saniyeden 230 saniyeye indi. Kod üretiminde süreç %27,5 daha fazla veri okudu. İki sürüm de eksik bir içe aktarmayı düzelterek aynı sonucu verdi. [İki örneği indirip](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/deepseek-examples.zip) açtığın klasörde `python3 verify.py` ile 16 kontrolü çalıştırabilirsin.

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.39.0) · [Kurulum ve deney yöntemi](experiments/expert639.md) · [Deney verisi](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.39.0/results.json)

`modai storage pin "/modelin/yolu.gguf" --as deepseek-agent` dosyayı kopyalamadan kaydeder. `modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto` ile çalıştırmadan önce tahmini bellek gereksinimini inceleyebilirsin.

- Yeni 6.39 Apple Silicon işçisiyle çevrimdışı CLI görevine `--expert-trace` eklersen uzman seçimleri yerel koşu klasörüne kaydedilir. Kayıtları özel tut. `modai --replay-experts KOŞU_ID` aynı seçimleri modeli açmadan tekrar oynatır.
- `--expert-cache-mib auto` sonraki çalıştırmada bellek baskısı ve doğrulanmış proje deneyimini değerlendirir. İki tokenın seçebileceği uzmanlar ayrılan alana sığmıyorsa MODAI bunları tek tek işler. Elle verdiğin MiB değeri korunur.
- `modai --expert-history argv` bulunduğun projedeki model, bağlam, önbellek, süre ve okuma miktarlarını gösterir. `--no-project-memory` ile deneyim aktarımı ve uzman kaydı kapatılır.

SSD kullanımı RAM ihtiyacını azaltabilir. Daha az okuma her zaman daha hızlı kod üretimi anlamına gelmez. Deneydeki 10,37 GB Agent modeli topluluk tarafından V2 Lite üzerine eğitilmiş bir sürümdür.

### 6.38 · Model kitaplığı ve görev kurtarma

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.38.0) · [Deney ve kurulum](experiments/residency638.md)

```bash
modai storage scan
modai storage pin "/modelin/yolu/model.gguf" --as kod
modai storage list
modai --gguf @kod
```

Kısayol, ağırlıkları kopyalamadan modelin konumunu kaydeder. İstediğiniz klasörde kullanabilir veya model kitaplığında `@kod` diye arayabilirsiniz. Harici diskin özel bir dizinini eklemek için `modai storage add "/Volumes/Diskim/Modeller"` çalıştırın. Bağlantı kesilirse kayıt korunur. Dosya ya da disk kimliği değiştiğinde konumu yeniden doğrulamak gerekir.

Yeni SSD motoru aynı önbellek bütçesi içinde yakın zamanda tekrar kullanılan uzmanlara öncelik verir. Komut satırı görevlerinde MODAI bazı çalışma zamanı hatalarını test çıktısından saptar, küçük bir yama dener ve tüm kontrolleri yineler. Çevrimdışı `--cli-contract` görevlerinde `--persist-kv` ile aynı istemin hesaplarını saklayabilirsiniz. Devam etmek için özgün komuta `--resume KOŞU_ID` ekleyin. Yarım cevaplar uygulanmaz. Bu kayıtlar özel proje bağlamı içerebilir.

[GitHub katkı grafiği](https://github.com/WeAreTheArtMakers/modAI-local/graphs/contributors) için `modai github contributors --repo WeAreTheArtMakers/modAI-local` komutu resmî uygulama kimliğini ve katkı sayısını kontrol eder.

### 6.37 · Yerel göreve devam

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.37.0) · [DeepSeek deneyi ve sınırlar](experiments/expert-learning.md)

Çevrimdışı Python komut satırı görevinde özgün komuta `--resume KOŞU_ID` ekleyin. MODAI temiz bir kopyada aynı proje sürümünü, model yolunu ve görev koşullarını denetler. Yarım kodu atar. Kabul testlerinden geçen bir dosya kaydedildiyse yeniden doğrular. `--resume-automatically` aynı zaman bütçesinde kaynak baskısından sonra en fazla iki ek denemeye izin verir.

MODAI, kesilen yanıttan sonra önceki test hatalarını korur. Komut satırı programlarında en fazla dört başarısız örneği kullanır ve modele farklı bir uygulama yaklaşımı önerir. Daha önce reddedilen kodu tanıyıp aynı testleri tekrar çalıştırmaz. [Deneme kayıtlarını indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/results.json).

Otomatik seçim, doğrulanmış başarı oranı ve kanıt miktarı eşit yerel modellerin takas, RAM, okuma ve süre ölçümlerini karşılaştırır. Uzman erişimlerini öğrenen SSD motoru ayrı derlenir. Normal kurulum için bu ek motor gerekmez.

[DiskPlan örneği](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.37.0/diskplan.zip) · 16 GiB M1 Pro'da DeepSeek Coder V2 Lite'ın ürettiği program ilk yedi kontrolde başarısız oldu. Kayıtlı yanıtı tekrar işleyen MODAI, fonksiyon içindeki bir modülün dosya düzeyinde eksik olduğunu saptadı. Tek satırlık otomatik düzeltmeden sonra 21 girdinin tamamı geçti.

GitHub'da katkı göstermek için önce dosyaları kendiniz seçip `git add` ile hazırlayın. `git diff --cached` ile denetleyin. `modai commit -m "Düzeltme ve test"` veya etkileşimli `/commit Düzeltme ve test` kendi Git kimliğinizi koruyarak MODAI Harness hesabını ortak yazar olarak ekler. `modai github push --remote origin` aynı adlı dala gönderir. `modai github pr --repo SAHİP/DEPO --title "Düzeltme"` oturum açılmış GitHub CLI ile logolu taslak PR oluşturur. Sıradan Git işlemleriniz değişmez.

### 6.36 geliştirme sürümü

**Dosya adından önce içeriğe bakın.** Yama, görüntü bileşeni ve yardımcı tahmin dosyaları tek başına sohbet modeli olarak kullanılamaz. `modai storage scan` bu klasörleri bildirir. `modai storage inspect` model yüklemeden ağırlık dağılımını hesaplar. `--ssd-plan` ayrıca kurulu llama.cpp araçlarını denetler.

```bash
MODEL="$(modai storage path 'DeepSeek-Coder-V2-Lite-Instruct-Q2_K')" &&
modai storage inspect "$MODEL" &&
modai --ssd-plan "$MODEL" --num-ctx 1024 --expert-cache-mib 128
```

**16 GiB M1 Pro ölçümü.** DeepSeek Coder V2 Lite Q2_K üç denemede de SSD üzerinden açıldı. Takas yükü yüzünden üçü de tam program üretilmeden durdu. Başlangıç kontrolü artık ilk komutu işlerken erişilebilecek uzman ağırlıkları için de pay ayırıyor. V4.1 Flash için yalnızca dosya başlıkları incelendi. [Ölçümler ve deney koşulları](experiments/deepseek-memory.md)

**Taşınan dosyaları bağlayın.** Aynı diskte konum değiştiyse yeni klasörü tarayın. Kitaplıkta önerilen yolu onaylayın veya `modai storage reconnect "ESKİ_YOL" "YENİ_YOL"` çalıştırın. Başka diske kopyaladıysanız yeni dosyayı doğrulayıp `modai storage pin "YENİ_YOL"` ile kaydedin.

**Güvendiğiniz Python depolarında** tek veya birden çok hata için `modai lab repair --library --allow-write --trust-project-commands` önce düşük maliyetli düzenlemeleri sınayabilir. Büyük model sıralamasını zorlamak için `--require-model` kullanın. Bu yol kayıtlı Strata Compact laboratuvarı gerektirir. [DeepSeek ile deney ve sınırlar](experiments/deepseek-memory.md)

### MODAI 6.35 · Yeni klasörde de aynı model kitaplığı

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.35.0) · [Deney ve sınırlar](experiments/model-library.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.35.0/results.json)

Proje klasöründe `modai` yazın. Model menüsünden **Model kitaplığı** seçeneğini açın veya sohbette `/model` yazın. Arama için `Qwen4 35B` yeterli. Tek eşleşme varsa `/model llamacpp:Qwen4 35B` ile doğrudan seçebilirsiniz. Esc geri döner. Seçtiğiniz GGUF sonraki projelerde kayıtlı görünür. Varsayılan modelinizi değiştirmek için menüdeki ayrı kaydetme seçeneğini kullanın.

```bash
modai storage scan
modai storage scan --home
modai storage add "/Volumes/Harici SSD/Models"
modai storage path "Qwen4 35B"
```

- Downloads, yaygın model klasörleri ve kayıtlı konumlar taranır. macOS’ta Spotlight ile görünür kullanıcı klasörlerine de bakılır. `MODAI_SPOTLIGHT=0` bu aramayı kapatır. Derin, gizli veya erişilemeyen klasörler atlanabilir. `modai storage pin "/tam/yol/model.gguf"` ile doğrudan kaydedebilirsiniz.
- Kayıt yalnızca konum ve dosya bilgisi tutar. Ağırlıklar taşınmaz veya çoğaltılmaz. Downloads’ı temizlerseniz model de silinir. Parçaları birlikte tutun. Harici diski yeniden bağlayın ve `modai storage scan` çalıştırın. `storage forget DOSYA` kaydı siler. `storage remove KLASÖR` klasörü listeden çıkarır. Otomatik taranan konumlar yine görünebilir.
- GGUF sohbeti için uyumlu llama.cpp gerekir. Apple Silicon üzerinde desteklenen parçalı Qwen4 modeli 2.048 token ve ölçülen bellek bütçesiyle başlar. Kapasite yoksa yükleme bekleyebilir.
- SSD destekli depo onarımı için ayrı [Strata Compact v3 kiti](../scripts/compact/README.md) ve dönüştürülmüş ağırlıklar gerekir. Dönüştürme ayrıca yer kaplar. Güvendiğiniz kurulumu bir kere `modai storage compact "$RUN"` ile kaydedin. Testler sizin yetkilerinizle çalışır.

```bash
modai lab repair --library --learn --require-model --allow-write --trust-project-commands
```

İşlem yalıtılmış kopyada yürür. Yama dışa aktarılır. `--require-model` olmadan yönlendirici basit hataları işlemcide çözebilir. SSD kullanımı RAM ihtiyacını azaltabilir. Yüksek takas altında süre sınırı aşılabilir. Kesintisiz çalışma garantisi yoktur.


**16 GiB M1 Pro ölçümü.** Downloads’taki iki parçalı Qwen4 35B, llama.cpp üzerinden kısa kontrolü yükleme dahil 47,9 saniyede tamamladı. Ayrı Strata deneyinde 10/10 depo bağımsız doğrulamadan geçti. İşlemci kontrolü aynı 10 yamayı üretti. 6.34 kayıtlarına göre örneklenen okuma %15,0 ve ortanca süre %6,5 azaldı. Toplam süre %23,5 arttı. Bu tür küçük hatalarda güvendiğiniz bir depoda önce `modai lab repair --allow-write --trust-project-commands` deneyin. [Deney ayrıntıları](experiments/model-library.md#observed-results)

### MODAI 6.34 · Modeli gerektiğinde çalıştırın

[macOS indirme](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.34.0) · [On depoluk deney](../scripts/lab/benchmark634/README.md) · [Deney raporu](experiments/router-benchmark.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.34.0/results.json)

Temiz bir Git deposunda bir ile beş arasında tekrarlanabilir pytest hatası varsa aşağıdaki komutla başlayın. Yalnızca güvendiğiniz depolarda çalıştırın. Testler hesabınızın izinlerini kullanır. MODAI ayrı kopyalarda çalışır ve inceleyebileceğiniz bir yama üretir. Model ve görev metni gerekmez.

```bash
modai lab repair --allow-write --trust-project-commands
```

Qwen4 35B için önce [6.34 Metal kitini](../scripts/compact/README.md) derleyin. `RUN` değişkenini güvenilir Strata laboratuvarının tam yoluna ayarlayın ve kılavuzdaki `MODAI_STRATA_CONTROL` değişkenini tanımlayın. Model dosyaları ve çalıştırıcı kurulum paketinden ayrı sağlanır.

```bash
modai lab repair --allow-write --trust-project-commands --learn \
  --strata-lab "$RUN" --checkpoint "$(mktemp -d)/image" --inference-budget 900
```

- **Adaptive Intelligence Router** doğrulanmış geçmişi ve düşük maliyetli adayları önce yerel olarak sınar. Gerektiğinde Qwen'den onarım türlerini sıralamasını ister. Bu komut buluta geçmez. `--inference-budget 0` model çağrısını kapatır. Süre sınırı yalnızca çıkarım içindir. Karşılaştırma için pozitif bütçe ve `--require-model` kullanın.
- **Self-Optimizing Weight Streaming** sıradaki yoğun ağırlık grubunun 1–4 MiB'lık bölümünü önceden okur. Geciken veya kullanılmayan okumalarda pencereyi azaltır. Kalan veriyi hesaplamadan önce tamamlar. Etkin ağırlıklar, bağlam ve çalışma alanı hâlâ RAM gerektirir. Deneysel Metal yolu yoğun takasta bekleyebilir veya durabilir.
- **Bağımsız deney laboratuvarı** aynı görevi dosya ve fonksiyon adı vermeden ölçer. `modai lab benchmark --help` ile komut seçeneklerini, `modai lab insights --state "$STATE"` ile yönlendirme kararını ve SSD sayaçlarını inceleyin.

**Gereksiz SSD okumalarını azaltın.** Otomatik komuta `--ssd-read-budget-gib 8` eklediğinizde tahmini okuma 8 GiB’ı aşarsa model açılmaz. Bu eşik başlatma kararı içindir. Fiziksel disk erişimini ve sistem takasını kesin olarak sınırlamaz.

16 GiB M1 Pro üzerinde iki yol da on depoda aynı yamaları üretti. Son teslimlerin her serisinde 1.103 proje testi ve 228 bağımsız kontrol geçti. Semver’de önceki bir deneme yama üretmeden durdu. Ortanca süre Qwen ile 210,990 saniye, modelin açılmadığı bir saniyelik çıkarım bütçesiyle 8,104 saniyeydi.

`--learn` proje geçmişini açar. Farklı projelerde çözüm tercihlerini paylaşmak için iki tarafta da `--share-repair-strategies` ekleyin. On depodaki dört geçmiş hata senaryosunu altı kontrollü bozulmadan ayrı değerlendirin. Üç tam depo ve yedi odaklı kesit kullanılır. Qwen onarım türünü seçer. MODAI düzenlemeyi üretir ve bağımsız kopyalarda sınar.


### MODAI 6.33 · SSD’den önden okuma ve projeler arası öğrenme

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.33.0) · [Toolz ve Funcy deneyi](../scripts/lab/repair633/README.md) · [Sonuçlar](experiments/predictive-streaming.md)

Temiz bir Python Git deposunda mevcut testlerden hata bulmak için önce CPU yolunu deneyin. Testler hesabınızın yetkileriyle çalışır. Yalnızca güvendiğiniz projelerde komut çalıştırma izni verin.

```bash
modai --auto-mode --mode solo --repair-repo --adaptive-solver cpu \
  --low-memory --no-internet --allow-write --trust-project-commands \
  --compact-learn --share-repair-strategies \
  "Hataları bul ve düzelt. Mevcut API'leri ve testleri koru."
```

**Predictive Weight Streaming** yeni Metal motorunda sıradaki katman için en fazla 4 MiB veriyi önceden okur. `--compact-ssd` ile etkinleşir. Karşılaştırma için `--compact-sync-reads` ekleyin. Neural Memory Engine, iki projenin de izin vermesi halinde doğrulanmış düzenleme türlerini yeni projede önceliklendirebilir. Yalnızca proje içi bellek için `--share-repair-strategies` seçeneğini kaldırın.

MODAI boş girdiler için çok satırlı kontroller, uygun tamsayı örneklerinden de birbiriyle bağlantılı yardımcı fonksiyonlar üretebilir. Klasör içindeki pytest paketlerini son kontrolde yeniden çalıştırır. Toolz ve Funcy’nin geçmiş sürümlerindeki iki hata için 409 proje testi ve 53 bağımsız kontrol geçti. Qwen4 35B düzenleme türlerini seçti. Değişiklikleri MODAI üretip doğruladı.

### MODAI 6.32 · Dosya adı vermeden hata bulma

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.32.0) · [Deneyi tekrarla](../scripts/lab/boltons632/README.md) · [Ölçümler ve kapsam](experiments/repository-repair.md)

Temiz, güvendiğiniz bir Python Git deposunda başarısız pytest testleri varsa önce CPU yolunu deneyin. MODAI ayrı bir Git kopyasında çalışır ve incelemeniz için bir yama üretir. Testler hesabınızın yetkileriyle çalıştığından `--trust-project-commands` seçeneğini yalnızca güvendiğiniz kodlarda kullanın.

```bash
modai --auto-mode --mode solo --repair-repo --adaptive-solver cpu \
  --low-memory --no-internet --allow-write --trust-project-commands --compact-learn \
  "Depodaki hataları bul ve düzelt. Mevcut API'leri ve testleri koru."
```

Bu pilot, bir ila beş başarısız testi ve dört düzenleme türünü kapsar. Atlanan test veya eksik kanıt varsa teslim durur. Neural Memory Engine kaynak, yerel bağımlılık ve test değişimlerini kontrol eder. Önceden başarılı olmuş değişiklikleri yeniden sınar. Bellekten yararlanmak istemiyorsanız `--compact-learn` yerine `--no-project-memory` kullanın.

Yamanın yanındaki `state.json` dosyasının yolunu `STATE` değişkenine atayın. `modai lab insights --state "$STATE"` ile hata kanıtlarını, elenen denemeleri ve önbellek ölçümlerini inceleyin. Strata Metal deneyinde SSD üzerinde bulunan modele ait en fazla 64 yoğun ağırlık bloğunun önceliği sonraki oturuma taşınır. Bellek baskısı artarsa önbellek sıfıra inebilir.

16 GiB M1 Pro üzerinde Boltons’un geçmiş bir sürümündeki iki hatayı yeniden ürettik. Son beş koşunun her birinde 446 proje testi ve 33 bağımsız kontrol geçti. CPU ile teslim 18,42 saniye, doğrulanmış bellek kullanan Auto ile 18,02 saniye sürdü. Model destekli koşular 177,60 ve 126,19 saniyede tamamlandı. Qwen4 35B düzenleme türlerini sıraladı. Kod değişikliklerini MODAI oluşturdu ve test etti.

### MODAI 6.31 · Çıkarım bütçesi, beceri grafiği ve bağımsız doğrulama

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.31.0) · [NDJSON deneyi](../scripts/lab/ndjson/README.md) · [Ölçümler](experiments/inference-budget.md)

**Adaptive Inference Budget** model açılmadan önce süreyi, token sayısını, çalışan sürecin bellek ihtiyacını ve okuma miktarını tahmin eder. Compact Metal laboratuvarında tek adaylı sıralama için [diğer ayarlarla birlikte](../scripts/lab/ndjson/README.md) `--adaptive-solver auto --compact-quality adaptive --inference-budget 300` kullanabilirsiniz. Sınır saniye cinsindendir. Sıfır değerinde yalnızca doğrulanmış beceriler ve işlemci kullanılabilir. Laboratuvar kurulu değilse `--adaptive-solver cpu` seçin. Doğrulama testleri model bütçesinden bağımsızdır.

**Neural Memory Engine · Skill Graph** artık sırasız tanımlanan işlevlerin bağımlılıklarını çözer ve ortak dönüşümleri yeni Python modüllerinde paylaşır. Son NDJSON denemesinde 16 GiB M1 Pro üzerinde Qwen4 35B destekli çalışma 249,39 saniye, aynı yamayı üreten CPU araması 5,16 saniye sürdü. Qwen işlemleri sıraladı. MODAI üç işlevi oluşturdu. Teslimler 11 proje testi ve önceden ayrı tutulan 99 kabul testiyle kontrol edilir.

**Autonomous Project Laboratory** bir Python yamasını üç temiz kopyada değerlendirir. Kabul dosyasını çalışma alanı dışında tutun ve SHA-256 değerini üretimden önce kaydedin. Yalnızca incelediğiniz projelerin testlerine çalışma izni verin.

```bash
modai lab verify --project "$PWD" --state "$STATE" \
  --holdout "$ACCEPTANCE" --sha256 "$SEAL" --trust-project-commands
```

`STATE`, yamanın yanındaki `state.json` dosyasının yoludur. Projeye özel bağımlılıklar için `--python /tam/yol/venv/bin/python` seçeneğini ekleyin. Testler kendi kullanıcı izinlerinizle çalışır.

### MODAI 6.30 · Göreve göre model hazırlığı ve doğrulanmış beceriler

[macOS paketini indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.30.0) · [Deney raporu](experiments/verified-skills.md) · [Başlangıç projesi](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.30.0/skills-replay.zip)

Compact araç setindeki `python3 run_report.py path/to/state.json` komutu, oturum dosyasından yalnızca model ve durum bilgisini çıkarır. Auto Mode bu araç için üç Python modülü oluşturdu. 16 GiB M1 Pro’da Qwen4 35B işlemleri sıraladı. MODAI, 19 korumalı örnekle üç hatalı varsayımı eledi ve yamayı temiz kopyada doğruladı.

İlk Qwen destekli çalışma **111,25 saniye**, yalnızca işlemciyle yapılan deneme **4,54 saniye** sürdü. İki yol da aynı yamayı üretti. Her yama 8 proje testini ve 3.072 ek kontrolü geçti. Bu sonuç küçük ve sınırları belirli bir veri dönüştürme görevi için geçerli.

Denemek için başlangıç projesini boş bir dizine açın. Kodu ve testleri inceleyin, dosyaları yerel bir Git deposuna kaydedin. Test komutlarına güveniyorsanız proje klasöründe çalıştırın.

```bash
modai --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --adaptive-solver cpu \
  --compact-contracts tests/test_report.py --compact-learn \
  "Rapor aracını tamamla. Model ve durum etiketlerini tek boşluklu küçük harfe dönüştür. Noktalama ve Unicode karakterleri koru."
```

Üretilen yamayı uygulamadan önce inceleyin. Neural Memory Engine, öğrenilen dönüşümleri, bağımlılıklarını ve güncel örnekleri yeniden denetler. Belleği kapatmak için `--compact-learn` yerine `--no-project-memory` kullanın. İsteğe bağlı Metal laboratuvarında `--compact-quality adaptive` yalnızca tek adaylı sıralamada kullanılabilir. Canlı yanıt ile seçilen işlemleri denetler. Kod yazma görevlerinde `strict` seçeneği korunur.

### MODAI 6.29 · Adaptive Solver ve doğrulanmış işlev belleği

[Türkçe altyazılı SSD videosu](https://wearetheartmakers.github.io/modAI-local/tr.html#ssd) · [macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.29.0) · [Deney raporu](experiments/adaptive-solver.md)

[Başlangıç projesini](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.29.0/solver-replay.zip) yeni klasörde açın, testleri inceleyin ve dosyaları yerel Git deposuna kaydedin. Aşağıdaki komut bu klasörde model indirmeden çalışır. Yalnızca güvendiğiniz projelerde test çalıştırma izni verin.

```bash
modai --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --adaptive-solver cpu --compact-learn \
  "Disk planlayıcısının eksik işlevlerini tamamla. Blok sayısını, kopyalar için gereken ve kalan alanı hesapla."
```

Çözücü, ilk adayın yanlış sonuç verdiği örnekleri aramaya ekler. Neural Memory Engine daha önce teslim edilen işlevleri güncel testlere göre tekrar denetler. [Metal deney ortamında](../scripts/compact/README.md) `auto` önce işlemciyle çözmeyi dener. `model` seçeneği Qwen'i çalıştırır. Her iki yol da yamayı temiz bir kopyada sınar.

16 GiB M1 Pro'da Qwen destekli koşu 557,59 saniye, işlemciyle tekrar 5,21 saniye, bellekli otomatik seçim 5,15 saniye sürdü. Üç modüllü disk planlayıcı her koşuda 4.758 ek kontrolü geçti. Qwen ayrı Python ön değerlendirmesini geçemedi. Sonuçlar sınırlı tam sayı işlevlerine ait.

### MODAI 6.28 · Örneklerden birden çok Python modülü üretme

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.28.0) · [Deney ve komutlar](experiments/dynamic-functions.md) · [Yalnızca kabul testleri](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.28.0/functions-replay.zip)

İsteğe bağlı Qwen4 Compact Metal ortamında `--compact-functions --compact-grammar --compact-candidates 2` ile başlayın. Testler, oluşturulacak 2–5 Python modülünü ve beklenen davranışı tanımlar. MODAI önce modelden doğrudan kod ister. Bu deneme başarısız olursa Qwen işlemleri sıralar, MODAI örnekleri karşılayan kısa ifadeleri arar. Bir işlev ancak derleme ve örnek kontrollerinden sonra diğer işlevlerde kullanılabilir. Yamanın tamamı temiz bir Git kopyasında yeniden sınanır.

16 GiB M1 Pro'daki ilk çevrimdışı Auto Mode koşusu üç modüllü kargo ücretlendirme kütüphanesini **391,98 saniyede** teslim etti. Qwen ön değerlendirmedeki Python görevini geçemedi. Doğrudan kod denemesi ilk adımda reddedildi. Modelin üç işlem tercihiyle MODAI'nin oluşturduğu kod 36 kabul koşulunu ve ayrı bir kopyadaki **37.448 ek kontrolü** geçti. Bu deney küçük tam sayı fonksiyonlarıyla sınırlı. Genel amaçlı çok dosyalı uygulamalar ve Swift bu deneyin kapsamı dışında.

### MODAI 6.27 · Neural Memory Engine ile daha kısa model hazırlığı

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.27.0) · [Deney sonuçları ve komutlar](experiments/readiness-memory.md) · [Yalnızca testleri içeren projeler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.27.0/cli-replay.zip)

Güncellemek için `modai --update` çalıştır. Qwen4 Compact laboratuvarında tek modelle `--compact-learn --compact-quality report` kullanıldığında Neural Memory Engine başarılı kodlama ölçümünü altı saate, başarısız ölçümü bir saate kadar hatırlar. Her açılışta sistem yükü ve model yanıtı canlı denetlenir. Ölçümü yenilemek için `--compact-refresh`, her seferinde başarılı canlı sınama şartı için `--compact-quality strict` kullan.

16 GiB M1 Pro'da hazırlık Python için 129,81 saniyeden 39,61 saniyeye, Swift için 189,91 saniyeden 27,68 saniyeye indi. Üçüncü Swift hazırlığı 80,71 saniye sürdü. Her iki dilin ön testi başarısız oldu. Yeni `--compact-synthesize` desteğiyle modelin sıraladığı işlemlerden kod üreten MODAI, Python kelime envanterinde 8, Swift sensör uygulamasında 9 testi geçti. Doğrudan kod üretimi tek başına başarılı olmadı. Deney küçük komut satırı uygulamalarını kapsıyor. Sistem yükü toplam süreyi hâlâ etkiliyor.

### MODAI 6.26 · Derleyici destekli onarım ve doğrulanmış işlem belleği

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.26.0) · [Komut ve deney raporu](experiments/compiler-synthesis.md) · [Metal kurulumu](../scripts/compact/README.md#compiler-repair-and-operation-search) · [Yalnızca testler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.26.0/quickcount-replay.zip)

Güncellemek için `modai --update` çalıştır. İsteğe bağlı Compact laboratuvarında `--compact-repair`, Python, Swift veya AppleScript hatasında yalnızca işaretlenen satırı yeniden ister. `--compact-synthesize --compact-grammar` kısa AppleScript metin işlemlerini testlerle seçer. `--compact-learn` aynı ortamda temiz kopyada doğrulanmış işlemleri sıralamaya katar. Her yeni yama yeniden sınanır.

16 GiB M1 Pro’da Qwen4 35B kelime sayımını seçti. İlk öneri pencere testinde kaldı. MODAI ikinci bileşimde iki pencereyi ekledi. Toplam 302,83 saniyede doğrulanmış bir yama çıktı. Üç kabul testi ve sekiz sayım örneği geçti. Modelin ön kodlama testi başarısız oldu ve arayüz denetimi zaman aşımına uğradı. Bu deney yalnızca sınırlı metin işlemlerini kapsıyor.

### MODAI 6.25 · Çıkarım denetimi ve sıralı yerel modeller

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.25.0) · [Ölçümler](experiments/independent-inference.md) · [Metal laboratuvarı](../scripts/compact/README.md#independent-inference-checks)

Güncellemek için `modai --update` çalıştır. Ayrı kurulan 6.25 Metal laboratuvarında `--compact-independent` çıkış katmanını CPU’da yeniden hesaplar. Tam model karşılaştırması için uyumlu ikinci bir motorun ölçümleri gerekir.

**Neural Memory Engine** görev metninin kopyalanmasını ve tekrarlanan üretimleri erken durdurur. **Adaptive Model Orchestra** açık izinle büyük modeli kapatıp kalibrasyonu doğrulanmış küçük bir GGUF modelini kullanabilir. [Sıralı kullanım rehberi](../scripts/compact/README.md#sequential-local-writers) gerekli seçenekleri açıklar.

16 GiB M1 Pro deneyinde Qwen4 üç tekrarı 227 yerine 57 adımda tespit etti. Aynı görevde büyük modelin gereksiz yüklemesi atlanınca iki reddedilen taslağın tekrar kontrolü 249,29 saniyeden 12,15 saniyeye indi. QuickCount için kabul testlerini geçen uygulama üretilemedi. Bu deneysel yolu gözetim altında kullan.

### MODAI 6.24 · Kodlamadan önce model dönüşümünü doğrula

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.24.0) · [Ölçümler ve QuickCount raporu](experiments/conversion-integrity.md) · [Metal kurulumu](../scripts/compact/README.md#model-conversion-integrity)

**Model Conversion Integrity** kaynak dosyalarını, sözcük ve özel token eşlemelerini, sohbet şablonunu, uzman konumlarını ve 40 katmandaki seçili ağırlıkları kontrol eder. Ayrı kurulan 6.24 Metal laboratuvarında `MODAI_STRATA_CONTROL` değişkenini ayarladıktan sonra `modai --strata-lab "$RUN" --compact-integrity --no-internet` komutunu çalıştır. İkinci bir dönüşümün tamamını karşılaştırmak için `--compact-rebuilt-gguf /tam/yol/rebuild.gguf` ekle.

[Auto Mode örneğinde](../scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor) `--compact-grammar` AppleScript, Swift ve Python için modelin ürettiği token seçeneklerini sınırlar. `--compact-ssd` sık okunan büyük bloklara öncelik verir. Başka bir yerel GGUF modeline geçiş açık izin ve geçerli kalibrasyon gerektirir.

**16 GiB M1 Pro deneyi.** Yeniden dönüştürülen dosya ve 744.960 puanın tamamı ilgili referansla eşleşti. Qwen4 35B dört QuickCount koşusunda doğrulanmış yama üretemedi. Proje değişmedi. Dil kontrolü başarısız olduğunda erken durmak için `--compact-quality strict` kullan. Bu deneysel yapı gözetim gerektirir.

### MODAI 6.23 · Qwen4 yeniden başlatma ve aday testi

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.23.0) · [Ölçümler](experiments/compact-fidelity.md) · [Metal kurulumu ve komutlar](../scripts/compact/README.md#numerical-parity-and-cold-replay) · [QuickCount kabul testleri](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.23.0/quickcount-replay.zip)

16 GiB M1 Pro’da üç istem için 744.960 puan uyarlanmış referansla birebir eşleşti. İlk tokendan sonra kapatıp açtığımız motor sekiz tokenlık diziyi yeniden üretti. Geri yükleme sonrası istemi tekrar işleme süresi 0 ms oldu. Değiştirilmemiş referans bellek baskısı yüzünden tamamlanamadı. Bu denemede SSD sürümü 172,745 saniye, uyarlanmış referans 71,670 saniye sürdü.

**QuickCount sonucu.** Üçer aday değerlendirilen iki oturumda da doğrulanmış yama çıkmadı. İlkinde üç biçim hatası, kısa görevde iki derleme ve bir biçim hatası görüldü. Hiçbir aday uygulama testlerine veya arayüz kontrolüne ulaşmadı. Kaynak proje değişmedi. Bu model yapılandırmasını gözetimli kullanın.

Metal deneyi ayrı kurulum gerektirir. `--compact-parity` üç girdinin tüm puanlarını, `--compact-replay` kesintisiz üretim ile SSD’den devam eden çıktıyı karşılaştırır. `--compact-quality strict` kısa kod sorusu başarısızsa asıl görevi göndermeden durur. Deney amacıyla `report` kullanılabilir. `--compact-candidates 3` en fazla üç adayı geçici proje kopyalarında dener. `--compact-learn` aynı proje, test, görev ve motorla sınırlı bir deneme geçmişi kullanır. Geçmişi kullanmak istemiyorsanız bunun yerine `--no-project-memory` seçin. Yalnızca güvendiğiniz testleri çalıştırın ve şifrelenmemiş kayıtları proje dışında tutun.

### MODAI 6.22 · Qwen4 ile SSD kaydından devam

[macOS sürümü](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.22.0) · [Metal kurulumu](../scripts/compact/README.md#private-auto-mode-with-adaptive-memory-governor) · [QuickCount ölçümleri](experiments/compact-checkpoint.md) · [Yalnızca testleri içeren proje](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.22.0/quickcount-replay.zip)

**Özel Metal süreci kapandığında son kayıttan devam edin.** 6.22 Metal motorunu ayrıca derleyin. Tek modelli, çevrimdışı bir `--compact-create` görevine `--compact-checkpoint "$HOME/.modai-quickcount-622"` ekleyin. Kesinti sonrasında aynı komutu aynı temiz projede çalıştırın. MODAI model dosyalarını, motoru, istemi, Git sürümünü ve testleri kontrol eder. Geri yüklediği durumu yeniden dışa aktarır ve SHA-256 özetini karşılaştırır. Yarım yanıt dosyaya yazılmaz.

Kayıt için proje dışında size özel, boş bir klasör seçin. Kayıt şifrelenmez ve kaynak kod bilgisi içerebilir. Doğrulamadan sonra klasörü kaldırın. Yeniden başlatmayı sınamak için ilk çalıştırmada `--compact-restart-after 4` ekleyin. Normal kullanımda bu test seçeneğini atlayın. Standart yükleyici model ağırlıklarını ve özel Metal derlemesini içermez. Bu özellik tek bir yeni AppleScript, Swift veya Python dosyasıyla, 2.048 token bağlam ve en fazla 256 token çıktıyla sınırlı.

**16 GiB M1 Pro sonucu · gözetimli önizleme.** Sekiz gerçek süreç yeniden başlatmasında kayıtlar doğrulandı. Bir yanıt kesinti noktasından önce bitti. **Dokuz QuickCount denemesinde doğrulanmış yama üretilemedi.** Bu yapılandırmayı gözetimsiz kodlama için önermiyoruz.

### MODAI 6.21 · Adaptive Memory Governor

[macOS için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.21.0) · [QuickCount deneyi](experiments/adaptive-governor.md) · [Metal kurulum adımları](../scripts/compact/README.md)

**Tek modelle yeni bir dosya oluşturma.** İsteğe bağlı Apple Silicon deneyi, Qwen4 35B Compact v3 motorunu kendi süreci olarak başlatır. MODAI bellek ve sıcaklık ölçümlerine göre önbellek üst sınırını seçer. Takas trafiği yükseldiğinde motoru güvenli bir okuma sınırında bekletir. Art arda iki sakin ölçümle aynı üretime devam eder. Bekleme süresi görev bütçesine dahildir. Diğer uygulamalara müdahale etmez.

[Yalnızca testleri içeren QuickCount paketini](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.21.0/quickcount-replay.zip) temiz bir Git deposuna alın. Proje komutlarına izin vermeden önce testleri inceleyin. Standart kurulum paketi Strata ve model dosyalarını içermez. Önce ayrı Metal motorunu derleyin. Kurulum kılavuzundaki `RUN` ve `MODAI_STRATA_CONTROL` yollarını ayarlayın.

```bash
modai --model strata:qwen4-35b-a3b-compact --auto-mode --mode solo \
  --low-memory --no-internet --no-project-memory --allow-write \
  --trust-project-commands --model-timeout 1200 --max-hours 0.75 \
  --strata-lab "$RUN" --compact-create QuickCount.applescript \
  "Create a macOS AppleScript app. Ask for text in a dialog, then show only its word count in a second dialog. Use built-ins. At most four lines."
```

Bu deney tek bir yeni AppleScript, Swift veya Python dosyasıyla sınırlı. MODAI eksik cevabı diske yazmaz. Başarı için korunan pytest kontrollerinin ve temiz kopyadaki teslim doğrulamasının geçmesi gerekir. Kesilen denemenin kaydı saklanır. Yeni bir özel motor başlatmak için aynı komutu tekrar çalıştırın. 16 GB Mac’te kullanmadan önce [ölçülen sonuçları](experiments/adaptive-governor.md) inceleyin.

**M1 Pro, 16 GB, dahili SSD.** Qwen4 35B hazırlık kontrolünü geçti ve kod üretimine başladı. QuickCount isteği 11 üretim adımından sonra zaman aşımına uğradı. Her iki çalışma kopyası da temiz kaldı. Bellek baskısından sonra devam etme ve yarım yanıtı reddetme doğrulandı. QuickCount’un bağımsız teslimi doğrulanamadı.

### MODAI 6.20 · Apple Silicon’da yoğun ağırlıkları yeniden kullanma

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.20.0) · [Deney ve sınırlar](experiments/dense-weights.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.20.0/results.json)

[Strata Compact v3 deney motoru](../scripts/compact/README.md) tekrar kullanılan yoğun ağırlık bloklarını önce Metal tamponunun boş bölümünde tutar. Ek alanı macOS geri alabilir. Takas trafiği arttığında bütçe daralır. Standart kurulum mevcut motoru değiştirmeden yerel raporlama komutunu ekler.

`RUN` değişkenini deney motorunu hazırladığınız klasöre ayarlayın. Okunan ve önbellekle atlanan baytları, düşürülen blokları ve en yüksek önbellek kullanımını görmek için çalıştırın.

```bash
modai --strata-cache-report "$RUN/native.log"
```

Deney motorunu hazırlarken `--dense-cache-mib 512` ile üst sınırı, `0` ile kontrol koşulunu seçebilirsiniz. 16 GB M1 Pro’da Qwen4 ağırlıklarının 16 MiB’lık bir bölümünde beş geçişte 80 MiB yerine 48 MiB mantıksal okuma yapıldı. Karşılaştırılan 40 bloğun tümü eşleşti. Bu ölçüm yalnızca seçilen bölümü kapsar. Tek modelli 35B Auto Mode deneyi raporda ayrıca açıklanıyor.

### MODAI 6.19 · Projede doğrulanmış sonuçlarla yerel model seçimi

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.19.0) · [Deney ve sınırlar](experiments/adaptive-prefill.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.19.0/results.json)

**Auto Mode**, son 24 saatte benzer koşullarda iki kez bellek baskısı ve aynı GGUF dosyasına doğrulanmış bir devir gördüyse göreve küçük modelle başlayabilir. Strata’yı boş bir yerel portta başlatın, llama.cpp ile `llama-server` kurun. Aşağıdaki örnekte portu, modelleri ve görevi kendi projenize uyarlayın. Proje komutlarına yalnızca güvendiğiniz depolarda izin verin.

```bash
export MODAI_STRATA_PORT=18089
MOD_AGENT_MODEL=strata:qwen4-35b-a3b-compact modai --auto-model --auto-mode \
  --mode solo --low-memory --no-internet --num-ctx 2048 --long-memory \
  --fallback-model "llamacpp:/absolute/path/to/writer.gguf" --cycles 2 \
  --allow-write --trust-project-commands "rate.py dosyasındaki girdi sınırlarını düzelt"
```

Kararı önceden görmek için `--explain-model` ekleyin. Başlangıç modelini `--model` ile sabitleyebilirsiniz. Tek model için `--fallback-model` seçeneğini çıkarın. `--no-project-memory` geçmişe göre seçimi kapatır.

**Adaptive Prefill**, [isteğe bağlı Strata Metal deneyinde](../scripts/compact/README.md) girdiyi bellek baskısına ve okuma hızına göre böler. Standart kurulum mevcut motoru değiştirmez. **Neural Memory Engine v6**, proje ve test kayıtları eşleştiğinde birbirine bağlı en fazla dört Python modülünde girdi denetimi önerebilir. Her yeni yama tekrar doğrulanır.

**16 GB M1 Pro deneyi.** Qwen4 35B dahili SSD ile 169 satırı tek geçişte işledi. Bellek baskısı 51 token sonra yanıtı kesti. Qwen2.5 Coder 1.5B, doğrulanmış düzeltme belleğiyle görevi tamamladı. Temiz kopyada 14 test geçti. Toplam süre 263,29 saniyeydi. Aynı bilinen sorunda doğrudan küçük modeli seçen önceki tekrar 9,28 saniye sürdü.

### MODAI 6.18 · Bellek baskısında yerel görevi sürdürme

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.18.0) · [Deney ve sınırlar](experiments/persistent-experts.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.18.0/results.json)

**Adaptive Model Handoff** ile Strata durduğunda görevi seçtiğiniz küçük GGUF devralabilir. Strata sunucusunu başlatın, llama.cpp içindeki `llama-server` komutunu PATH’e ekleyin ve örnekteki iki model adını kendi sisteminize uyarlayın. Test komutları Mac’inizde kod çalıştırabildiği için yalnızca güvendiğiniz bir Git projesinde kullanın.

```bash
modai --strata-models
modai --model strata:qwen4-35b-a3b-compact --fallback-model "llamacpp:/absolute/path/to/writer.gguf" \
  --auto-mode --mode solo --low-memory --no-internet --num-ctx 2048 --cycles 2 \
  --allow-write --trust-project-commands --long-memory "Başarısız sayım testini düzelt"
modai --memory-trace "count"
```

Geçiş için en fazla 4 GiB boyutunda tek dosyalık bir GGUF, temiz bir çalışma kopyası, sonuçlanmamış ilk ekleme çağrısı veya başarısız üretim kontrolü ve art arda üç sağlıklı macOS ölçümü gerekir. Yeterli kaynak veya izinli model yoksa oturum kaydedilir. Sorunu giderince `--resume KOŞU_ID` ile dönün. İlk ek hak model değişimine ayrılır. İkincisi, korunan pytest testi başarısız olan ve geri alınan bir eklemeyi tekrar denemeye yarar.

**Neural Memory Engine v5** işlev ve parametre adları değişse bile daha önce doğrulanmış bir Python tamsayı kontrolünü tanıyabilir. Kod yapısı, izlenen bağımlılıklar ve korunan testler eşleşirse yeni bir öneriye yön verir. Arşivden kod taşımaz. Teslim için testler yeniden çalışır.

**Persistent Expert Cache** Strata Compact v3 için [ayrı derlenen Metal deneyinde](../scripts/compact/README.md) model açık kaldığı sürece sık kullanılan uzmanları mevcut tamponda tutar. Standart kurulum mevcut HTTP sunucusuyla çalışır.

16 GiB M1 Pro deneyinde 35B bellek baskısında durdu. İzin verilen 1.5B model aynı oturumda hedefi belirtilmiş düzeltmeyi tamamladı. **Temiz kopyada 14/14 test geçti. Toplam süre 53,706 saniyeydi.**

### MODAI 6.17 · Yerel modeli işe başlamadan önce sınayın

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.17.0) · [Deney raporu](experiments/inference-readiness.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.17.0/results.json)

**Inference Readiness Gate** ile Auto Mode, proje istemini göndermeden önce Strata modelinden kısa bir yanıt ister. macOS’ta bellek, takas hareketi ve sıcaklık durumunu da ölçer. Sunucuyu açın ve ikinci komutta ilk komutun listelediği model kimliğini kullanın.

```bash
modai --strata-models
modai --readiness --model strata:qwen4-35b-a3b-compact
modai --memory-trace "modai/models/experience.py"
```

**Neural Memory Engine v4** başarısız test ile daha sonra doğrulanan çözümü ilişkilendirir. Dosyası ve hedef satırı belirtilen Python görevinde Qwen2.5 Coder 1.5B önce 13/14, ikinci çalıştırmada 14/14 aldı. Üçüncü çalıştırmada MODAI doğrulanmış koşulu yeni öneriden tekrar oluşturdu. Dosya özeti eşleşti ve tek model çağrısıyla temiz kopyada 14 test yeniden geçti.

**16 GB Mac’te günlük işler için küçük model öneriyoruz.** [Adaptive Expert Streaming deneyinde](../scripts/compact/README.md) dahili SSD’deki Qwen4 35B Compact v3 hazırlık kontrolünü 43,21 saniyede geçti. Kodlama isteği sırasında takas baskısı yükseldi. Oturum kaydedildi, yama üretilmedi. Deneysel Metal motorunu ayrı kaynak paketi olarak sunuyoruz. Standart kurulum mevcut motorlara dokunmaz.

### MODAI 6.16 · Aynı başarısız yamayı yeniden denemeyi önleme

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.16.0) · [Deney ve sınırlar](experiments/failed-patch-memory.md) · [Ölçümler](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.16.0/results.json)

Yerel Auto Mode, güvenilen Git projelerinin yalıtılmış kopyalarında, korunan pytest testlerinde başarısız olan aynı yamayı tanır. MODAI’den alınan küçük bir örnekte Qwen2.5 Coder 1.5B ilk seferde `True` değerini tamsayı kabul etti. Sonraki çalıştırmada Neural Memory Engine aynı yamayı yazmadan durdurdu. Modelin ürettiği yeni koşul temiz kopyada 14 testin tamamını geçti. Proje belleğini kapattığımızda aynı hata tekrarlandı. Bu deneyde dosya, işlev ve satır belirtildi.

Strata’yı ayrıca başlatın. `modai --strata-models` çıktısındaki yüklü metin modelinin adını kullanın. Güvendiğiniz projede dosyayı ve satırı uyarlayın.

```bash
modai --model strata:qwen4-35b-a3b-compact --auto-mode --mode solo \
  --low-memory --num-ctx 2048 --long-memory --no-internet \
  --allow-write --trust-project-commands \
  "Sadece src/cart.py dosyasını düzenle. total(items) işlevinde boş girdi kontrolünü 12. satırdan önce ekle."
modai --memory-trace "src/cart.py"
```

`failed_patches.active` proje ve gizlilik profili genelindeki etkin kayıt sayısıdır. Kayıtlar 24 saat sonra etkisizleşir. `--no-project-memory` proje belleğini devre dışı bırakır. `MODAI_TEST_LEARNING=0` ile testlerden öğrenmeyi kapatabilirsiniz.

### MODAI 6.15.1 · Büyük model planlar, küçük model kodu yazar

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.15.1) · [Deney, kurulum ve sınırlamalar](experiments/predictive-rotation.md)

**Yoğun bir Mac’te tek küçük modelle başla.** MODAI’den ayrılan dört testlik örnekte dosya, işlev ve satırı belirttik. Qwen2.5 Coder 1.5B tek çağrı ve 145 yerel token ile iki satır ekledi. Korumalı testler ve temiz kopyada doğrulama geçti. Tam depo kopyalarında iki modelle yapılan [dört denemede](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.15.0/rotation-results.json) 35B planı tamamlanamadı. Bu koşullarda iki modelin birlikte doğrulanmış teslimi yok.

Tek GGUF ile düşük bellek modunda bağlam dolarsa aynı model ve proje için aşağıdaki komutu kullan. `RUN_ID` yerine kayıtlı oturum kimliğini yaz. Yalnızca güvendiğin projelerin komutlarına izin ver. Canlı kaynak, kalibrasyon, SSD ve planlayıcı sınırları geçerliliğini korur.

```bash
modai --auto-mode --mode solo --gguf "$WRITER" --low-memory --num-ctx 4096 \
  --no-internet --allow-write --trust-project-commands --resume RUN_ID
```

Apple Silicon Mac'te uyumlu llama.cpp sunucusu ile eşleşen fit aracını kullanın. Model klasörlerini kaydedin. Aşağıdaki örnekte `PLANNER` büyük modelin ilk GGUF dosyası, `WRITER` farklı bir küçük modeldir. Komut izole bir kopyada kodu değiştirebilir ve testleri çalıştırabilir. Yalnızca güvendiğiniz depolarda kullanın.

```bash
PLANNER="$(modai storage path IQ2_XXS)"
WRITER="$(modai storage path qwen2.5-coder-1.5b)"
modai --auto-mode --mode solo --allow-write --trust-project-commands --no-internet \
  --metal --ssd --num-ctx 2048 --expert-cache-mib auto \
  --planner-gguf "$PLANNER" --planner-seconds 180 --gguf "$WRITER" \
  "Başarısız Python testini yeniden üret ve en küçük doğru düzeltmeyi yap."
```

Planlayıcı araç kullanmadan dört onarım yaklaşımından birini seçer. Süreci kapandıktan sonra küçük model yüklenir. Geçerli yanıt gelmezse kaynak kontrolünün ardından küçük model tek başına deneyebilir. 16 GB M1 Pro'da ilk 35B denemesi takas baskısıyla durdu. 1.5B modelin ürettiği yama negatif teslim sayısını düzeltti. Ek sınamada eksik sayıyla hata verdi. Yayımlanan düzeltme iki durumu da kapsıyor.

- **Predictive Expert Cache** için [ayrı yerel derlemeyi](experiments/predictive-rotation.md) hazırlayıp `--predictive-cache` ekleyin. Motor tekrar eden uzman seçimlerini öğrenir, önbellekten çıkarma sırasını ayarlar ve sınırlı önden okuma ister. Etkinleştiğini oturum kaydından doğrulayın.
- **Neural Memory Engine v3** doğrulanmış onarımı bağımlılıktan veya testten bulabilir. `modai --memory-trace "src/cart.py"` ile geçmiş kanıtları inceleyin.
- **Donanıma göre seçim** benzer başarıdaki yerel modellerin müdahale, bellek, disk ve süre ölçümlerini karşılaştırır. `modai --auto-model --explain-model --no-internet "src/cart.py hatasını düzelt"` ile sıralamayı inceleyin.

### MODAI 6.14.0 · Uyarlanabilir uzman önbelleği ve Neural Memory Engine v2

[Mac için indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.14.0) · [Mimari ve deney sonuçları](experiments/adaptive-ssd.md)

Önce [uyumlu llama.cpp araçlarını](experiments/ssd-magnitude.md#reproduce-locally) kurun. Harici model klasörünü bir kez kaydedin. Planlama komutu en fazla 64 KiB örnek uzman verisi okur ve bellek tahminini gösterir.

```bash
modai storage add "/Volumes/Diskim/Modeller"
MODEL="$(modai storage path IQ2_XXS)" &&
modai --ssd-plan "$MODEL" --num-ctx 2048 --expert-cache-mib auto
```

`ssd_profile_available` değerini kontrol edin. Aşağıdaki komut izole bir kopyada değişiklik yapabilir ve proje testlerini çalıştırabilir. Yalnızca güvendiğiniz Git depolarında kullanın.

```bash
modai --gguf "$MODEL" --metal --ssd --expert-cache-mib auto --num-ctx 2048 \
  --auto-mode --mode solo --resume-automatically --max-hours 1 \
  --no-internet --allow-write --trust-project-commands \
  "Başarısız Python testini yeniden üret ve en küçük düzeltmeyi uygula"
```

`auto` önbelleği başlangıçta seçer ve bellek baskısından sonra yeni denemede küçültebilir. Sayısal boyutlar sabit kalır. `lookup_supported` açıksa tekrar eden kodlarda iki token taslak denemesi için `--ssd-lookup` ekleyebilirsiniz. Bu seçenek deneysel. 16 GB bir Mac’te model yüklenebilse bile üretim sırasında görev duraklayabilir.

Strata kullanıyorsanız önce kendi sunucunuzda bir metin modeli yükleyin. MODAI, `127.0.0.1:8080` adresindeki anahtarsız yerel API'ye bağlanır. İlk komutun döndürdüğü tam kimliği kullanın.

```bash
modai --strata-models
modai --model "strata:MODEL_ID" --no-internet "Projeyi açıkla"
modai --memory-trace "src/cart.py"
modai --auto-model --explain-model --no-internet "src/cart.py içindeki hatayı düzelt"
```

`--long-memory` ile doğrulanmış aşamalı onarımlardan ilgili işlev ve test bilgisi geri çağrılır. Kod, bağımlılıklar veya test kanıtı değişirse eski adım kullanılmaz. `--auto-model` küçük görevlerde benzer başarıdaki kalibre edilmiş modellerden daha az bellek isteyen modeli seçebilir. Çok dosyalı görevlerde başarı sıralaması korunur. Elle seçtiğiniz model değiştirilmez.

### MODAI 6.13.0 · Harici HDD ve SSD’den GGUF kullanımı

[macOS sürümünü indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.13.0) · [Deney ve ölçümler](experiments/ssd-magnitude.md)

Terminalde `modai storage`, MODAI içinde `/storage` yazın. Bağlı diskleri, boş alanı ve kayıtlı model klasörlerini görebilirsiniz. HDD üzerinde model saklayabilirsiniz. Uzman ağırlıklarını sık sık okuyan büyük modeller için hızlı bir SSD önerilir. Proje belleğiniz, ayarlarınız ve kaynak kodunuz yerinde kalır.

**Model diskteyse** klasörünü bir kez ekleyin. Model, disk bağlıyken seçim menüsünde ve `modai --list-models` çıktısında görünür.

```bash
modai storage
modai storage add "/Volumes/Diskim/Modeller"
modai storage path Qwen4
```

**Modeli kopyalamak için** ilk parçayı ve bağlı diski gösterin. Tüm parçalar `MODAI/Models` altına kopyalanır. MODAI dosyaları yeniden okuyup SHA-256 özetlerini karşılaştırır ve klasörü kaydeder. Kaynak dosyalar korunur. Mevcut hedefin üzerine yazılmaz. Kopyalama veya üretim bitene kadar diski bağlı tutun.

```bash
SOURCE="$HOME/Downloads/Qwen4-35B-A3B-UD-IQ2_XXS/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"
modai storage copy "$SOURCE" "/Volumes/Diskim"
MODEL="$(modai storage path IQ2_XXS)" && modai --ssd-plan "$MODEL" --num-ctx 4096 --expert-cache-mib 512
```

Birden fazla sonuç varsa daha uzun bir dosya adı kullanın. `modai storage remove "/Volumes/Diskim/Modeller"` yalnızca kayıtlı klasörü listeden çıkarır. Dosyalar silinmez. Disk çıkarılır veya yerine aynı isimli farklı bir disk takılırsa kayıtlı klasör atlanır.

**Apple Silicon’da deneysel Qwen4 Auto Mode.** Önce [uyumlu llama.cpp sürümünü](experiments/ssd-magnitude.md#reproduce-locally) kurun ve `ssd_profile_available` alanını kontrol edin. Metal tahmini tüm sistemin RAM kullanımını kapsamaz. Güvendiğiniz Git projesinin klasöründe çalıştırın. `--resume-automatically` etkinse kaynakların uygun hale gelmesi için görev süresi boyunca bekleyebilir.

Otomatik devam ve 512 MiB uzman önbelleği birlikte seçildiğinde MODAI tek CPU iş parçacığı ve küçük Metal grupları kullanır. Yüklemeden sonra bellek baskısını tekrar ölçer. Sistem hâlâ yoğunsa kaydedilen oturumun ekranda gösterdiği komutla devam edin. Modelin yüklenmesi yamanın testleri geçtiği anlamına gelmez.

```bash
modai --metal --ssd --gguf "$MODEL" --num-ctx 4096 --expert-cache-mib 512 \
  --auto-mode --resume-automatically --max-hours 1 --allow-write \
  --trust-project-commands --no-internet "Başarısız testi tekrar çalıştır ve hatayı düzelt"
```

Ayrıca çalışan yerel Magnitude sunucusundaki modelleri `modai --magnitude-models` ile görebilirsiniz.

### MODAI 6.12.0 · Apple Silicon’da tek bir GGUF ile komut satırı uygulaması üretin

[macOS pilot sürümünü indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.12.0) · [Deneyi tekrarla](experiments/metal-auto.md) · [Deneme projesini indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.12.0/metal-fixture.zip) · [14 kontrolü incele](experiments/metal-fixture/)

Apple Silicon üzerinde çalışan macOS, Git ve `llama-server` gerekir. Modeli kendiniz sağlarsınız. LM Studio, Ollama ve bulut hesabı gerekmez. `--calibrate --metal` iki kısa Python yanıtını ölçer ve GPU’ya aktarılan katmanları kontrol eder. Ayrı kalibrasyonu atlarsanız ilk görev ölçümü kendisi yapar. MODAI aynı görevdeki denemelerde modeli bellekte tutar. Disk takası sürerse kendi sürecini kısa süre duraklatır. Kaynaklar toparlanmazsa üretimi durdurur.

```bash
# contract.json ve gözden geçirdiğiniz testleri içeren temiz Git projesinde
MODEL="$HOME/Downloads/llama-3-8b-instruct.Q4_K_M.gguf"
unset MODAI_LLAMA_GPU_LAYERS
modai --calibrate --metal --gguf "$MODEL" --num-ctx 1024 --no-internet
modai --auto-mode --cli-contract contract.json --metal --gguf "$MODEL" \
  --num-ctx 1024 --allow-write --trust-project-commands --no-internet \
  --low-memory --cycles 3 --max-hours 0.2 --no-color
```

Bu akış **yeni ve tek dosyalı bir Python aracı** üretir. Proje testleri kendi kullanıcı yetkilerinizle çalışır. Yalnızca incelediğiniz projelerde izin verin. MODAI üretilen programı yeni girdilerle sınar ve temiz kopyada proje testleriyle birlikte tekrar doğrular. Kaynak klasörünüze dokunmaz. Oluşan yamayı uygulamadan önce inceleyin. Yedi günlük hata belleğini kapatmak için `--no-project-memory` kullanın.

**16 GB M1 Pro ölçümü.** Llama 3 8B’nin 33 katmanı GPU’ya aktarıldı. Yükleme sonrası iki kısa yanıt 0,615 ve 0,403 saniye sürdü. Geliştirme sırasında yeni kod 20 kontrolden 12’sini geçebildi ve elendi. Önceki Llama çıktısı ayrı bir deneyde iki turdaki 20’şer kontrolü ve projenin 14 kontrolünü geçti. [Son koşular ve sınırlar](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.12.0).

### MODAI 6.11.0 · Mac’te gerçek bir Python hatasını yeniden dene

[macOS geliştirici sürümünü indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.11.0) · [Türkçe altyazılı terminal videosu](https://wearetheartmakers.github.io/modAI-local/tr.html#repair) · [Ölçümler ve sınırlar](experiments/independent-lab.md)

Bilgisayarındaki GGUF dosyasını doğrudan llama.cpp ile kullanabilirsin. Terminalde `llama-server` erişilebilir olmalı. Komut, Inflection’ın geçmiş bir hatasını ayrı bir kopyada yeniden oluşturur. Testler hesabının izinleriyle çalışır. Önce projeyi incele.

```bash
git clone https://github.com/jpvanhal/inflection.git
cd inflection
export MODAI_LLAMA_GPU_LAYERS=0
modai lab --case inflection --repo . --out ../deney --num-ctx 2048 \
  --gguf "$HOME/Downloads/llama-3-8b-instruct.Q4_K_M.gguf" \
  --control --trust-project-commands
cat ../deney/report.json
```

Her denemede yeni bir çıktı klasörü seç. İlk aşamada model yalnızca sorunun tarifini alır. Laboratuvar, yamayı temiz bir kopyada tüm proje testleri ve yedi ek örnekle denetler. Belge değişikliğinin ardından aynı işi önce bellek açıkken, sonra `--control` ile kapalıyken tekrarlar. İlk depo değişmez. Deney için Inflection veya Boltons seçebilirsin. [Kendi projende kullanma örneği](experiments/independent-lab.md#your-own-repository).

**Mac yoğunken** isteğe bağlı `--warm-file` GGUF dosyasını kademeli okur ve hazırlık süresini kaydeder. macOS bu belleği geri alabilir. Model yine yüklenemezse sistemin sakinleşmesini bekle. Videoda Qwen2.5-Coder 1.5B ile ölçülen koşu yer alıyor. Yukarıdaki komut kendi GGUF dosyanın yolunu nasıl vereceğini gösteriyor.

Proje belleği aynı girdilerle doğrulanan onarımı güncel koddan yeniden oluşturabilir. Model çağrısı gerekmese bile doğrulama tekrarlanır. Aşamalı onarım ve aday karşılaştırmasında `--trial-token-budget 6000` ile yeni üretimler için tahmini yerel bütçe belirleyebilirsin. İlk adayın maliyeti ve token sayımındaki farklar yüzünden bu tutar aşılabilir.

### MODAI 6.10.0 · Doğrulanmış onarım denemeleri ve tasarım sürekliliği

[Ölçümler ve teknik yol haritası](experiments/strategy-trials.md#teknik-yol-haritası) · [Beş işletme deneyi](experiments/design-continuity.md)

Seçtiğin klasörde `modai` yaz. Parametreleri doldurmadan geri dönmek için Esc tuşuna bas. `modai --shell` içinde `/a` yazınca eşleşen komutlar görünür. Dosyalara erişmeden soru sormak için `/ask` kullan. LM Studio'nun modele ayırdığı gerçek bağlam sınırını model menüsünde görebilirsin.

Hatalı bir pytest testi olan temiz Git deposunda proje komutlarını inceleyip güvendiğinde iki yama dene. Model kimliğini ve görev metnini kendi projene uyarla.

```bash
modai --alternatives 2 --allow-write --long-memory --trust-project-commands \
  --model lmstudio:qwen2.5-coder-1.5b-instruct --num-ctx 8192 \
  "billing.py dosyasındaki hatayı düzelt. Sadece dönüş ifadesini tüm öğeleri toplayacak şekilde değiştir."
```

Kaynak klasörün değişmez. `comparison.json` içindeki `selected` alanında temiz kopyada doğrulanmış yamayı incele. Hiçbiri geçmezse seçim boş kalır. Sabit bir modelle başka görevlerden gelen kanıtlar deneme sırasını değiştirebilir. Her yama yeniden sınanır.

16 GB M1 Pro'daki tek bir küçük görevde Qwen2.5-Coder 1.5B ile son üç koşu aynı doğrulanmış yamayı verdi. Ortanca süre **24,70 saniye**, dört çağrıdaki ortanca kullanım **12.087 yerel token** oldu. [Ara denemelerdeki başarısızlıklar ve deney tarifi](experiments/strategy-trials.md).

Web sitesi çalışmalarında işletme sahibinin yanıtları saklanır. MODAI eksik bilgileri sorar, yeni bölümün başlıklarını ve ürünlerle fiyatların eşleşmesini denetler.

#### Siteyi Claude tasarlar, yerel model sürdürür

[6.9 tasarım denemeleri](experiments/design-intelligence.md)

Komut ekranında `/model claude` yaz. MODAI, Claude Code oturumunu kullanır; API anahtarı gerekmez. Sonra "fırınım için bir web sitesi yap" de. MODAI hazır bir şablonla değil, bir sanat yönetimiyle başlar.

```text
sen › /model claude                          önce sorar · bilgisayardan neyin çıkacağını söyler
sen › fırınım için bir web sitesi yap        üç soru: ne satıyorsun, nasıl hissettirmeli, nerede ve ne zaman
                                             Opus tarihli trend kaynağından üç yön önerir
                                             birini seçersin · Sonnet yazar · Opus jüri olarak inceler
sen › /model lmstudio:qwen2.5-coder-7b-instruct-mlx
sen › index.html'e DESIGN.md'ye uyarak "Bu haftanın özel ürünleri" bölümü ekle
                                             tek çapa satırı, sayfanın kendi bölüm iskeleti
                                             design_system ve style_drift görünüşü korur
```

- Üç cevap sayfaya bilgi olarak girer. Örnek metin yalnızca boş bıraktıkların için kullanılır.
- Site her rengi, yazı tipini ve boşluk adımını `:root` değişkenlerine koyar ve `DESIGN.md` yazar.
- Jüri yalnızca ziyaretçinin fark edeceği bozuklukları engeller. Zevke dair öneriler en çok iki cila turu alır, sonra not olarak kalır.
- Sonraki bir düzenleme öğe ekleyebilir. Ama mevcut öğelerin görünüşünü değiştiremez, `DESIGN.md` dışında renk veya yazı tipi de ekleyemez.
- "Placeholder:", "00:00" veya "Map goes here" gibi kaba yer tutucular sayfayı geçemez.

`/design trends`, trend kaynağını güncel kaynaklardan bağlantılarıyla birlikte yeniler.

Bilgisayarın yanıt vermeye devam etmesini sağlayan sınırlar yalnızca yerel modellere uygulanır: bağlam penceresi, yazma parçaları, bellek korumaları ve onarım turları. Claude kendi penceresini, daha büyük yazmaları ve daha çok inceleme turunu kullanır. Claude yalnızca yanıt verir. Araçları, kontrolleri, makbuzları ve `/geri-al`'ı MODAI çalıştırır. api.anthropic.com'a giden her istek `/ağ` ekranında listelenir.

`/selftest`, MODAI'yi güvenmeden önce seçili modelle geçici bir klasörde sınar. `/selftest all` kurulu bütün modelleri bu bilgisayar için sıralar. Python veya JavaScript API'si hakkındaki bir soru, kaynakları gösterilerek yerel belgelerden yanıtlanır.

### Süren ve kaynağını bilen terminal sohbeti

[6.8 terminal denemeleri ve sınırlar](experiments/conversation.md)

Bir proje klasöründe `modai` yaz, Yeni görev'i seç ve sorunu yaz. Yanıt ekranda kalır, sohbet altında sürer. Soru sor, takip et, model değiştir, ertesi gün kaldığın yerden devam et.

```text
sen › sen kimsin?                     MODAI kendisi yanıtlar · model ve dosya yok
sen › bu bilgi nereden geldi?          önceki yanıtın MODAI kaydından
sen › bu proje ne yapıyor?             salt okunur · LM Studio'nun yüklediği bağlama göre
sen › bunu kısaca özetle               klasörü değil önceki yanıtı özetler
sen › /hatırla aç                      bu klasörün sohbeti, yalnızca sende, gizli bilgiler maskeli
sen › /model                           daha uygun kurulu modeli işaretler · eskisini çıkarmayı önerir
```

Kod oturumunu yalnızca yapılacak bir iş söyleyen istek başlatır. MODAI'ye, güncel bilgiye ve projeye dair sorular dosyalara dokunmadan yanıtlanır. Hava durumu, döviz kuru ve saat adı verilen kaynaklardan gelir. `/web` kaynak göstererek yanıt verir. Her yanıtın altında ağ kullanımını ve değişen dosyaları gösteren bir makbuz bulunur. Canlı bir yanıttan sonra gelen kısa takip sorusu tam bir soruya çevrilir ve bu çeviri ekranda gösterilir.

Her istek `num_ctx` ile modelin gerçekte yüklendiği bağlamın küçüğüne sığdırılır. Motor yine de reddederse MODAI iki token sayısını da gösterir ve bildirilen pencereyle bir kez yeniden dener. Uzunluk sınırında kesilen yanıt ekranda kalır, `devam` yazınca gerisi gelir. `/boşalt` modelin belleğini boşaltır, sonraki model aynı sohbeti sürdürür.

Kod oturumunda, mevcut bir dosyanın çoğunu silecek tam yazma reddedilir. Görev açıkça yeniden yazmayı istiyorsa izin verilir. Modele nedeni bildirilir, model hedefli bir düzenleme yapabilir.

Sohbet, bir klasörde `/hatırla aç` yazılmadıkça yalnızca bellekte kalır. Açıldığında son 12 tur, gizli bilgiler maskelenerek, yalnızca senin okuyabildiğin tek bir dosyada tutulur. MODAI o klasörde yeniden açılınca 30 güne kadar eski turlar geri yüklenir. `/hatırla kapat` dosyayı siler. Katı gizlilik profilinde hiç dosya yazılmaz.

Model önerisi yalnızca kurulu bir LM Studio modelini önerir; o model ölçülen boş belleğe, yüklü modelin bırakacağı bellek de eklenince sığmalıdır. MODAI hiçbir modeli kendiliğinden yüklemez.

[Gerçek terminal denemeleri, ölçümler ve sınırlar](experiments/conversation.md)

### Doğrulanmış proje deneyimini yeniden kullanma

Aynı hata geri geldiğinde Neural Memory Engine daha önce teslim edilen düzeltmeyi yeni bir model çağrısından önce sınayabilir. Örneğin Boltons deneyinde Qwen’in ürettiği düzeltme Gemma seçili ikinci çalışmada yeniden oluşturuldu. Yeni model çağrısı gerekmedi ve 471 test yeniden geçti.

Aşağıdaki `--discover` akışında bellek varsayılan olarak açıktır. Aynı proje klasöründe model değiştirebilirsin. Eşleştirme başarısız teste, kaynak dosyanın ve bağımlılıkların içeriğine, önceki adımlara ve doğrulanmış teslim kaydına bağlıdır. Kayıt kaybolursa, girdiler değişirse veya çözümler çelişirse bellekten yama alınmaz.

`modai --inspect-run RUN_ID` çıktısında `experience_replay` alanını incele. `trial_passed` yalnızca o adımın testlerinin geçtiğini gösterir. Sonuç için `delivery.verdict` alanına bak. Bağımsız bir karşılaştırma için yeni göreve `--no-project-memory` ekle. Bu sürümde projeler arasında otomatik aktarım yoktur.

[İki açık kaynak deposunda ölçümler ve deney yöntemi](experiments/project-replay.md)

### Dosya adı vermeden hata keşfi

Güvendiğin, kaydedilmemiş değişiklik içermeyen bir Git deposunda çalıştır. Testlerde geçen ifadelerle sorunu tarif edebilir veya genel tarama yapabilirsin.

```bash
modai --auto-mode --discover --auto-model --low-memory --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet --resume-automatically \
  "Başarısız testleri bul ve düzelt"
```

MODAI en fazla 16 uygun pytest kontrolünü geçici bir Git kopyasında çalıştırır. Başarısız koşulu o satırda çalışan proje fonksiyonuyla eşleştirirse yerel modelden sınırlı bir düzeltme ister. Kanıt yoksa yama üretmeden durur. Bu tarama tüm projenin hatasız olduğunu göstermez.

`modai --inspect-run RUN_ID` ile bulunan hedefleri ve reddedilen denemeleri incele. Kaldığın yerden devam etmek için aynı model ve izinlerle `--discover` seçeneğini çıkarıp görev metni yerine `--resume RUN_ID` yaz. Önceki adımlar yeniden kontrol edilir. Birleşik yama temiz kopyada doğrulanır.

Pilot, doğrudan ve sabit girdilerle sınanan kısa Python fonksiyonlarını destekler. Dosya başına tek üst düzey fonksiyon, tek satırlık düzenleme ve en fazla 12 dosya gerekir. Desteklenen örnekler arasında adlandırılmış argümanlar, basit mantıksal parametreler ve hata satırı belirlenebilen ilk öğe erişimleri var. Testler ve önerilen kod kendi kullanıcı izinlerinle çalışır. Bulut modelleri ve kapsamlı değişiklikler için standart Auto Mode kullan.

[Gemma ve Qwen ile deneyler, süreler ve sınırlar](experiments/task-discovery.md)

### Adlarını bildiğin Python fonksiyonlarını bağımlılık sırasıyla düzeltme

Temiz ve güvendiğin bir Git deposunda her satıra bir dosya, fonksiyon ve beklenen davranışı yaz. Örnekte `price` fonksiyonu `amount` fonksiyonunu çağırıyor. İkisinin de başarısız olan ayrı pytest kontrolleri var. Dosya adlarını kendi projene göre değiştir.

```bash
modai --auto-mode --staged --auto-model --low-memory --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet --resume-automatically \
  "Düzelt app.py:price tutarın iki katını döndürsün
Düzelt core.py:amount girdiyi bir artırarak döndürsün"
```

MODAI önce bağımlılığı düzeltir, ardından her aday yamada önceki adımların testlerini de çalıştırır. Doğrudan örneklerden üretilen kabul kontrollerini ters sırayla tekrarlar. Kesilen çalışmayı `modai --inspect-run RUN_ID` ile incele. Aynı model ve izinlerle görevin yerine `--resume RUN_ID` yaz ve `--staged` seçeneğini çıkar. Kaydedilen dosyalar ve test sonuçları tekrar kontrol edilir. Teslimden önce yama temiz kopyada sınanır.

Pilot akış 2–12 ayrı Python dosyasındaki kısa, tek satırlık `return` içeren üst düzey fonksiyonlar içindir. Proje testleri ve aday kod kullanıcı izinlerinle çalışır. Bulut modelleri veya daha kapsamlı değişiklikler için standart Auto Mode kullan. `--calibrate` ile ölçülen yerel modeller arasında seçim yaparken bellek baskısı ve geçmiş duraklamalar da değerlendirilir. Elle seçilen model korunur.

[İki dosyalı deney, bellek ölçümleri ve sınırlar](experiments/staged-repair.md)

### Küçük modellerle uzun görevler

`modai --plan "modai/updates.py ve modai/__init__.py dosyalarını güncelle"` ile bağımlılık sırasını model yüklemeden incele. Auto Mode değişen girdileri yeniden denetler. İlgili testleri önerir ve son doğrulamayı korur. `--transfer-from auto` ile öğrenilen ifade, modelden düzenleme istenmeden önce ayrı bir kopyada sınanır.

`--auto-model --low-memory --resume-automatically` ile kaynaklar rahatladığında uygun yerel modelle sınırlı yeniden denemeyi açabilirsin. Elle seçilen model korunur. Komut çalıştırma iznini yalnızca güvendiğin projelerde ver. `modai --performance` doğrulanan teslim başına maliyeti, `modai --memory-trace "sorgu"` ilgili bellek kayıtlarını gösterir. [6.4 deneyi ve sınırları](experiments/stage-memory.md)

### Modeller arası proje deneyimi

Neural Memory Engine, bir modelin temiz teslimden geçmiş düzeltmesini aynı projede başka bir modele örnek olarak sunabiliyor. [Komut örnekleri](RELEASES.md#teach-from-a-successful-run) ve [deney sonuçları](experiments/model-transfer.md) ile başlayabilirsin.

1. Başarılı Auto Mode yamasını incele. Uygulamadan önce `--learn-repair` ile bir fonksiyon ve bir regresyon testi belirt. Test önce aynı fonksiyonu çağırarak hata vermeli, yama sonrasında geçmeli.
2. `modai --transfer-status OTURUM_KİMLİĞİ` ile güncelliği denetle. Bu komut test çalıştırmaz. Değişen test, bağımlılık veya uyumsuz kaynak kodu eski örneği devre dışı bırakır.
3. Yeni çevrimdışı Auto Mode görevinde `--transfer-from OTURUM_KİMLİĞİ` ile örneği seç. `--transfer-from auto` uygun örnekleri bu yerel modelin doğrulanmış sonuçlarına göre sıralar. Karşılaştırma için aktarım seçeneğini kaldırıp `--no-project-memory` kullan.

Bu pilot tek parametreli bir Python fonksiyonundaki dönüş ifadesine odaklanır. Alıcı model, güncel değişken adlarıyla hazırlanmış aday ifadeyi görür. Öğretici modelin konuşması aktarılmaz. Uzun işlerde her parçayı ayrı bir kabul testiyle doğrula. Kesintisiz gece çalışması veya hatasız üretim garantisi yoktur.

### MODAI 6.2.0 · Geliştirici pilotu

Neural Memory Engine artık proje kararını belirli bir Git sürümü, Python fonksiyonu ve pytest testi ile ilişkilendiriyor. [Yukarıdaki örneği](RELEASES.md#try-a-tested-decision) temiz bir MODAI kopyasında deneyebilirsin. `--verify-decision` güvenilen projenin kodunu ayrı Git kopyasında kendi kullanıcı izinlerinle çalıştırır. Testin geçmesi ve ilgili fonksiyonu çağırması gerekir. `--decision-status releaseOrder` herhangi bir test çalıştırmadan kanıtı gösterir.

- **verified** durumunda seçilen test ve izlenen dosyalar kaydedilen kanıtla uyumludur.
- **stale**, **failed** veya **blocked** durumunda karar otomatik geri çağrılmaz. Dosyaları inceleyip aynı testi yeniden doğrula.
- **unverified** henüz sınanmamış yerel nottur. Bulutla paylaşılamaz.

Yerel Auto Mode geçmiş proje bilgisini varsayılan olarak kullanır. Aynı görevin yeni denemesinde `--no-project-memory` ile eski not ve oturum ipuçlarını dışarıda bırakabilirsin. Devam kaydı ve testler korunur. Bulut yazarı için yalnızca paylaşmak istediğin doğrulanmış metnin sürümünü `--share-decision releaseOrder@1` biçiminde belirt. Normal bulut yazarı API yapılandırması ister. Deneylerde kullanılan abonelik istemcileri ayrı bir ölçüm düzenine aittir.

Gece boyunca her görevin tamamlanması, kusursuz kod üretimi ve milyar token ölçeğinde doğru hatırlama bu pilotta kanıtlanmadı. [Deney raporunda](experiments/decision-pilot.md) başarılar ve kesintiler birlikte yer alıyor.

### Studio 6.1 ve Neural Memory Engine

`modai demo --auto-model` yüklü bir yerel modelle ayrı bir Git projesinde küçük bir onarım dener. Modelle başlattığın örnek proje `~/.modai/demos/` altında saklanır. Terminal kapandıysa veya Mac yeniden başladıysa `modai demo --list-runs` ile kayıtlı demoları listele. Önceki sürecin durduğunu ve klasöre hâlâ güvendiğini doğruladıktan sonra ekranda gösterilen devam komutunu kullan. `modai --memory-trace "cart"` aynı proje ve gizlilik profilindeki oturum kayıtlarını tarar. Sürüm eşleşmelerini, kaynağı ve elenen kayıt sayılarını gösterir. `modai --memory` ise açıkça kaydettiğin proje notlarını gösterir. Arşiv disktedir. Modelin bağlam sınırı korunur.

[Telefonla takip ve yönlendirme videosu](https://wearetheartmakers.github.io/modAI-local/tr.html#mobile) İngilizce anlatım ve Türkçe altyazı içerir. Örnek oturumdaki QR kodu eşleştirme yapmaz.

```bash
modai studio
modai studio --studio-run --trust-project-commands --studio-apply
```

İkinci komutu yalnızca test komutlarına güvendiğin projede kullan. Mac’te **Workspace → Find models** ile yerel model seç. Proje kararını kaydet, görev ekle ve sıradaki işi kontrol ettikten sonra başlat. Onaylanan tek iş 4.096 bağlamda ve yalıtılmış Git kopyasında yürütülür. **Apply reviewed patch** yalnızca doğrulanmış, görüntülediğin yama ile temiz ve aynı commit’teki çalışma ağacında kullanılabilir. İşlem commit atmaz.

Telefon için aynı güvenilir ağda Mac’in yerel IP adresine ait ve telefonda güvenilen TLS sertifikasını hazırla. Sertifikayı `~/.modai/studio/cert.pem`, özel anahtarı `~/.modai/studio/key.pem` konumunda tutabilir veya dosyaları parametre olarak verebilirsin.

```bash
modai remote
modai remote --studio-tasks --device-minutes 30
```

İlk komutla oturumu takip edebilir, duraklatabilir ve sürdürebilirsin. İkinci komut görev iletimine izin verir. QR’ı iki dakika içinde tara. Mac’teki özel bağlantıyı aç, iki cihazdaki altı haneyi karşılaştır ve eşleşiyorsa onayla. **Revoke** erişimi iptal eder. Kaynak kodunu telefonda görmek için ayrı olarak `--studio-diff` ekle. Şifreleme uyarısı alırsan dur. Genel internete port açma.

Yerel Auto Mode üretim sırasında takas hızını, kalan belleği, sistem yükünü, sıcaklığı ve geçen süreyi takip eder. Durdurulan isteğin yarım düzenlemesi uygulanmaz. Mevcut oturumu ve önceki düzenlemeleri kontrol ettikten sonra devam et. MODAI 6.0, [MIT lisansıyla](../LICENSE) dağıtılır.

Proje klasöründe `modai studio` ile bir oturum seç. Taranan test sayısını, temiz doğrulamanın süredeki payını ve yama eşleşmesini incele. **Preview Markdown report** ile raporu gözden geçir, **Save report** ile kaydet. Aynı özeti terminalde `modai --studio-report RUN_ID` ile alabilirsin. Komut, kayıtlı kanıtları okur. Testleri veya modeli yeniden çalıştırmaz. `modai studio --studio-diff` doğrulanmış yamanın değişen bölümlerini önce ve sonra gösterir. Kaynak görünümü varsayılan olarak kapalıdır.

Telefon desteği için Mac açık ve aynı güvenilir yerel ağda olmalı. TLS ve kişisel bağlantı gerekir. `--studio-tasks` izniyle sıraya yeni iş ekleyebilir veya duraklatılmış, çevrimdışı ve yalıtılmış yerel Auto Mode oturumuna talimat gönderebilirsin. İşleri başlatma yetkisi Mac’te kalır. `modai demo --model lmstudio:google/gemma-4-e2b` ayrı bir Git örneğinde indirim hatasını dener. `modai --check-logins` yerel istemcilerin oturum durumunu kontrol eder. [Kapsam ve sınırlamalar](STUDIO_6.md)

### 5.10.0 ile dosyalar arası proje belleği

`calc.py`, `fields.py` üzerinden `settings.py` içindeki bir değeri kullanıyorsa yalnızca ayar dosyasındaki değişiklik bile doğru çözümü değiştirebilir. Yerel Auto Mode ve `--repair-search` artık doğrudan ve dolaylı Python bağımlılıklarını karşılaştırıyor. Öncelik kararı için ek bir model çağrısı gerekmiyor.

Güvendiğin temiz bir Git deposunda `modai --repair-search --trust-project-commands --allow-write --search-budget 8` komutunu kullanabilirsin. `solution_memory.reason` veya `modai --inspect-run RUN_ID` içindeki `repair_memory.conditions` alanında `dependency_changed` görürsen MODAI uygun bir bağımlılık kaydı bulamamıştır. Normal arama devam eder. `MODAI_REPAIR_LEARNING=0` bu sıralamayı kapatır.

Kök dizindeki ve `src/` altındaki statik Python içe aktarmaları izlenir. Çalışma anında seçilen modüller, haricî paket sürümleri ve ortam değişkenleri kapsam dışındadır. [Deney sonuçları ve sınırlar](experiments/dependency-memory-5100.md) · [MODAI'yi destekle](https://github.com/sponsors/WeAreTheArtMakers)

### 5.9.0 ile çözümün geçerli olduğu koşulları hatırlama

Aynı satır, önceki bir işlem değiştiğinde farklı bir düzeltme gerektirebilir. Yerel Auto Mode ve `--repair-search` artık fonksiyonun yapısını, ait olduğu sınıfı, Python dosyasını ve korunan testleri birlikte değerlendiriyor. Boş satırlar veya açıklama satırları değişebilir. Sonuç her seferinde yeniden sınanır.

`modai --inspect-run RUN_ID` çıktısında `repair_memory.conditions` alanı her konumu ayrı gösterir. Test güdümlü aramada `solution_memory.reason` alanına bakabilirsin.

- `exact` güncel kod yapısının ve korunan testlerin eşleştiğini gösterir.
- `transfer` aynı fonksiyon ve test koşullarında çözümün en az iki farklı dosya sürümünde işe yaradığını gösterir.
- `routine_changed` veya `insufficient_contexts` durumunda normal arama devam eder.
- `contradicted` veya `conflicting_solutions` durumunda çelişen kanıt nedeniyle öneri verilmez.

Test güdümlü aramada son deneme de olsa doğrulanmış bir ret önceki öneriyi geri çektirebilir. Zaman aşımı ret sayılmaz. Yerel Auto Mode’da tek bir düzenlemeyi izleyen aynı hata aynı testte ve satırda yeniden oluşursa öneri geri çekilir. Önceki kayıtların güvenilirliği yeniden doğrulanamıyorsa bunlara öncelik verilmez. [Karşılaştırma, testler ve model ölçümleri](experiments/repair-context-590.md).

### 5.8.0 ile başarılı onarımlardan öğrenen çözüm seçimi

Aynı Python hatası geri geldiğinde MODAI daha önce doğrulanmış yaklaşımı önerebilir. Düzenlemeyi güncel dosyadan oluşturur. Önce güvendiğin temiz Git projesinin test komutlarını incele. Hatanın yerini bilmiyorsan yerel modelle şu akışı kullan.

```bash
modai --auto-mode --local-first --no-internet --allow-write \
  --trust-project-commands --model lmstudio:google/gemma-4-e2b \
  --num-ctx 4096 "Projede birden fazla hata bul, yeniden üret ve testleri değiştirmeden düzelt"
modai --list-runs
modai --inspect-run RUN_ID
```

`RUN_ID` yerine oturum kimliğini yaz. `repair_memory.selection` öneriyi, `adopted` modelin tercihini gösterir. Model başka bir geçerli seçeneği kullanabilir veya düzenleme yapmaktan vazgeçebilir. Yamayı uygulamadan önce `delivery.verdict` değerini ve değişiklikleri incele.

Elinde zaten başarısız bir pytest testi varsa model yüklemeden küçük değişiklikleri deneyebilirsin.

```bash
modai --repair-search --search-budget 6 --allow-write --trust-project-commands
```

Aynı kaynak satırı başka bir konuma taşınsa bile doğrulanmış aday ilk sıraya gelebilir. `solution_memory.prioritized` bunu, `learned` yeni bir başarı kaydını gösterir. Öğrenmek için tek düzenlemenin bütün hataları gidermesi ve temiz tekrarda da geçmesi gerekir. Eşitlikte, yetersiz kanıtta veya korunan testler değiştiğinde eski tercihe öncelik verilmez.

Yeni tablolarda veritabanı başına en çok 512 kayıt tutulur. 90 günü aşan kanıtlar sıralamaya girmez. `MODAI_REPAIR_LEARNING=0` bu özelliği kapatır. Başarısız deneme belleği ve test sıralaması ayrı çalışır. [Ölçümler, model denemeleri ve sınırlar](experiments/solution-selection-580.md).

### 5.7.0 ile geçmiş hatalardan öğrenen test sırası

MODAI, hangi Python fonksiyonundaki değişikliğin hangi testi bozduğunu proje bazında hatırlar. Görev daha sonra başarıyla tamamlansa bile ara denemelerden öğrenebilir. Aynı sınıf ve fonksiyon yeniden değiştiğinde ilgili testi öne alır. Hatalı aday erken elenir. Başarılı bir adayın temiz tesliminde test paketi eksiksiz çalışır.

```bash
modai --auto-mode --local-first --no-internet --allow-write \
  --trust-project-commands "Hatayı yeniden üret, düzelt ve testleri çalıştır"
modai --list-runs
modai --inspect-run RUN_ID
```

Komutları yalnızca incelediğin ve güvendiğin temiz Git projesinde çalıştır. `RUN_ID` yerine kayıt numarasını yaz. `pytest_impact` içindeki `details.change_history` bölümünde seçilen testi, farklı hatalı sürüm sayısını ve puanı görebilirsin.

Aynı yamanın tekrarı puanı artırmaz. Her kaydın ağırlığı yedi günde yarıya iner. 30 günü aşan kayıtlar ve değişen testler dikkate alınmaz. En fazla 256 ilişki yerelde tutulur. Bu özelliği kapatmak için komutun başına `MODAI_TEST_LEARNING=0` ekle. [Deney sonuçları ve kapsam](experiments/change-history-570.md).

### 5.6.0 ile bağımsız süreçlerde teslim doğrulaması

[Türkçe altyazılı rehber](https://wearetheartmakers.github.io/modAI-local/tr.html#video) İngilizce sesle açılır. Kurulum, yerel model, Auto Mode, Studio, doğrulama, kesilen görev, bulut incelemesi ve yamanın uygulanması sekiz bölümde gösterilir.

Güvendiğin projenin test komutlarını incele. Temiz Git klasöründe, test dosyaları birbirinden bağımsızsa şu komutu kullan.

```bash
MODAI_DELIVERY_WORKERS=adaptive modai --auto-mode --local-first --allow-write \
  --trust-project-commands --no-internet "Hatayı yeniden üret, düzelt ve testleri çalıştır"
```

MODAI kendi deposunda uyarlamalı seçimi açar. Uygun projelerde her süreç aynı yamayı ayrı Git kopyasında sınar. Önceki test süreleri yalnızca çalışma sırasını belirler. Eksik, çift veya tutarsız test kayıtları teslimi durdurur. Testler aynı veritabanını, portu veya dosyalar arası ortak durumu kullanıyorsa `MODAI_DELIVERY_WORKERS=1` seç.

M1 Pro’da aynı yama ve üç süreçle 810 testin temiz doğrulaması 279,72 saniyeden 233,25 saniyeye indi. [Ölçümler ve sınırlamalar](experiments/distribution-560.md).

### 5.5.0 ile kaldığın yerden devam et

M1 Pro ve 16 GiB bellekte, Gemma 4 E2B ile teslim aşamasını kontrollü kestik. Oturum sürdürülünce 810 test 5.4.0 hedef deposunda geçti. Yama değişmedi, sayaç 353 tokenda kaldı. Kurtarma 499,29 saniye sürdü.

Güvendiğin temiz bir Git deposunda başla. `--trust-project-commands` proje komutlarını çalıştırma izni verir. Önce bu komutları gözden geçir. MODAI izole bir kopyada çalışır ve başarılı teslimden sonra incelenebilir bir yama üretir.

```bash
modai --overnight --resume-automatically --max-hours 12 \
  --local-first --model lmstudio:google/gemma-4-e2b --num-ctx 4096 \
  --allow-write --trust-project-commands --no-internet \
  "Projeyi incele, bir hatayı yeniden üret, düzelt ve testleri çalıştır"
```

- **Görevi izle.** Aynı klasördeki ikinci terminalde `modai studio` yaz, yalnızca kendi bilgisayarında açılan özel bağlantıyı kullan. Görev adımlarını, testleri, model kullanımını, son bellek örneğini ve değişen yolları gör. Duraklatma sonraki tur sınırında devreye girer. Süre sayacı işlemeye devam eder.
- **Oturumu sürdür.** `modai --list-runs` ile oturum kimliğini bul. Model çalışırken kapanmış bir göreve aynı izinlerle `modai --overnight --resume-automatically --local-first --no-internet --allow-write --trust-project-commands --resume RUN_ID` yazarak dön. Otomatik bekleme geçici servis sorunlarıyla sınırlıdır. Kapanan bir süreç yeniden başlatılmalıdır. 12 saat bir üst sınırdır.
- **Teslimi kurtar.** Doğrulama kesildiyse veya pytest zaman aşımına uğradıysa `modai --recover-delivery RUN_ID --trust-project-commands` kullan. Kayıtlı yama, temel commit ve gizlilik kapsamı kontrol edilir. Temiz kopyada tam testler baştan çalışır. Model yeniden çağrılmaz. Başarısız testler başarılı sayılmaz.
- **Küçük bağlamı koru.** 4.096 token bağlamda bellek özeti en çok 2.048 bayt kullanır. İlgili kararlar, geçmiş hatalar ve doğrulanmış örnekler seçilir. Kaynak ve test kaydı eşleşen eski hatalar erken kontrol edilir. [Deney raporunda](experiments/continuity-550.md) bir milyon tokenlık arşiv ölçümü ve iki yerel modelin sonuçları var.

**Yerel yazıcıya bulut desteği** için `/cloud setup` ile sağlayıcı ve modeli ayarla. API anahtarını sağlayıcının ortam değişkeninde tut. Güncel birim fiyatları `MODAI_CLOUD_INPUT_USD_PER_MILLION` ve `MODAI_CLOUD_OUTPUT_USD_PER_MILLION` olarak tanımla. `guarded` profilinde, paylaşma yetkin olan projelerde kullan.

```bash
modai --intelligent --local-first --allow-write --trust-project-commands \
  --internet --allow-cloud --cloud-budget-usd 2 --cloud-review \
  "Fatura hesabındaki hatayı düzelt ve testleri doğrula"
```

Tekrarlanan uygun bir hatada yerel yazıcı en fazla bir kez görüş isteyebilir. `--cloud-review` seçilirse teslim öncesi aynı yama için bağımsız onay gerekir. Buluta yalnızca görevden en çok 420 karakter, seçili kontrol adları ve en çok altı dosyadan toplam 3.200 baytlık fark gönderilir. Büyük yamalar ya da eksik görev açıklamaları onaylanmaz. Ücret tahmini sağlayıcının faturasıyla farklılık gösterebilir. Kullanım belirsizse yeni danışma yapılmaz. Bulutun doğrudan kod yazması için ayrı `--cloud-coder` seçeneği kullanılabilir.

Terminalde proje dizinine geçip `modai` yaz. [Yerel kalibrasyon](#yerel-modeli-ölç-ve-otomatik-seç) veya [belge araştırması](#kodlamadan-önce-güncel-belge-araştırması) ile başlayabilirsin.

### macOS için hızlı kurulum

Paket imzasızdır. Uyarı alırsan resmî sürümü ve SHA-256 değerini kontrol et. [Apple’ın açıklamasını](https://support.apple.com/tr-tr/102445) incele. İhtiyaç duyarsan [Sentinel](https://github.com/alienator88/Sentinel) bağımsız bir yardımcı araçtır. Yayıncıyı doğrulamaz. Sistem korumalarını açık tut.

[Mac paketini indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/modai-macos.zip) · [Sürümler ve SHA-256 özetleri](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest)

ZIP dosyasını açıp **Install MODAI.command** dosyasını çalıştır. Terminal üzerinden de kurabilirsin. Bu komut yayımlanan betiği çalıştırır. İstersen önce `install.sh` dosyasını indirip incele.

```bash
curl -fsSL https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/install.sh | /bin/bash
```

Yeni bir Terminal penceresi aç, projenin klasörüne gir ve `modai` yaz. Aynı pencerede devam etmek için önce `export PATH="$HOME/.local/bin:$PATH"` çalıştır. Yazılı komut ekranı için `modai --shell` kullan.

Menülerde ok tuşlarıyla gezin. Enter açar, Esc bir üst seviyeye döner; ayar listesinde Esc kaydedilmemiş taslağı iptal eder. Sayısal ayarlarda hazır değerler listelenir, yazmak isteğe bağlıdır. Komut ekranında `/` yazınca eşleşen komutlar görünür: ↑ ↓ seçer, Tab tamamlar, Esc satırı temizler veya menüye döner. Genel bir soru dosyalara erişmeden yerel modelle yanıtlanır. Proje hakkındaki soru salt okunur yanıtlanır ve dayandığı dosyalar gösterilir. Yalnızca açık bir değişiklik isteği ("oluştur", "düzelt", "güncelle" …) yazma izinli kod oturumu başlatır. LM Studio sunucusu kapalıysa MODAI, görev kaydı oluşturmadan önce sunucuyu 127.0.0.1 üzerinde başlatmayı önerir.

Kod oturumunu yalnızca yapılacak bir iş söyleyen istek başlatır: düzelt, oluştur veya ekle gibi bir değişiklik fiili ya da landing page gibi yapılacak bir şey. Geri kalan her şey, yazım hatalı selamlar dahil, dosyalara dokunmadan yanıtlanır. Sen kimsin, seni kim yarattı veya seni nasıl kullanırım gibi MODAI'nin kendisiyle ilgili sorulara MODAI anında yanıt verir. Bu yanıt kullanılan modeli, klasörü ve internet durumunu gösterir, kullanım yollarını listeler ve modele tahmin yaptırmaz. İsteğiniz soru gibi okunuyorsa `/görev GÖREV` onu görev olarak çalıştırır. Çalışan bir görevi Ctrl+C durdurur; makbuz yine de değişen dosyaları listeler ve `/geri-al` onları geri alır.

Bir yanıt sohbeti bitirmez. Yeni görev ekranına yazılan istek aynı ekranda bir sohbet açar; yazmaya devam edin, Esc menüye döner. Yerel model son soruları ve yanıtları bağlam penceresine sığacak kadar görür; böylece "neden?" konusunu kaybetmez. Canlı bir yanıttan sonra gelen kısa takip sorusu tam bir soruya çevrilir ve bu çeviri ekranda gösterilir: hava durumundan sonra "peki Ankara?", "ya yarın?" veya "şemsiye almalı mıyım?" yeni yer ya da gün için tahmini yeniden alır; kurdan sonra "peki euro?" veya "ya 250?" diğer para birimini korur. Kaynağa yalnızca yer, gün veya para birimi gider, cümlenin geri kalanı gitmez. `/unut` sohbeti temizler. `/boşalt [MODEL]` LM Studio veya Ollama modellerini bellekten çıkarır ve boşalan belleği gösterir. `/model` bir seçici açar; başka bir model hâlâ bellekteyse MODAI önce onu çıkarmayı önerir. Sohbet modelde değil MODAI'de tutulur; bu yüzden sonraki model sohbeti sürdürür ve MODAI kaç sorunun aktarıldığını söyler. Seçili model bellekte değil de başka bir model yüklüyse MODAI ikisini birden yüklemek yerine diğerini çıkarıp sizin seçtiğinizle devam etmeyi önerir.

Bir yanıtın nereden geldiğini sorarsan MODAI modele sormadan kendi kaydından yanıtlar. Kaynak MODAI'nin kendi bilgileri, bu bilgisayarın saati, Open-Meteo ya da Frankfurter, gösterilen web kaynakları veya modelin okuduğu dosyalar olabilir. Yerel modele giden her istek `num_ctx` ile LM Studio'nun modeli yüklediği bağlamın küçüğüne sığdırılır. Önce eski turlar, sonra dosya alıntıları kısaltılır. Motor yine de reddederse mesaj iki token sayısını da gösterir ve MODAI bildirilen pencereyle bir kez yeniden dener. Uzunluk sınırında kesilen yanıt ekranda kalır, `devam` yazınca gerisi gelir. MODAI bir yanıttan sonra o tür sorular için açıkça daha uygun, kurulu bir modelin adını verebilir. Öneri modelin boyutunu, kullanılabilir belleği ve geçiş için `/model` komutunu gösterir; MODAI modeli kendiliğinden yüklemez. `/hatırla aç` bu klasörün sohbetini oturumlar arasında, gizli bilgiler maskelenerek, yalnızca senin okuyabildiğin bir dosyada saklar. `/hatırla kapat` bu dosyayı siler.

`/selftest` (veya `modai --selftest`) MODAI'yi, ona güvenmeden önce bu bilgisayarda seçili modelle sınar. Geçici bir klasörde çalışır ve hiçbir proje dosyasına dokunmaz. Sınanan adımlar şunlardır: modelsiz kimlik sorusu, içerik silme koruması, genel soru, proje sorusu, dosya görevi, `/geri-al` ve internet açıksa güncel bilgi. Karne her adımın süresini verir ve başarısız adımlar için ne yapılacağını söyler. Modelin araç çağrısını Markdown olarak yazıp şemayla bir kez daha sorulması gerekip gerekmediğini de gösterir. Bu yeniden deneme artık tek seferlik `modai "GÖREV"` dahil her kipte açıktır; `--no-recover-tools` kapatır. "Bunu" veya "onu" özetleme, çevirme ya da yeniden yazma istekleri dosyalara değil önceki yanıta uygulanır. Bir görevin kontrolleri başarısız olursa MODAI statik site, tarayıcı ve Python kalitesi kontrollerini klasörün görevden önceki hâlinde yeniden çalıştırır. Zaten var olan bir başarısızlık raporlanır ve olduğu gibi bırakılır; modele "onarması" için verilmez. Görevin yarattığı başarısızlık teslimi engellemeye devam eder. Onarım görevleri, başarısız testler, istenen dosyanın eksik olması ve çalıştırılamayan kontroller hiçbir zaman eski hata sayılmaz. Tek bir dosyayı ve içeriğini birebir veren bir görev ("hello.txt oluştur ve içine şu satırı yaz: …") MODAI dosyayı denetlediği anda biter. Böyle bir görev yalnızca o dosyaya yazabilir ve dosya o metni içerene kadar tamamlanmış sayılmaz. Yazma koruması her yazmayı dosyanın görevden önceki hâliyle karşılaştırır; art arda iki yazma onu adım adım silemez. Bir sayfada okuyucunun gördüğü kelimelere bakar. Aynı boyutta ama başka bir konudan söz eden sayfa ya da yerini bir yer tutucuya bırakmış bir menü reddedilir; ret mesajı düşen kelimeleri sayar. Korumayı yalnızca açıkça "baştan yaz" ya da "sıfırdan" demek kaldırır. Bir düzenlemenin eski metni dosyada yoksa hata, modelin kopyalayabilmesi için en yakın gerçek satırları numaralarıyla gösterir. Bir web sitesi görevi sayfaya da ulaşmalıdır. Görevin adını verdiği sayfa ("index.html'e bir düğme ekle") değişmiş olmalı, yeni bir betik ya da stil dosyası da bir sayfadan yüklenmelidir. Aksi hâlde iş bitmiş sayılmaz; MODAI modele hangi etiketi nereye ekleyeceğini söyler. Görev yalnızca bir şey eklemeyi istiyorsa, sayfanın görevden önceki metni yerinde kalmalıdır. Görevin bir düğme ya da anahtar için eklediği düğmeyi de bir betik karşılamalıdır. Model, görevin değiştirmesini istediği dosyaların güncel metnini (her biri 12 KB'a kadar) baştan alır; böylece gerçekte orada olanı düzenler. Bir sayfanın </html> etiketinden sonrasına ekleme reddedilir. Eski metni dosyadan yalnızca boşluklarla ayrılan bir düzenleme ("<body>" yerine "<body >") tek bir eşleşme varsa uygulanır. Bir sayfa telefonda ya da tablette sarmayan bir flex satırı yüzünden taşarsa, tarayıcı kontrolü o satırı ve öğe sayısını söyler. Onarım isteği, satırı nowrap yapan her CSS kuralını (@media içindekiler dahil) dosya ve satır numarasıyla listeler. Dolgu ve kenarlık tam genişlikteki bir kutuyu kapsayıcısından genişletiyorsa (box-sizing: content-box), kontrol bunu söyler ve box-sizing: border-box ister. Görev tek bir dosya adı veriyorsa ve model yolu olmayan bir düzenleme gönderirse, düzenleme o dosyaya uygulanır; yine de dosyanın metniyle eşleşmesi gerekir. Gerçek bir düzenlemenin yanındaki boş düzenleme nesnesi, tüm çağrıyı geçersiz saymak yerine atlanır. Aynı görevde daha önce silinmiş bir metni hedefleyen düzenleme, bunu söyleyen ve dosyanın şimdi nasıl bittiğini gösteren bir hata alır.

`/model claude` (veya `/model claude:opus`) Claude'u Claude Code oturumunla (claude.ai aboneliğinle) sohbete getirir; API anahtarı gerekmez. MODAI önce sorar ve bilgisayardan nelerin çıkacağını söyler: soruların, görev, MODAI'nin okuduğu dosyalar ve araç çıktıları Anthropic'e gider. Claude yalnızca yanıt verir; araçları, kontrolleri, makbuzları ve `/geri-al`'ı MODAI çalıştırmaya devam eder. Claude Code CLI düz bir model olarak çalışır: kendi araçları, ayarları, MCP sunucuları ve oturum geçmişi kapalıdır. Her istek `/ağ` listesinde api.anthropic.com olarak görünür. Yerel model seçili kalır; `/model MODEL` ile geri dönülür. Web sitesi görevleri ("tek sayfalık web sitesi", "web sayfası", herhangi bir `*.html`) artık açılış sayfası ve ön yüz tasarım becerilerini yükler. Bir bulut modelinin metinle sardığı ya da XML olarak yazdığı araç çağrısı asla çalıştırılmaz; MODAI düz JSON çağrıyı bir kez yeniden ister. Tarayıcı kontrolü bir karanlık mod veya tema düğmesine, bir ziyaretçi gibi bir kez tıklar ve görünür hiçbir şey değişmezse başarısız sayar. Bulut görevlerinin bağlam bütçesi bulut modelinin penceresine göre ayarlanır (Claude için 160.000 token); yerel modelin o an yüklendiği pencere bunu hiçbir zaman sınırlamaz. Değişmemiş aynı dosya üçüncü kez okunursa, "öncekini kullan" hatırlatması yerine tam metin yeniden verilir. MODAI'nin bu bilgisayarı yormamak için koyduğu sınırlar (bağlam penceresi, sınırlı yazma parçaları, bellek ve ısı korumaları) yalnızca yerel modellerde geçerlidir; bir bulut modeli tek seferde 60.000 karaktere kadar yazabilir. Bulut token bütçesi API anahtarlarındaki harcamayı korur, Claude Code aboneliğine uygulanmaz. Claude seçiliyken görsel tasarım incelemesini de Claude yapar: mobil ve masaüstü ekran görüntüleri isteğin içinde gider (dosya aracı açılmaz). Claude'un kararı, yerel görüntü modelininki gibi teslimi durdurabilir. Yerel modele, tek seferde yalnızca yanıt sınırına sığacak kadar yazabileceği söylenir (yanıt tokenı başına yaklaşık 2,5 karakter, 4.000 ile 16.000 karakter arası); daha büyük dosyalar append ile devam eder. İçeriği yalnızca "içerik sonra eklenecek" notundan oluşan bir sayfa bölümü ("<!-- Bread items will be added here -->") onu dolduran bir betik yoksa kontrolden geçemez.

**Web siteleri için tasarım zekâsı.** Claude seçiliyken bir web sitesi oluşturma veya yeniden tasarlama isteği ("fırınım için bir web sitesi yap") bir sanat yönetimiyle başlar. MODAI, Claude'a güncel, tarihli ve kaynaklı trend dosyasını (`resources/skills/landing-page-design/references/trends.md`) verir. Claude birbirinden belirgin biçimde farklı üç yön önerir: palet, başlık ve metin yazı tipi, yerleşim imzası ve işe özgü tek bir unutulmaz an. Sen menüden birini seçersin. Sayfayı yazan bu yönü izler, bütün renk, yazı tipi, boşluk ve köşe değerlerini `:root` tokenlarına koyar ve `DESIGN.md` yazar. Ardından Claude mobil ve masaüstü ekran görüntülerini bir ödül jürisi gibi inceler. Hazır şablon gibi görünen bir sayfa, CSS düzeyinde somut değişikliklerle bir cila turu alır; ondan sonra 7 ve üzeri puan alan sayfa teslim edilir, kalan notlar görünür kalır. Sonraki düzenlemeler, Claude da yapsa küçük bir yerel model de yapsa, önce `DESIGN.md`'yi okur. `DESIGN.md` dışında renk veya yazı tipi ekleyemez (`design_system` kontrolü). `/design` hangi trend dosyasının kullanıldığını gösterir; `/design trends` onu güncel kaynaklardan, URL'leriyle birlikte `~/.modai/design/trends.md` dosyasına yeniden yazar. Bulut görevi en fazla sekiz onarım turu ve dört jüri incelemesi alır; yerel görev bu bilgisayarı yormamak için üç ve iki turda kalır. Sayfalar kaba yer tutucular gösteremez ("Placeholder:" etiketleri, "00" sayılar, "00:00" saatler). Örnek metin bitmiş gibi okunmalıdır; bilinmeyen bilgiler ya hiç yazılmaz ya da küçük bir "Sample content" notunda bir kez belirtilir. Jüri kusurları (kesilme, üst üste binme, düşük kontrast) zevke dayalı yükseltme önerilerinden ayrı listeler. Kusurlar her zaman teslimi durdurur; öneriler en fazla iki cila turu kazandırır, ardından sayfa notlarla birlikte teslim edilir. Yanıtında yalnızca kod basan bir değişiklik görevine MODAI'nin basılan kodu dosyaya kopyalamadığı söylenir ve dosyayı düzenlemesi bir kez daha istenir. Böyle bir görev ("index.html'e … ekle") hiçbir dosya değişmeden hiçbir zaman "completed" olmaz. Bir sayfaya "… ekle" görevinde MODAI modele sayfayı ve önüne ekleme yapacağı tek ve kesin bir çapa satırını (`</main>`, bir footer ya da `</body>`) gösterir. Böylece küçük bir model sayfayı yeniden basmak yerine yalnızca yeni kısmı yazar. Yer tutucu kontrolleri yalnızca o görevin eklediği metni sayar; yerel bir düzenleme sayfada zaten olan metin yüzünden suçlanmaz. Dosyada zaten bulunan bir ekleme "önceki bir düzenleme bunu ekledi" uyarısıyla reddedilir; böylece bir model aynı bölümü tekrar tekrar ekleyemez. İş yapılmış ve denetlenmişken modelin kapanış notu bunu yapılacak bir plan gibi anlatıyorsa, MODAI onun yerine değişen dosyaları ve geçen kontrolleri gösteren kendi özetini yazar.

Sanat yönetiminden önce MODAI üç kısa soru sorar: ne satıyorsun, nasıl hissettirmeli, nerede ve ne zaman. Enter soruyu atlar. Cevaplar yönlere ve sayfaya bilgi olarak girer; örnek metin yalnızca boş bıraktıkların için gerekir. Tasarım kararı daha güçlü modele verilir: `/model claude` ile sanat yönlerini Opus önerir ve tasarım jürisine Opus başkanlık eder; kodu oturumun modeli (varsayılan Sonnet) yazar. Opus erişilemezse oturumun modeli devralır. "… ekle" görevinde tarif artık sayfanın kendi bölüm iskeletini (bölüm etiketi ve başlık sınıfları) kopyalanmak üzere gösterir ve var olan "Sample content" notunun tekrarlanmamasını söyler. DESIGN.md'si olan bir sayfa görsel bir referans tutar: bütün kontrollerden geçen her görevden sonra MODAI sayfadaki öğelerin hesaplanmış stillerini (yazı tipi, boyut, ağırlık, renk, arka plan, köşe) `.modai/design/baseline.json` dosyasına kaydeder. Sonraki düzenleme öğe ekleyebilir, ama var olanların görünüşünü değiştiremez; bu `style_drift` kontrolüdür. Yeni bir görünüm isteyen görevler ("yeniden tasarla", "renkleri değiştir") bu kontrolden muaftır. Jüri yalnızca ziyaretçinin bozuk diyeceği şeyleri kusur sayar (kesilme, üst üste binme, okunmayan kontrast, yatay kaydırma); boşluk, denge ve ritim önerilere girer. Jürinin inceleme sınırı dolduğunda, belirleyici kontrollerinin hepsi geçen bulut yapımı bir sayfa, jürinin son notlarıyla birlikte teslim edilir. LM Studio bir modeli ilk istekte kendi varsayılan bağlamıyla, çoğu zaman 8.192 tokenla yükler. MODAI bir model için diğerini bellekten çıkardığında yenisini oturumun bağlam boyutuyla (`context_size`) kendisi yükler; bunun için model ve bağlam belleğe sığmalıdır. 4 GB'tan az pay kalıyorsa 16.384 token kullanır. 2 GB'tan az pay varsa ya da bellek ölçülemiyorsa LM Studio'nun varsayılanı geçerli kalır. Küçük modeller bazen düzenlemeye satır numaralarını ("47: ") da kopyalar ya da satır sonlarını ters bölü n olarak yazar. Böyle bir düzenleme hiçbir yere uymazsa MODAI ikisini de temizleyip uygular. Bunu yalnızca gösterilen satır numaraları doğruysa ve metin dosyada tam bir kez geçiyorsa yapar.

**Tasarlanmış site, yerel model sürdürürken de dürüst kalır.**

- MODAI görüşme cevaplarını siteyle birlikte `.modai/design/facts.json` dosyasında saklar. Sonraki her düzenleme bu cevapları alır.
- Adını vermeden bir şey isteyen değişiklik görevine ("üç mevsimlik ürün ekle") önce tek bir soru sorulur: hangileri, fiyatlarıyla? Enter fiyatsız örnek ürünler yazdırır, Esc vazgeçer.
- MODAI'nin tasarladığı bir sitede, görevin eklediği ama sahibin hiç vermediği fiyat, saat veya telefon numarası sayfayı geçirmez. Bunları bir "Sample content" notuyla işaretlemek yeterlidir.
- Yeni bölüm başlığı sayfanın kalıbına uymalıdır: bütün başlıkların paylaştığı sınıfa ve hepsinin kullandığı vurguya, örneğin `<em>` içindeki tek bir kelimeye. Model bu kalıbı yazmadan önce öğrenir.
- `DESIGN.md` artık her bileşenin kopyalanabilir HTML'ini de içerir.
- Bir "ekle" görevi, ancak eklenen kısım görevin verdiği sahip bilgilerini gösteriyorsa bitmiş sayılır. Boşluklar dışında değişmeyen bir sayfa geçmez. Tek başına yazılan yeni bir bölüme kullanılacak edit çağrısı gösterilir; aynı bölüm yeniden gönderilirse kendi kimlikleriyle `</main>`'in önüne eklenir.

**Tasarımı seçmek ve denetlemek.** Üç sanat yönü tarayıcıda tek bir önizleme sayfası olarak da açılır (`.modai/design/directions.html`). Her yön, kendi paleti ve yazı tipleriyle küçük bir giriş bölümü olarak görünür. Trend kaynağı 30 günden eskiyse MODAI önce yenilemeyi önerir.

Tarayıcı kontrolü, ziyaretçinin okuyamayacağı metni görüntü modeli olmadan bulur:

- taşmayı gizleyen bir kutunun kestiği metin;
- üst üste binen metin blokları.

Kayan yazılar, kaydırmalı galeriler, çevrilen kartlar ve konumlandırılmış çıkartmalar kapsam dışıdır. Yerel modelin görsel kontrolü budur. Yaklaşık 6 GB'lık ikinci bir yerel görüntü modeli, 16 GB'lık bir Mac'te yazar modelin yanına sığmaz.

**Daha düşük bulut maliyeti.** Bulut isteği, son üç model turundan önce yazılan dosyaların tam metnini artık yeniden göndermez. Dosyalar diskte durur, oturum kaydı her şeyi saklar. Tasarım jürisinin yalnızca ilk incelemesi Opus'la yapılır. Ekran görüntülerini değiştirmeyen ya da turlarını bitiren bir cila turu, kontroller yeniden çalıştırıldıktan sonra jürinin notlarıyla teslim edilir. Claude aboneliğinin kullanım hakkı dolduğunda MODAI bunu açıkça söyler ve isteği boşuna yeniden denemez. Claude bir yanıtta birkaç tam araç çağrısı gönderirse çağrılar sırayla çalışır. O aşamada izin verilmeyen bir araç çağrılırsa izinli araçlar söylenir; diğer bozuk çağrılara en çok iki düzeltme fırsatı verilir. Döndürülmüş bir öğe telefon ekranından taşarsa onarım ipucu döndürmeyi açıkça belirtir.

`/selftest all` (veya `modai --selftest --all-models`) kurulu her LM Studio ve Ollama sohbet modelini sırayla sınar ve bu bilgisayar için sıralar. Dosya görevi en çok puanı taşır; eşit puanlı modellerden hızlı olan öne geçer. Ölçülen belleğe sığmayan modeller ve adı güvenlik eğitiminin kaldırıldığını belirten modeller nedenleriyle birlikte atlanır. Sınamanın sonunda daha önce yüklü olan modeller kendi bağlamlarıyla yeniden yüklenir. Bir Python ya da JavaScript API'sini anan soru ("Python'da tuple nedir?", "JavaScript'te Array.map ne yapar?") yerel belgelerden yanıtlanır ve kaynaklarını listeler. Python belgeleri yüklü yorumlayıcının `pydoc`'undan, JavaScript ve DOM belgeleri ise VS Code gibi editörlerin içinde gelen TypeScript kütüphane dosyalarından okunur. Başka bir kopya için `MODAI_TS_LIB` ayarlanabilir. Sayfa, stil, betik ya da görsel değiştirmeyen görevler artık görsel inceleme başlatmaz.

Sürümden önce `scripts/tour/run_tour.py --model MODEL` gerçek terminali sırayla şu adımlardan geçirir: menü, sorular, eğik çizgi komutları, `/geri-al` ile dosya görevi, bellek ve modeller, belge yanıtı, `/selftest` ve yeniden açılan klasör. Her adımda MODAI'nin kendi işaretlerini denetler. İngilizce bir ekranda Python hata izi veya Türkçe harf görünürse turu başarısız sayar. Ayrıntılar `scripts/tour/README.md` dosyasında.

Güncel bilgi soruları kod oturumu başlatmaz. Yerel model bugünün hava durumunu veya fiyatları bilemez. Bu yüzden MODAI bu verileri kendisi alır ve tüm sayıları kendisi yazar. Hava durumu Open-Meteo'dan gelir; yer adları yazım hatalarını tolere eden OpenStreetMap Photon ile bulunur. Döviz kurları Frankfurter üzerinden Avrupa Merkez Bankası referans kurundan, tarih ve saat bu bilgisayarın saatinden alınır. Her yanıt kaynağını ve alındığı saati gösterir. `/web SORU` web'de arar, ilk sayfaları okur ve yerel modelin bu sayfalara numaralı kaynak vererek yanıt yazmasını ister. MODAI ardından yanıtı denetler: kaynak gösterilmemişse, olmayan bir kaynağa atıf yapılmışsa ya da hiçbir kaynakta geçmeyen bir sayı varsa uyarır. Yanıtın altına kaynaklardaki en ilgili satırları aynen ekler. İnternet kapalıysa MODAI önce izin ister ve bağlanılacak adresleri gösterir. İzni yalnızca o soru için ya da oturum boyunca verebilirsiniz. İzin vermezseniz tahmin yürütmez, yanıt veremeyeceğini söyler. Yalnızca soru ile yer adı veya para birimi gönderilir; proje dosyaları bilgisayardan çıkmaz.

Terminaldeki her istek bir makbuz satırıyla biter, örneğin `Makbuz · ağ: yok · 1 dosya değişti: notes.txt · geri al: /geri-al KOŞU_ID`. Makbuz üç soruyu yanıtlar: internete ne gitti, hangi dosyalar değişti ve değişiklik nasıl geri alınır. `/geri-al [KOŞU_ID]`, bir görevin yazdığı tüm dosyaları görevden önceki hâline döndürür. Bu, Git kullanılsın ya da kullanılmasın her klasörde çalışır: düzenlenen dosyalar eski içeriğine ve izinlerine kavuşur, oluşturulan dosyalar silinir. Geri alma ya tamamen yapılır ya da hiç yapılmaz. Bu dosyalardan biri görevden sonra değiştiyse MODAI onları listeler ve hiçbir dosyaya dokunmaz; böylece sonradan yaptığınız düzenlemelerin üzerine asla yazılmaz. Ajanın çalıştırdığı komutların (ör. bir derleme) yaptığı değişiklikler kapsam dışıdır. `/ağ`, bu oturumda MODAI'nin bilgisayar dışına açtığı her bağlantıyı saat, adres ve amaçla listeler. Kayıt soket katmanında tutulduğu için MODAI içindeki tüm kütüphaneleri kapsar. İçerik hiç kaydedilmez; yalnızca adres ve amaç, yalnızca sahibinin okuyabildiği `memory/egress.jsonl` dosyasına yazılır. 127.0.0.1 üzerindeki yerel model sayılmaz. git, lms, codex ve claude gibi ayrı programlar kendi bağlantılarını açar ve bu kaydın dışında kalır.

Kurulum kendi kullanıcı hesabında yapılır. İnternetten uv, Python 3.12, sürümleri sabitlenmiş bağımlılıklar ve ripgrep indirilir. Mevcut modellerin korunur. Yerel çalışma için LM Studio veya Ollama sunucusunu başlat ya da llama.cpp ile GGUF kullan. Yalıtılmış işler için Git gerekir. Eksikse `xcode-select --install` çalıştır. Tarayıcı kontrolleri için bir kez `"$HOME/.local/share/modai/current/.venv/bin/python" -m playwright install chromium` komutunu kullan.

Apple Silicon üzerinde denendi. Intel için indirme yolu var ancak gerçek Intel Mac üzerinde sınanmadı. Kurucu Apple imzası ve noter onayı taşımıyor. Kurucu `~/.local/bin/modai` konumundaki farklı bir kurulumu değiştirmez. Kaynaktan çalışıyorsan Git ile güncellemeye devam edebilir veya geçişten önce eski komut bağlantını başka bir konuma taşıyabilirsin.

```bash
modai --version
modai --check-update
modai --update
```

İnternet açıkken paketle kurulan etkileşimli menü günde en fazla bir kez GitHub'daki kararlı sürümü denetler. Denetimde proje ve görev içeriği gönderilmez. `MODAI_UPDATE_CHECK=0` veya `--no-internet` bildirimi kapatır. Yeni sürüm yalnızca sen `--update` çalıştırınca kurulur. Dosya özeti ve açılış doğrulanır. Ayarlar ve oturumlar `~/.local/share/modai/data`, proje notları `~/.modai` içinde korunur. Önceki kurulum `~/.local/share/modai/previous` altında kalır.

### Kodlamadan önce güncel belge araştırması

```bash
modai --research-topics
modai --research-only --internet "HTTPX timeout ayarlarını kontrol et"
modai --research-only --internet "İkili arama için bisect_left kullanımını incele"
```

İlk komut desteklenen konuları listeler. `--research-only` modeli başlatmadan ve projeyi değiştirmeden kaynakları gösterir. Konuyu elle seçmek için `--research-topic heapq` gibi bir seçenek ekleyebilirsin. Gerçek bir düzeltme için test betiklerine güvendiğin temiz bir Git projesinde aşağıdaki örneği kullan.

```bash
modai --auto-model --auto-mode --mode solo --num-ctx 4096 \
  --research --internet --allow-write --trust-project-commands \
  "HTTPX zaman aşımı davranışını düzelt. Desteklenen sürümleri koru ve testleri çalıştır."
```

Araştırma modülü görev metnini ve kaynak kodunu arama sorgusu olarak göndermez. En fazla üç başlık için belirlenmiş resmî adresleri okur. Desteklediği Python paketlerinde PyPI bilgisini `requirements.txt` içindeki basit sürüm sınırlarıyla birlikte gösterir. Kaynak tarihi, bağlantı, kısa alıntı ve içerik özeti `--inspect-run RUN_ID` ile incelenebilir. Yeni bir sürüm yayımlanmış olması otomatik yükseltme gerekçesi sayılmaz.

Testlerden ve temiz kopyadaki teslim doğrulamasından geçen oturumların kaynakları aynı proje için 24 saat kullanılabilir. İnternetsiz çalışırken `--research --low-memory` kullan. Canlı araştırma için `--low-memory` seçeneğini kaldır ve `--internet` ekle. Yeterli kaynak bulunamazsa araştırma görevi dosya düzenlemeden durur. Kaynak belleği model ağırlıklarını değiştirmez.

### Canlı kaynaklarla depoyu incele

Görev metninde bir başlık eşleşmezse MODAI proje kökünde sırayla `pytest.ini` veya `conftest.py`, `requirements.txt` içindeki desteklenen paketler, `tsconfig.json` ve `package.json` üzerinden bir konu seçebilir. Terminalde `project →` bu seçimi gösterir. Önce `--research-only` ile kaynağı inceleyebilir, konuyu `--research-topic NAME` ile belirleyebilirsiniz.

Aşağıdaki komut proje kodunu ve testleri yerel bilgisayarınızda çalıştırır. Yalnızca güvendiğiniz temiz bir Git deposunda kullanın. Yama ayrı bir kopyada hazırlanır.

```bash
modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands \
  --mode solo --num-ctx 4096 --cycles 3 \
  "Kullanıcıyı etkileyen bir hatayı bul, yeniden üret ve en küçük düzeltmeyi yap. Mevcut testleri değiştirme."
```

**Bir teslimde birden fazla onarım.** Hedef dosya vermeden yerel solo incelemede “birden fazla hatayı bul ve düzelt” isteyebilirsin. MODAI aynı Python dosyasındaki salt okunur araçlarla ilgili en çok üç bulguyu birleştirebilir. Her hata iki kez yeniden üretilir. Model bir düzeltmeden emin değilse grup uygulanmaz. Çakışan düzenlemeler yazma öncesinde reddedilir. MODAI birleşik yamada her bulguyu ayrı ayrı sınar. Temiz Git kopyasında aynı kontrolleri tekrarlar ve tam test paketini bir kez çalıştırır.

```bash
modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 --cycles 4 \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

Bu denetimler korunan pytest testlerindeki çağrıları gözlemler. Listelemeyi farklı sınırlarla tekrarlar ve ripgrep aramalarında eşdeğer düzenli ifadeleri karşılaştırır. Çağrı gözlenemezse denetim başarılı sayılmaz. `--probe-inputs`, dosya ipucu veya incelenen depoya yeni test eklemek gerekmez. MODAI bu kontrolleri ve modelin seçebileceği düzenlemeleri belirli araç yapıları için sağlar. [Öz inceleme ve süre raporunu oku](experiments/batched-delivery.md).

**Hangi testler önce çalışır?** Proje komutlarına izin verdiğinde MODAI, korunan testleri olan Python projelerinde hangi işlevlerin değiştiğini Git üzerinden belirler. İçe aktarmaları ve çağıran işlevleri üç bağlantıya kadar izler. En fazla dört ilişkili test seçip bunları `pytest -x` ile çalıştırır. İlk başarısızlıkta kodu düzenleyen ajan sonucu hemen görür. Pytest seçilen testi bulamazsa normal paket çalışır. Grafik verisi yoksa, açık pytest filtresi veya keşif sınırı varsa bu ek seçim yapılmaz. Temiz teslimde tüm paket yine çalışır.

**Geçen bir test yeni hatayı nasıl ortaya çıkarır?** MODAI, bir okuma çağrısının çıktısı örneğin 100 karakterse aynı çağrıyı 99, 100 ve 101 karakter sınırlarıyla tekrarlayabilir. Küçük geçici arama dizinlerinde sonuç sınırını değiştirerek eksik eşleşmelerin bildirildiğini denetler. Bu kontroller tam sığan son satırın kaybolduğunu, kesilen satırın tam gösterildiğini ve eksik arama sonuçlarının bildirilmediğini ortaya çıkardı. Model önceden tanımlanmış düzeltmeler arasından seçim yapabilir veya değişiklikten vazgeçebilir. Aynı uygulama dosyası tekrar değişirse ve korunan test hâlâ eşleşirse MODAI önceki doğrulanmış oturumlardan en çok altı ilgili kontrolü yeniden çalıştırabilir. `--probe-inputs` gerekmez. [Yöntem, ölçümler ve kapsam](experiments/learned-delivery.md).

**MODAI hangi hatayı onaracağına nasıl karar veriyor?** Hedef belirtilmeyen yeni bir yerel solo incelemede MODAI, Python işlevleriyle mevcut testleri içe aktarmalar ve işlev çağrıları üzerinden eşleştirir. Yapılandırılmış metinlerin sistem diline bağlı okunmasını, değişken bölenleri ve girdi dönüşümlerini inceler. Öncelikli incelemede toplam 45 saniyelik süre içinde en fazla dört olası sorun ve her biri için en fazla üç ilişkili test seçilir. Kodda bir örüntü bulunması yalnızca kontrol sırasını belirler.

Modelden düzenleme istemeden önce MODAI hatayı ayrı temiz kopyalarda doğrular. Normal kontrol geçtiğinde aynı testlerde Python'un `EncodingWarning` uyarısını yalnızca seçilen dosya okuma satırlarında hataya dönüştürebilir. Böylece farklı sistemlerde ortaya çıkabilecek bir kodlama sorununu sınar. Düzenleme sonrasında test grubunu yineler, aynı hatayı üç ayrı satıra kadar izler ve temiz teslimde tüm test paketini çalıştırır. Devam eden bir oturumda, pytest filtresi varken veya `MODAI_REVIEW_MAX_TESTS` ayarlandığında bu ön incelemeyi atlar.

Ön incelemede hata doğrulanamazsa aşağıdaki taramaya geçilir. Aynı arama tekrarlanmaz. Modelin başarı beyanı tek başına görevi tamamlamaz. `modai --inspect-run RUN_ID` çıktısındaki `review_evidence` alanında son 32 adımı, incelenen varsayımı, test kimliklerini, sonucu ve sıradaki işlemi görebilirsiniz.

16 GiB M1 Pro'da üç ayrı incelemede gözetici, rapor okuyucu ve Python onarım kodunda toplam beş UTF-8 düzenlemesi doğrulandı. MODAI, LM Studio'daki Qwen2.5-Coder 1.5B'yi seçti. İlk denemede gözden kaçan yeniden başlatma yolu, ilişkili testlerin birlikte sınanmasıyla bulundu. [Ölçümler ve deneyin sınırları](experiments/evidence-review.md)

Yerel Auto Mode, hedef dosya belirtilmeden bir hata bulup düzeltmesi istendiğinde mevcut Python testlerini ayrı bir Git kopyasında çalıştırabilir. Bu akışta `--probe-inputs` gerekmez. Sistem diline bağlı hataları yakalamak için `LC_ALL=C` ve `PYTHONUTF8=0` kullanır. Her keşif turu en fazla 180 saniye sürer. MODAI, uygulama koduna ulaşan ilk istisnayı yeni bir kopyada aynı testle doğrular. Sadece test kodunda oluşan hataları onarım hedefi olarak seçmez. Tekrarlanabilir bir hata bulamazsa normal incelemeye devam eder.

Python hata kaydında varsa modele hatanın oluştuğu ifade ve işlevin parametre adları verilir. Aynı istisna yeni bir satıra taşınırsa MODAI aynı dosyada en fazla üç ayrı satırı ele alır. Temiz teslim kontrolü önce aynı testi hatanın oluştuğu ortamda, ardından tüm testleri normal ortamda çalıştırır. Sonucu `modai --inspect-run RUN_ID` ile inceleyebilirsiniz.

**Uzun incelemeye devam etme.** MODAI son tamamlanan testin sırasını kaydeder. Süresi dolan testi sonraki turda yeniden dener. `--cycles 3` ile Auto Mode ilerleme ve süre kaldıkça üç ek tur başlatabilir. Duraklayan keşifte yama üretilmez. Aynı depoda aşağıdaki `RUN_ID` yerine ekrandaki oturum kimliğini yazın. İlk isteğin araştırma sonuçları oturumda korunur.

```bash
modai --inspect-run RUN_ID
modai --auto-model --auto-mode --allow-write --trust-project-commands \
  --mode solo --num-ctx 4096 --cycles 3 --resume RUN_ID
```

- `review_progress` keşif sırasını gösterir. Git sürümü, test seçimi veya sırası değişirse tarama baştan başlar. Her keşif turunu 20 testle sınırlamak için `MODAI_REVIEW_MAX_TESTS=20` kullanın. Bu sınır ve ilerleme kaydı teslim kontrollerini kısaltmaz.
- `modai --graph` yeniden çözümlenen, dizinden kullanılan ve kaldırılan dosya sayılarını gösterir. MODAI her dosyanın içeriğini denetler ve bağımlılık ilişkilerini yeniden kurar. Dizin ve keşif kaydı `~/.modai/projects/` altında tutulur.
- Uzun süreli bellek açıkken doğrulanmış Python onarımları, aynı proje ve gizlilik profilindeki başka bir yerel modele yöntem önerebilir. Yeni model düzenlemeyi kendisi yazar ve doğrulamayı tekrarlar. Oturum raporundaki `project_index` ve `repair_memory` alanlarını inceleyebilirsiniz.

16 GiB M1 Pro'da MODAI, `--probe-inputs` kullanmadan iki zaman aşımından sonra 638 testin sonuna ulaştı. Tekrarlanabilir uygulama hatası bulamadı ve depoyu değiştirmedi. Değişmeyen 185 dosyanın grafiğini oluşturma süresinin ortancası 394,04 ms'den 34,01 ms'ye düştü. [Test koşulları, sonuçlar ve ayrı bir projede Qwen'den Gemma'ya aktarılan yöntem](experiments/review-continuity.md)

**İsteğe bağlı girdi üretimi.** `--probe-inputs`, büyük ve küçük harfleri eşleştiren ve etiket listesi döndüren Python işlevlerinde testteki bir sözcüğü README'deki yazımıyla da dener. Özgün girdi ve büyük harfli biçimi geçmeli, belgede kullanılan biçim aynı etiketi iki denemede de kaybetmelidir. Küçük modelin önerdiği karakter değişikliğini ve dil varsayımını `modai --inspect-run RUN_ID` ile inceleyin. İlgili satır belirlendiğinde ek izleme adımı atlanır. Temiz kopyadaki teslim kontrolü tüm testleri çalıştırır.

**Yeni bağımsız deneme.** Auto Mode, dosya, hata, test ipucu ve üretilmiş girdi olmadan Türkçe karakter içeren kaynak kodunu kopyalarken oluşan bir hatayı buldu. Qwen2.5-Coder 1.5B tek satırlık UTF-8 düzeltmesi için 197 yerel token kullandı. 475,96 saniyenin 276,10 saniyesi temiz teslim kontrolünde geçti. [Denemeler, ek düzeltmeler ve ölçümler](experiments/parallel-delivery.md).

Hedefsiz incelemede aynı satırlar tekrar okunursa MODAI yeni kanıt aramak için dosya ya da içerik aramasına geçer. Arama sonuç vermezse veya hata doğrulanmadan inceleme sınırına ulaşılırsa oturum insan incelemesi için durur. Düzeltilen depoda ek tarama süresi içinde ikinci bir hata doğrulanamadı. Bu sonuç tüm hataların giderildiğini göstermez.

**MODAI kendi deposunda denedi.** Dosya ipucu, test seçimi ve üretilmiş girdi olmadan görev kuyruğundaki bir hatayı tekrar üretti. LM Studio'daki Qwen2.5-Coder 1.5B, iki turda 411 yerel token kullanarak iki UTF-8 düzenlemesi seçti. 653,24 saniyenin 543,29 saniyesi temiz teslim kontrolüne gitti. [Sonuçlar ve deneyin sınırları](experiments/independent-review.md).

**Üretilen girdilerle önceki deney.** 16 GiB M1 Pro üzerinde MODAI, LM Studio'daki Qwen2.5-Coder 1.5B modelini seçti. Genel istek tek başına yama üretmedi. Belgelerdeki yazımları sınayan denetimi ekledikten sonra MODAI Türkçe konu eşleştirmesini 389 yerel tokenla tek satırda düzeltti. 403,32 saniyenin 384,11 saniyesi bağımsız doğrulamaya gitti. [Deneyin kapsamı ve sonuçları](experiments/repository-self-review.md).

Genel incelemede geçersiz bir JSON araç çağrısı, ikinci ve sonraki turlar dahil her turda bir defa yeniden denenebilir. İlk değişikliğe kadar uyumluluk modundaki yeniden deneme yalnızca izinli okuma araçlarını kullanır. Dizin bir kez listelendikten sonra yeniden denemeler dosya okumaya ve aramaya yönelir. İkinci yanıt da geçersizse oturum kaydını kontrol edin. Teslimden önce testlerin ve kabul örneklerinin geçmesi gerekir.

### Yerel modeli ölç ve otomatik seç

```bash
modai --calibrate
modai --calibrate --calibration-contexts 4096,8192 --calibration-layers auto,0
modai --explain-model --low-memory --num-ctx 4096 "Fatura toplamını düzelt"
```

İlk komut llama.cpp, LM Studio ve Ollama için bulabildiği en küçük yerel modelleri sırayla 4.096 token bağlamda ölçer. İkinci komut daha kapsamlı bir karşılaştırma yapar. `auto,0` yalnızca llama.cpp için otomatik GPU yerleşimi ile CPU kullanımını dener. Aynı ağırlıkları karşılaştırmak için `modai --list-models` çıktısından aldığın her kimliği ayrı bir `--calibration-model` ile ver. Komut model indirmez, buluta bağlanmaz ve proje dosyalarını kullanmaz. Ölçümden önce kullanmadığın modelleri boşalt. Servisler açık kalabilir.

Kalibrasyonu görevden önce ayrı çalıştır. MODAI önce iki Python onarımını sekizer örnekle sınar. Ardından geçici bir dosyada okuma, düzenleme, kontrol isteme ve başarısız bir sınır örneğini düzeltme adımlarını ölçer. Gerçek dosya işlemleri bu geçici dizinde yapılır. Kısıtlı bir yorumlayıcı sonuçları denetler. Modelin yazdığı Python kodu ve projenin komutları çalıştırılmaz.

- `writer` dört adımı normal araç çağrılarıyla geçti. `--auto-model` genel kod yazımında bu profili değerlendirebilir.
- `guided` en az bir adımda yapılandırılmış JSON desteği kullandı. Otomatik seçim yalnızca desteklenen, düşük bellekli ve güvenilen Auto Mode onarımlarında kullanılabilir. Görevle eşleşen pytest hatası yeniden üretilemezse bu profille düzenleme yapılmaz. Yalnızca bu sonuç varsa komut başarıyla çıkabilir ve `recommended` boş kalır.
- `unqualified` gerekli kontrollerden birini geçemedi. `paused` veya `skipped` görürsen bellek baskısını ve yüklü modelleri kontrol et. Geçici bellek baskısında kalibrasyon toplam 60 saniyeye kadar ek bekleme yapabilir.

Son ölçüm grubu `~/.modai/calibration-v2.json` dosyasına yazılır. Donanım, model ve bağlamla eşleşen sonuçlar 30 gün geçerlidir. v1 kullanıyorsan, motoru veya modelin nicemlemesini değiştirdiysen yeniden ölç. Elle seçtiğin model korunur. [Gemma ve Qwen pilotu, başarısız denemeler ve ölçümler](experiments/preflight-pilot.md)

### Auto Mode sırasında uyarlamalı model seçimi

Kalibrasyondan sonra, test komutlarına güvendiğin temiz bir Git deposunda çalıştır.

```bash
modai --auto-model --auto-mode --local-first --no-internet --low-memory \
  --num-ctx 4096 --cycles 2 --allow-write --trust-project-commands \
  "Kalibrasyondaki bir hatayı bul ve düzelt. Testlere dokunma."
modai --performance
modai --inspect-run RUN_ID
```

`RUN_ID` yerine oturum kimliğini yaz. MODAI her modelin okuma, düzenleme, geçersiz yanıt ve doğrulama sonuçlarını izler. İlk hatalı yanıttan sonra daha küçük bir işlem ister. Önbellekten aynı dosyayı tekrar okumak hata sayacını sıfırlamaz. Düzenlemeden sonra başarısız olan test yeni düzeltmeye yön verir. Başlangıçta başarısız olan bir test veya zaman aşımı tek başına model değişikliğine yol açmaz.

Bu ayarlarla arka arkaya iki kullanılamayan yanıttan sonra MODAI kalan turlardan birini başka bir yerel `writer` için kullanabilir. Bu devir oturum başına en fazla bir kez yapılır. Süre, kaynaklar, kalibrasyon, bağlam, Git sürümü, temiz çalışma kopyası ve korunan testler yeniden kontrol edilir. Oturum ve token hesabı korunur. Bu özellik buluta geçmez, elle seçtiğin modeli, yedek modeli veya inceleme modelini değiştirmez. Uygun bir aday yoksa kayıtlı oturumu inceleyebilirsin.

`adaptive_routing` alanında son 24 kararın gerekçesi bulunur. Bu kayda istemler ve araç argümanları eklenmez. İlk model kapandığında bellek yetersiz görünüyorsa MODAI süre sınırını ve bellek eşiğini koruyarak ikişer saniye arayla en fazla on kez yeniden ölçer. Düşük bellekli incelemelerde korunan en az 40 Python dosyası varsa MODAI testi tekrarlamadan önce kendi yüklediği modeli bellekten çıkarmayı dener. Önceden açık modellerini korur.

Gemma 4 E2B ve Qwen2.5-Coder 1.5B, MODAI deposunun deney sürümünde 932 testin tümünü geçen birer yama üretti. Qwen'in ilk denemesi başarısız oldu ve geri alındı. Ayrı bir pilotta Qwen'in iki yanıtını kontrollü olarak kestik. MODAI iki yanıtı da uygulamadan attı, belleği yeniden ölçtü ve görevi temiz kopyada Gemma'ya devretti. İki test de geçti. Toplam süre 68,6 saniyeydi. [Deney, süreler ve sınırlar](experiments/adaptive-routing.md) · [Ölçümler](experiments/adaptive-routing.json)

**İsteğe bağlı bulut ölçümü** için önce `modai --shell` içinde `/cloud setup` ile API sağlayıcısını kur. Bu ayrı komut ücretli olabilir.

```bash
modai --calibrate --cloud-coder --internet --allow-cloud --cloud-token-budget 6000
```

Yalnızca yapay deneme verileri gönderilir. API denemesi yapılandırılmış JSON üzerinden yürür ve yerel profili değiştirmez. Başarılı sonuç `guided` olarak görünür. `missing_api_key` sağlayıcıya istek gönderilemediğini gösterir. Anahtarını görev metnine yazma.

Komutlarına güvendiğin temiz bir Git deposunda tek bir hatayla başla.

```bash
modai --auto-model --auto-mode --low-memory --num-ctx 4096 --mode solo \
  --allow-write --trust-project-commands "Fatura toplamını düzelt, testleri koru"
```

Auto Mode model yüklemeden önce bellek baskısını kontrol eder. Baskı sürerse otomatik seçimde doğrulanmış en az %10 daha küçük bir modele bir kez geçebilir veya büyük bağlamı 4.096'ya düşürür. Aynı ayarlarla tekrar yükleme yapmak yerine oturumu kaydeder. Bellek rahatlayınca görev metninin yerine `--resume RUN_ID` yazarak aynı izinlerle devam edebilirsin. [M1 Pro ölçümleri ve deneyin sınırları](experiments/local-calibration.md)

### Terminalden başlama

**Model ve parametreler** menüsünden llama.cpp, Ollama veya LM Studio modelini seç. Ajan dosyaları okuyabilir, kodu düzenleyebilir ve projenin testlerini çalıştırabilir. LM Studio ile ilk kurulum için `./setup.sh --lmstudio`, bağlantı ve araç çağrısını denemek için `modai --model 'lmstudio:MODEL_KİMLİĞİ' doctor` kullan. Model kimliklerini `modai --list-models` gösterir.

Yerelde MODAI hesabı, üyelik veya API anahtarı gerekmez. LM Studio veya Ollama ile kendi modelini kullanabilirsin. İstersen yerel kodlayıcıya bulut üzerinden araştırma desteği ekleyebilirsin. Web sitesi komutları tarayıcı içinde hazırlar. Görevler kendi bilgisayarındaki terminalde çalışır.

Metin tabanlı terminal için `modai --shell` kullan. Uzun projelerde her göreve bir kabul testi ekle ve doğrulanmış adımları sırayla ilerlet. 16 GB bellekte önce tek yerel yazıcıyla başla. Bulutta araştırma için [hibrit modu](#isteğe-bağlı-bulut-desteği), kodu API modelinin yazması için [bulut yazıcısını](GUIDE.md#use-an-api-model-as-the-writer) seç. İki seçenekte de önce `/cloud setup` ile sağlayıcıyı kur ve bir token bütçesi belirle.

### GGUF dosyasıyla doğrudan çalışma

Mac'te `brew install llama.cpp` ile çalışma motorunu kur. İlk MODAI kurulumunda `./setup.sh --llamacpp` kullanabilirsin. Elindeki ana GGUF dosyasını seç. LM Studio ile indirilmiş GGUF dosyaları da aynı yerden açılır. MLX modellerini LM Studio ile kullanmaya devam et.

```bash
MODEL="$HOME/Models/kod-modelim.gguf"
modai --gguf "$MODEL" --num-ctx 4096 doctor
modai --gguf "$MODEL" --num-ctx 4096 --mode solo --low-memory \
  --auto-mode --allow-write --trust-project-commands \
  "Başarısız testi yeniden üret, hatayı düzelt ve mevcut testleri koru."
modai --handoff
modai --inspect-run RUN_ID
modai --verify-delivery RUN_ID --trust-project-commands
```

`RUN_ID` yerine `modai --list-runs` çıktısındaki kimliği yaz. `--handoff` son doğrulanmış çalışmayı, başarısız denemeleri, bekleyen dosyaları ve sıradaki adımı gösterir. Duraklayan görevi başka bir yerel modelle sürdürmek için görev metni yerine `--resume RUN_ID` kullan. Bulut yazıcısına geçiş ayrı yetkilendirme gerektirir.

**Ölçüm** · 16 GB M1 Pro üzerinde Gemma 4 E4B Q4_K_M ile düzeltmesi açıkça verilen tek iş, izole solo modda 31,34 saniyede tamamlandı. Auto Mode aynı bilgisayarda yoğun takas belleği kullanımı nedeniyle durakladı. [Tekrar çalıştırılabilir örnek ve sınırlar](experiments/gguf-delivery.md)

**Teslim zaman aşımından sonra modeli tekrar çağırmadan doğrula.** Kaynak depoyu aynı temiz sürümde ve yalıtılmış çalışma kopyasını yerinde bırak. Aday kontrolleri geçtikten sonra yalnızca teslimdeki pytest komutu süreyi aşmışsa MODAI değişiklikleri yeniden çıkarır ve kayıtlı SHA-256 özetiyle karşılaştırır. Eşleşirse tüm kontrolleri baştan çalıştırır. Değişmiş yama, gerçek bir test hatası veya eksik çalışma kopyası bu kurtarmayı engeller. Komut ayrı bir rapor verir. Eski kaydı değiştirmez ve kendiliğinden yama yayımlamaz. 16 GiB M1 Pro üzerinde bu yolla kurtarılan üç düzeltmeli aday, 671 testin ve üç davranış kontrolünün tamamından geçti. Temiz kopya ve bütünlük denetimleri dahil toplam süre 618,11 saniyeydi.

```bash
MODAI_PYTEST_TIMEOUT=900 modai --verify-delivery RUN_ID --trust-project-commands
```

Teslimden önce MODAI yamayı temiz bir Git kopyasına uygular. Algılanan testleri, üst görevlerden gelen kabul örneklerini ve korunan dosyaları yeniden denetler. `--verify-delivery` aynı kontrolü model çağırmadan tekrarlar. Proje komutlarına yalnızca güvendiğin depolarda izin ver. Yama otomatik olarak asıl projeye uygulanmaz.

### Kalıcı doğrulama belleği

**Üst klasörün adı `build` olduğunda proje boş görünebiliyordu.** Auto Mode, `--probe-inputs` olmadan mevcut bir testle hem `ls` hem de `find` için hatayı tekrarladı. İki araç artık dışlama kurallarını proje köküne göre uyguluyor. MODAI konum kontrolünü sağlıyor ve modeli göreli yol ifadesi üretmeye yönlendiriyor.

MODAI, temiz kopyada doğrulanmış Python incelemelerinden her proje dizini ve gizlilik profili için en fazla 64 oturumu ayrı bir dizinde tutar. Bu dizinde oturum kimliği ile kaynak yolunun ve son oturum kaydının özetleri bulunur. Başka projelerde 250 yeni oturum açılsa bile bu kayıtlar erişilebilir kalır. Asıl oturumu ve dışa aktarılan yamayı sakla. Bunlar kaybolur veya değişirse ilgili kayıt kullanılamaz.

Aynı dosyada yeni bir düzenleme yapılırsa dört öncelikli testin en fazla ikisi geçmişte hata gösteren testlerden seçilir. Profil, dosya, korunan test ve yama özetleri denetlenir. Normal pytest hatalarını ortaya çıkaran testler de bu sıralamaya katılır. Desteklenen sınır kontrolleri ayrıca temiz teslimde yeniden çalışır. Yeni yamanın kabulü için tam paket yine geçmelidir.

`modai --inspect-run RUN_ID` ile hangi testlerin hatırlandığını `pytest_impact` → `details.remembered` alanında görebilirsin. Yeniden çalıştırılan geçmiş kontroller `delivery.recalled_diagnostics` alanında gösterilir. [Deneyin yöntemi ve süreler](experiments/verification-memory.md).

### Pytest zaman aşımından sonra otomatik doğrulama

İzin verdiğin yalıtılmış Auto Mode görevinde MODAI ilk sonucu kaydeder. Projenin tek test komutu pytest ise ve yalnızca bu süreç zaman aşımına uğradıysa macOS bellek durumunu, takas hareketini, işlemci yükünü ve kalan süreyi denetler. Koşullar uygunsa **bir kez** yeni bir Git kopyası açar. İlk sürümü, yama özetini ve korunan testleri denetler. Modeli çağırmadan tüm testleri çalıştırır. Başarısız bir doğrulama koşulu, işçi çökmesi veya testin yazdırdığı zaman aşımı mesajı tekrarı başlatmaz.

Görev süresi uzamaz. Uyarlamalı tekrarda en fazla iki işçi kullanılır. Ölçüm alınamazsa, yük yüksekse veya süre yetmezse aday saklanır. `MODAI_DELIVERY_RETRY=0` otomatik tekrarı kapatır. `modai --inspect-run RUN_ID` çıktısında `delivery.first_attempt`, `recovered_from_timeout`, `total_seconds` ve varsa `retry_skipped` alanlarını incele. Yama ancak tüm kontroller geçince dışa aktarılır.

**MODAI kendi kodunu `--probe-inputs` olmadan inceledi.** Yeni denetim, `read` ve `grep` araçlarında bazı özel karakterlerin satır numaralarını kaydırdığını veya eşleşmeyi kestiğini gösterdi. Örnekleri MODAI üretti, yerel modelin seçtiği satır okuma kuralını uyguladı. Kaynak baskısı yüzünden Auto Mode tekrarı atladı. Ayrı başlatılan iki işçili doğrulamada aynı yama 724 testi ve iki örneği 528,61 saniyede geçti. [Onarım, kontrollü kurtarma ve bulut ölçümleri](experiments/timeout-retry.md).

### Teslim süresini geçmişten öğrenme

**16 GiB M1 Pro ile önceki deneme.** Auto Mode, LM Studio üzerinden Qwen2.5 Coder 1.5B ile önceki sürümde üç okuma ve arama hatasını düzeltti. Temiz kopyada 690 testin tamamı geçti. Sistem yükü nedeniyle tek işçi ve 900 saniye seçildi. Pytest aşaması 843,10 saniye sürdü. [Modelin ve MODAI’nin rolü, ölçümler ve sınırlar](experiments/learned-delivery.md).

Temiz teslimin pytest süresini MODAI'nin belirlemesi için `MODAI_PYTEST_TIMEOUT` değişkenini tanımlama. Sistem proje dizini, gizlilik profili ve Python ortamına göre en fazla 12 süre ve zaman aşımı kaydı saklar. Aynı işçi sayısındaki ölçümlere öncelik verir. Zaman aşımını gereken sürenin alt sınırı olarak kullanır. Otomatik bütçe 600–900 saniyedir. Büyük paketlerde kaynak baskısı nedeniyle tek işçiye düşüldüğünde 900 saniye ayrılır. Açıkça verilen 1–900 saniyelik `MODAI_PYTEST_TIMEOUT` değeri tahmini geçersiz kılar. Görev için daha erken bir bitiş sınırı varsa o sınır korunur.

```bash
modai --performance
modai --inspect-run RUN_ID
```

Performans paneli son temiz teslimin süresini, sonucunu ve tekrarlanan geçmiş kontrol sayısını gösterir. Ayrıca son kaydedilen bütçeyi, başarılı örnek sürelerinin 90. yüzdelik değerini ve son zaman aşımlarının sayısını gösterir. Ayrıntılar için `delivery.pytest_budget`, `delivery.timings`, `delivery.recalled_diagnostics` ve adayın `pytest_impact` kontrolünü incele. Süre kayıtlarına kod veya test çıktısı yazılmaz.

### Tam test paketini koruyarak teslimi hızlandırma

16 GiB M1 Pro üzerinde aynı yama, tek işçi, 690 test ve üç ek kontrolle temiz teslim süresi bir karşılaştırmada **850,48 saniyeden 832,00 saniyeye** indi. Ölçülen fark %2,17. Sistem yükü iki koşuda değişti. [Ölçüm ayrıntıları](experiments/verification-memory.md).

**16 GiB M1 Pro ile önceki 604 testlik ölçüm.** Aynı Git sürümünde aynı yamayı 604 testle tekrar doğrulamak tek işçiyle 428,20 saniye, iki işçiyle 294,87 saniye sürdü. Bu karşılaştırmada süre %31,1 kısaldı. [Ölçüm yöntemi, sınırlamalar ve otonom onarım sonuçları](experiments/parallel-delivery.md).

Sonraki denemede değişken yük altında aynı yama iki işçiyle 265,69 saniye, dört işçiyle 286,09 saniye sürdü. Daha fazla işçi teslimi yavaşlatabilir. Desteklenen gruplarda üç bulgu artık tek bir tam test çalıştırmasını paylaşır. [Ölçümler ve sınırlar](experiments/batched-delivery.md).

MODAI kendi deposunda `delivery_workers = adaptive` kullanır. Diğer projelerin varsayılan pytest komutu korunur. Bağımsız test dosyaları olan güvenilir bir depoda aynı yamayı farklı işçi sayılarıyla karşılaştırabilirsin. Paralel çalıştırma için MODAI'nin Python ortamında `pytest-xdist` gerekir.

```bash
MODAI_DELIVERY_WORKERS=adaptive modai --verify-delivery RUN_ID --trust-project-commands
MODAI_DELIVERY_WORKERS=2 modai --verify-delivery RUN_ID --trust-project-commands
MODAI_DELIVERY_WORKERS=1 modai --verify-delivery RUN_ID --trust-project-commands
```

**Zaman aşımı giderilemediyse** yalıtılmış kopyayı ve oturum dizinini sakla. `modai --inspect-run RUN_ID` ile sonucu incele. Bellek baskısı azaldığında aynı temiz proje dizininde yukarıdaki komutlardan birini çalıştır. İki işçiyi yalnızca birbirinden bağımsız test dosyalarında kullan. Elle doğrulama ilk kaydı koruduğu için yeni çıktıyı ayrıca sakla. [709 testin iki işçiyle geçtiği önceki deney](experiments/delivery-709-recheck.json).

Kalıcı seçim için depodaki `pytest.ini` dosyasına `[modai]` bölümü altında `delivery_workers = 2` ekleyip kaydet ve commit et. Ortam değişkeni önceliklidir. Bağımsız testler için 2–4 işçi seçebilirsin. Dosyalar arasında ortak veritabanı, port, oturum kaynağı veya sıra bağımlılığı varsa 1 kullan. macOS bellek baskısı algıladığında, iç içe işçi çalıştırıldığında veya xdist kullanılamadığında MODAI ek paralellik açmaz.

Aynı POSIX hesabında eşzamanlı başlatılan `adaptive` teslimlerin pytest aşamaları sıraya girer. `delivery.timings.pytest_queue` bekleme süresini gösterir. macOS üzerinde `adaptive` kullanılabilir belleği, anlık takas etkinliğini, çekirdek sayısını ve sistem yükünü dikkate alır. Üst sınır 16 GiB bellekte üç, daha büyük sistemlerde dört işçidir. Ölçüm yoksa veya baskı yüksekse testler sırayla çalışır. Paralel çalışmalarda ve en az 40 korunan Python dosyası olan tek işçili çalışmalarda Python ve pytest için o teslime özel, kaynak özeti denetlenen bir bayt kodu önbelleği hazırlanabilir. Aynı komutun alt süreçleri bu önbelleği kullanabilir. `delivery.pytest_runtime` alanında `checked_hash` veya `cold` görünür. Proje kodu bu hazırlığa girmez. Hazırlık başarısızsa testler önbelleksiz çalışır. Temiz kopya kaldırıldığında önbellek de silinir. Raporda pytest özeti varsa `pytest_counts`, toplu onarımda `replayed_diagnostics` alanını görebilirsin.

Aynı dosyanın testleri birlikte çalışır. Hatanın ilk görüldüğü koşullarda tekrar testi, tam paket, korunan dosya kontrolleri ve kabul örnekleri korunur. İşçi veya test hatası teslimi durdurur. `modai --inspect-run RUN_ID` ile ilk koşunun `delivery.timings`, `pytest_workers` ve `pytest_mode` alanlarına bakabilirsin. Yeniden doğrulama kendi ölçümünü ekrana yazdırır ve ilk raporu korur.

**Doğrulanmış onarım** · Git projesindeki `prices.py:total` işlevi listedeki bütün tutarları toplamalıysa ve korunan pytest testleri varsa aşağıdaki örneği kullan. Proje komutlarına yalnızca güvendiğin depoda izin ver.

```bash
modai --auto-mode --allow-write --trust-project-commands --finish-on-pass \
  --low-memory --num-ctx 4096 --model lmstudio:google/gemma-4-e2b \
  --mode solo --max-hours 0.5 --cycles 2 --acceptance prices.py:total --oracle sum \
  "prices.py içinde indirimleri de toplama kat. Testleri koru."
```

Önce hatayı yeniden üretir. Yalnızca hedef dosya değişmişse proje testlerini, kabul örneklerini, üst görevlerin koşullarını ve test bütünlüğünü iki kez denetler. İki tur da geçince durur. Açık uçlu işlerde üç sözleşme seçeneğini çıkar. Model takılırsa önceki başarılı tek dosya yaması uygun koşullarda temiz kopyalarda yeniden denenir. `modai --inspect-run RUN_ID` içindeki `recovery` kaydı incelemeye hazır adayı gösterir. Asıl depoya kendiliğinden uygulanmaz.

**Ölçüm** · 16 GiB M1 Pro üzerinde 4.096 bağlamla tek sepet onarımı 62,3 saniyede tamamlandı. Aynı örnek Git projesinde birbirine bağlı dört ayrı görev toplam 270,2 saniye ve 22.472 yerel token kullandı. Birleşik yama temiz kopyada gizli girdileri de geçti. Bu işler için sekiz saat gerekmedi. [Deney kayıtları ve sınırlar](experiments/completion.md).

### 16 GiB Apple Silicon ile ilk gece

Aşağıdaki adımlar kaynak koddan kurulum içindir. Hazır paketi kurduysan [hızlı kurulumdaki](#macos-için-hızlı-kurulum) model seçimiyle devam et. İki kurulum yöntemini birlikte çalıştırman gerekmez.

1. macOS'te Git ve Python 3.10+ hazır olsun. LM Studio'da `google/gemma-4-e2b` indir, yerel sunucuyu 1234 portunda başlat. Yönetilen yükleme için `lms` komutunun PATH üzerinde olduğundan emin ol.
2. İlk kurulumda bağımlılıklar ve Chromium indirilir. Mevcut kullanıcı ayarları korunur.

```bash
git clone https://github.com/WeAreTheArtMakers/modAI-local.git
cd modAI-local
./setup.sh --lmstudio
modai --list-models
modai --resources
modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 6144 doctor
```

3. Terminali kendi projenin temiz Git kökünde aç. Önce küçük bir görevle projenin testlerinin geçici kopyada çalışabildiğini doğrula. Örnek dosya ve beklentiyi kendi projene uyarla.

```bash
modai --auto-mode --allow-write --low-memory --num-ctx 6144 \
  --model lmstudio:google/gemma-4-e2b --max-hours 8 --cycles 8 \
  "prices.py içindeki toplam hatasını düzelt. Negatif indirimleri hesaba kat. Testleri koru."
```

`--auto-mode` görevi planlar, Git kopyasında çalışır, testleri korur, geçmişi düzenler ve kaynaklara göre çıktı bütçesini ayarlar. Modeli sen seçersin. Yerel karşılaştırma sonuçlarına göre seçim istersen `--model ...` yerine `--auto-model` kullan. `--mode auto` tek kodlayıcı veya orkestra seçimini yönetir. Ollama ile de `--low-memory` kullanabilirsin. Yalnızca kaynak izlemek için `--adaptive-resources` yeterli. Daha büyük makinelerde `--low-memory` zorunlu değildir. Seçtiğin modelin desteklediği `--num-ctx` ve kaynak profilini kullanabilirsin.

**Bilgisayarı uyanık, terminali açık tut.** macOS'te gerekirse komutun önüne `caffeinate -i` ekle. Varsayılan süre ayarlardan alınır. `--max-hours` aktif çalışma için üst sınırdır. Başlamış bir model isteği veya test bu süreyi aşabilir. `--cycles` ek devam bütçesidir ve 1–12 aralığındadır. Ajan, tur sınırına ulaşınca dosyalarda yeni ilerleme varsa devam eder. Bellek baskısında bekler. Aynı dosya durumuna tekrar dönerse, doğrulama sağlanamazsa veya bütçe biterse durabilir. Sabah her görevin tamamlanması garanti edilmez.

```bash
modai --live
modai --performance
modai --list-runs
modai --inspect-run RUN_ID
modai --auto-mode --allow-write --resume RUN_ID
```

`--resources` macOS üzerinde sistem belleğini, bellek baskısı göstergesini, takas kullanımını, gözlenen sayfa hareketini, süreç RSS ölçümlerini ve sistemin ısıl durumunu verir. RSS, Metal belleğini ve paylaşılan sayfaları kesin ölçmez. Desteklenmeyen ölçümler `null` kalır. Ciddi ısıl baskıda çıktı 768 token ile sınırlanır. Kritik durumda yeni çıkarım duraklatılır. Oturumlarda son 96 örnek saklanır.

**Canlı deneme.** [Gemma 4 E2B ile örnek gece görevinde](experiments/README.md#canlı-gece-modu-denemesi) ajan 83,7 saniyede fiyat hatasını düzeltti. İki proje testi, altı kabul örneği ve temiz klon kontrolü geçti. Bu kısa doğrulama bütün gece süren bir yük testi değildir.

### Aynı dosyadaki başarılı düzeltmeleri birleştirme

```bash
modai --search-patches RUN_A RUN_B --granularity function --allow-write --trust-project-commands
modai --search-patches RUN_A RUN_B --granularity line --allow-write --trust-project-commands
```

Varsayılan `file` önceki davranışı korur. `function` Python fonksiyonlarının ve metotların sınırlarını AST ile bulur. `line` ayrı satırları aynı fonksiyon içinde de birleştirebilir. Birbirine bağlı ekleme ve silmeler blok olarak kalabilir. Çakışan veya derlenmeyen seçimler elenir. En fazla 24 grup ve 64 deneme desteklenir.

### Testten hata konumuna ve küçük aday yamaya

```bash
modai --locate --data-flow --trust-project-commands
modai --knowledge-graph prices.py
modai --panel
modai --repair-search --search-budget 12 --allow-write --trust-project-commands
```

Temiz bir Python deposunda pytest çalışırken satır izleri toplanır. Ochiai puanı, başarısız testlerin sık, başarılıların seyrek çalıştırdığı satırları öne çıkarır. Puan bir ipucudur. Ayrı süreçler ve yerel uzantılar izlenmeyebilir. Arama, ilgili satırlarda belirli aritmetik işleçleri, karşılaştırmaları ve küçük tamsayıları değiştirerek adaylar üretir. Her aday temiz kopyada sınanır. Sonunda yeniden geçenler için yama kaydedilir. Bu iki komut model gerektirmez. `--auto-mode --trust-project-commands` uygun Python projelerinde şüpheli konumları kodlayıcıya da aktarır.

**Yalnızca güvendiğin depolarda kullan.** Git kopyası çalışma ağacını ayırır. Proje testleri bilgisayarındaki normal yetkilerle çalışır ve kendi ağ isteklerini yapabilir. MODAI'nin yerel modu işletim sistemi düzeyinde bir sanal alan sağlamaz.

**Gemma 4 E2B ölçümü.** [17 projedeki 100 gerçek hata kaydında](experiments/README.md#yüz-gerçek-hata-kaydında-kör-satır-tahmini) modele yalnızca test adı ipucu ve üç eski satır verildi. İlk değiştirilen satırı 45 kez doğru seçti. Her zaman ortayı seçmek 41 kez doğru sonuç veriyordu. Özgün ilk düzeltme satırıyla birlikte tam eşleşme 0/100 kaldı. Bu bir metin tahmini deneyidir. Proje testleriyle doğrulanmış bir çözüm için tek başına kullanma.

### Görev bağımlılığı ve bellek bakımı

```bash
modai --enqueue "prices.py içindeki indirim hesabını düzelt"
modai --enqueue --after JOB_ID "receipt.py içinde düzeltilmiş fiyatı kullan"
modai --queue
modai --auto-mode --queue-run 2 --allow-write --max-hours 8
modai --maintain-memory
```

İlk komuttaki `id` değerini `JOB_ID` yerine yaz. Bir iş daha önce eklenmiş tek bir üst işe bağlanır. Zincir oluşturabilirsin. Üst işin doğrulanmış yaması SHA-256 kontrolünden sonra alt işin izole kopyasına aktarılır. Son yama önceki değişiklikleri de içerir. Aynı zincirin tüm yamalarını üst üste uygulama. Üst iş başarısızsa veya Git sürümü değişirse işlem durur. Kuyruk yerel çalışır. Her alt görev en fazla 32 önceki kabul sözleşmesini yeniden sınar. Bir öncekini bozarsa teslim edilmez. `modai --decision istek "Timeout after 10 seconds"` ile kaydedilen karar `modai --recall-decision "Zaman aşımı"` ile bulunur. Eşleştirme güncel sürümler ve sınırlı bir Türkçe-İngilizce kavram sözlüğü kullanır.

`--maintain-memory` yinelenen metinleri, eski sürümleri ve aynı sürümde çelişen açık kayıtları normal aramadan çıkarır. Özgün oturumlar korunur. `--recall` ham kayıtları da gösterir. `--semantic --recall` doğrulanmış sonuçları kullanır. Örneğin `cart@2 timeout 30` ve `cart@2 timeout 60` arasındaki çelişkiyi `cart@3 timeout 45` gibi daha yeni bir açık kararla çöz. Serbest metin kararlarında otomatik hüküm verilmez.

### Birden fazla ajan ve bulut yazıcısı

`--advisors 4` mimari, test, uyumluluk ve güvenilirlik için dört kısa görüş alır. Dosyaları tek ajan düzenler. Güçlü makinelerde sunucu destekliyorsa görüşler eşzamanlı alınabilir. 16 GiB ve altındaki yerel sistemlerde veya dinamik yüklemede sırayla çalışırlar. Bulutta her ek danışman ücretli bir istek oluşturabilir.

```bash
modai --mode orchestra --advisors 4 --isolate --protect-tests \
  --allow-write --trust-project-commands "Fatura yuvarlama hatasını düzelt."
modai --cloud-coder --internet --allow-cloud --allow-write --advisors 3 \
  --trust-project-commands --cloud-token-budget 30000 "Fatura yuvarlama hatasını düzelt."
```

İkinci komut için önce `/cloud setup` ile sağlayıcıyı yapılandır. `--cloud-coder` görevle birlikte proje bağlamını, dosya bölümlerini ve araç çıktılarını seçtiğin API'ye iletir. Hassas projelerde yerel modu kullan. Bütçe denetimi yanıtlar geldikçe yapılır. Eşzamanlı istekler sınırı aşabilir. [API ayarları ve devam ettirme](GUIDE.md#use-an-api-model-as-the-writer).

### ChatGPT ve Claude Code oturumlarını kontrol et

`modai --check-logins --language tr` komutunu çalıştır veya `modai --shell` içinde `/cloud logins` yaz. Komut, resmî istemcilerin oturum türünü boş bir klasörden sorgular. Model çağrısı yapmaz, hesap bilgilerini yazdırmaz ve bulut kullanımını açmaz. En az bir istemci `chatgpt` veya `claude.ai` bildirirse çıkış kodu 0 olur. Her satırı ayrı kontrol et. Oturum kapalıysa kendi terminalinde `codex login` veya `claude auth login` kullanıp yeniden dene.

İsteğe bağlı CLI karşılaştırması sabit bir görevle çalışır ve üyelik kotası tüketebilir. Ortam değişkenlerindeki API anahtarlarını istemciye aktarmaz. İstemci API anahtarı bildirirse, oturum kapalıysa veya türü doğrulanamazsa o deneme durur. `--cloud-coder` ayrı API kimlik bilgileri gerektirir. [Ölçümler ve sınırlar](experiments/native-sessions.md)

### Bulut modellerinin kod kalitesini karşılaştır

MODAI kaynak dizininde aşağıdaki komutlardan birini kullan. İlki yapılandırılmış API anahtarlarıyla, ikincisi oturum açılmış Codex ve Claude komut satırı araçlarıyla çalışır. İkisi de kota harcayabilir. Tek sağlayıcı için `--provider openai` veya `--provider anthropic` ekle. Gerekiyorsa uyumlu Codex çalıştırılabilir dosyasını `MODAI_CODEX_CLI` ile seç.

```bash
python -m scripts.benchmark_cloud --transport api --allow-cloud
python -m scripts.benchmark_cloud --transport cli --allow-cloud
```

Karşılaştırma, proje dosyalarını eklemeden `gpt-6.3-astra` ve `claude-opus-5-5` için aynı iki işlevi ister. Üretilen kodu sınırlandırılmış bir alt süreçte çalıştırır. Geçici bir ortam kullan. İstek süresini, bildirilen token sayılarını, 38 işlevsel kontrolü, aynı kontrollerin yalnızca izin verilen yerleşik işlevlerle sonucunu ve üç ek geçersiz girdiyi karşılaştır. Sonucu modele atfetmeden önce `model_confirmed` alanını denetle. [Ölçülen sonuçlar ve sınırlar](experiments/timeout-retry.md).

### İsteğe bağlı bulut desteği

`modai` içinde `/cloud setup` ile OpenAI, Anthropic, Google veya Groq ve sağlayıcı modelini seç. API anahtarını yalnızca gizli girişe yaz. macOS Keychain kullanılır. Sağlayıcı ücretleri ve hizmet sınırları geçerlidir. Anahtarı görev metnine, web sitesine veya Git'e ekleme.

```bash
modai --auto-mode --allow-write --trust-project-commands --mode orchestra --internet --allow-cloud \
  --cloud-token-budget 10000 --max-hours 4 \
  "Açık kaynak belgelerini araştır ve projedeki uyumluluk hatasını düzelt."
```

Bu örnekte yerel model dosyaları düzenler. Orkestra izin verilen araştırmaları bulut sağlayıcısına devredebilir. Bulut kullanımı her çağrıda zorunlu değildir. `--internet` bu çalıştırmada ağ araçlarını açar. `--allow-cloud` ayrıca izin verir. Gece modunda ücretli bütçe dolduğunda otomatik bütçe artırımı yapılmaz. `--low-memory`, yerel kuyruk ve çevrimdışı seçenekler bulut izniyle birlikte kullanılmamalıdır.

### Gemma ile depoyu denetleme

Güvendiğiniz temiz bir Git deposunda, LM Studio sunucusu çalışırken deneyin. Bu izinle proje kodu, testler ve üretilen girdilerle işlev çağrıları bilgisayarınızda çalışır. MODAI yamayı ayrı Git kopyasında tutar.

```bash
modai --auto-mode --allow-write --trust-project-commands --probe-inputs \
  --mode solo --low-memory --model lmstudio:google/gemma-4-e2b \
  --num-ctx 8192 --cycles 1 --max-hours 0.5 \
  "Tekrarlanabilir bir hata bul ve düzelt. Geçerli davranışı koru. Testleri değiştirme."
```

`--probe-inputs` yerel ve ön planda çalışan genel incelemelerde, Python testlerindeki metin örneklerinin sayısal alanlarını değiştirir. Hata tekrarlanırsa işlevin geçersiz girdi için `None` döndürmesi gerektiği varsayımını sınar. Bu davranışın projeye uygunluğunu ve yamayı `modai --inspect-run RUN_ID` ile gözden geçirin. Bilinen bir hedef için `--acceptance` kullanın.

Pytest için varsayılan süre 600 saniyedir. Temiz teslimde geçmiş süreler ve sistem yüküne göre bu sınır kendiliğinden 900 saniyeye çıkabilir. Süreyi elle belirlemek için komutun başına örneğin `MODAI_PYTEST_TIMEOUT=750` ekleyebilirsin. Korunan Python dosyası sayısı 12'yi aşınca otomatik satır izleme için test seçimi gerekir. `PYTEST_ADDOPTS="-k test_adi"` izleme ve aday aramayı aynı testlere sınırlar. Yayından önce seçimi kaldırıp tüm testleri çalıştırın. [Gerçek depo deneyinin ölçümlerini inceleyin.](experiments/self-audit.md)

## MODAI Local · Yerel ajan orkestrasyonu

**[Kurulum](GUIDE.md#quick-start-on-macos)** · [Düşük bellekle çalışma](#uzun-projeler-için-yerel-kullanım-kılavuzu) · [Deneyler ve sınırlar](experiments/README.md)

### Önce sorunu daralt

Güvendiğin bir Git projesinin kökünde aşağıdaki sırayla başla. LM Studio sunucusunu aç ve Gemma'yı indir. İlk iki komut model üretimi başlatmaz. Görevi küçük tutmak için bir dosya, bir beklenen davranış ve değişmemesi gereken bir kural ver.

```bash
modai --model lmstudio:google/gemma-4-e2b --num-ctx 6144 --estimate "Fix billing.py total"
modai --patterns "billing.py"
modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 6144 \
  --isolate --protect-tests --allow-write --acceptance billing.py:total \
  $'Fix billing.py total. Include discounts. Leave tests unchanged.\ntotal([5, -2]) == 3'
modai --list-runs
modai --inspect-run RUN_ID
```

* **Görev tahmini** aynı model ve görev türündeki son 12 uygun testli yerel kaydın medyan süresini ve token sayısını verir. Aynı dilde en az iki kayıt varsa onları kullanır. Kayıt yoksa iki değer de `null` kalır. RAM planı, LM Studio model dosyasının GiB boyutuna 1 GiB ve 4.096 bağlam tokenı başına 1 GiB ekleyen kaba bir tahmindir. Gerçek tepe bellek kullanımı donanım ve modele göre değişir.
* **Hata örüntüleri** aynı hata ve dilde en az iki onarım gözlemi arar. Kaynak dosya özeti uyuşmayan veya doğrulanamayan önerileri eler. Uzun bellek açıkken en fazla iki örneği ajanla paylaşır. Geçmiş kod kendiliğinden uygulanmaz.
* **Araç kurtarma** yerel yazıcıda `--auto-mode`, `--low-memory` veya `--recover-tools` ile açılır. Kesilen çağrı veya bozuk JSON içeren çağrı grubu bütünüyle atılır. Süre ve bağlam yeterliyse her turda en fazla bir kez yeniden üretilir. İkinci çağrı da bozuksa deneme durur ve oturum kaydı saklanır. Bağlantı zaman aşımının ayrı bir deneme sınırı vardır. [Oturumu inceleyip sürdürme](GUIDE.md#resume-after-an-interrupted-edit) · [Gemma ölçümleri](experiments/self-audit.md)
* **Anlamsal arama** için `modai --semantic --recall "billing.py indirim"` kullan. SQLite ile eşleşen en çok 32 doğrulanmış alıntıdaki sürüm çelişkileri elenir. Yerel `text-embedding-nomic-embed-text-v1.5` ilk üç alıntıyı sıralar. Aramaya dosya veya modül adı ekle. Ek model yüklenemiyorsa sözcük sonuçları korunur. Ham `hits` alanında eksik oturumlar da olabilir.

### Kısmi yamaları testlerle birleştir

İki denemeden biri toplamı, diğeri vergiyi düzelttiyse adayları dosya bazında birleştirmeyi dene. Depo temiz olmalı. İki ile sekiz aday aynı çalışma dizini, Git sürümü, görev metni, korunan testler ve kabul örnekleriyle üretilmiş olmalı. `--alternatives 2` ile bu adayları sırayla üretebilirsin. Komut çıktısındaki gerçek oturum kimliklerini `RUN_A` ve `RUN_B` yerine yaz.

```bash
modai --low-memory --model lmstudio:google/gemma-4-e2b --num-ctx 6144 \
  --alternatives 2 --allow-write "Fix billing.py and tax.py. Preserve and run the tests."
modai --search-patches RUN_A RUN_B --search-budget 12 --allow-write --trust-project-commands
```

1. MODAI önce temiz kopyada pytest hatalarını kaydeder. Mevcut, Git tarafından izlenen Python kaynak dosyaları desteklenir. Aynı dosyadaki değişiklikler için `--granularity function` veya `--granularity line` seç.
2. Her deneme temiz kopyada çalışır. Önceden geçen testler korunmalı, test kimlikleri aynı kalmalı ve en az bir hata çözülmelidir. Tekli adaylardan sonra ikili kombinasyonlar denenir. Varsayılan bütçe 12, üst sınır 64 denemedir. Başlangıç ve son doğrulama bu sayıya dahil değildir.
3. Sonuç tekrar sınanır. Kısmi ilerleme `search.json` içinde kalır. Yalnızca tüm kontroller tekrar geçtiğinde `changes.patch` çıkar. Raporun verdiği yolu kullanarak `git apply --stat YAMA_YOLU` ve `git apply --check YAMA_YOLU` ile incele. Uygulama kararı sende kalır.

### Kabul hatasını kalıcı regresyon testine dönüştür

```bash
modai --regression-tests RUN_ID --allow-write --trust-project-commands
```

Yukarıdaki `--acceptance` örneği gibi başarılı, izole ve test korumalı bir oturumu seç. MODAI, başlangıçta başarısız olan en fazla 16 örneği çıkarır. Her test eski kodda başarısız olup yama uygulandığında geçerse oturum klasörüne `test_modai_regression.py` kaydeder. İnceleyip projenin köküne ekleyebilirsin. Proje komutları ve aday kodları bilgisayarında çalışır. Geçici Git kopyası dosya değişikliklerini ayırır, işletim sistemi düzeyinde güvenlik sağlamaz. Sadece güvendiğin kodla kullan.

### Son ölçümler

16 GiB Apple Silicon sistemde, LM Studio ve Gemma 4 E2B ile çalışıldı. 1.001.740 ve [10.001.833 tokenlık sentetik arşivlerde](experiments/semantic-10m.json), mağaza adına göre daraltılmış aynı 100 sorunun tamamı 2.048 tokenlık bağlamda doğru yanıtlandı. İki gerçek açık kaynak hatasında serbest ilk yanıtlar 0/2, seçeneklerle yapılan ikinci deneme 2/2 sonuç verdi. Eski Gemma önerilerinin çevrimdışı tekrarında 100 iki dosyalı senaryonun 63'ü tamamen, 34'ü kısmen düzeldi. [Yöntem, örnek veriler ve yeniden çalıştırma komutları](experiments/README.md) ölçümlerin kapsamını açıklar.

## Uzun projeler için yerel kullanım kılavuzu

Önce terminalde çalışacağın proje dizinine geç. Yeni bir görev için bir hata, beklenen davranış ve çalıştırılacak test belirt. Bir sonraki adıma geçmeden önce dosya farkını ve test sonucunu kontrol et.

### Sistem sağlık kontrolü

```bash
modai --list-models
modai doctor
```

İlk kurulumda LM Studio sunucusunu aç. Modeli **Model ve parametreler** menüsünden seç ve varsayılan olarak kaydet. Sağlık kontrolü gerçek bir yanıt ve araç çağrısı dener. Otomatik yükleme açıksa sunucu modeli belleğe alabilir. Bellek sınırında çalışan bir bilgisayarda aşağıdaki yönetilen denemeyi kullan.

```bash
modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 6144 doctor
```

### Akıllı model seçimi

MODAI son 250 oturum klasöründe aynı projeye ait kayıtları tarar. Her model ve kapsam için en fazla 12 sonuç kullanır. Model ağırlıklarını değiştirmeden proje deneyiminden öğrenir. Yerel ve bulut kayıtları ayrı değerlendirilir.

**Doğrulanmış proje deneyimi** görev türünü, dili, belirtilen hata sınıfını veya kabul kuralını, yerel bellek modunu ve bağlam boyutunu dikkate alır. Dosya, klasör, dil ve senaryo sırasıyla incelenir. Uygun modeller arasında aynı kapsamda en az iki gözlem ve bir başarı varsa `verified_experience` seçimi yapılabilir. Puan `(başarı + 1) / (deneme + 2)` formülüyle hesaplanır. Eşitlikte önce kanıt sayısına, sonra başarılı görevlerin temiz teslim dışında geçen ortanca süresine bakılır. Yeterli eşleşme yoksa genel proje sonuçları, ölçümler ve kalibrasyon kullanılır.

Aynı modelin aynı sürümde ürettiği aynı yama bir kez sayılır. MODAI yamanın SHA-256 değerini ve başlangıç sürümünü teslim kaydıyla karşılaştırır. Silinen veya değiştirilen yama puan kazandırmaz. Geri alınan bir düzenlemenin başarısız testi hatırlanabilir. Zaman aşımı ve birden fazla modelin birlikte ürettiği sonuç tek bir modele yazılmaz. Bulut anahtarı eksikse başka bir sağlayıcıya geçilmez. Auto Mode yalnızca sağlayıcının kimliğini doğruladığı bulut modeline başarı kaydeder.

Komutlarına güvendiğin bir Git deposunda önce seçimi incele. İkinci komut izole kopyada düzenleme ve test izni verir. Son komutta `RUN_ID` yerine oturum kimliğini yazarak `model_plan.experience` alanına bakabilirsin.

```bash
task="billing.py içindeki KeyError hatasını düzelt. Testleri koru."
modai --explain-model --auto-mode --allow-write --trust-project-commands \
  --low-memory --num-ctx 4096 "$task"
modai --auto-model --auto-mode --allow-write --trust-project-commands \
  --low-memory --num-ctx 4096 --local-first --no-internet "$task"
modai --inspect-run RUN_ID
```

[MODAI deposu deneyi ve sınırları](experiments/project-experience.md) · [Ölçümler](experiments/project-experience.json)

```bash
modai --explain-model "billing.py için testler yaz"
modai --explain-model --cloud-candidate openai:gpt-6.3-astra \
  --cloud-candidate anthropic:claude-opus-5-5 "billing.py için testler yaz"
```

İkinci komut API çağrısı yapmadan açıkça belirttiğin bulut adaylarını karşılaştırır. Veri yetersizse ilk aday seçilir. Gerçek bulut çalışması için [açık izin ve API ayarlarıyla örneği](GUIDE.md#choose-a-writer-using-verified-results) incele. Seçilen API'ye proje içeriği iletilir ve ücret doğabilir. [Sürüm deneyleri](experiments/macos-540.md)

```bash
modai --auto-model --allow-write "Projeyi incele ve hataları düzelt"
```

Bu komut dosya yazma izni verir. `--auto-model` kodlayıcıyı belirler. `--mode auto` ise görevin tek ajanla mı, orkestrayla mı çalışacağını seçer. İlk incelemeyi salt okunur yapmak ve sonra dar kapsamlı bir düzeltme istemek için aşağıdaki sırayı izle.

```bash
modai --no-internet --read-only "Sipariş toplamını hesaplayan fonksiyonu ve ilgili testleri bul."
modai --low-memory --num-ctx 6144 --model lmstudio:google/gemma-4-e2b \
  --auto-rollback --allow-write "pricing.py dosyasındaki yuvarlama hatasını düzelt. Testleri değiştirme ve doğrula."
```

### Proje belleği

```bash
modai --remember "Bu projede TypeScript ve React kullanıyoruz."
modai --memory
modai --graph
modai --graph pricing.py
modai --recall "yuvarlama"
```

**Kalıcı kararlar** için `--remember` kullan. **Uzun görev geçmişi** için görevi `--long-memory` ile başlat. `--low-memory` bu özelliği de açar. Kararları ve mimari özeti `--memory`, dizine alınmış geçmişten kısa alıntıları `--recall` gösterir. Aynı komutlar etkileşimli ekranda `/remember`, `/memory`, `/graph` ve `/recall` olarak da kullanılabilir.

### Performans paneli

```bash
modai --performance
modai --live
modai --list-runs
modai --inspect-run RUN_ID
```

İkinci terminali aynı proje klasöründe aç. `--live` önce çalışan görevi, yoksa son görevi seçer. `--live RUN_ID` ile belirli bir görevi izle. Panel aşamayı, modeli, turu, aracı, değişen dosyaları, doğrulamayı, bağlamı ve token tüketimini iki saniyede bir okur. Ctrl+C yalnızca izlemeyi kapatır. Çıktı dosyaya yönlendirilirse tek görüntü alınır. Panel model çağırmaz.

### 8.192 tokenlık pencereyle uzun süreli çalışma

| Kaynak | Nasıl kullanılır? |
| --- | --- |
| Aktif bağlam | Model tek istekte yalnızca kendi penceresine sığan içeriği görür. Düşük bellek modunda üst sınır 8.192, örnekte 6.144 token. |
| Oturum kaydı | Araç çıktıları ve görev adımları yerel JSONL dosyasına eklenir. Devam ederken son sıkıştırılmış bağlam ve sonraki adımlar okunur. |
| Aranabilir geçmiş | SQLite FTS5, yaklaşık 1.900 karakterlik ve 100 karakter örtüşen parçaları saklar. Yeni kayıtlar dosya konumundan başlayarak eklenir. Ek bir model veya harici veritabanı gerekmez. |
| Geri çağırma | Görev başında ve bağlam sıkıştırılınca anahtar sözcüklerle en fazla dört parça seçilir. Boş bütçeye göre en fazla 1.600 karakter aktarılır. Geçmişteki öneriler güncel dosya ve testlerle kontrol edilir. |
| Proje grafiği | Python tanımları ve yerel importlar ile JS/TS tanımları ve göreli importlar taranır. `used_by` değişiklikten etkilenebilecek dosyaları gösterir. Dinamik importlar ve özel takma adlar eksik kalabilir. Tarama en fazla 600 dosya ve 8 MB kaynakla sınırlıdır. |

Bir milyon tokenlık geçmişi **diskte aramak** mümkündür. Bu, modelin yerel bağlam sınırını büyütmez. `estimated_tokens` değeri karakter sayısının dörde bölünmesiyle tahmin edilir. Anahtar sözcük araması eş anlamlıları kaçırabilir. Uzun projelerde benzersiz özellik, dosya, fonksiyon ve hata adlarını kullan. Kritik kararları ayrıca kaydet.

Arşiv proje yolu ve gizlilik profiline göre ayrılır. Yeni görevler önceki başarılı oturumlardan yararlanır. `--recall` tamamlanmamış kayıtları da gösterir. Geçmişe yalnızca arşiv açıkken dizine alınan mesajlar eklenir. Kararlar ve arama dizini `~/.modai/projects/` altında, oturumlar ve geri alma kopyaları uygulamanın `memory/runs/` dizinindedir. Düz metin kayıtlar kod ve araç çıktılarını içerebilir. Hassas bilgi kaydetme. Ayrı projeler için ayrı dizinler kullan.

### Küçük modelle uzun bir projeyi yönetme

Örnekte bir sipariş hesabındaki hatayı ele alıyoruz. Terminali temiz bir Git deposunun kökünde aç. Örnek dosya adını ve beklenen davranışı kendi projene uyarla. Önce kararları kaydet ve planı model yüklemeden incele.

```bash
modai --remember-architecture "Para tutarları tam sayı kuruş olarak saklanır."
modai --remember-module prices.py "Ara toplam tüm kalemleri içerir. İndirimler negatif tutardır."
modai --knowledge "prices.py"
modai --plan "prices.py içindeki ara toplamı düzelt. Testleri değiştirme. Sonucu doğrula."
```

Düşük bellek için bir kodlayıcı ve tek görevle başla. Aşağıdaki komut güvenilen bir projenin testlerini çalıştırabilir. LM Studio sunucusunun açık, Gemma'nın indirilmiş ve diğer modellerin boşaltılmış olması gerekir.

```bash
modai --model lmstudio:google/gemma-4-e2b --mode solo --low-memory \
  --num-ctx 6144 --model-timeout 600 --autonomous --cycles 2 --max-hours 2 \
  --isolate --auto-rollback --allow-write \
  "prices.py içindeki ara toplamı düzelt. Üçüncü kalem de toplama katılmalı. Testleri değiştirme. Sonucu doğrula."
```

İkinci terminalde aynı proje dizininde ilerlemeyi ve sonuçları incele. `RUN_ID` yerine ekranda görünen görev kimliğini yaz.

```bash
modai --live
modai --inspect-run RUN_ID
modai --knowledge "prices.py"
modai --capabilities
```

#### Sekiz özellik nasıl birlikte çalışır?

1. **Hiyerarşik bellek.** `--remember` proje kararını, `--remember-architecture` mimari kuralı, `--remember-module` dosya veya klasör notunu kaydeder. `--knowledge` son 100 kayıtlı değişiklikten en fazla yedi günlük özeti ve ilgili modülleri gösterir. Dosya adıyla aramada eski bir eşleşme yeni ve ilgisiz kayıtlardan önce gelir. Proje kararları aynı proje yolunda paylaşılır. Modül ve mimari notları arşivin gizlilik profiline bağlıdır.
2. **Görev parçalama.** `--decompose`, `--low-memory` veya `--autonomous` ile inceleme, en çok 12 iş adımı ve son doğrulama izlenir. Türkçe ve İngilizce eylemlerle dosya adları ipucu olarak kullanılır. Açıkça oluşturulması istenen yeni dosya eksikse doğrulama başarısız olur. `changed` dosyada değişiklik olduğunu, `unconfirmed` adımın ayrıca incelenmesi gerektiğini gösterir. Doğal dildeki tüm koşulların sağlandığını anlamak için kabul testleri yaz.
3. **Başarısızlık belleği.** Uzun bellek son 500 hatalı metin eşleşmesini veya örtüşen düzenlemeyi hatırlar. Dosya içeriği ve düzenleme aynıysa tekrar engellenir. Dosya ya da istek değişince yeni deneme yapılabilir.
4. **Anlama göre arama.** LM Studio'da `text-embedding-nomic-embed-text-v1.5` indirilmişse `modai --semantic --knowledge "Oturum kaç dakika açık kalır?"` komutunu dene. Göreve de `--semantic` eklenebilir. En fazla 32 yakın tarihli karar ve onarım arasından üç aday sıralanır. Kodlayıcıya en iyi aday kısa bir ipucu olarak verilir. Arşivin tamamında kelime aramak için `--recall` kullan. Başka bir model açıksa ek model yüklenmez. Nomic yoksa normal yerel bellek kullanılır.
5. **Testlerden öğrenme.** Bir test başarısız olduğunda hata özeti ve sonraki kısa değişiklik kaydedilir. Aynı test takımı geçip görev tamamlanırsa `lessons` alanında görünür. Sonraki görevde ajan benzer örneği kontrol edebilir. Bu işlem model ağırlıklarını değiştirmez. Geçmiş bir onarımı otomatik uygulamaz.
6. **Ayrı Git kopyası.** `--isolate` temiz HEAD'in sığ yerel kopyasında çalışır. Git'in izlemediği bağımlılıklar, ortam dosyaları ve yerel ayarlar kopyalanmaz. Kaynak dizin olduğu gibi kalır. Bu bir işletim sistemi sanal alanı değildir. Testler makinenin izinleriyle çalışır. Başarılı doğrulamadan sonra ajan tarafından değiştirilen dosyalar için `changes.patch` üretilir. Kopya diskte saklanır. Testi olmayan bir projede PASS yalnızca mevcut denetimleri kapsar.
7. **Model yetenek tablosu.** `--capabilities` proje, dil ve görev türüne göre model başına en fazla 12 uygun sonucun başarı sayısını ve başarılı denemelerin medyan süresini gösterir. `--auto-model` aynı dil ve görev türünde en az iki sonuç varsa bu örneklemi genel proje geçmişine tercih eder. Yeterli ölçüm yoksa elle seçilmiş çalışan modeli korumak için `--model` kullan.
8. **Sınırlı otonom devam.** Uygulamanın internet ve bulut kullanımı kapatılır. Her tur sınırında değişmiş dosyaların içerik özeti karşılaştırılır. Yeni içerik veya geçici bellek baskısı varsa en çok `--cycles` kadar ek deneme yapılır (varsayılan 3, aralık 1–12). Baskıda MODAI kendi yüklediği modeli bırakıp 20 saniyeye kadar bekler. Süre bütçesi çağrı başına geçerlidir ve turlar arasında kontrol edilir. Devam eden model isteği veya test süre sınırını aşabilir. Yetki, model yükleme ya da tekrarlanan düzenleme hatasında sınırsız döngüye girilmez.

Etkileşimli ekranda `/plan GÖREV`, `/knowledge SORGU` ve `/capabilities` aynı bilgileri verir. Duraklamadan sonra `modai --autonomous --cycles 1 --low-memory --num-ctx 6144 --resume RUN_ID` ile kayıtlı kopyada devam edebilirsin. Başarılı görevde `--inspect-run` çıktısındaki `patch` yolunu kullan. Önce içeriği ve uygulanabilirliğini incele. Son komut özgün çalışma dizinini değiştirir.

```bash
PATCH="/tam/yol/changes.patch"
cat "$PATCH"
git apply --check "$PATCH"
git apply "$PATCH"
```

### Küçük modellerle uzun proje geçmişi ve değişiklik denetimi

#### Düşük bellekle ilk onarım

Temiz ve güvendiğin bir Git projesinde, önce ilgili dosyaları belirle. Örneğin sepet toplamı yanlış hesaplanıyorsa aşağıdaki komutlarla hangi modüllerin etkilenebileceğini, hangi testlerin bulunduğunu ve model seçimi için yeterli geçmiş olup olmadığını incele.

```bash
modai --simulate billing.py
modai --plan "Fix billing.py and receipt.py"
modai --explain-model "Fix billing.py"
```

`--simulate` yerel Python, JS ve TS içe aktarımlarını ters yönde izler. Doğrudan bağımlılar, dolaylı bağımlılar, ilgili olabilecek testler ve bulunamayan dosyalar ayrı gösterilir. Dinamik yüklemeleri, çalışma zamanı etkilerini ve tüm derleyici takma adlarını tespit edemez. `limited` tarama sınırına ulaşıldığını veya bazı dosyaların atlandığını belirtir. Tarama kaynak kodunu çalıştırmaz.

`--auto-model` aynı görev türünde ve dilde bir model için en az iki kabul sonucu varsa önce aynı `--oracle` kuralındaki son 12 sonucu kullanır. Bu kanıt yoksa önce ilgili dosyayı, sonra aynı alt dizini, ardından proje geçmişini dikkate alır. Her model için en az iki uygun dosya veya dizin gözlemi gerekir. Son 12 uygun sonuç kullanılır. `--explain-model` çıktısındaki `project_scope` kanıtın kaynağını, `project_results` başarı ve deneme sayısını gösterir. Bu seçim model ağırlıklarını değiştirmez. Elle belirtilen model önceliklidir.

```bash
modai --mode solo --model lmstudio:google/gemma-4-e2b \
  --low-memory --dynamic-context --num-ctx 4096 --model-timeout 720 \
  --allow-write --isolate --protect-tests --decompose \
  --acceptance billing.py:total --oracle sum \
  "billing.py içindeki total fonksiyonunu düzelt. İndirim dahil tüm kalemleri topla."
```

- **Dinamik bağlam.** `--dynamic-context` kısa salt okunur görevlerde 2.048, tek dosya onarımlarında 4.096, çok dosyalı veya yoğun görevlerde koşullar elverirse 8.192 token hedefler. Açık modelin bağlamı, kullanıcı sınırı ve bellek baskısı bu hedefi düşürebilir. 4.096 üst sınırıyla 8.192 seçilmez. Seçim görev veya devam girişiminde yenilenir. Araç çıktısı ve yanıt bütçesi her turda ayarlanır. MODAI, LM Studio'da zaten açık olan modeli farklı bir bellek boyutuyla yeniden yüklemez.
- **Hata küçültme.** Yerel kuralı olan başarısız bir kabul örneğinde listeden parçalar çıkarılır ve sayılar küçültülür. En fazla beş turda 80 aday denenir. Küçük örnek ayrı süreçte yeniden başarısız olursa girdi, beklenen sonuç, gerçek sonuç ve gözlenen son kaynak satırı kaydedilir. Bu satır hatanın kesin nedeni olmayabilir. En küçük olası örneğin bulunması garanti edilmez. Özgün kabul testleri korunur. Bu özellik proje fonksiyonunu ek kez çalıştırır. Yan etkisiz fonksiyonlarda kullan.
- **Kanıta dayalı plan.** `--decompose` ve `--low-memory` dosya hedefleri için değişiklik öncesi etki tahmini ve kontrol ölçütleri ekler. `modai --inspect-run RUN_ID` çıktısında `impact_preview`, `context_budget`, `reduced_failure` ve `work_plan` alanlarını incele. Doğrudan dosyaya bağlı kabul testi varsa ilgili adımın `evidence.status` alanı sonucu gösterir. Genel testlerin geçmesi her alt hedefin kanıtlandığı anlamına gelmez. `unconfirmed` kalan hedefleri yama üzerinde kontrol et.

#### Çelişkili proje kararları

```bash
modai --remember-module billing.py "timeout=15"
modai --remember-module billing.py "timeout=30"
modai --distill
modai --review-conflicts --model lmstudio:google/gemma-4-e2b --model-timeout 720
```

İnceleme ajanı en fazla altı açık çelişki için araç kullanmadan açıklama soruları üretir. Belleğe otomatik karar yazmaz. Örneğin 30 saniye geçerli değerse aşağıdaki sürümlü kararı kaydet.

```bash
modai --decision billing-timeout "timeout=30" --affects billing.py
modai --distill
```

Aynı kapsam ve alanda tek bir güncel karar değeriyle uyuşan çelişki `resolved` altında görünür. Eşleşmeyen notlar `conflicts` içinde kalır. Özgün kayıtlar silinmez. Geçmişten getirilen doğrulanmış kısa alıntılarda `billing@2 timeout=30` veya `billing revision 2 timeout 30` gibi açık kayıtlar bulunursa aynı anahtar ve alanın en yüksek sürümü seçilir. Aynı sürümde farklı değerler varsa ikisi de otomatik ipuçlarından çıkarılır. Bu kural arama sonuçlarıyla sınırlıdır. Kalıcı proje kararları için `--decision` kullan. `--recall` ham geçmişi de gösterir.

#### 1M token bellek dayanıklılık testi

MODAI kaynak dizininde çalıştır. Token sayımında isteğe bağlı `tokenizers` paketi ve yerel modelin `tokenizer.json` dosyası kullanılır. Yol, indirilen MLX varyantına göre değişebilir.

```bash
.venv/bin/python -m pip install 'tokenizers>=0.22,<0.24'
TOK="$HOME/.lmstudio/models/lmstudio-community/gemma-4-E2B-it-MLX-8bit/tokenizer.json"
.venv/bin/python scripts/benchmark_million.py --tokenizer "$TOK" --report /tmp/modai-raw.json
.venv/bin/python scripts/benchmark_million.py --tokenizer "$TOK" --resolved --report /tmp/modai-current.json
```

Deney geçici SQLite arşivinde 300 sentetik oturum oluşturur. Her modül için doğrulanmış iki sürüm ve doğrulanmamış bir taslak bulunur. Mesajlar özel başlangıç ve bitiş tokenları hariç tek tek sayılır. Arşiv yeniden açıldıktan sonra 100 sorgu çalıştırılır. Modele yalnızca ilgili kısa kayıtlar verilir. İlk komut iki sürümü de sunar. İkinci komut doğrulanmış sürümleri önceden ayıklar.

12 Aralık 2026 tarihli Gemma 4 E2B denemesinde 1.000.108 tokenlık arşivden 100 güncel kayıt bulundu. Sonuçlara doğrulanmamış taslak girmedi. Ham sonuçlarla model 55/100, sürüm ayıklamasıyla 100/100 doğru timeout değeri verdi. Bu ölçüm açık sürüm numaralı kayıtlar içindir. Modelin tek çağrıda bir milyon token okuyabildiğini veya serbest metindeki tüm kararları hatırlayacağını göstermez.

#### İki dosyalı depo onarım laboratuvarı

```bash
.venv/bin/python scripts/benchmark_repo.py --tasks 10 --report /tmp/modai-repairs.json
.venv/bin/python scripts/benchmark_repo.py --tasks 100 --retry --report /tmp/modai-repairs.json
```

Laboratuvar son Git sürümünden gerçek MODAI modüllerini geçici klasöre alır. Dört üretim dosyasında tanımlanan 20 kontrollü hata, 100 farklı iki dosyalı kombinasyon oluşturur. Önce hatasız kod ve her bozuk çift sınanır. Gemma verilen test ve kod satırına göre sınırlı bir sözlükten yeni değer seçer. İzin verilen değerler yerine konur ve 20 kontrol yeniden çalıştırılır. Modelin serbest metni çalıştırılmaz. Başarı için tüm kontroller geçmelidir.

`--retry` başarısız konumlardaki eski değeri gizler ve benzersiz her konum için bir kez daha öneri ister. Aynı konumun önerisi farklı çiftlerde yeniden kullanılır. İlk sonuçlar `results`, yeniden sınananlar `retested` altında tutulur. Bunlar birbirinden bağımsız 100 gerçek kullanıcı hatası değildir. Aynı raporla aynı Git sürümünde devam edebilirsin. Gerekirse güvendiğin sürümün tam SHA değerini `--revision` ile belirt. Yarım kalan yanıtlar için `--batch 2` kullan.

12 Aralık 2026 tarihinde `google/gemma-4-e2b` ve `659d515` kaynak sürümüyle yapılan bu kontrollü deneyde ilk geçişte 7/100 çift başarılı oldu. Model 200 yanıtın 170’inde hatalı değeri tekrarladı. İkinci geçişte, hatalı değer gizlendiğinde 20 konumdan 13’ü için doğru öneri geldi. İlk geçenler korunarak toplam 47/100 çift bütün kontrolleri geçti. 53 çift başarısız kaldı. Bu nedenle testten geçmeyen bir öneriyi projeye uygulama.

Mevcut dosyalardaki onarım görevlerinde keşif sınırına gelindiğinde ajan kısa bir `edit` işlemi için yönlendirilir. Eksik satırları görmek için `read` ve `grep` kullanılabilir. Salt okunur bir görev bu aşamada yazma moduna geçmez.

Yanıt uzunluk sınırında kesilirse, açıkça sayısal sabit düzenlemesi istenen görevler için ek bir kurtarma adımı vardır. Test koruması ve proje komutu izni açıkken en fazla üç Python dosyasında, dosya başına bir tam sayı değişikliği denenebilir. Model sadece satır konumu seçer. Kaynakta aranacak metni MODAI çıkarır ve yeni değerleri görevde verilen sayılarla sınırlar. Konumlar eşleşmezse düzenleme yapılmaz. Her hedefte değişiklik ve başarılı test gerekir.

Aşağıdaki örnek görevde ilk deneme çıktı sınırına takıldı. Kayıtlı oturum sürdürülürken Gemma iki konumu seçti. Üretilen yamayı temiz bir kopyaya uyguladığımızda test dosyası değişmeden 18/20 olan sonuç 20/20 oldu. Bu tek örnekte değerler görevde açıkça verildi. Bu ölçüm yukarıdaki 100 çiftlik deneyden ayrıdır.

Ajanın dosyaları kendisi okuyup yama üretmesini sınamak için ayrı bir örnek Git projesi oluştur. Hedef klasör yeni olmalı.

```bash
LAB="$(mktemp -d)/task"
.venv/bin/python scripts/benchmark_repo.py --fixture "$LAB"
cd "$LAB"
modai --low-memory --dynamic-context --mode solo --num-ctx 4096 \
  --model lmstudio:google/gemma-4-e2b --model-timeout 720 --model-max-output 512 \
  --allow-write --isolate --protect-tests \
  "Fix modai/core/budget.py and modai/core/reliability.py. The repair phase must target 1024 tokens. Each successful observation should add 10 points. Edit only the two constants, then verify. Do not change tests."
```

### Küçük modellerle hatayı kanıtlama ve kesilen işleri sürdürme

Örnek senaryoda `billing.py` içindeki `total(items)` iki kalemi doğru topluyor. Üçüncü kalem bir indirim olduğunda onu atlıyor. Var olan testler yalnızca iki kalem gönderdiği için hata gözden kaçıyor.

#### Karşı örnek üreten ajan ve otomatik kabul testleri

Güvendiğin temiz bir Git projesinde LM Studio sunucusunu aç. Makinede başka bir model çalışmıyorsa aşağıdaki komut Gemma'yı tek örnek olarak yükler.

```bash
modai --mode solo --model lmstudio:google/gemma-4-e2b \
  --low-memory --num-ctx 4096 --model-max-output 512 --model-timeout 720 \
  --isolate --allow-write --acceptance billing.py:total --oracle sum \
  --counterexamples "billing.py içindeki total fonksiyonu bütün kalemleri toplamalı. Testleri değiştirme."
```

1. MODAI seçtiğin kurala göre altı sınır örneği hazırlar. `--counterexamples` ayrı, araçsız bir yerel model çağrısıyla ek girdi ister. Modelin önerdiği sayı dizisinin biçimi denetlenir. Beklenen değeri yerel kural hesaplar.
2. Kod değişmeden önce örnekler çalışır. Koşu klasöründe `acceptance.json` saklanır. Başlangıçtaki FAIL onarılacak davranışı gösterir. Örneğin `[1, 2, 3, 4]` için sonuç 3 ise beklenen 10 değeri yazıcıya iletilir.
3. Sabit örnekler sonraki doğrulamalarda, görevi sürdürürken ve alternatif yamalar temiz kopyada sınanırken tekrar kullanılır. Yeni geçerli girdi üretilemezse işlem durur. `modai --resume RUN_ID` ile yeniden dene.
4. `modai --inspect-run RUN_ID` içindeki `initial_acceptance` ve son `verification.checks` sonuçlarını karşılaştır. `source` alanı görev örneği için `task`, yerel sınır örneği için `boundary`, model girdisi için `agent` olur.

| Kural | Beklenen Python davranışı |
| --- | --- |
| `sum` | Tek tam sayı listesinin toplamı |
| `gap` | İki tam sayı arasındaki mutlak fark |
| `sorted` | Artan sırada yeni liste |
| `reverse` | Ters sırada yeni liste |
| `unique` | İlk görülme sırasını koruyarak tekrarları kaldırma |

Daha az model çağrısı için `--counterexamples` seçeneğini çıkar. Kendi iş kuralın için `--oracle` yerine ayrı satırlarda açık girdi ve sonuçlar da verebilirsin.

```bash
modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 4096 \
  --isolate --allow-write --acceptance fees.py:fee \
  "fees.py içindeki ücret hesabını düzelt.
fee(0) == 0
fee(120) == 12"
```

Bu sürüm, dosyadan doğrudan içe aktarılabilen senkron Python fonksiyonlarını destekler. Açık örneklerde sabit sayılar (tam sayı), metin, mantıksal değer, None ve kısa listeler kullanılabilir. Projenin kendi kodu ayrı bir Python sürecinde 12 saniye zaman aşımıyla çalışır. Bu işlem işletim sistemi seviyesinde yalıtım sağlamaz. Güvenmediğin proje kodunu çalıştırma. Kabul örnekleri ek kontroldür, bütün olası girdileri kapsamaz.

#### Bellek güvenilirliği ve tekrarlayan hata bağlantıları

```bash
modai --trust-memory "billing.py"
modai --causes "billing.py"
modai --knowledge "billing.py"
```

Uzun bellek açıkken süit sonuçları, düzenlenen dosyaların içerik özetleri ve görevle ilişkilendirilen karar sürümleri kaydedilir. `--trust-memory` güncel kararları ve son 500 hata kaydından gelen ilgili onarımları sıralar. Güncel sürüm veya doğrulanabilen içerik eşleşmesi 35 puan, başarılı gözlem başına 10 puan (en çok 40), son doğrulamanın güncelliği en çok 25 puan getirir. Güncellik her hafta bir puan azalır. Puan sıralama içindir. Bir testin geçmesi, ilgili kararın doğruluğunu tek başına kanıtlamaz.

İçeriği değişmiş dosyanın eski onarımı en fazla 20 puan alır ve yapılandırılmış çözüm ipuçlarından çıkarılır. Ayrı kopyada çalışılmışsa yama uygulanana kadar özgün dosya farklı görünebilir. `valid: null` eski kayıt veya içerik özeti bütçesi nedeniyle eşleşmenin doğrulanamadığını belirtir. Ham oturum alıntıları yine geçmiş bilgiler içerebilir.

`--causes` benzer hata iletilerini gruplar. Koşu kimlikleri, dosyalar, geçmişte testten geçen onarımlar ve ortak kod bağımlılıkları üzerinden incelemeye nereden başlayacağını gösterir. Ortak bağımlılık yalnızca bir ipucudur. Gerçek nedeni yeniden üreterek doğrula.

#### Anlamsal kod haritası ve farklı çözüm arama

```bash
modai --code-map "tutar hesapla"
modai --semantic --code-map "calculate the shopping basket amount"
```

İlk komut isimler, açıklamalar, kısa kod parçaları ve Türkçe/İngilizce kavramlarla arama yapar. İkincisi LM Studio'daki Nomic modelini kullanarak en fazla 32 adayı anlam benzerliğine göre yeniden sıralar. Model kullanılamazsa yerel sözcük araması sürer. Sonuçta dosya, satır, sembol ve arama yöntemi görünür. Tarama Python, JS ve TS ailesiyle ve proje grafiğinin sınırlarıyla kısıtlıdır.

`--alternatives 2` veya `--alternatives 3` önceki adayların kullandığı yapıları sonraki yazıcıya bildirir. Python için yorum, biçim ve belge dizgesi farkları ayıklanarak sözdizimi ağacı karşılaştırılır. Diğer dosyalar bayt düzeyinde karşılaştırılır. Farklı yamalar aynı yapıyı tekrar ederse süre elverdiğince en çok bir ek deneme yapılır. Tıpatıp aynı iki yama ve düşük bellek modu ek deneme başlatmaz. Bu yüzden iki aday isteği üç çalıştırma gerektirebilir. `comparison.json` içinde `distinct_structures` ve varsa `duplicate_of` alanlarına bak. Farklı kod yapıları aynı algoritmayı kullanabilir.

#### Kalıcı görev kuyruğu

```bash
modai --enqueue --acceptance billing.py:total --oracle sum "billing.py toplam hesabını düzelt."
modai --enqueue --independent-review "receipt.py biçimlendirme hatasını düzelt."
modai --queue
modai --queue-run 1 --allow-write --low-memory --num-ctx 4096 \
  --model lmstudio:google/gemma-4-e2b --model-timeout 720
```

Görevler proje ve gizlilik profiline göre `~/.modai/projects/` altında saklanır. `--enqueue` model yüklemez. Kabul ve inceleme ayarlarını ekleme sırasında, model ve kaynak ayarlarını çalıştırma sırasında belirt. Görev metni diskte açık yazı olarak tutulur. Gizli bilgi ekleme.

Kuyruk tek bir ön plan çalışanıyla sırayla ilerler. Her görev kendi Git kopyasını ve yamasını üretir. Önceki yama sonraki göreve otomatik uygulanmaz. Birbirine bağlı işler için önce ilk yamayı incele, uygulayıp kaydet ve sonra yeni görevi ekle. Bilgisayar yeniden başlarsa aynı `--queue-run` komutunu çalıştır. Kayıtlı koşu varsa aynı kimlikle sürdürülür. Yazma yetkisi yeniden açıkça verilir. Sistem kendiliğinden başlamaz. Duraklama, doğrulama hatası veya değişmiş HEAD kuyruğu durdurur. `modai --queue-skip GÖREV_KİMLİĞİ` bir işi dosyalarını silmeden atlar.

Etkileşimli ekranda `/queue`, `/trust-memory`, `/causes` ve `/code-map` ile sonuçları görüntüleyebilirsin.

#### Gerçek modelle kademeli kodlama deneyi

MODAI kaynak deposunda LM Studio ve `lms` ile çalıştır.

```bash
.venv/bin/python scripts/benchmark_live.py --tasks 10 --report /tmp/modai-expressions.json
.venv/bin/python scripts/benchmark_live.py --tasks 100 --report /tmp/modai-expressions.json
```

10, 25, 50 ve 100 görev eşiklerinde birikimli sonuç alınır. Aynı rapor dosyasıyla son kaydedilen gruptan sürer. Tek bir Gemma 4 E2B örneği 4.096 bağlamla en fazla on küçük Python ifade görevini bir çağrıda yanıtlar. Her ifade altı farklı girdiyle, izin verilen işlemleri yorumlayan sınırlı bir değerlendiricide sınanır. Üretilen metin Python kodu olarak çalıştırılmaz. Bu deney kod üretme doğruluğunu ve yanıt sürelerini ölçer. Tam depo onarımını ölçmek için ayrıca gerçek proje testlerini ve izole yama akışını kullan.

### Kararları izleyerek hata düzeltme

Bir hesaplama kuralı değiştiğinde hangi dosyaları ve testleri incelemek gerekir? Aşağıdaki örnekte `test_billing.py`, `billing.py` dosyasını içe aktarıyor. Örnek komutları kendi projenin dosya adlarına uyarla.

#### 1. Karar bağımlılık grafiği

```bash
modai --decision currency "Parayı tam sayı kuruş olarak sakla."
modai --decision cart "İndirimleri negatif tutar olarak toplama kat." \
  --affects billing.py --depends-on currency
modai --impact currency
```

`currency → cart → billing.py → test_billing.py` zincirini incele. Güncellemek için aynı anahtarla tekrar `--decision` çalıştır. Belirtmediğin dosya ve üst karar bağlantıları korunur. Birden fazla yol veya üst karar için ilgili seçeneği tekrarla. Döngüsel bağlantılar reddedilir. `--impact` son beş eski sürümü, alt kararları, dosyaları ve olası testleri gösterir. `limited` alanı tarama sınırlarını bildirir. Python ile JS/TS içe aktarımları statik olarak çözümlenir. Dinamik bağlantılar eksik kalabilir.

Uzun bellek açıkken görevde geçen dosyaların içe aktardığı modüllere bağlı kararlar ve bunların üst kararları da aranır. Kodlayıcının kısa bellek bölümüne ilk üç eşleşme eklenir.

#### 2. Bağımsız doğrulama ajanı

Aşağıdaki düşük bellek ayarlarıyla güvenilir bir Git projesinde tek bir hatayla başla. LM Studio sunucusunu aç ve diğer modelleri boşalt. `--isolate` için temiz bir Git deposunun kökünde olmalısın.

```bash
modai --model lmstudio:google/gemma-4-e2b --mode solo --low-memory \
  --num-ctx 6144 --model-max-output 512 --model-timeout 720 \
  --isolate --protect-tests --independent-review --auto-rollback \
  --autonomous --cycles 1 --max-hours 1 --allow-write \
  "billing.py içindeki total fonksiyonunu düzelt. İki kalemden sonraki indirimler de toplama katılmalı. Testleri değiştirme ve doğrula."
```

Proje kontrolleri geçince aynı yerel model ayrı bir konuşmada görevi, ilgili kararları, değişen dosyaları ve kontrol sonuçlarını inceler. Bağımlılık grafiğinde bulunan en fazla iki ilgili testten ilk 1.200 baytı da bağlam elverdiğince görür. Böylece örnek girdileri ve beklenen sonuçları kontrol edebilir. Yazıcının konuşmasını veya başarı iddiasını görmez. Araç kullanamaz. İkinci bir model yüklemez. Aynı model iki aşamada da benzer hatalar yapabilir. Bu nedenle kabul testleri önemlidir.

Olumsuz, eksik veya okunamayan inceleme sonucu yama teslimini durdurur. İncelemeye sığmayan değişiklikleri daha küçük görevlere böl. İnceleme için değişen metin dosyalarının tamamı gönderilir. Toplam sınır bağlama göre en çok 10.000 bayttır. Kontrol sonuçlarını `modai --inspect-run RUN_ID` ile incele. Geri alma çalıştıysa sonuçlar `rollback.failed_checks` alanındadır.

#### 3. Otomatik bellek birleştirme

```bash
modai --remember-module billing.py "rounding=half_even"
modai --distill
```

Uzun bellek yeni bir görev hazırlarken tekrarları birleştirir, adlandırılmış kararların en güncel sürümünü seçer ve tekrarlanan başarılı onarımların sayısını çıkarır. Aynı kapsamda `alan=değer` veya `alan: değer` biçimindeki farklı değerler `conflicts` altında tutulur ve normal modül/mimari ipuçlarından çıkarılır. Serbest metinde her çelişkiyi algılayamaz. Ham kayıtlar silinmez. Sık değişen kurallar için sürümlü `--decision` kullan. Etkileşimli komutlar `/impact ANAHTAR` ve `/distill` ile aynı görünümleri açar.

#### 4. Dinamik bağlam bütçesi

`--low-memory` veya `--adaptive-resources` ile inceleme sırasında geçmişe ve araç çıktılarına daha fazla yer açılır. Uygulama sırasında üretim payı artabilir. Onarım sırasında geçerli hatalar önceliklidir. Kullanıcının yanıt sınırı korunur. `modai --live` görünümünde `output`, `history` ve `tool` alanları ilgili tur için hedeflenen token bütçelerini gösterir. Karakterlerden hesaplanan değerler yaklaşıktır.

#### 5. Test bütünlüğü koruması

`--protect-tests` başlangıçta tanınan testlerin ve yaygın proje yapılandırmalarının SHA-256 özetini alır. Ajanın dosya araçları bu dosyaları değiştiremez. Kontrollerden önce ve sonra, ayrıca bağımsız incelemenin ardından bütünlük yeniden denetlenir. Koruma mevcut dosyalarla sınırlıdır. Yeni testler eklenebilir. Özel test düzenlerini ve dış süreçlerin tüm etkilerini kapsamaz. Test betikleri makinenin izinleriyle çalıştığı için yalnızca güvendiğin projelerde kullan.

#### 6. İki veya üç çözümü karşılaştırma

```bash
modai --model lmstudio:google/gemma-4-e2b --low-memory --mode solo \
  --num-ctx 6144 --model-timeout 720 --alternatives 2 --allow-write \
  "billing.py içindeki indirim hesaplamasını düzelt. Mevcut API aynı kalsın."
```

Adaylar aynı temiz Git sürümünden ayrı kopyalarda sırayla üretilir. Her aday farklı bir yaklaşım önerisi alır. Aynı çözüm birden çok kez çıkabilir. Test koruması ve dosya izolasyonu otomatik açılır. Geçerli bir proje testi, kabul testi veya tarayıcı kontrolü bulunmalıdır. Başarılı her yama başka bir temiz kopyaya uygulanır ve kontroller tekrarlanır. Geçenler arasında değişen satır sayısı, dosya sayısı ve yama boyutu sırasıyla karşılaştırılır. Sonuçtaki `selected.patch` önerilen yamadır. Kendiliğinden uygulanmaz. Son adayın klasöründeki `comparison.json` tüm sonuçları içerir. Her aday ek zaman ve disk alanı gerektirir. İlk denemede tek çözüm tercih et.

#### 7. Uyarlanabilir kaynak yönetimi

Düşük bellek modunda bu özellik otomatik çalışır. Diğer yerel çalıştırmalarda `--adaptive-resources` ile açabilirsin. Yüklemeden önce ölçülen kullanılabilir bellek düşükse bağlam hedefi düşürülür. Turlar arasında bellek, etkin takas, bağlam doluluğu ve son yanıt süresi izlenir. 90 saniyeyi aşan yanıtın ardından sonraki üretim bütçesi en çok 1.024 tokendir. Otomatik ayar, açık bir modeli tur ortasında yeniden yüklemez. Sistem ölçümleri yoksa sabit sınırlardan yararlanır. Uzun işlerde önce `modai --live`, kesintiden sonra `modai --inspect-run RUN_ID` kullan.

#### 8. Uzun proje dayanıklılık deneyi

MODAI kaynak deposunda çalıştır:

```bash
.venv/bin/python scripts/benchmark_continuity.py --tasks 1000
```

Bu tekrar üretilebilir deney, geçici bir projede 1–1.000 görev yürütür. Her 25 görevde bir üst karar yenilenir. Güncel kararın gelişi, yinelenen hatanın engellenmesi, gerçek dosya düzenlemeleri, korunan başlangıç dosyası ve ilk kaydın arşivden geri gelmesi ölçülür. Model yanıtları betikle üretilir. Bellek ölçümü yalnızca Python sürecine aittir. Gerçek model başarısını değerlendirmek için yukarıdaki Gemma görevini ve kendi proje testlerini kullan.

### Az bellekle güvenilir çalışma

- `--low-memory` LM Studio için dinamik yüklemeyi ve uzun belleği açar, uygulamanın internet araştırmasını ve bulut kullanımını kapatır. Bir yanıta en fazla 2.048 token ayrılır. Proje betiklerinin ağ erişimi işletim sistemi düzeyinde engellenmez.
- `--dynamic-load` tek başına da kullanılabilir. Yerel LM Studio sunucusu, varsayılan 1234 portu ve terminalde çalışan `lms` komutu gerekir. Model önceden indirilmiş olmalıdır. Tüm seçili modeller LM Studio kimliği kullanmalıdır. Ollama için `--low-memory` tek başına yeterli.
- MODAI kendi yüklediği modele benzersiz kimlik ve bir işlem yuvası verir. Model değişirken ve görev biterken kendi örneğini boşaltır. Dışarıdan yüklenen aynı modeli mevcut ayarlarıyla kullanabilir. Başka bir model açıksa onu kapatmadan duraklar. Model geçişi için LM Studio'da gereksiz modelleri önceden boşalt.
- `--auto-rollback` açıkken ajan, yazma, ekleme ve düzenleme araçlarıyla değiştirdiği dosyaların önceki baytlarını saklar. Proje testi veya tarayıcı denetimi geçtiğinde yeni kontrol noktası oluşur. Son doğrulama başarısız olur ve görev müdahale gerektirirse henüz doğrulanmamış değişiklikler geri alınır. İlk başarılı kontrolden önce başlangıç durumu kullanılır. Dışarıdan değişmiş bir dosya algılanırsa geri alma durur. Duraklatma sırasında dosyalar korunur.
- Geri alma dosya başına atomiktir. Testlerin, kabuk komutlarının veya diğer süreçlerin yazdıkları ve yeni klasörler kapsam dışındadır. Önceden var olan 8 MB üzerindeki dosyalar bu modda değiştirilmez. Uzun çalışmalarda ayrıca Git kontrol noktaları oluştur.

### Sorun giderme

| Belirti | İlk adım |
| --- | --- |
| Model görünmüyor | `modai --list-models` ve `lms ps` ile sunucuyu ve tam kimliği kontrol et. `modai doctor` ile yanıt ve araç desteğini dene. |
| İlk yanıt çok yavaş | LM Studio'da model durumunu ve `modai --live` ekranını kontrol et. Yanıt süresi aşılırsa `modai --model-timeout 600 --resume RUN_ID` ile sürdür. |
| Yükleme sırasında motor kapanıyor veya mimari tanınmıyor | LM Studio çalışma zamanı ile model biçiminin uyumluluğunu kontrol et. Çalıştığı doğrulanmış bir modele geçmek için `modai --model lmstudio:google/gemma-4-e2b --low-memory --num-ctx 6144 --resume RUN_ID` kullan. |
| Bellek baskısı veya takas nedeniyle durakladı | Diğer ağır uygulamaları ve kullanmadığın modelleri kapat. `modai --low-memory --num-ctx 6144 --resume RUN_ID` ile aynı görevi sürdür. Baskı sürerse daha küçük model seç. |
| Bağlam doluyor | `modai --compact RUN_ID` komutunu duraklatılmış bir görev için çalıştır. Ardından `modai --long-memory --resume RUN_ID` kullan. Dosya ve işlev adlarını belirterek işi küçük adımlara böl. |
| Test çalışmadı | `modai --inspect-run RUN_ID` içindeki kontrolleri incele. Orkestrada proje komutlarına yalnızca betikleri inceledikten sonra `--trust-project-commands` ile izin ver. |
| Geri alma durdu | Dosya farkını `git diff` ile incele. `rollback` kaydındaki dosya ve hata bilgilerini kontrol et. Dışarıdan yapılan değişikliği koru. |

## Yerel modelleri aynı kodlama görevinde karşılaştırma

Depo kökünde aşağıdaki komutu çalıştır. Model adlarını `modai --list-models` çıktısından al. Aynı komutta Ollama ve LM Studio kimlikleri kullanılabilir.

```bash
.venv/bin/python scripts/benchmark_models.py --python-repair \
  --model 'lmstudio:MODEL_A' --model 'lmstudio:MODEL_B' --repeat 3

# Gemma 4 E2B ile üç görevi sırayla çalıştır
modai --model lmstudio:google/gemma-4-e2b doctor
.venv/bin/python scripts/benchmark_models.py --scenario all --model lmstudio:google/gemma-4-e2b
```

Her deneme yeni bir geçici klasörde başlar. Tek görev için `--scenario repair`, `--scenario multi` veya `--scenario compat` kullan. Eski `--python-repair` seçeneği de ilk görevi çalıştırır.

| Görev | Bağımsız kabul ölçütü |
| --- | --- |
| Hata onarımı | Yalnızca kesişen aralıkları birleştirir, girdi listesini korur. |
| Çok dosyalı değişiklik | Fiş çıktısı toplamı ikinci modüldeki fonksiyondan alır. Kontrol, fonksiyonu farklı bir değer döndürecek şekilde değiştirerek bağlantıyı sınar. |
| Geriye uyumluluk | Yeni parametre yalnızca adıyla verilebilir. Eski çağrılar ve varsayılan sonuç korunur. |

Başarı için oturum tamamlanmalı, proje testleri ve bağımsız kontroller geçmeli, özgün test dosyası korunmalı ve kapsam dışında dosya eklenmemelidir. İnternet ve bulut kapalıdır. **Model ve parametreler** menüsünde modelin üzerine gel veya `modai --list-models` çalıştır. Her model kimliği ve görev için son grubun özeti `~/.modai/benchmarks/` altında saklanır. Başarı oranından sonraki sayılar başarılı denemelerin medyan süresi ve token tüketimidir.

Terminalde yolu gösterilen `summary.json` her model için başarı sayısını, toplam denemeyi ve başarılı denemelerin medyan süresini, ilk dosya değişikliğine kadar geçen süreyi ve yerel token kullanımını içerir. Modelleri seçerken önce kaç denemenin geçtiğine bak. Tek başarılı koşudan genel bir hız sıralaması çıkarmak için yeterli veri elde edilmez.

## Yerel ajan orkestrasyonu

Proje klasöründe `modai` yazıp **Model ve parametreler** menüsünü aç. Otomatik seçimi, yedek kodlayıcıyı ve bağımsız incelemeyi ayrı ayrı açabilirsin. **Seçili modeli varsayılan yap** bu tercihleri de yerel config.json dosyasına kaydeder. Önce tek modelle başlamak için aşağıdaki komutu kullan.

```bash
modai --model lmstudio:google/gemma-4-e2b --no-internet --allow-write "Hatalı toplam hesabını düzelt ve test et"
modai --remember "Fiyatlar kuruş cinsinden tam sayı tutulur."
modai --memory
modai --auto-model --no-internet --allow-write "pricing.py içindeki hesap hatasını düzelt"
modai --performance
```

### Kodlayıcı ve inceleme modeli

`--auto-model` görev metninden geriye uyumluluk, çok dosyalı değişiklik veya hata onarımı türünü tahmin eder. Aynı proje ve görev türünde model başına son 12 uygun sonucu kullanır. Başarılı proje testleri veya tarayıcı kontrolleri ve tamamlanma durumu birlikte değerlendirilir. Salt okunur, bulutlu, yedek modele geçmiş veya bağımsız incelemeli görevler tek model puanına katılmaz. Son karşılaştırma grubunun ağırlığı en fazla altı deneme, her proje sonucunun ağırlığı iki denemedir. Eşitlikte kanıt miktarı, ardından medyan süre kullanılır. Karşılaştırma başarısı bulunmayan bir model için en az iki proje sonucu ve en az bir başarı gerekir. Uygun başarılı ölçüm yoksa seçili modeli korur. Elle verilen `--model` önceliklidir. Ölçümler donanım veya yükleme ayarları değişince eskir. Karşılaştırmayı aynı koşullarda tekrarla.

Kalibrasyon dışındaki standart otomatik seçimde, Auto Mode kapalıyken ikinci başarılı model yedek olabilir. Elle de yedek belirleyebilirsin. Tekrarlanan boş veya hatalı araç yanıtları, geçici bağlantı denemelerinin tükenmesi ya da başarısız onarım sınırı sonrasında en fazla bir kez aynı oturumdan devam edilir. Dosyalar, izinler ve toplam token sayısı korunur. Bellek baskısında ölçülmüş daha küçük bir modele geçiş istisnası dışında, duraklatma veya proje komutu izninin eksikliği model değişimini tetiklemez. `modai --inspect-run RUN_ID` çıktısındaki `model_plan` alanında seçim ve geçiş nedeni görünür.

```bash
# MODEL_B ve MODEL_C yerine --list-models çıktısındaki farklı kimlikleri yaz.
modai --model lmstudio:google/gemma-4-e2b --fallback-model lmstudio:MODEL_B \
  --review-model lmstudio:MODEL_C --no-internet --allow-write --trust-project-commands \
  "Hesap hatasını düzelt, mevcut API'yi koru ve test et"
```

Yazma izni verilen görevlerde `--review-model` orkestrayı etkinleştirir. İnceleme için kodlayıcılardan farklı bir model kimliği gerekir. İnceleyici yalnızca değişen dosyalardan sınırlı alıntılar ve doğrulama özeti alır. Araç kullanamaz. Engelleyici bulgu varsa kodlayıcıya bir onarım hakkı verilir ve inceleme tekrarlanır. Proje testlerini orkestrada çalıştırmak için yalnızca güvendiğin projelerde `--trust-project-commands` kullan. Modeller sırayla çağrılır. Sunucu birden fazla modeli bellekte tutabilir. 16 GB makinelerde LM Studio yükleme ve boşaltma ayarlarını kontrol et.

### Bağlam, kalite ve performans

- **Proje belleği** klasörün tam yoluna göre ayrılır. `/remember` ile eklenen son 20 karar yerel `~/.modai/projects/` dizininde tutulur. Yeni görevlerde en yeni beş karar, ana dizinler, bağımlılık adları ve son üç doğrulanmış değişikliğin dosya adları sınırlı uzunlukta kullanılır. `/memory` bu bağlamı gösterir. Kararlara gizli bilgi yazma.
- **Bağlam yönetimi** dosya listesinde görevde geçen yolları öne alır. Uzun oturumlar sıkıştırılırken asıl görev, kabul ölçütleri, son yönlendirme ve son hata korunur.
- **Python denetimi** değişen ve en fazla 512.000 bayt olan Python dosyalarında sözdizimini ve aynı kapsamda yinelenen dekoratörsüz fonksiyonları denetler. Bunlar testler geçse bile onarım gerektirir. Olası kullanılmayan importlar, ulaşılamayan satırlar ve dosya kapsamı uyarıları tek başına teslimi engellemez.
- **Görsel denetim** statik site kontrolleri geçtikten sonra mobil ve masaüstü ekran görüntülerini görsel destekli yerel modele gönderir. Aynı görüntü için sonuç tekrar kullanılır. Değişen görüntüler en fazla iki kez incelenir. Somut kusurlar onarıma döner. Görsel model veya geçerli yanıt yoksa sonuç `UNAVAILABLE` olur. Bu durumda tarayıcı testleri kendi sonuçlarını korur.
- **Performans** menüden veya `/performance` ile açılır. En yeni 250 oturum dizininde bu projeye ait tamamlanan ve dikkat gerektiren görevler taranır. Başarı için hem tamamlanma hem doğrulama gerekir. Süre görev medyanı, token sayısı yerel toplamdır. RAM bilgisi sistemin o anki ölçümüdür. Yedek ve inceleme modelleri ayrı kombinasyonlar olarak gösterilir.
