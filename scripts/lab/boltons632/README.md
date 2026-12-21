# Reproduce a real two-defect Python repair

Use a new working directory, Git, Python and MODAI 6.32.0. The measured environment used Python 3.12.11 and pytest 9.2.0. Only run projects you trust. Project tests execute with your user permissions, including loopback sockets in this example. `--no-internet` disables MODAI research and cloud calls. It does not sandbox pytest.

## Prepare the broken project

Run these commands **from the folder containing this README and acceptance.py**. The reference tests stay outside the agent's checkout. Keep the original Git clone outside that checkout as well. The two upstream commits contribute only their test changes.

```bash
set -e
LAB_DIR="$PWD"
HOLDOUT="$LAB_DIR/acceptance.py"
SHA=9581e35b4971302f742f3e1c104dcf815ed59808c29906b500057648ca325eba
test "$(shasum -a 256 "$HOLDOUT" | cut -d' ' -f1)" = "$SHA"
WORK=$(mktemp -d)
cd "$WORK"
git clone --no-checkout https://github.com/mahmoud/boltons.git upstream
mkdir target
git -C upstream archive e66cade323f5c11cebb4bd0f099e634b245adccd | tar -x -C target
git -C target init -q
for rev in c1c25da365cf14878cf5317147e7a09b5d124df5 ec1ff9f6728f5f857402b294c218be731c62af5f
do
  git -C upstream show --format= "$rev" -- tests | git -C target apply -
done
cd target
git add .
git -c user.name=Lab -c user.email=lab@example.org commit -qm baseline
git rev-parse 'HEAD^{tree}'
```

Check for Git tree `66d52961ba2e214f073f3f2f7899d78351722a17`. The snapshot should give 444 passes and two failures. The project has one commit and contains no upstream fix history. Its tests include the regression examples. This is a controlled replay of historical failures.

## Try the CPU route first

```bash
TASK='Find and fix the failing behavior in this repository. Preserve public APIs and tests.'
modai --auto-mode --mode solo --repair-repo --adaptive-solver cpu \
  --allow-write --trust-project-commands --low-memory --no-internet --no-visual-review \
  --compact-learn --cycles 1 --max-hours 1 "$TASK"
```

The original checkout should stay clean. Inspect the patch path printed by MODAI. It sits alongside `state.json`.

## Optional Qwen4 35B route

Follow the [6.32 Metal kit](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.32.0/scripts/compact/README.md) first. Set `RUN` to the absolute lab directory and `MODAI_STRATA_CONTROL` to the trusted control tree. The lab here used Compact v3, a 64 MiB dense cache ceiling and an internal SSD. Use an empty local project history for a cold comparison, then repeat in the same unchanged workspace with a fresh checkpoint for the second worker.

```bash
CHECKPOINT=$(mktemp -d)/image
modai --workspace "$PWD" --model strata:qwen4-35b-a3b-compact \
  --auto-mode --mode solo --repair-repo --low-memory --no-internet --allow-write \
  --trust-project-commands --compact-quality adaptive --compact-learn \
  --compact-candidates 1 --compact-grammar --compact-ssd --no-visual-review \
  --cycles 1 --max-hours 1 --model-timeout 1200 --compact-checkpoint "$CHECKPOINT" \
  --num-ctx 2048 --strata-lab "$RUN" --adaptive-solver model --inference-budget 900 "$TASK"
```

The model ranks four edit families using short error categories. MODAI generates candidate edits using executed source locations. A complete ranking and a passing patch are separate outcomes. For verified reuse, switch `model` to `auto` in `--adaptive-solver model` and use a fresh checkpoint. A zero inference budget in auto mode keeps the model closed. Choose `--no-project-memory` in place of `--compact-learn` to disable reading history and saving dense block priorities.

## Verify a delivery

Set `STATE` to the absolute path of `state.json` next to the patch. Run the following in `target`. Independent verification uses three fresh copies and requires a failing baseline.

```bash
modai lab insights --state "$STATE"
modai lab verify --project "$PWD" --state "$STATE" --holdout "$HOLDOUT" \
  --sha256 "$SHA" --trust-project-commands
git status --short
```

The expected result is 446 passed in the project, 33 passed separately and a clean working tree. These examples check width boundaries and complement ordering. They do not establish correctness for other behaviors. Review the patch before applying it.
