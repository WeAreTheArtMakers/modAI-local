# MODAI teslim süresi ve bağımsız depo onarımı

14 Aralık 2026 · Apple M1 Pro · 16 GiB · Python 3.12.11 · pytest 9.2.0 · pytest-xdist 3.9.0

## Aynı yama ile karşılaştırma

[Önceki deneyde](independent-review.md) 653,24 saniyenin 543,29 saniyesi temiz kopyadaki son doğrulamaya gitmişti. Bugünkü karşılaştırmada önceki koşunun kaydedilmiş yamasını [aynı Git sürümünde](https://github.com/WeAreTheArtMakers/modAI-local/tree/2ea858bad636ddb39afb075536a9fe7d91323b2d) yeniden doğruladık. Her iki koşu da ayrı ve temiz bir kopyayla başladı. Model çağrısı yapılmadı. Yamanın SHA-256 değeri `d45ba2b42bf3b59192be5ee4b304b9d135071744725b3f1448b73653c8b74e33` idi.

| Çalıştırma | Tam pytest komutu | Toplam teslim | Geçen test |
| --- | ---: | ---: | ---: |
| İlk uygulama, tek işçi | 424,60 sn | 428,20 sn | 604 |
| Dosya başına dağıtım, iki işçi | 289,77 sn | 294,87 sn | 604 |

Teslim **133,33 saniye daha az** sürdü. Bu ölçümde toplam süre %31,1 kısaldı. Önceki günün 543,29 saniyelik değeri bu hesabın dışında tutuldu.

İki koşuda da önce hata veren test özgün sistem diliyle tekrarlandı. Python kodu, tam pytest paketi, test dosyalarının bütünlüğü, Git tabanı ve yamanın kapsamı denetlendi. Ortamdan gelen `PYTEST_ADDOPTS` temizlendi. Test komutuna tanınan üst sınır her iki durumda da 900 saniyeydi. Birer ölçüm yapıldı. Arka planda başka testler de çalıştığından bu değerler aynı cihazda gözlenen sürelerdir. Farklı iş yüklerinde aynı kazanç beklenmemeli.

### Kendi yamanda ölç

Güvendiğin projenin orijinal ve temiz Git sürümünde, `RUN_ID` yerine teslim edilen yamanın oturum kimliğini yaz.

```bash
MODAI_DELIVERY_WORKERS=1 modai --verify-delivery RUN_ID --trust-project-commands
MODAI_DELIVERY_WORKERS=2 modai --verify-delivery RUN_ID --trust-project-commands
```

İki JSON çıktısında `sha256`, `base_commit`, `checks` ve `commands` alanlarını karşılaştır. `seconds` toplam süredir. `timings.pytest` test sürecinin açılışını ve kapanışını da kapsar. `pytest_workers` ve `pytest_mode` MODAI'nin seçimini gösterir. Tek işçide projenin mevcut pytest ayarları geçerlidir.

- MODAI kendi deposunda iki işçi seçer. Diğer depolarda varsayılan komut korunur. Tercih, korunan kök `pytest.ini` içindeki `[modai]` bölümünden veya ortam değişkeninden gelir.
- `--dist=loadfile` bir test dosyasını aynı işçide tutar. Dosyalar arası sıra, oturum kapsamlı ortak kaynak, sabit port veya tek veritabanı bağımlılığı varsa tek işçide kal.
- İşçi çökmesi başarısızlıktır. Zaman aşımında bağımsız pytest süreç grubu durdurulur. Başarısız paralel koşu otomatik bir seri geçişle örtülmez.
- [Teslim testleri](../../tests/test_direct_delivery.py) başka modüldeki hatayı gizlemeye çalışan test filtresini, çöken işçiyi, düşük bellek durumunu, zaman aşımını ve teslim tamamlanmadan kaydedilen oturumu kapsar.

## Yeni bir hatayı arama

Hedef, [3761893](https://github.com/WeAreTheArtMakers/modAI-local/tree/3761893e47d7757f4a2bcff816c6a5307a2c3354) sürümünün ayrı ve temiz kopyalarıydı. İlk denemeden önce hata yeri bilinmiyordu. Hedefe kusur eklenmedi. Dosya adı, test adı, beklenen yanıt, test filtresi, `--probe-inputs` veya `--acceptance` verilmedi. MODAI mevcut pytest testlerini sistemin varsayılan dosya kodlamasına duyarlı hataları görünür kılan `C` ortamında taradı. Bu yöntem mevcut test kapsamı ve 180 saniyelik keşif süresiyle sınırlıdır. Canlı araştırma pytest belgelerini ve PyPI bilgisini aldı. Hatanın kanıtı yerel testlerden geldi.

```bash
env -u PYTEST_ADDOPTS MODAI_HARNESS_MAX_TURNS=8 MODAI_PYTEST_TIMEOUT=900 MODAI_DELIVERY_WORKERS=2 \
  modai --auto-model --auto-mode --research --internet \
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 \
  --cycles 1 --model-timeout 90 --model-max-output 384 --language en --verbose \
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen bir hatayı bul, yeniden üret, en küçük doğru düzeltmeyi yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

| Deneme | Yerel token | Sonuç |
| --- | ---: | --- |
| İlk keşif | 202 | Hedef test geçti. Çalışan MODAI'nin kodu eşzamanlı güncellenince teslim modülü yüklenemedi. Bu koşu teslim sayılmadı. |
| İkinci temiz kopya | 200 | Aynı hata tekrarlandı. Geçerli yama alınamadı. Dosya değişmedi. |
| Son koşu | 197 | Tek çağrıda aynı yama üretildi ve temiz teslim geçti. |

Son koşu **475,96 saniye** sürdü. 174 girdi ve 23 çıktı tokenı yerel modelde kullanıldı. Bulut token tüketimi sıfırdı. Temiz teslim 276,10 saniye sürdü. Bunun 270,39 saniyesi tam pytest komutunda geçti. 626 testli bu sürümde teslimin payı %58 oldu. Önceki deneydeki %83 farklı bir görevden geldiği için hız karşılaştırmasında yukarıdaki aynı yama ölçümü esas alındı.

MODAI'nin test çalıştırıcısı `tests/test_field_reliability.py::test_repo_isolated_cases_and_unsafe_answers` testinde [benchmark_repo.py](../../scripts/benchmark_repo.py) içindeki kaynak kopyalama işlemini buldu. LM Studio'daki Qwen2.5-Coder 1.5B, `p.write_text(raw)` çağrısına `encoding='utf-8'` ekledi. İlk ve son model yamaları aynıydı. SHA-256 değeri `2696fc56cdc11bf72c08302c53648ee5b6309fff8edd4833fab46e77afc07591`. Model test dosyalarını değiştirmedi.

İkinci denemeden sonra MODAI'nin modele sunduğu parametreler daraltıldı. Hata yönetimini gevşeten seçenekler çıkarıldı. Geçersiz veya kesilen öneri atılıp en fazla bir yeni öneri istenebiliyor. Model açıkça öneride bulunmazsa yeni istek yapılmıyor. Son koşuda tek çağrı yeterli oldu. Yeniden deneme sınırı [ayrı testlerle](../../tests/test_independent_review.py) doğrulandı.

**Ek geliştirici düzeltmeleri.** Türkçe içerikli iki modülü değiştiren ve eski haline döndüren yeni bir test, modelin yamasından sonra da ikinci yazma noktasında başarısız oldu. Aynı betikte dosya değiştirme, düzeltme, geri yükleme ve örnek proje oluşturma yollarını da UTF-8 ile çalışacak şekilde güncelledik. [İlgili modüldeki](../../tests/test_field_reliability.py) 25 test `C` ortamında geçti. Bu sonuç tüm paketin her dil ayarında çalıştığını göstermez.

## Düzeltmeden sonraki ikinci hata araması

Aynı genel görevle, dosya veya test adı vermeden [6dcabed](https://github.com/WeAreTheArtMakers/modAI-local/tree/6dcabed25b96d0b4d997697cd482fdcc95b6aa9a) sürümünün iki temiz kopyasını da inceledik. Yukarıdaki komuttan işçi sayısı değişkeni çıkarıldı. Projenin kendi pytest ayarı iki işçiyi seçiyor. İki tarama da keşif süresi içinde başka bir uygulama istisnasını doğrulayamadı.

| İnceleme | Tur | Yerel token | Toplam süre | Sonuç |
| --- | ---: | ---: | ---: | --- |
| İlk deneme | 8 | 37.608 | 234,00 sn | Aynı README satırlarına döndü. Yama çıkmadı. |
| Döngü önlemiyle deneme | 3 | 15.477 | 211,09 sn | Var olmayan bir dosya iki kez istendi. Düzenleme yapılmadan durdu. |

İki oturum da `needs_attention` durumunda kaldı. İkinci bir onarım başarıyla sonuçlanmadı. Daha az tur ve token gözlendi, ancak iki koşunun araç seçimleri farklıydı. Bu gözlemlerden genellenebilir bir performans oranı çıkarılamaz.

Aynı dosyaya giden yollar ve varsayılan satır aralıkları artık aynı içerik için tek önbellek kaydı kullanıyor. Hedefsiz bir incelemede yeni kanıt getirmeyen tekrarın ardından model yalnızca `grep` veya `find` seçebiliyor. Yeni bulgu yoksa ya da inceleme sınırı dolarsa yazmaya zorlanmıyor. Değişen içerik veya farklı satır aralığı tekrar sayılmıyor. [Denetimli testler](../../tests/test_independent_review.py) bu davranışı ve yeni bulgu gelirse incelemenin devam etmesini sınar.

İlk uygulamada önbellek kuralı yeni dosya oluşturma görevlerini de etkiledi. 16 test başarısız oldu. Kuralı hedefsiz inceleme ile sınırladıktan sonra aynı 16 test ve 55 testlik ilgili grup geçti. Canlı ikinci denemede kullanılan inceleme kuralı korundu.

## Son regresyon koşusu

Dokuz yeni test eklendikten sonra Mac üzerindeki **635 testin tamamı 241,63 saniyede** geçti. Bu sürümün Ubuntu 24.04 üzerindeki seri testleri 218,51 saniyede geçti. Üç inceleme testi daha eklendikten sonra Mac üzerindeki **638 testin tamamı 205,04 saniyede** geçti. Doğrudan çalıştırılan bu komutun süresi, ayrı Git kopyası oluşturan teslim ölçümüyle karşılaştırılmamalıdır.

```bash
env -u PYTEST_ADDOPTS -u MODAI_DELIVERY_WORKERS .venv/bin/python -m pytest -q --tb=short -n 2 --dist=loadfile --max-worker-restart=0 --durations=6
```

## Python ve Rust kararı

Tek işçili teslimin 428,20 saniyesinden 424,60 saniyesi çağrılan pytest sürecinde geçti. Bu test komutu ve diğer koşullar sabitken çağıran uygulamanın geri kalan süresi tamamen ortadan kalksa bile kazanç yaklaşık 3,60 saniyeyle sınırlı. Bu hesap yalnızca teslimi başlatan katmanın değiştiği senaryo içindir. Testlerin içinde çalışan Python kodu da değişirse yeniden ölçüm gerekir.

Temiz 3761893 kopyasında aynı Python sürecindeki yedi çağrının ortanca süreleri aşağıdadır. Arka planda test çalışıyordu.

| İşlem | Ortanca |
| --- | ---: |
| Proje grafiği, 185 dosya, mevcut tarama sınırlarıyla | 368,23 ms |
| 50 korunan dosyanın özetlerini çıkarma | 13,68 ms |
| Dosya bütünlüğü karşılaştırması | 2,75 ms |
| Test komutlarını keşfetme | 0,11 ms |

Python ile devam etme gerekçemiz bu profildir. Model sağlayıcılarını, oturum biçimini, araç kurallarını ve doğrulama akışını aynı anda yeniden yazmak geçiş yükü getirir. Modelin kod üretme kalitesi için doğru bağlam, hata kanıtı ve test sonuçları önceliklidir. Daha büyük depolarda grafiğin veya aramanın sürekli darboğaz olduğu ölçülürse önce değişmeyen dosyaları tekrar işlememeyi denemek, ardından yalnızca o bileşeni Rust ile prototiplemek mantıklıdır. Karşılaştırmada aynı depo, aynı model ve aynı testler kullanılarak süre, tepe bellek, üretilen sonuçlar ve kabul edilen yama oranı izlenmelidir. Bu çalışmada Rust sürümü yazılmadı veya ölçülmedi.
