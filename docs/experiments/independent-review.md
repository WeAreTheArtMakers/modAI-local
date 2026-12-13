# MODAI kendi deposunda girdi üretmeden hata aradı

13 Aralık 2026 · M1 Pro · 16 GiB · Python 3.12 · LM Studio · 4.096 token bağlam

[Deneyin hedefi olan sürüm](https://github.com/WeAreTheArtMakers/modAI-local/tree/2ea858bad636ddb39afb075536a9fe7d91323b2d) 268 kayıtlı dosya, 41 Python test modülü ve 604 test içeriyordu. Deneyler sırasında hedef sürüm sabit kaldı. Geliştirilmekte olan MODAI ayrı bir dizinden çalıştı. Hedefe hata eklenmedi. Otomatik seçim her seferinde LM Studio'daki `qwen2.5-coder-1.5b-instruct` modelini kullandı. Bulut token tüketimi sıfırdı.

## Genel görev

Temiz hedef kopyasında aşağıdaki komut kullanıldı. Görevde dosya, test, istisna, çözüm, araştırma konusu veya beklenen kodlama adı verilmedi. Test filtresi kullanılmadı. `--probe-inputs` ve `--acceptance` kapalıydı.

```bash
env -u PYTEST_ADDOPTS MODAI_HARNESS_MAX_TURNS=8 \\
  modai --auto-model --auto-mode --research --internet \\
  --allow-write --trust-project-commands --mode solo --num-ctx 4096 \\
  --cycles 1 --model-timeout 90 --model-max-output 384 --language en --verbose \\
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen bir hatayı bul, yeniden üret, en küçük doğru düzeltmeyi yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

Yalnızca koduna ve test komutlarına güvendiğiniz projelerde çalıştırın. Git kopyası proje dosyalarını ayırır. Testler çalıştıkları bilgisayarın kaynaklarını kullanabilir. Canlı araştırma [pytest belgelerini](https://docs.pytest.org/en/stable/how-to/assert.html) ve [PyPI paket bilgisini](https://pypi.org/pypi/pytest/json) aldı. Hata kanıtı yerel pytest çağrılarından geldi.

## Denemeler

| Koşu | Süre | Yerel token | Gözlem |
| --- | ---: | ---: | --- |
| Başlangıç | 20,69 sn | 10.679 | İlk araç çağrısı kurtarıldı. İkinci turdaki hatalı JSON tekrarlandı. Yama yok. |
| Her turda kısıtlı yeniden deneme | 44,00 sn | 27.842 | İkinci tur geçti. Beş tur boyunca aynı dizin listelendi. Döngü durdu. |
| Mevcut testlerden hata konumu | 107,80 sn | 374 | Model parametreyi dıştaki JSON çağrısına ekledi. Test başarısız oldu ve aday geri alındı. |
| Hatalı ifadenin sütunları | 101,70 sn | 363 | Model okumadan sonra `.decode()` önerdi. Aynı hata tekrarlanınca aday geri alındı. |
| Çalışan işlevin parametre adları | 653,24 sn | 411 | İki turda iki düzenleme. Hedef test, temiz kopyadaki tekrar ve tam paket geçti. |

## Kim hangi kararı verdi?

- Geliştirme sırasında sistem diline bağlı hataları görünür kılmak için Python testlerinin `LC_ALL=C`, `PYTHONUTF8=0` ve `PYTHONCOERCECLOCALE=0` ile tekrar çalıştırılmasını seçtik. Ön incelemede bu yöntem kuyruk hatasını ortaya çıkardı. Son koşudan önce hatanın türünü biliyorduk. Uygulama kodunda dosya adına, teste, UTF-8 değerine veya bu istisnaya özel bir düzeltme kuralı yok.
- Normal araç döngüsündeki ikinci tur kurtarmasını ve testlerden hareket eden onarımı ayrı ölçtük. İlkinde hatalı JSON içinden bir işlem çıkarılmadı. Modelden her turda bir kez yeni, sınırlı bir okuma isteği alındı. Sonraki sürümde başarılı bir listelemeden sonra `ls` yeniden deneme seçeneklerinden çıkarıldı.
- [Test çalıştırıcısı](../../modai/quality/review_runner.py), korunan testlerdeki doğrudan hataları eledi. MODAI uygulama kodundaki istisnayı farklı bir kopyada doğruladı. Başarılı koşuda test çalıştırıcısı dosyayı ve satırı buldu. Qwen gerçek işlev parametreleri arasından `encoding` seçti ve değerini `utf-8` olarak üretti. [Düzenleme kodu](../../modai/core/review_repair.py) seçilen parametreyi yalnızca hatanın oluştuğu çağrıya ekledi.
- [Kuyruk testi](../../tests/test_evidence_workflow.py) ilk düzenlemeden sonra kaydın yeniden açıldığı başka bir satırda aynı hatayı verdi. MODAI bu bulguyu ikinci düzenlemede kullandı. [TaskQueue](../../modai/orchestration/task_queue.py) içinde önce 143, ardından 125. satırdaki oturum okumaları düzeltildi. Modelin iki yanıtı toplam 411 yerel token kullandı. Hiçbir test dosyası model yamasına girmedi.

## Doğrulama sınırları

İlk keşif en fazla 180 saniye, seçilen testin her tekrarı en fazla 30 saniye sürer. Kalan görev bütçesi bu süreleri kısaltabilir. Seçilen test yeniden başarısız olursa aynı dosya ve istisna türünde en fazla üç ayrı satır ele alınır. Bu sınır yalnızca bu onarım akışı içindir. Hedef testi geçmek teslim için yeterli değildir. Yeni kopyada hem bu test hatanın görüldüğü ortamda hem de filtrelenmemiş paket normal ortamda geçmelidir.

Ek incelemede, Türkçe görev başlıklarını okuyan üçüncü bir kuyruk noktasını ve aday karşılaştırmada oturum JSON dosyasının okunmasını da düzelttik. Diğer yerel JSON kayıtlarına açık UTF-8 kodlaması ekledik. Bazı testler de oturum dosyalarını sistemin varsayılan kodlamasıyla okuyordu. Testlerin beklentilerini değiştirmeden bu okumaları düzelttik. Bu ek düzenlemeler modelin iki satırlık yamasından ayrı tutuldu.

İlk taramada başarısız olan sekiz test `C` ortamında 29,50 saniyede geçti. Türkçe görev başlığı için yeni bir kuyruk testi de eklendi. Ek dil ayarında tüm paketin geçtiği yönünde bir ölçüm yapılmadı. Bu deney tek bir uygulama hatasında doğrulanmış bir onarımı gösterir. Farklı depolarda veya henüz test edilmeyen davranışlarda genel bir başarı oranı vermez.

## Son koşu

Toplam 653,24 saniyenin 543,29 saniyesi temiz teslim kontrolüne gitti. Süre, testlerin de çalıştığı bu Mac üzerindeki tek ölçümdür. Yama yalnızca `modai/orchestration/task_queue.py` dosyasını değiştirdi. SHA-256 değeri `d45ba2b42bf3b59192be5ee4b304b9d135071744725b3f1448b73653c8b74e33` idi. İlk ve ikinci düzeltme sırasıyla 209 ve 202 yerel token kullandı. [Çağrı kurtarma testleri](../../tests/test_ollama_native_compat.py) ve [bağımsız onarım testleri](../../tests/test_independent_review.py) bu davranışları farklı hata durumlarıyla sınar.
