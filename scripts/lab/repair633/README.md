# MODAI 6.33 · Two historical repairs

The [report](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.33.0/docs/experiments/predictive-streaming.md) explains the experiment. Keep this folder outside both target projects. The agent needs only the broken checkouts, their own pytest suites and a general repair request. Do not copy the acceptance files or upstream repositories into the projects.

Use trusted code only. This recipe executes build tools and project tests with your user permissions. Git isolation protects the original checkout from edits. It does not sandbox project commands. Preparing the repositories and test environments needs a network connection. Model runs use local storage and no MODAI web research or cloud model.

## Create the inputs

Run in Bash from the folder with the two external checks. Use a clean source checkout of the [MODAI 6.33.0 tag](https://github.com/WeAreTheArtMakers/modAI-local/tree/v6.33.0). Set `MODAI` to that checkout's absolute path. Both interpreters should use the same isolated MODAI data directory for the transfer experiment.

```bash
set -eo pipefail
LAB="$PWD"
WORK=$(mktemp -d)
cd "$WORK"
git clone --filter=blob:none --no-checkout https://github.com/pytoolz/toolz.git toolz-history
git clone --filter=blob:none --no-checkout https://github.com/Suor/funcy.git funcy-history

snapshot() {
  local project="$1" parent="$2" testrev="$3" expected="$4"
  mkdir "$project"
  git -C "$project-history" archive "$parent" | tar -x -C "$project"
  git -C "$project" init -q
  git -C "$project-history" show --format= "$testrev" -- 'tests/*.py' '*/tests/*.py' |
    git -C "$project" apply -
  git -C "$project" add -f .
  git -C "$project" -c user.name=Lab -c user.email=lab@example.org commit -qm baseline
  test "$(git -C "$project" rev-parse 'HEAD^{tree}')" = "$expected"
}

snapshot toolz 55ce42dc3b6f786ed9d4e38633cc5cfe3622a526 \
  d2eba0374a452c2b18fe188b04527e22bda3548c b8355a3c7aa886a795106bc66df454882497ad82
snapshot funcy d2b98600021ef2d6760ca7db84b266decb4f2e3b \
  6637a4fd263a0614bd681727662e1cb5fab56f73 a2e3a0130a07c9553b4bb67619b1bab9d061ff4c

uv venv --python 3.14 v314
uv venv --python 3.12 v312
for env in v314 v312
do
  uv pip install --python "$env/bin/python" -r "$MODAI/requirements.txt" \
    pytest==9.2.0 whatever==0.7 freezegun
done
git clone --no-local toolz toolz-build
git -C toolz-build tag 1.1.0
uv pip install --python v314/bin/python --no-deps ./toolz-build
```

Toolz has a version metadata test and a Python 3.14-specific test. The tag above is local to the disposable build clone and supplies the version metadata from the same broken source. Funcy uses a separate test-only commit. All target project changes are upstream tests. Expect 192 passes and one failure in Toolz, 215 passes and one failure in Funcy.

## Repair locally

Choose `project=toolz` first, then `project=funcy`. Run the following setup again when switching projects. Use a new shell or return to `"$WORK"` first.

```bash
project=toolz
case "$project" in
  toolz) env=v314; seal=f7fe90c7e5cdf18b964614fa843a6fefbb4c875ad231f2d80863fb56cf261d71 ;;
  funcy) env=v312; seal=95384bcd76d86445c5480d88c1a73b10ab23b78cc5d35e2471f809cc01746a2d ;;
esac
PY="$WORK/$env/bin/python"
export PATH="$WORK/$env/bin:$PATH"
cd "$WORK/$project"
HOLDOUT="$LAB/check_$project.py"
test "$(shasum -a 256 "$HOLDOUT" | cut -d' ' -f1)" = "$seal"
TASK='Find and fix the failing behavior in this repository. Preserve public APIs and tests.'
common=(--workspace "$PWD" --mode solo --auto-mode --repair-repo --low-memory
  --allow-write --trust-project-commands --no-internet --no-visual-review --cycles 1 --max-hours 1)
"$PY" -B "$MODAI/orchestrator.py" "${common[@]}" --adaptive-solver cpu --no-project-memory "$TASK"
```

## Optional Qwen4 35B experiment

Build and stage the [6.33 Metal kit](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.33.0/scripts/compact/README.md). Set `RUN` to the absolute lab directory and export `MODAI_STRATA_CONTROL` for that build. Use an empty private checkpoint path for every run. Use the same MODAI history for both projects. A different source checkout with empty run history was used for the synchronous control.

```bash
"$PY" -B "$MODAI/orchestrator.py" "${common[@]}" \
  --model strata:qwen4-35b-a3b-compact --strata-lab "$RUN" --num-ctx 2048 \
  --adaptive-solver model --compact-quality adaptive --compact-candidates 1 \
  --compact-grammar --compact-ssd --compact-learn --share-repair-strategies \
  --compact-checkpoint "$(mktemp -d)/image" --model-timeout 1200 --inference-budget 900 "$TASK"
```

Use `--compact-sync-reads` on the same command to disable predictive read overlap while retaining cache and OS advice. To recheck a local repair with the worker closed, change `--adaptive-solver model` to `--adaptive-solver auto` and set `--inference-budget 0`.

Cross-project preferences require `--compact-learn --share-repair-strategies` on both deliveries. Only a small set of strategy labels is eligible. Existing source, test names, model text and old replacement code never enter the receiving model prompt. Omit the sharing flag to use only local project history.

## Verify outside the agent

Set `STATE` to the absolute path to `state.json` next to a delivered patch. The separate laboratory reproduces the failure, applies the patch to a fresh clone and then runs additional tests in a third clone. The acceptance file only enters this step.

```bash
"$PY" -B "$MODAI/orchestrator.py" lab insights --state "$STATE"
"$PY" -B "$MODAI/orchestrator.py" lab verify --project "$PWD" --state "$STATE" \
  --holdout "$HOLDOUT" --sha256 "$seal" --trust-project-commands
git status --short
```

Expected counts are 193 project and 20 independent checks in Toolz, 216 project and 33 independent checks in Funcy. Review the exported patch before applying it.
