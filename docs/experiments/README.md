# MODAI Local · 12 Aralık 2026 deney raporu

Model `google/gemma-4-e2b`, MLX 8 bit, LM Studio kataloğunda 5.919.250.702 bayt. Makine 16 GiB birleşik bellekli Apple Silicon. Yönetilen çıkarımda aynı anda bir model ve bir istek kullanıldı. 2.048 token iki yeni canlı deneyin bağlamıdır. Tam ajan için daha fazla bağlam gerekebilir. Deneyler tepe RAM ölçümü veya minimum donanım garantisi sunmaz.

| Deney | İlk ölçüm | Sonuç | Kapsam |
| --- | --- | --- | --- |
| [İki dosyalı onarımlar](search.json) | 7/100 ilk yanıt, 47/100 hedefli tekrar | 63 tam, 34 kısmi, 3 ilerlemesiz | Önceki 4.096 bağlamlı yanıtlar çevrimdışı tekrar sınandı |
| [Geçmişten bilgi getirme](semantic.json) | Sözcük sorgusunda ilk sırada 5/100 | Nomic ilk sırada 100/100, Gemma yanıtı 100/100 | 10 mağaza × 10 soru kalıbı, sentetik İngilizce notlar |
| [Gerçek hata sürümleri](upstream.json) | Serbest ifade 0/2 | Kısıtlı ikinci seçim 2/2, 10 davranış kontrolü geçti | Hatalı satır ve istenen davranış verildi |

## 10 milyon token ve gece modu

[10 milyon token deneyinin ham sonuçları](semantic-10m.json) aynı 10 mağaza ve 10 soru şablonunu daha fazla ilgisiz kayıtla sınar. Aşağıdaki iki çalışmada aynı sorular ve politika değerleri kullanıldı. Bu sonuçlar bağımsız 200 soru olarak toplanamaz.

| Ölçüm | İlk arşiv | Büyütülmüş arşiv |
| --- | ---: | ---: |
| Gemma tokenizer ile sayılan token | 1.001.740 | 10.001.833 |
| SQLite dosyası | 6.160.384 bayt | 59.813.888 bayt |
| Yerel Nomic ile ilk sırada doğru not | 100/100 | 100/100 |
| Gemma 4 E2B ile doğru yanıt | 100/100 | 100/100 |
| LM Studio aktif bağlamı | 2.048 | 2.048 |
| Raporlanan Gemma token toplamı | 7.986 | 7.986 |
| 20 çağrının toplam süresi | 317 sn | 1.072 sn |

Her sorunun ait olduğu mağaza önceden biliniyor. Ön filtreleme sonunda 10 not kalıyor. Kodlayıcıya yalnızca üçü aktarılıyor. 10 milyon token bu deneyde disk üzerinde aranan sentetik veri miktarıdır. Modelin tek seferde okuduğu metni veya projenin tamamını hatırlama oranını belirtmez. Görev süreleri farklı sistem yüklerinde ölçüldü. Süre farkı tek başına dizin boyutuna bağlanamaz. Dizini oluşturma ve gömme işlemleri Gemma sürelerine dahil değildir.

Aşağıdaki komut için LM Studio sunucusu, Gemma 4 E2B, Nomic v1.5, `lms` ve `tokenizers` gerekir. Yeni bir rapor yolu kullan. Kesinti olursa aynı komutu tekrarla.

```bash
mkdir -p memory/benchmarks
.venv/bin/python -m pip install tokenizers
.venv/bin/python scripts/benchmark_semantic.py --millions 10 \
  --tokenizer "$HOME/.lmstudio/models/lmstudio-community/gemma-4-E2B-it-MLX-8bit/tokenizer.json" \
  --report memory/benchmarks/semantic-10m.json
```

## Tekrarlanabilir yama araması

20 ayrı bozulma 100 farklı çift oluşturur. Aynı hata konumu farklı çiftlerde tekrar eder. [Kaydedilmiş Gemma önerileri](gemma-proposals.json) tüm çiftlerden ve önceki hedefli tekrardan havuzlanır. Her çift için 20 kontrol çalışır. Önceden sınanmış değerler 144 kez yeniden seçildi. Bunlar 100 bağımsız yeni görev veya yeni model çağrısı sayılmaz. Tamamlanamayan 37 senaryoda yama yayımlanmaz. Deneyi tam Git geçmişine sahip bir klonda çalıştır.

```bash
mkdir -p memory/benchmarks
.venv/bin/python scripts/benchmark_search.py --input docs/experiments/gemma-proposals.json \
  --report memory/benchmarks/search.json --budget 12
```

## Bir milyon tokenlık dış bellek

Gemma tokenizer ile sayılan 1.001.740 token, 310 oturum ve 6.160.384 baytlık SQLite dizini kullanıldı. Arşivde gürültü, sürümlü kayıtlar ve 100 sürümsüz politika notu bulunuyor. Sözcük ölçümü mağaza adı ve soruyu birlikte arar. Anlamsal deneyde bilinen mağaza adıyla 10 aday seçilir, Nomic yeniden sıralar ve Gemma yalnızca ilk üç nottan saat değerini çıkarır. İki yöntem farklı ön filtreler kullanır. Model tüm arşivi okumaz. 20 çağrı, toplam 7.986 raporlanan token ve yükleme dahil yaklaşık 317 saniye ölçüldü. Dizini hazırlama ve gömme süresi bu sayıya dahil değildir.

LM Studio sunucusu, `lms`, yerel Nomic v1.5 ve Gemma gerekir. Aşağıdaki tokenizer yolunu indirdiğin sürüme göre ayarla. Sadece bu deney için ek Python bağımlılığı gerekir.

```bash
.venv/bin/python -m pip install tokenizers
.venv/bin/python scripts/benchmark_semantic.py \
  --tokenizer "$HOME/.lmstudio/models/lmstudio-community/gemma-4-E2B-it-MLX-8bit/tokenizer.json" \
  --report memory/benchmarks/semantic.json
```

## Gerçek depolardaki iki hata

* [more-itertools düzeltmesi](https://github.com/more-itertools/more-itertools/commit/c0ede7fcd50340170bc7f428b7b658f6e767a34c) için önceki sürümde yanlış mantıksal değer döndüren çağrılabilir bir anahtar denendi. İlk öneri `all_unique is None` reddedildi. İkinci seçim `key is not None` oldu.
* [boltons düzeltmesi](https://github.com/mahmoud/boltons/commit/a180020c760b532e8889f161d97d05647adfee8c) için birden çok yinelenebilir girdinin sırayla eklenmesi sınandı. İlk öneri `itertools.chain(*others)` izin verilen ifadelerle eşleşmedi. Dosyada doğrudan içe aktarılan `chain(*others)` ikinci denemede seçildi.

Deney iki projenin sabitlenmiş eski sürümlerinden SHA-256 ile doğrulanmış beş dosya kullanır. Serbest çıktı doğrudan çalıştırılmaz. Yalnızca önceden tanımlanmış ifadeler ayrı bir Python sürecinde sınanır. Her proje için beş özel kontrol vardır. Projelerin tüm test paketleri çalıştırılmadı. İkinci turda doğru seçenek de aday listesinde bulunduğundan sonuç bağımsız hata bulma başarısını ölçmez.

```bash
mkdir -p memory/validation memory/benchmarks
git clone --no-checkout https://github.com/more-itertools/more-itertools.git memory/validation/itertools
git clone --no-checkout https://github.com/mahmoud/boltons.git memory/validation/boltons
.venv/bin/python scripts/benchmark_upstream.py --report memory/benchmarks/upstream.json
```

Canlı deneyler aynı rapor yoluyla kesintiden devam eder. Baştan ölçmek için boş bir rapor yolu kullan. Çalışma dizininde yalnızca güvendiğin projelerin testlerini çalıştır.
