# 16 GB'lık bir Mac'te ölçtüğümüz modeller

[English](MODELS.md)

16 GB'lık bir M1 Pro, Aralık 2026. Mac'te aynı anda başka hizmetler de çalışıyordu. Denediğimiz her modeli ekliyoruz, başarısız olanları da. Son değişiklik: 28 Aralık 2026, MODAI 6.47. [Sonraki sürüm için ölçümler](experiments/ssd648.md)

## Hangisini kullanmalı

- **⭐ Kod için en iyisi: Qwen4 35B A3B, 4 bit.** Küçük görevlerin hepsini çözdü. MODAI gerçek hatayı en çok üç kez geri verdiğinde 7 zor görevin 4'ünü de çözdü.
- **⚡ RAM'den büyükler arasında en hızlısı: Qwen4 35B A3B, 2 bit.** Aynı küçük görevleri iki kata varan hızla çözüyor. Küçük web uygulamaları yapabiliyor, ama her zaman ilk denemede değil.

4 bitlik model, on sıradan güvenlik sorusunun hiçbirini reddetmedi. Sansürsüz olup burada kodda daha iyi sonuç veren bir model henüz bulamadık.

## RAM'den büyük, SSD'den çalışan

| Model | Dosya | Token/sn | Küçük kod görevleri | Daha zor görevler, ilk deneme | Mac'e yükü | Karar |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| **⭐ Qwen4 35B A3B, 4 bit** | 35,2 GB | 5–8, en çok 11,5 | 9/9 | 1/6 | yaklaşık 2 GB | **önerilen** |
| **⚡ Qwen4 35B A3B, 2 bit** | 23,4 GB | 8–15, en çok 19 | 9/9 | 0/7 | yaklaşık 2 GB | **hız için önerilen** |
| Qwen4 27B A3B Coder, 3 bit | 24,9 GB | 6–11 | 8/9 | denenmedi | normal | üstünlüğü yok |
| Qwen3-Coder-Next 80B, 4 bit | 48,4 GB | 3,6–4,8 | 8/9 | denenmedi | normal | yavaş |
| [Qwen3-Coder-Next 80B Heretic](https://huggingface.co/llmfan46/Qwen3-Coder-Next-Uncensored-Heretic-GGUF), 4 bit, sansürsüz | 49,8 GB | 3,9; [taslak modelle](https://huggingface.co/AtomicChat/Qwen3-Coder-Next-DFlash-GGUF) 5,0 | 3/9³ | aşağıda | takas büyüdü, 5 kez durduruldu | daha iyi değil, bırakıldı |
| Qwen4 35B "Swift Max v3", 4 bit, sansürsüz | 35,5 GB | 4,7 | 5/9 (düz model: 5/9)¹ | 1/10 (düz model: 1/10)¹ | normal | daha yavaş, daha iyi değil |
| [SC117'nin Qwen4 35B abliterated sürümü](https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF), 4 bit, sansürsüz | 35,2 GB⁴ | 5–6 | 6/9 | aşağıda | koruma betiğimiz dört kez durdurdu | küçük görevlerde daha zayıf, sunulmuyor |
| [AtomicChat'in Qwen4 35B Uncensored sürümü](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF), 4 bit, sansürsüz | 38,6 GB | harici SSD'den 1,3; içeride 12 GB'lık kopyayla 2,4⁵ | denenmedi | "Büyük görevler"e bak | koruma betiğimiz bir kez durdurdu | büyük görevlerimizde daha zayıf |
| Aynısı, 6 bit | 54,1 GB | 0,9; kopyayla 1,4⁵ | denenmedi | denenmedi | normal | çok yavaş |
| Aynısı, 8 bit | 60 GB | 0,7; kopyayla 1,1⁵ | denenmedi | bitmedi | iki kez durdu, biri 74 dakika sonra | burada kod için kullanılamaz |
| [Magnitude motoruyla Qwen4 35B EQ3](https://huggingface.co/magnitudedev/Qwen4-35B-A3B-Magnitude), 3 bit | 27,2 GB | tek yanıtta 5,1 | denenmedi | denenmedi | üç başlatmada da bellek yetmedi | burada kullanılamaz |
| Mistral 5 Nano 95B A7B, 2 bit | 38,3 GB | 2,1–2,7 | bitmedi | denenmedi | 4 GB, takas yapıyor | kullanışsız |
| DeepSeek V4.1 Flash 1214 K128-A, 1–2 bit, sansürsüz | 108,8 GB² | 0,74 | denenmedi | denenmedi | 6,3 GB, 5 açılışın 3'ü durduruldu | kullanışsız |
| Qwen4 35B MLX 4 bit, oMLX ile, sansürsüz | 35,6 GB | yok | denenmedi | denenmedi | ilk istekte durdu | kullanışsız |

¹ 0,7 sıcaklıkta, aynı koşullarda düz 4 bitlik modelle karşılaştırıldı. Diğer satırlarla kıyaslamayın.
² 44,3 GB'ı indirdik, 64,5 GB'lık n-gram tablosu yerine boş bir dosya kullandık. Yani hızı biliyoruz, kaliteyi bilmiyoruz.
³ Aynı değişkeni iki kez tanımlayan kodu hoş görürsek 5/9.
⁴ Düz 4 bitlik dosyadan yalnızca 5,1 GB'ı farklı. Yalnızca o bölümü indirdik, sonuç yayıncının SHA-256 özetiyle aynı çıktı.
⁵ Düz 4 bit model aynı istemle, taslak token'lar olmadan dahili diskten 3,6 token/s yazdı. Bu satırları yalnızca o sayıyla karşılaştırın.

## Düzeltmeli zor görevler

Hesap makinesi, tablo ve planlayıcı gibi yedi görev. MODAI gerçek hatayı en çok üç kez geri verir.

| Model | Çözülen | Süre |
| --- | ---: | --- |
| **⭐ Qwen4 35B A3B, 4 bit** | **4/7** | 54 dakika |
| SC117'nin Qwen4 35B abliterated sürümü, 4 bit | 4/7, aynı dördü değil | 61 dakika |
| Qwen3-Coder-Next 80B Heretic, 4 bit | biten 4 görevde 0 | kalan üçü bitmeden durduruldu |

12 güvenlik görevinde düz 35B 8, SC117 sürümü 7, 80B 5 görev çözdü.

## Büyük görevler

Bir fatura servisinin açıklarını kapatmak, bir depo bulmacası ve bir randevu panosu; 31 gizli denetim, görev başına en çok 60 dakika. MODAI'yi bu görevlere bakarak geliştirdik. Sayılar modelleri karşılaştırır, MODAI için bağımsız bir test değildir.

| Model | Fatura (11) | Bulmaca (10) | Pano (10) | Toplam |
| --- | ---: | ---: | ---: | ---: |
| **⭐ Qwen4 35B A3B, 4 bit** | 9 | 5 | 5 | **19/31** |
| AtomicChat'in Qwen4 35B Uncensored sürümü, 4 bit | 8 | 1 | 5 | 14/31, iki kez süre doldu |
| AtomicChat'in Qwen4 35B Uncensored sürümü, 8 bit | durdu | denenmedi | denenmedi | sonuç yok |

Hiçbir model üç görevden birini tamamen bitiremedi.

## RAM'e sığanlar

| Model | Dosya | Token/sn | Küçük kod görevleri | Karar |
| --- | ---: | ---: | ---: | --- |
| Muse Glimmer 1.5 30B, 2 bit, sansürsüz | 8,0 GB | 5–6 | düşük düşünme ayarıyla 9/9 | çalışıyor, çok boş bellek istiyor |
| Qwen2.5-Coder 7B, MLX 4 bit | 4,3 GB | 33–37 | 3/18 | hızlı, projeler için çok zayıf |

## Yamalar

| Qwen4 35B yaması | Boyut | Sonuç | Karar |
| --- | ---: | --- | --- |
| Cyber | 74 MB | 12 güvenlik görevinin 8'i, yamasızla aynı. Dosyalara gizlenmiş emirlere daha sık uydu | sunulmuyor |
| [Heretic v3](https://huggingface.co/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF), daha az ret | 0,2 GB | Küçük görevler 9/9, güvenlik görevleri 7/12 (yamasız 8/12), %7 daha yavaş. Yamasız model on sorumuzun hiçbirini reddetmedi. Zor görevler: sonuç yok, koruma betiğimiz on denemenin hepsini ilk görev bitmeden takas yüzünden durdurdu | sunulmuyor |
| [omp-v3](https://huggingface.co/wolfiesch/Qwen4-35B-A3B-omp-v3-lora), kod için | 50 MB | Düzeltmeli zor görevlerde 1/5, sonra durduruldu. Yamasız model 4/7 çözdü | sunulmuyor |
| [AtomicChat Pi step 070](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Pi-LoRA), kod için | 0,2 MB | Zor görevler 4/7, yamasız modelle aynı dördü, 54 yerine 66 dakika | sunulmuyor |

## İncelendi, denenmedi

- [Kolibri-1](https://huggingface.co/bartowski/Kolibri-1-GGUF), 4 bit, 49,8 GB. Token başına 80B'den az veri okuyor, ama düşünmesi kapatılamıyor ve [cevap başına yaklaşık 10.000 token](https://aleph-alpha.com/en/blog/bienenelfe-1-1/) yazıyor. Beklediğimiz 5 token/sn hızla bu 30 dakikadan uzun sürer. [Bağımsız bir kod testinde](https://github.com/ccarokh/AI-Model-Benchmark-Runs/blob/main/use-cases/coding.md) %20 aldı, Qwen4 35B %59.
- [Bienenelfe 1.1](https://huggingface.co/Aleph-Alpha/Bienenelfe-1.1), 5 bit, 53,4 GB. Cevapları daha kısa, ama llama.cpp onu [henüz açamıyor](https://github.com/ggml-org/llama.cpp/pull/32891).

## Hızı neden dosya boyutu belirlemiyor

Her token yalnızca gereken uzmanları okur. Önemli olan bunun kaç bayt tuttuğu ve ne kadarının bellekte kalması gerektiği. Önbellek olmadan Qwen4 35B token başına 2 bitte 0,3 GB, 4 bitte 0,64 GB okur. DeepSeek V4.1 Flash, uzmanlarının üçte ikisi çıkarıldığında bile 1,8 GB okur, çünkü her token 40 katmanda yine altı büyük uzman kullanır.

İndirmeden önce modeli denetleyin:

```bash
modai ssd check sahip/ad
```

## Tablo nasıl okunmalı

- Hızların çoğu yoğun bir Mac'te tek ölçümdür. Boş belleğe ve sıcaklığa göre değişir.
- Küçük sette dokuz görev ve her biri için tek deneme var. Bir görevlik fark bir şey ifade etmez.
- "Durduruldu", takas alanı 1,5 GB'tan fazla büyüdüğü, boş bellek %8'in altına indiği ya da disk dolmak üzere olduğu için korumamızın denemeyi bitirdiği anlamına gelir.

[Bütün ayrıntılar ve testler](experiments/ssd647.md)
