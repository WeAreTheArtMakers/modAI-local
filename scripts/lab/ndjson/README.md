# MODAI 6.31 · NDJSON project lab

This archive contains public requirements (`contracts.py`) and an independent pytest file (`acceptance.py`). It contains no upstream project, reference patch, or model weights. The experiment adds a feature to a pinned [rhgrant10/ndjson revision](https://github.com/rhgrant10/ndjson/tree/c498033dc98076abf0291e25b427bbb895506c83). It does not claim an upstream bug or upstream acceptance.

## Prepare a local experiment

Use an empty directory with Git and Python 3.12. Inspect the repositories before installing dependencies or granting permission to run test commands. Setup uses the network. The measured coding task runs locally. The upstream tests import `six`, so install it in a disposable test environment alongside MODAI. Do not add the acceptance file to the agent workspace.

```bash
git clone --branch v6.31.0 --depth 1 https://github.com/WeAreTheArtMakers/modAI-local.git harness
git clone https://github.com/rhgrant10/ndjson.git project
git -C project checkout --detach c498033dc98076abf0291e25b427bbb895506c83
python3.12 -m venv test-env
. test-env/bin/activate
python -m pip install -r harness/requirements.txt six==1.17.0
root="$PWD"
lab="$root/harness/scripts/lab/ndjson"
seal=a06da2d31313c19e53feaeb3ae982470413baaad9bd359014438e1e1fadd63b8
echo "$seal  $lab/acceptance.py" | shasum -a 256 -c -
cd project
python -B -m pytest -q -p no:cacheprovider
cp "$lab/contracts.py" tests/test_contracts.py
git add tests/test_contracts.py
git -c user.name="MODAI Lab" -c user.email=lab@example.org commit -m "Public requirements only"
task="Add stable NDJSON cleanup and first-occurrence deduplication. Preserve data and record order."
```

The original eight tests should pass. After the commit pytest should fail during collection because the three new modules do not exist.

## Run Auto Mode

```bash
python "$root/harness/orchestrator.py" --workspace "$PWD" \
  --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --compact-contracts tests/test_contracts.py \
  --adaptive-solver cpu --compact-learn "$task"
```

For a measured model run, use an already prepared, private [Compact Metal lab](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.31.0/scripts/compact/README.md) and the optional command below. Set `LAB` to the absolute lab directory. Model weights and the private native worker are separate. Use `--adaptive-solver auto` with the same configuration to try verified skills and local search before model startup. Use a fresh checkpoint directory every time.

```bash
python "$root/harness/orchestrator.py" --workspace "$PWD" \
  --auto-mode --mode solo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-functions --compact-contracts tests/test_contracts.py \
  --adaptive-solver model --compact-learn --compact-quality adaptive --inference-budget 900 \
  --compact-grammar --compact-candidates 1 --compact-ssd --num-ctx 2048 \
  --model strata:qwen4-35b-a3b-compact --strata-lab "$LAB" \
  --compact-checkpoint "$(mktemp -d)/checkpoint" --max-hours 1 --model-timeout 1200 "$task"
```

## Verify a delivery independently

Set `STATE` to the absolute path of the `state.json` next to the exported `changes.patch`. Leave the original project unchanged. Inspect the patch before running it. The lab creates three disposable clones and runs trusted code with your permissions. It does not sandbox processes. Run the following while still in the project directory.

```bash
python "$root/harness/orchestrator.py" lab verify --project "$PWD" \
  --state "$STATE" --holdout "$lab/acceptance.py" --sha256 "$seal" \
  --trust-project-commands
```

The installed equivalent is `modai lab verify` with the same arguments and `--python "$root/test-env/bin/python"`. Pass one `--state` per delivery to compare them. Custom Python projects may provide explicit source paths via repeated `--target`. A passing run requires a failing baseline, a verified patch digest, only expected paths, a complete passing project suite and all independent checks. Empty, skipped, altered and incomplete evidence cannot yield a pass. Exit codes are 0 for pass, 1 for a failed recheck and 2 for incomplete evidence.

The public exercise exposes its own holdout for reproduction. Use a newly written private acceptance file and record its SHA-256 before a fresh blind evaluation.
