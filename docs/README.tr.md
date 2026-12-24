<div align="center">

<img src="../site/modai.png" width="96" alt="MODAI logosu">

# MODAI

**Mac’in için ücretsiz yapay zekâ kodlama yardımcısı.**<br>Ne istediğini düz cümleyle yaz. MODAI kodu yazdırır ve dener,<br>Mac’inin belleğinden büyük modellerle bile.

[![GitHub’da MODAI sponsoru ol](../site/sponsor.svg)](https://github.com/sponsors/WeAreTheArtMakers)

[Kurulum](#kurulum) · [Kullanım](#kullanım) · [Teknoloji](#teknoloji) · [Kılavuz](KILAVUZ.md) · [Web sitesi](https://wearetheartmakers.github.io/modAI-local/tr.html) · [**English**](../README.md)

[![23 GB’lık bir model 16 GB’lık bir Mac’te web sitesi ve uygulama üretiyor](../site/demo-646.gif)](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.46.0/MODAI-6.46-Big-Model-Small-Mac-EN.mp4)

**[▶ Videonun tamamını izle (5 dk, İngilizce)](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.46.0/MODAI-6.46-Big-Model-Small-Mac-EN.mp4)** · [Türkçe altyazı](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.46.0/MODAI-6.46-Big-Model-Small-Mac.tr.srt) · gerçek oturumlar, uzun beklemeler hızlandırıldı

</div>

## Nasıl çalışır?

![Sen tarif edersin, yerel model yazar, MODAI dener, kararı sen verirsin. Deneme başarısız olursa model nedeni öğrenir ve yeniden dener.](../site/how-tr.svg)

Yerel bir modelle yapay zekâ Mac’inde çalışır ve kodun orada kalır. Bulut modelleri isteğe bağlıdır.

## Kurulum

**⌘ Boşluk** tuşlarına bas, **Terminal** yazıp **Return**’e bas. Şu satırı yapıştır ve yeniden **Return**’e bas:

```bash
curl -fsSL https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/install.sh | /bin/bash
```

Dosyayla kurmak istersen [macOS için MODAI’yi indir](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/modai-macos.zip), zip’i aç ve **Install MODAI.command** dosyasını çalıştır.

<details>
<summary>macOS dosyayı engelliyor mu?</summary>

Pakette Apple imzası yok. Önce [SHA-256 değerini](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest) karşılaştır, sonra [Apple’ın yönergesini](https://support.apple.com/tr-tr/102445) izle. [Sentinel](https://github.com/alienator88/Sentinel), imzasız yazılımlar için isteğe bağlı bir üçüncü taraf uygulamasıdır. [Bütün kurulum notları](KILAVUZ.md#macos-için-hızlı-kurulum)

</details>

## Kullanım

### Küçük bir modelle başla

1. [LM Studio](https://lmstudio.ai)’yu kur, içinden **Qwen2.5-Coder 7B Instruct** modelini indir ve yerel sunucusunu başlat. [Ollama](https://ollama.com) da olur.
2. Terminal’i aç, bir klasör oluştur ve MODAI’yi başlat:

   ```bash
   mkdir -p ~/projem && cd ~/projem
   modai
   ```

3. **Yeni görev başlat**’ı seç ve ne istediğini yaz, örneğin *“Koyu tema düğmesi olan bir ana sayfa oluştur.”* `/geri-al` son görevi geri alır.

### Belleğinden büyük bir model kullan

Apple Silicon bir Mac gerekir (M1 veya yenisi). [Qwen4 35B’nin (23,4 GB)](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-IQ2_XXS) iki dosyasını da aynı klasöre indir. Videodaki model budur.

```bash
# yalnızca bir kez: modele kısa bir ad ver, sonra SSD bileşenini ve deneme tarayıcısını kur
modai storage pin ~/Downloads/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf --as big
modai ssd setup

# boş bir klasörde: sayfanı ve nasıl deneneceğini tarif et
modai ssd web --model @big
```

| Komut | Ne yapar |
| --- | --- |
| `modai ssd` | Neyin hazır, neyin eksik olduğunu gösterir |
| `modai ssd web --change "başlığı büyüt"` | Bitmiş bir sayfayı düzeltir |
| `modai ssd web --undo` | Son düzeltmeyi geri alır |
| `modai ssd check sahip/ad` | Hugging Face modelinin bu Mac’e uygun olup olmadığını indirmeden söyler |
| `modai ssd stats` | Onarımların kaç kez işe yaradığını sayar |

DeepSeek Coder V2 Lite dosyaları da komut satırı programları için SSD’den çalışır. [Adım adım kılavuz](KILAVUZ.md)

## MODAI ile yapıldı

İkisini de 23,4 GB’lık bir model, 16 GB belleği olan bir dizüstünde üretti.

| Polaris, web sitesi | Streak, uygulama |
| :---: | :---: |
| ![Yıldız haritalı gözlemevi sitesi Polaris](../site/polaris-646.jpg) | ![Takvimli alışkanlık takipçisi Streak](../site/streak-646.jpg) |
| 64 dakika, 6 tarayıcı denetiminin 6’sı | 38 dakika, 7 tarayıcı denetiminin 7’si |

Hızlı değil. Polaris ikinci bir çalıştırma istedi, birkaç ayrıntıyı da sonradan düz cümleyle düzelttirdik. [Nasıl ölçtük](experiments/ssd646.md) · [Denediğimiz bütün modeller, en iyisi işaretli](MODELLER.md)

## Neden MODAI?

- **Sıradan bir Mac’te büyük modeller.** Model SSD’de kalır. MODAI yalnızca gereken parçaları okur.
- **Önce diğer programların.** Bellek daralınca MODAI modeli duraklatır, sonra sürdürür.
- **Kararı testler verir.** Tarayıcıdaki adımlarını geçemeyen sayfa teslim edilmez.
- **Model takılınca çıkış yolu.** MODAI bozuk kodu gizler ve başka bir yöntem ister.
- **Kontrol sende.** Her görev, değişen dosyaların ve ağ kullanımının listesiyle biter.

## Teknoloji

| Bölüm | Kullandığımız |
| --- | --- |
| Ajan ve komutlar | Python |
| Modeli çalıştırma | SSD’den akıtan kendi bileşenimizle [llama.cpp](https://github.com/ggml-org/llama.cpp), Apple Metal |
| Büyük modeller | Uzman karışımı (MoE) GGUF dosyaları, boş belleği izleyen uzman önbelleği, taslak token’lar |
| Sayfa denemeleri | İnternetsiz Chromium ile [Playwright](https://playwright.dev) |
| Güvenli değişiklik | Yalıtılmış Git kopyaları ve dosyalarının saklanan sürümleri |
| İsteğe bağlı model sunucuları | LM Studio, Ollama |

[Mimari](HARNESS_ARCHITECTURE.md) · [Sürüm notları](RELEASES.md) · [Üçüncü taraf bildirimleri](../THIRD_PARTY_NOTICES.md)

## MODAI’yi destekle

MODAI ücretsizdir ve 16 GB’lık tek bir Mac’te geliştirilir. Desteğin, geliştirme zamanını ve başka çiplere, başka bellek boyutlarına sahip Mac’lerdeki testleri karşılar.

**[♥ Sponsor ol](https://github.com/sponsors/WeAreTheArtMakers)** · Depoya yıldız ver · [Sorun bildir](https://github.com/WeAreTheArtMakers/modAI-local/issues)

[MIT lisansı](../LICENSE) · [We Are The Art Makers](https://wearetheartmakers.com) tarafından geliştirildi
