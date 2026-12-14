# Kalıcı doğrulama belleği ve temiz teslim deneyi

14 Aralık 2026 · 16 GiB Apple M1 Pro · Python 3.12.11

## Proje eski bir hatayı nasıl hatırlıyor?

Önceki sürüm son 250 oturum içinde o projeye ait doğrulanmış karşı örnekleri arıyordu. Başka projelerde çalışmak, uzun süre ara verilen bir projeyi bu aralığın dışına çıkarabiliyordu.

Artık başarılı ve yalıtılmış tek dosyalık Python incelemelerinin en fazla 64 tanesi proje dizini ve gizlilik profiline göre ayrı olarak dizine eklenir. Her kayıt, oturum kimliğiyle adlandırılan özel bir dosyadır. İçinde kaynak yolunun ve kesinleşen oturum kaydının SHA-256 özetleri bulunur. Yeni dizine kaynak kod, model çıktısı veya komut yazılmaz. Asıl kayıt ve yama yerinde kalmalıdır. Sınır dolduğunda en eski dizin girdisi kaldırılır. Oturumlar ve yamalar korunur.

1. MODAI değişen dosyanın önceki incelemelerini bulur. Profil, korunan test içeriği, oturum kaydı, temel sürüm ve dışa aktarılan yamanın özeti denetlenir.
2. Hatayı daha önce gösteren en fazla iki test, adayın dört öncelikli testi arasında öne alınır. Diğer testler değişen işlevlerin bağımlılık grafiğinden seçilir. Kullanıcı bir pytest filtresi veya keşif sınırı belirlediyse bu ek sıralama kullanılmaz.
3. Desteklenen karşı örnekler, temiz teslimde en fazla altı ayrı kontrol olarak yeniden çalışır. Şimdiki görevde yinelenmiş olanlar ikinci kez seçilmez. Normal bir testin geçmişte başarılı olması, desteklenmeyen bir karşı örneğin doğrulandığı anlamına gelmez.
4. Teslim için tüm test paketi, dosya bütünlüğü ve varsa kabul örnekleri tekrar doğrulanır. Başarısız veya gözlenemeyen bir karşı örnek teslimi engeller.

[Bellek testleri](../../tests/test_boundary_memory.py) başka projelerin 251 oturum açmasını, eski dosya özetini, değiştirilmiş yamayı, değiştirilmiş korunan testi ve saklama sınırını kapsar. İlk entegrasyon denemesinde son rapor satırının başarısız öncelik testi olduğunu varsaymıştık. Son satır dosya bütünlüğü kontrolüydü. Test artık denetimleri adlarına göre buluyor ve reddedilen bir yamada da bütünlük kontrolünün geçtiğini ayrıca doğruluyor.

Gerçek bir önceki MODAI oturumunu yeni dizine ekleyip sürüm değiştikten sonra tekrar okuduk. İki test kimliği öncelik için seçildi. Üç davranış kontrolü (`search_rows`, `exact_width`, `partial_row`) [yeni kodun](https://github.com/WeAreTheArtMakers/modAI-local/commit/cf95a6738f4a8ec2869690f1b7b19a579ae9c620) temiz kopyasında yeniden çalıştı ve üçü de geçti. Korunan dosyalar ve Git çalışma ağacı değişmedi.

## Tek işçili doğrulamada ne değişti?

Büyük paketlerde pytest birçok alt Python süreci başlatabiliyor. Önceki sürüm sadece paralel doğrulamada Python ve pytest bileşenlerini önceden derliyordu. Yeni sürüm en az 40 korunan Python dosyası bulunan tek işçili teslimlerde de bu hazırlığı yapabiliyor. 15 saniyeden az süre kalmışsa hazırlık atlanıyor.

Önbellek komuta özeldir. Yalıtılmış Python yorumlayıcısı kaynak özeti denetlenen bayt kodunu geçici dizine yazar. Proje dosyaları önceden derlenmez. Kaynakla eşleşmeyen veya hazırlanması başarısız olan önbelleğe güvenilmez. Hazırlık süresi zaman bütçesine dahildir. Sonuçlar saklanıp sonraki teslimde başarı olarak kullanılamaz.

```bash
modai --performance
modai --inspect-run RUN_ID
MODAI_DELIVERY_WORKERS=1 modai --verify-delivery RUN_ID --trust-project-commands
```

Komutları asıl oturumun açıldığı temiz Git dizininde çalıştır. Yalnızca güvendiğin projenin komutlarına izin ver. Yeniden doğrulama için ilk sürüm ve yama özeti eşleşmelidir. Tekrar çalıştırma, kendi sonuçlarını yazdırır ve ilk teslim raporunu değiştirmez.

## Aynı yamanın süre karşılaştırması

[İlk deneyin](learned-delivery.md) hedefi [77a6115](https://github.com/WeAreTheArtMakers/modAI-local/tree/77a6115301c75e8b3fa7772a6658edde1c49aa8f) sürümüydü. Aynı dizinde aynı yama, aynı 690 test, aynı üç karşı örnek ve tek pytest işçisiyle yeniden denendi. Yamanın SHA-256 özeti `2225bc7f5c70c84be24a942ab87c6b24fc1daad9e0a4cd1cf63b42a3d9abf482` idi.

| Aşama | Önce | Yeni tek işçili koşu |
| --- | ---: | ---: |
| Temiz kopyayı hazırlama | 1,230 sn | 1,943 sn |
| Üç karşı örneği tekrarlama | 5,537 sn | 6,378 sn |
| Pytest aşaması | 843,098 sn | 822,449 sn |
| Toplam temiz teslim | 850,475 sn | 832,002 sn |
| Filtresiz test sonucu | 690/690 | 690/690 |

[Tek işçili tekrarın JSON çıktısı](delivery-690-serial.json) ile ilk raporda sürüm, yama özeti, işçi sayısı, komut listesi, denetimler ve sonuçları eşleşti. Tekrar çalıştırmada süre geçmişi 900 saniyelik bütçeyi seçti. `pytest_runtime` değeri `checked_hash` oldu. Ölçülen fark **18,473 saniye (%2,17)**. Bu tek çift ölçümde sistem yükü değişti. İlk çalışmada işçi sayısı otomatik seçildi, ikincisinde aynı sayı elle sabitlendi. Farkın tümünü önbelleğe bağlamak veya başka projelere genellemek mümkün değil. Daha önceki %94, temiz teslimin o görevin uçtan uca süresi içindeki payıydı.

## Auto Mode ile çalışma dizini deneyi

Hedef [c462f64](https://github.com/WeAreTheArtMakers/modAI-local/tree/c462f64a24eeccd201de1244e8a3fa47cbd6641f) sürümünün temiz bir kopyasıydı. Yeni inceleme kodu bu kopyanın dışındaki MODAI kurulumunda çalıştı. Hedefe hata, dosya veya test eklenmedi. Kullanıcı komutunda hata türü, dosya, test adı ya da örnek girdi yoktu.

```bash
unset PYTEST_ADDOPTS MODAI_DELIVERY_WORKERS MODAI_REVIEW_MAX_TESTS MODAI_PYTEST_TIMEOUT
export MODAI_HARNESS_MAX_TURNS=8
modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 \
  --cycles 4 --model-timeout 90 --model-max-output 384 --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen birden fazla hatayı bul, yeniden üret, en küçük doğru düzeltmeleri yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

[Konum kontrolü](../../modai/quality/relocation.py) bir varsayımı sınar. Projenin göreli dosya listesi, projeyi farklı bir üst dizine koyunca değişmemelidir. MODAI, mevcut bir testteki gerçek listeleme çağrısından küçük bir dizin yapısı elde eder. Dosya içeriklerini kopyalamaz. Boş dosyalardan oluşan geçici bir ağaçta önce asıl sonucu tekrar elde etmesi gerekir. Ardından yöntemin dışlama kümesindeki adları üst dizin olarak kullanır. Aynı adların proje içindeki kopyaları hâlâ dışarıda kalmalıdır.

İnceleme altyapısı, korunan `test_internal_benchmark_paths_are_hidden` testini seçti. Normal test geçti. Testte gözlenen `ls` ve `find` çağrıları başka bir üst klasör altında çalıştırıldığında iki tutarsızlık görüldü. İkisi de ikinci bir temiz kopyada tekrarlandı.

**Kök neden.** Her iki yöntem, dışlama kurallarını tüm mutlak dosya yoluna uyguluyordu. Örneğin `/work/build/app/src/main.py` dosyası, proje kökü `/work/build/app` olduğu hâlde görünmüyordu. Düzeltmeden sonra denetim yalnızca `src/main.py` üzerinde yapılır. Proje içindeki `src/build` gibi dizinler yine dışarıda kalır.

| Deneme | Toplam yerel token | Sonuç |
| --- | ---: | --- |
| 1 | 1.009 | İlk konum için ifade kabul edildi. İkinci konumda geçerli bir öneri çıkmadı. Dosya değişmedi. |
| 2 | 703 | İlk konumda geçerli ifade alınamadı. Dosya değişmedi. |
| 3 | 164 | Modelin tek ifadesi iki ayrı konumda doğrulandı. İki düzenleme aynı dosyaya tek işlemde yazıldı. |

İlk denemeden sonra aynı sınıf ve dosyadaki ikinci filtre için ilk ifadeyi yeniden değerlendirme desteği eklendi. İkinci denemeden sonra istem, sözdizimi ağacında belirlenen döngü değişkeni ve istenen göreli yol işlemiyle sınırlandırıldı. Çalışma alanları ve başarısız oturum kayıtları korundu. İki konum için de geçerli aday üreten üçüncü koşuda 144 girdi ve 20 çıktı tokeni kullanıldı. Üç denemede toplam 1.876 yerel token harcandı. Bulut modeline istek yapılmadı. Çevrimiçi araştırma açık olduğu için pytest belgelerine ve PyPI'a erişildi.

**Deneyin sınırı.** LM Studio üzerinde otomatik seçilen Qwen2.5 Coder 1.5B Instruct, 4.096 token bağlamla çalıştı. Yeni konum denetimi bu çalışmadan önce MODAI'ye eklendi. Görevde hedef dosya veya örnek girdi verilmedi. Altyapı belirli Python listeleme yöntemlerini tanıyor, modeli `pathlib` ile göreli yol hesaplamaya yönlendiriyor ve ürettiği ifadeyi sözdizimi ağacında denetliyor. Bu, genel amaçlı ve yönlendirmesiz hata keşfi ölçümü değildir.

İlk denemelerden bağımsız eklenen [regresyon testlerinde](../../tests/test_workspace_relocation.py) iki araç da orijinal kodla başarısız oldu. Yama uygulandıktan sonra aynı iki test ve diğer dört kontrol geçti (0,69 sn). Bunlar farklı çalışma dizinlerini, gerçek proje içi dışlamaları, farklı döngü değişkenlerini ve geçersiz bir ikinci öneri geldiğinde ilk düzenlemenin de iptal edilmesini kapsıyor. Aday aşamasında ayrıca seçilen dört test 1,73 saniyede geçti.

## Sürüm kontrolleri

[Yamanın uygulandığı geliştirme dalında](https://github.com/WeAreTheArtMakers/modAI-local/actions/runs/49199305584) Ubuntu 24.04 ve Python 3.13 ile **724 test 274,13 saniyede** geçti. Hedef sürümde 709 test vardı. Bu çalışmada 15 yeni test eklendi. GitHub süresi, farklı makinede ve farklı test paketiyle ölçüldüğü için Mac'teki hız karşılaştırmasına katılmadı.

Auto Mode tarafından üretilen iki satırlık yamanın SHA-256 özeti `d3f46a040ef3fb0564131f34727ff62cf032fc9f9897a27f2e7dea09f461c1b2`. [Kod değişiklikleri](https://github.com/WeAreTheArtMakers/modAI-local/commit/cf95a6738f4a8ec2869690f1b7b19a579ae9c620) yamanın yanı sıra bellek, doğrulama ve test altyapısını da içeriyor.

### Tek işçili Auto Mode teslimi

Üçüncü denemede adayın iki davranış kontrolü, Python kalite kontrolü ve dosya bütünlüğü temiz kopyada geçti. Sistem yükü nedeniyle tek pytest işçisi seçildi. Ön hazırlık dahil 900 saniyelik pytest bütçesi doldu. Test alt sürecine kalan süre 896 saniyeydi. Temiz teslim 907,766 saniyede `FAIL` sonucuyla durdu. MODAI yamayı teslim edilmiş saymadı ve özgün oturum kaydını korudu.

Aynı çalışma dizininde yalıtılmış adayın SHA-256 özeti yeniden hesaplandı. Kayıtla eşleşen yama için yeni model çağrısı yapmadan aşağıdaki komut kullanıldı. Bu seçenek yalnızca birbirinden bağımsız test dosyaları için uygundur.

```bash
MODAI_DELIVERY_WORKERS=2 modai --verify-delivery RUN_ID --trust-project-commands
```

**İki işçili tekrarın sonucu PASS.** [Kaydedilen tekrar doğrulama çıktısı](delivery-709-recheck.json) ilk Git sürümünü, yama özetini, denetimleri ve süreleri içerir.

| Ölçüm | Sonuç |
| --- | ---: |
| Karşı örneklerin yeniden çalıştırılması | 2/2 geçti · 2,960 sn |
| Pytest, dosya başına işçi ataması | 709/709 geçti · 712,708 sn |
| Temiz teslim | 719,637 sn |
| Komutun toplam süresi | 721,70 sn |

İlk deneme tamamlanmadığı için iki işçinin yüzdesel hız kazancı bu karşılaştırmadan hesaplanamaz. İki işçi elle seçildi. Zamanlayıcı son zaman aşımını tanıdı ve 900 saniyelik bütçeyi korudu. Bu ölçüm, tek işçili 690 test deneyinden farklı bir hedef sürümde yapıldı.

İlk oturumun kayıt özeti tekrar öncesi ve sonrası aynıydı. Durum `needs_attention` olarak kaldı. Kurtarma komutu kendi sonucunu üretir, ilk oturumu başarılı olarak yeniden yazmaz ve ilk oturum için `changes.patch` oluşturmaz. Bu nedenle ilk oturum otomatik olarak başarılı doğrulama belleğine eklenmedi. [Yayımlanan kodda](../../modai/tools/coding.py) iki düzenlemenin bulunduğu da doğrulandı.

[README](../../README.md) · [Tüm deneyler](README.md)
