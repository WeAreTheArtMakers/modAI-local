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

## Compatibility passes

A blocked test is retried in project-specific images. The legacy Dockerfile uses the extended image built above. The `tools` target uses the repository's own mpl_toolkits package and relaxes historical escape-sequence warnings. The `markers` target supports the old pytest marker API. The `requests` target uses the legacy HTTP client. Networking stays disabled. No external services are contacted by the tests.

```bash
for target in compat tools markers requests nlp images locale; do
  docker build --platform linux/amd64 -f scripts/lab/Dockerfile.legacy \
    --target "$target" -t "modai-replay:$target" scripts/lab
done
python scripts/replay_lab.py memory/validation/BugsInPy memory/validation/lab \
  --image modai-replay:tools --only black-3 matplotlib-28 --retry
docker build --platform linux/amd64 -f scripts/lab/Dockerfile.tf1 -t modai-replay:tf1 scripts/lab
python scripts/replay_lab.py memory/validation/BugsInPy memory/validation/lab \
  --image modai-replay:tf1 --only keras-4 --retry
docker build --platform linux/arm64 -f scripts/lab/Dockerfile.pandas \
  -t modai-replay:pandas scripts/lab
python scripts/replay_lab.py memory/validation/BugsInPy memory/validation/lab \
  --image modai-replay:pandas --compile-pandas --only pandas-59 --retry
```

The locale image runs the tests under an ASCII default file encoding so implicit UTF-8 assumptions become observable. The images target adds Pillow, the nlp target uses older spaCy wheels and the tf1 build provides Python 3.7 with TensorFlow 1.15 for one optimizer test. Older archive readers extract only regular files into a fresh directory. The container init process gives subprocess-aware tests a parent process.

For the Python-only pandas changes, the native path builds extensions once per commit with a single compiler worker and a separate 900-second build timeout. A temporary tar file passes the binaries to two fresh offline containers. The host never imports those extensions. Each regression has the same 100-second test timeout as the other projects.

## Bounded follow-up

```bash
python scripts/replay_lab.py memory/validation/BugsInPy memory/validation/lab \
  --model lmstudio:google/gemma-4-e2b --rank-edits --only luigi-25 youtube-dl-18
```

The follow-up keeps the first result. The marked pre-fix statement is parsed into a syntax tree. The generator produces up to six options from operators, constants, slices, calls and small literal collections. If there is a choice, the model selects which candidate to try first. Single options need no model inference. The harness tests alternatives until a candidate passes twice or the options run out. No options counts as unsolved. This is a targeted, test-guided experiment with a known location. It does not measure autonomous bug discovery.

## Live panel smoke test

On a 16 GiB Apple Silicon Mac, [a separate integration run](panel-smoke.json) used Gemma 4 E2B in LM Studio with a 6,144-token context. A 390 px Chromium window sent a pause during the first turn, observed a pause before turn two and resumed the same process. The trace connected the subtotal return to checkout. The patch removed the unwanted slice, passed the original tests, acceptance oracle and test-integrity checks, and passed `git apply --check` against the unchanged source. This run took 227.432 seconds and used 11,112 local tokens across multiple requests, with zero cloud tokens. Other local workloads were active. The panel was tested on loopback. The automated TLS test uses a temporary certificate, without exposing the machine on a LAN.

## Recovering a local soak

For a long test started by an editor, use a separate macOS Terminal session as a fallback. Find the Python PID for the running `scripts/endurance.py` process. Use the same trusted output folder and model as the original process.

```bash
pgrep -fl 'scripts/endurance.py'
caffeinate -i .venv/bin/python -u scripts/endurance.py \
  --output memory/validation/overnight --supervise-pid WORKER_PID
```

The supervisor waits without calling the model. If that process exits before completing the run, the supervisor checks the frozen revision and model, records the takeover in `recoveries` and continues from the last saved elapsed time. An unfinished trial counts as unsuccessful. A lock prevents two supervisors from taking over together. To disable takeover before intentionally stopping the worker, create `stop-supervisor` inside the output folder. This does not stop a worker already running. Keep the computer awake and LM Studio available. The supervisor is a local process and does not handle a reboot or sign-out.

Read the current report from the project root without asking a model or using any cloud service.

```bash
.venv/bin/python -c 'import json,sys; r=json.load(open(sys.argv[1])); print(r["status"], r["passed"], "/", len(r["trials"]), "elapsed seconds", r["elapsed"], "recoveries", len(r.get("recoveries", [])))' memory/validation/overnight/report.json
```
