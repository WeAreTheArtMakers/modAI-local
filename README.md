<div align="center">

<img src="site/modai.png" width="96" alt="MODAI logo">

# MODAI

**A free AI coding assistant for your Mac.**<br>Say what you want in plain words. MODAI writes and tests the code,<br>even with models larger than your Mac’s memory.

[![Release](https://img.shields.io/github/v/release/WeAreTheArtMakers/modAI-local?color=c0fb70&labelColor=0b0f16)](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest) [![Tests](https://github.com/WeAreTheArtMakers/modAI-local/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/WeAreTheArtMakers/modAI-local/actions/workflows/tests.yml) [![MIT license](https://img.shields.io/badge/license-MIT-36cfff?labelColor=0b0f16)](LICENSE)

[![Sponsor MODAI on GitHub](site/sponsor.svg)](https://github.com/sponsors/WeAreTheArtMakers)

[Install](#install) · [Use](#use) · [Technology](#technology) · [Guide](docs/GUIDE.md) · [Website](https://wearetheartmakers.github.io/modAI-local/) · [**Türkçe**](docs/README.tr.md)

[![A 23 GB model builds a website and an app on a 16 GB Mac](site/demo-646.gif)](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.46.0/MODAI-6.46-Big-Model-Small-Mac-EN.mp4)

**[▶ Watch the full video (5 min)](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.46.0/MODAI-6.46-Big-Model-Small-Mac-EN.mp4)** · real sessions, long waits sped up

</div>

## How it works

![You describe, a local model writes, MODAI tests, you decide. If a test fails, the model gets the reason and tries again.](site/how-en.svg)

With a local model, the AI runs on your Mac and your code stays there. Cloud models are optional.

## Install

Press **⌘ Space**, type **Terminal** and press **Return**. Paste this line and press **Return**:

```bash
curl -fsSL https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/install.sh | /bin/bash
```

Prefer a file? [Download MODAI for macOS](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest/download/modai-macos.zip), unzip it and open **Install MODAI.command**.

<details>
<summary>macOS blocks the file?</summary>

The package has no Apple signature. Compare its [SHA-256 value](https://github.com/WeAreTheArtMakers/modAI-local/releases/latest) first, then follow [Apple's guidance](https://support.apple.com/en-us/102445). [Sentinel](https://github.com/alienator88/Sentinel) is an optional third-party app for unsigned software. [All installation notes](docs/GUIDE.md#install-modai-on-macos)

</details>

## Use

### Start with a small model

1. Install [LM Studio](https://lmstudio.ai), download **Qwen2.5-Coder 7B Instruct** in it and start its local server. [Ollama](https://ollama.com) works too.
2. Open Terminal, make a folder and start MODAI:

   ```bash
   mkdir -p ~/my-project && cd ~/my-project
   modai
   ```

3. Choose **Start a new task** and write what you need, for example *"Create a homepage with a dark mode button."* `/undo` takes the last task back.

### Use a model larger than your memory

You need an Apple Silicon Mac (M1 or newer). Download both files of [Qwen4 35B (23.4 GB)](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-IQ2_XXS) into one folder. This is the model in the video.

```bash
# only once: give the model a short name, then install the SSD part and the test browser
modai storage pin ~/Downloads/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf --as big
modai ssd setup

# in an empty folder: describe your page and how to test it
modai ssd web --model @big
```

| Command | What it does |
| --- | --- |
| `modai ssd` | Shows what is ready and what is missing |
| `modai ssd web --change "make the title larger"` | Corrects a finished page |
| `modai ssd web --undo` | Takes the last correction back |
| `modai ssd check owner/name` | Says whether a Hugging Face model suits this Mac, before the download |
| `modai ssd stats` | Counts how often repairs helped |

DeepSeek Coder V2 Lite files also run from the SSD, for command line programs. [Step-by-step guide](docs/GUIDE.md)

## Made with MODAI

A 23.4 GB model built both of these on a laptop with 16 GB of memory.

| Polaris, a website | Streak, an app |
| :---: | :---: |
| ![Polaris, an observatory website with a star map](site/polaris-646.jpg) | ![Streak, a habit tracker with a calendar](site/streak-646.jpg) |
| 64 minutes, 6 of 6 browser checks | 38 minutes, 7 of 7 browser checks |

It is not fast. Polaris needed a second run, and we corrected a few details afterwards in plain words. [How we measured](docs/experiments/ssd646.md) · [All models we tried, with the best one marked](docs/MODELS.md)

## Why MODAI?

- **Big models on an ordinary Mac.** The model stays on the SSD. MODAI reads only the parts it needs.
- **Your other apps come first.** When memory gets tight, MODAI pauses the model and continues later.
- **Tests decide, not the model.** A page that fails your steps in the browser is not handed over.
- **A way out when the model is stuck.** MODAI hides the failed code and asks for another method.
- **You stay in control.** Every task ends with a list of changed files and network use.

## Technology

| Part | We use |
| --- | --- |
| Agent and commands | Python |
| Running models | [llama.cpp](https://github.com/ggml-org/llama.cpp) with our SSD streaming worker, Apple Metal |
| Large models | Mixture-of-experts GGUF files, an expert cache that follows free memory, draft tokens |
| Testing pages | [Playwright](https://playwright.dev) with Chromium, offline |
| Safe changes | Isolated Git copies and saved versions of your files |
| Optional model servers | LM Studio, Ollama |

[Architecture](docs/HARNESS_ARCHITECTURE.md) · [Changes by version](docs/RELEASES.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) · The agent loop was informed by [pi](https://github.com/earendil-works/pi)

## Support MODAI

MODAI is free and is built on a single 16 GB Mac. Your support pays for development time and for tests on Macs with other chips and memory sizes.

**[♥ Become a sponsor](https://github.com/sponsors/WeAreTheArtMakers)** · Star this repository · [Report a problem](https://github.com/WeAreTheArtMakers/modAI-local/issues)

[MIT license](LICENSE) · Built by [We Are The Art Makers](https://wearetheartmakers.com)
