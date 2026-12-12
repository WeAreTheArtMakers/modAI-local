# Repository replay and overnight protocol

Use a disposable machine for historical code. This benchmark builds an old Linux image for compatibility. Keep it separate from production and do not install the archived requirements in your local Python environment. Building the images and downloading repositories require internet access. The test phase runs offline.

## 100 historical cases

```bash
git clone https://github.com/soarsmu/BugsInPy.git memory/validation/BugsInPy
git -C memory/validation/BugsInPy checkout 11c5f1eea954a42132cfd06bf257766a7963e0fd
docker build --platform linux/amd64 --target base -t modai-replay:py38 scripts/lab
docker build --platform linux/amd64 -t modai-replay:extended scripts/lab
python scripts/replay_lab.py memory/validation/BugsInPy memory/validation/lab --download
python scripts/replay_lab.py memory/validation/BugsInPy memory/validation/lab
python scripts/replay_lab.py memory/validation/BugsInPy memory/validation/lab \
  --image modai-replay:extended --retry --only pandas-59
```

The selector uses the same 100 IDs as [the earlier three-line prediction experiment](bugs-100.json). Each archive comes from the fixed upstream commit. The broken variant reverses the BugsInPy production patch while retaining the regression tests. Each side runs in a fresh container with no network, read-only inputs, a disposable temporary filesystem, one CPU, 1 GiB of memory and a 100-second timeout. Commands are parsed as explicit pytest or unittest arguments. The two cookiecutter tox selectors use pytest directly. A shared set of compatible dependencies replaces the heterogeneous historical environments. Native extensions are copied from installed wheels when available. Results apply to these configurations and the selected tests only.

A reproduced control requires a failing test on broken code and a passing test on fixed code. Imports, missing packages, failed collection, unavailable binaries, skipped tests and timeouts are separate outcomes. Only a matching control can be used for the model experiment. The model receives a test selector, a short excerpt of failing output and a hunk with one marked faulty line. It does not receive the upstream replacement. A single-line proposal is evaluated in a new offline container. A passing proposal is evidence for the selected regression, not a general correctness guarantee.

```bash
python scripts/replay_lab.py memory/validation/BugsInPy memory/validation/lab \
  --model lmstudio:google/gemma-4-e2b --only luigi-25 youtube-dl-18
```

Use the same output folder for downloads, controls and candidates. Each case stores its archive hash, image ID, test selection, control results and separate local logs. The original image must still exist for candidate testing. Use a fresh folder if changing the runner or dataset.

## Eight-hour intermittent soak

```bash
caffeinate -i .venv/bin/python scripts/endurance.py --output memory/validation/overnight \
  --hours 8 --interval 600 --model lmstudio:google/gemma-4-e2b
```

Start from a committed checkout with LM Studio running. Use a new private output directory. The script freezes the application at local HEAD. It runs a solo, 6,144-token auto-mode task every ten minutes, varying the input and truncation width in a cart-total fixture. Each attempt starts in a new Git project. A pass requires local-only execution, the expected model, a clean source, successful verification, a patch confined to prices.py and a second replay including hidden inputs. Thermal skips and timeouts count as unsuccessful trials. See `report.json` for the timestamped progress. The clock includes idle time. Samples describe the host at task start and cannot establish peak memory, continuous inference, or reliability on a single eight-hour coding task.
