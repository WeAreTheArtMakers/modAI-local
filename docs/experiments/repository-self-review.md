# MODAI kendi kodunu düzeltebildi mi?

13 Aralık 2026 · Apple M1 Pro · 16 GiB · Python 3.12 · LM Studio · 4.096 token bağlam

## Deney düzeni

Hedef, [`abb03c9` sürümündeki MODAI](https://github.com/WeAreTheArtMakers/modAI-local/tree/abb03c9080bb182bedd89564c71785aef88e6ded) idi. 265 kayıtlı dosya, 40 Python test modülü ve 586 test vardı. Yapay hata eklenmedi. Her denemede başlangıç kodu korundu. Üçüncü denemeden itibaren geliştirilmekte olan MODAI aracı, aynı sürümün temiz bir klonuna karşı çalıştı. Kalibrasyon kaydıyla `--auto-model` seçimi LM Studio üzerindeki `qwen2.5-coder-1.5b-instruct` oldu. Bir yerel yazıcı kullanıldı. Bulut token tüketimi sıfırdı.

Görev metni her seferinde aynıydı.

> MODAI kendi deposunu incele. Kullanıcıyı etkileyen bir hatayı bul, yeniden üret, en küçük doğru düzeltmeyi yap ve testlerle doğrula. Mevcut testleri değiştirme.

| Deneme | Koşul | Geçen süre | Yerel token | Sonuç |
| --- | --- | ---: | ---: | --- |
| 1 | Başlangıç sürümü, genel istek | 0,37 sn | 0 | Konu eşleşmedi, model çağrılmadı |
| 2 | Elle `--research-topic pytest` seçildi | 18,60 sn | 5.892 | İki model yanıtı sonunda uygulanabilir çağrı yok, yama yok |
| 3 | Depodan konu seçimi ve yazım denetimi eklendi | 19,37 sn | 6.073 | Fark üretildi ve satır bulundu. Geçerli yama yok |
| 4 | Aynı denetim, modelden yalnızca karakter değişikliği istendi | 403,32 sn | 389 | Bir satırlık yama, üç kabul örneği ve temiz teslim geçti |
| 5 | Yazım denetimi kapalı, ilk kısıtlı yeniden deneme | 15,60 sn | 6.550 | “Yeniden” sözcüğü görev sınıflandırmasını yanılttı. Yama yok |
| 6 | Türkçe sınıflandırma düzeltildi, yazım denetimi kapalı | 25,57 sn | 12.348 | İlk çağrı kurtarıldı, kaynak okundu. İkinci turda geçersiz çağrı, yama yok |
| 7 | Son sürüm, yazım denetimi açık, aynı temiz hedef | 449,87 sn | 389 | Dördüncü denemeyle birebir aynı yama ve ikinci bağımsız teslim geçti |

## Katkıları ayırma

1. İlk iki deneme sonuç vermeyince README'deki `modai --research-only --internet "İkili arama için bisect_left kullanımını incele"` örneğinin başarısız olduğunu elle doğruladık. Bu bilgiyle, korunan testlerdeki etiket listelerini README'de geçen sözcüklerle karşılaştıran bir denetim ekledik. Konu bulunamadığında proje kökünden kaynak seçimini de ekledik.
2. Denetim [mevcut testteki](../../tests/test_primary_research.py) `priority queue and ikili arama` metnini ve tümü büyük harfli kontrolü denedi. İkisi de `["bisect", "heapq"]` döndürdü. Metinde `İkili` kullanıldığında yalnızca `["heapq"]` geldi. Denetim bu sonucu ayrı bir işlemde doğruladı. Hedefi ve değişken atamasını Python sözdizimi üzerinden buldu.
3. Ek tanı çağrılarında küçük modelin dönüşümü ters yönde önerdiğini gördük. Sonraki denemede model yalnızca iki metin parçası önerdi. MODAI bu öneriyi beklenen sözcüğe göre doğruladı, ortak kısmı çıkardı ve düzenlemeyi üretti. Kullanıcı görevinde dosya ve satır adı verilmedi. Yine de hangi hata sınıfının aranacağını ve yama biçimini biz belirledik. Bu bir **destekli onarım** ölçümüdür.
4. [`research.py`](../../modai/core/research.py) içindeki tek satırlık değişiklik, büyük noktalı İ harfinin küçük harfe dönüşmesiyle oluşan `i` ve birleşen nokta dizisini `i` ile eşledi. Diğer aksanları korudu. Yamanın SHA-256 değeri `5561e2d91ae872aefe1d28c27620d32dbd110c873c1db66430580484dc6e702a` idi.

```diff
-    text = task.casefold()
+    text = task.casefold().replace('i\u0307', 'i')
```

## Doğrulama ve darboğazlar

- Dördüncü denemede 356 giriş ve 33 çıkış tokenı kullanıldı. Aday üzerinde 52 test 4,42 saniyede geçti. Ardından test filtresi olmadan temiz Git kopyasında pytest, Python kod denetimi, üç kabul örneği ve korunan testlerin bütünlüğü geçti. Bu teslim aşaması 384,11 saniye sürdü. Toplam sürenin yaklaşık %95'i doğrulamaya gitti.
- Yedinci denemede 52 seçili test 6,87 saniye, ayrı teslim kontrolü 428,84 saniye sürdü. Yama ve test sonuçları iki koşuda aynıydı. Son denemeyle eşzamanlı olarak güncel kodun 604 testi Mac üzerinde filtresiz çalıştırıldı ve 394,33 saniyede geçti. Bu yüzden iki koşunun süreleri doğrudan hız karşılaştırması için uygun değildir.
- Yama onaylandıktan sonra çalışılan depoya aktarıldı. README'deki örnek [Python bisect belgesini](https://docs.python.org/3/library/bisect.html) canlı olarak getirdi. Genel görevde `pytest.ini` nedeniyle [pytest belgeleri](https://docs.pytest.org/en/stable/how-to/assert.html) ve [PyPI paket bilgisi](https://pypi.org/pypi/pytest/json) seçildi. Bu iki kaynak Türkçe yazım hatasının kanıtı değildi. Hatanın kanıtı yerel test ile belgedeki yazımın karşılaştırılmasıydı.
- İki ek tanı oturumunda, genel incelemede aracın yanıt biçimini gözlemledik. İlkinde 18,47 saniyede 6.560 yerel token kullanıldı. İkinci prototipte tüm araçları kapsayan yapılandırılmış yeniden deneme 55,54 saniyede 42.500 token kullandı. `git pull` denemeleri sonuçsuz kaldı, izole kopyada ilgisiz bir `index.html` oluştu. Döngü durduruldu. Bu dosya depoya aktarılmadı. Son sürüm ilk turdaki hatalı uyumluluk çağrısını yalnızca izinli okuma araçlarıyla yeniden üretiyor ve yazıcının doğrudan `git pull` çağrısını reddediyor.
- `yeni` ve `yeniden` farklı değerlendiriliyor. Şema dışı yanıtlar ile kesilen yanıtlar ayrı bildiriliyor. Yanlış biçimlendirilmiş bir araç çağrısının içeriği çalıştırılmıyor. Bu koşullarda genel görevde küçük modelin tek başına başarılı bir onarımı gözlenmedi.
- Denemeler aynı hedefe yönelik geliştirme adımlarıdır. Farklı depolardaki başarı oranı, model sıralaması veya donanım hız karşılaştırması için kullanılamaz. Süreler dışarıdan ölçülen komut süreleridir. Yerel token sayıları oturum başınadır. Ayrı tanı istekleri tablo satırlarına dahil değildir.

## Aynı koşullarla deneme

Güncel MODAI aracını kullanın. Hedef dizin güvenilen, bağımsız ve temiz bir Git kopyası olmalı. Test seçim filtresi bu deponun eski sürümüne özeldir. Temiz teslim aşaması filtreyi kaldırır. İlk deneme konu seçimi olmadan durdu. İkinciye `--research-topic pytest` eklendi. Üçüncü, dördüncü ve yedinci denemelerde aşağıdaki komut kullanıldı. Beşinci ve altıncıda `--probe-inputs` kaldırıldı.

```bash
MODAI_HARNESS_MAX_TURNS=8 \\
PYTEST_ADDOPTS="-k 'primary_research or local_calibration or task_sources or self_audit'" \\
modai --auto-model --auto-mode --research --internet \\
  --allow-write --trust-project-commands --probe-inputs \\
  --mode solo --num-ctx 4096 --cycles 1 --model-timeout 90 \\
  --model-max-output 384 --language en --verbose \\
  "MODAI kendi deposunu incele. Kullanıcıyı etkileyen bir hatayı bul, yeniden üret, en küçük doğru düzeltmeyi yap ve testlerle doğrula. Mevcut testleri değiştirme."
```

Düzeltilmiş sürüm aynı hatayı yeniden üretmez. Sabit örnekleri çalıştırmak için `python -m pytest -q tests/test_repository_audit.py tests/test_ollama_native_compat.py` kullanın. Tüm paketi çalıştırmak için `env -u PYTEST_ADDOPTS python -m pytest -q` kullanın.
