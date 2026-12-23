# MODAI

**Build software with AI models on your own Mac, including models that do not fit in its memory.**

[![Sponsor MODAI on GitHub](site/sponsor.svg)](https://github.com/sponsors/WeAreTheArtMakers)

[Install](#install) · [Use](#use) · [Türkçe](#türkçe) · [Website](https://wearetheartmakers.github.io/modAI-local/) · [Guide](docs/GUIDE.md) · [Changes by version](docs/RELEASES.md)

MODAI is an open-source coding agent for the terminal. It runs a local model, writes code in your project, tests the result and shows you what changed. Your code stays on your computer unless you choose a cloud model.

[![A 23 GB model builds a website and an app on a 16 GB Mac](site/video-646.jpg)](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.46.0/MODAI-6.46-Big-Model-Small-Mac-EN.mp4)

*Watch: a 23 GB model builds a website and an app on a 16 GB Mac (5 min). Real sessions, long waits sped up.*

## What makes it different

- **Models larger than your RAM.** MODAI streams the weights of supported mixture-of-experts models from the SSD. A 23.4 GB Qwen4 35B builds web apps on a 16 GB M1 Pro.
- **Work survives a busy Mac.** MODAI watches memory, heat and swap. When the Mac is under pressure it saves the text, waits and continues from the same place.
- **Tests decide, not the model.** A program must pass your examples. A page must pass your steps in a real browser. Otherwise MODAI does not deliver it.
- **You stay in control.** Every task ends with a list of changed files and network use. `/undo` restores the files.

## Install

You need macOS. The SSD features need an Apple Silicon Mac.

```bash
curl -fsSL https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/install.sh | /bin/bash
```

You can also [download the installer](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/modai-macos.zip) and open **Install MODAI.command**. The package has no Apple signature. If macOS stops it, compare the [SHA-256 value](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest) and read [Apple's guidance](https://support.apple.com/en-us/102445). [Sentinel](https://github.com/alienator88/Sentinel) is an optional third-party app for unsigned software. [Full installation notes](docs/GUIDE.md#install-modai-on-macos)

## Use

Open a project folder and start MODAI. It works with models from LM Studio, Ollama or a GGUF file.

```bash
cd my-project
modai
```

For a model larger than your memory:

```bash
modai storage pin /path/to/model.gguf --as big   # name a GGUF file you already have
modai ssd setup                                  # install the SSD worker once
modai ssd                                        # see what is ready and what is missing
modai ssd web --model @big                       # build a web app and test it in a browser
modai ssd new && modai ssd run --model @big      # build a command line program from examples
```

Supported for SSD streaming: Qwen4 MoE and DeepSeek Coder V2 Lite GGUF files. [Task format, measurements and limits](docs/experiments/ssd646.md)

## Built with

Python · [llama.cpp](https://github.com/ggml-org/llama.cpp) with a patched worker for SSD streaming · Apple Metal · [Playwright](https://playwright.dev) and Chromium for browser checks · isolated Git copies for coding runs · LM Studio and Ollama as optional model servers

The design of the persistent agent loop was informed by [pi](https://github.com/earendil-works/pi). [Architecture](docs/HARNESS_ARCHITECTURE.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

## Support MODAI

MODAI is free and MIT licensed. It is built and measured on one 16 GB laptop. Sponsorship pays for development time and for testing on more Macs and more models.

**[Become a sponsor](https://github.com/sponsors/WeAreTheArtMakers)** · Star the repository · [Report a problem](https://github.com/WeAreTheArtMakers/modAI-local/issues)

## Türkçe

**Kendi Mac’inde, belleğine sığmayan modellerle bile yazılım geliştir.**

MODAI, terminalde çalışan açık kaynaklı bir kodlama ajanıdır. Yerel bir model çalıştırır, projende kod yazar, sonucu test eder ve neyin değiştiğini gösterir. Bulut modeli seçmediğin sürece kodun bilgisayarından çıkmaz.

[Videoyu izle](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.46.0/MODAI-6.46-Big-Model-Small-Mac-EN.mp4): 23 GB’lık bir model, 16 GB’lık bir Mac’te bir web sitesi ve bir uygulama üretiyor (5 dk, İngilizce).

- **RAM’den büyük modeller.** Desteklenen uzman karışımı modellerin ağırlıklarını SSD’den okur. 23,4 GB’lık Qwen4 35B, 16 GB’lık bir M1 Pro’da web uygulaması üretir.
- **Yoğun Mac’te kaybolmayan iş.** Bellek, ısı ve takas izlenir. Baskı artınca yazılanlar kaydedilir, MODAI bekler ve aynı yerden sürdürür.
- **Kararı testler verir.** Program örneklerini, sayfa gerçek tarayıcıdaki adımlarını geçmeden teslim edilmez.
- **Kontrol sende.** Her görev değişen dosyaları ve ağ kullanımını yazarak biter. `/geri-al` dosyaları geri getirir.

Kurulum için yukarıdaki `curl` komutunu çalıştır, proje klasöründe `modai` yaz. RAM’den büyük modeller için `modai ssd setup`, ardından `modai ssd` yaz. macOS imzasız paketi durdurursa [kurulum notlarına](docs/KILAVUZ.md#macos-için-hızlı-kurulum) bak.

[Ayrıntılı Türkçe kılavuz](docs/KILAVUZ.md) · [Türkçe site](https://wearetheartmakers.github.io/modAI-local/tr.html) · **[Sponsor ol](https://github.com/sponsors/WeAreTheArtMakers)**

## License

[MIT](LICENSE) · Built by [We Are The Art Makers](https://wearetheartmakers.com)
