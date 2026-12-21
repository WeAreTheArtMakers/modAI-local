# MODAI 6.34 · Ten-project Auto Mode benchmark

[Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.34.0) · [Measured results](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.34.0/results.json) · [Method](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.34.0/docs/experiments/router-benchmark.md)

The same request goes to every project. It contains no code, example, file or function name.

> Find and fix the failing behavior in this repository. Preserve public APIs and tests.

## Inputs

The pinned [manifest](manifest.json) includes the exact Git tree, scope, repository, revision, upstream test commits and SHA-256 of each external acceptance file. The projects are separate, single-commit working copies. Keep this kit, upstream Git histories, all acceptance files and MODAI's own checkout outside the ten working copies.

| Case | Source | Task origin | Test scope |
| --- | --- | --- | --- |
| toolz | [Toolz](https://github.com/pytoolz/toolz) | Historical exhausted iteration | Full snapshot |
| funcy | [Funcy](https://github.com/Suor/funcy) | Historical empty suffix | Full snapshot |
| boltons | [Boltons](https://github.com/mahmoud/boltons) | Two historical regressions | Full snapshot |
| humanize | [Humanize](https://github.com/python-humanize/humanize) | Historical empty input | List formatting tests |
| more | [More Itertools](https://github.com/more-itertools/more-itertools) | Injected comparison change | Recipe tests |
| semver | [python-semver](https://github.com/python-semver/python-semver) | Injected arithmetic change | Bump tests |
| jmespath | [JMESPath](https://github.com/jmespath/jmespath.py) | Two injected defects in different files | Function tests and new behavioral checks |
| schedule | [Schedule](https://github.com/dbader/schedule) | Injected method typo | New cancellation and clearing checks |
| colorama | [Colorama](https://github.com/tartley/colorama) | Injected comparison change | Two ANSI test modules |
| sorted | [Sorted Containers](https://github.com/grantjenks/python-sortedcontainers) | Injected arithmetic change | New slice and insertion checks |

Do not report these tasks as new upstream defects. The six injected cases measure known regressions. In the four historical cases the only content taken from later fixes is test code. The Humanize slice supplies a local version stub. The other source slices include the package and the files listed in `prepare.py`.

## Prepare in an isolated directory

Review each upstream snapshot and the scripts before execution. Use only trusted code. Project tests, including loopback socket tests in Boltons, run with your account permissions. Git copies protect the checkout from normal edits. They provide no operating-system sandbox. Fetching the inputs and setting up Python require network access.

Run from this kit using Bash on macOS with Git, `uv` and a checkout of [MODAI v6.34.0](https://github.com/WeAreTheArtMakers/modAI-local/tree/v6.34.0). Set `MODAI` to that checkout's absolute path. A separate, clean checkout per strategy keeps previous evidence out of cold comparisons.

```bash
set -eo pipefail
KIT="$PWD"
WORK=$(mktemp -d)
python3 prepare.py "$WORK"
cmp manifest.json "$WORK/manifest.json"
cd "$WORK"
uv venv --python 3.12 v312
uv venv --python 3.14 v314
for env in v312 v314
do
  uv pip install --python "$env/bin/python" -r "$MODAI/requirements.txt" pytest==9.2.0 whatever==0.7 freezegun
done
git clone --no-local cases/toolz build-toolz
git -C build-toolz tag 1.1.0
uv pip install --python v314/bin/python --no-deps ./build-toolz
```

Toolz needs the Python 3.14-specific tests and version metadata built from its own broken snapshot. No external reference implementation is installed. Boltons may also use a separate trusted Python 3.12 environment with the MODAI requirements. Set `BOLTONS_PY` if needed.

## Run

`run.py` checks the pinned tree and acceptance hashes before each run. It never fetches a remote fix and never submits a patch upstream. Keep all projects clean. Each invocation creates a new output directory. Keep local logs private. The lab returns a failing exit status for missing evidence.

```bash
python3 "$KIT/run.py" "$WORK" "$MODAI" "$WORK/cpu" --mode cpu --trust-project-commands --allow-write
```

For the experimental Qwen4 35B route, build and stage the [6.34 Metal worker](https://github.com/WeAreTheArtMakers/modAI-local/blob/v6.34.0/scripts/compact/README.md) with the dense cache set to 64 MiB. Set `RUN` to that trusted lab's absolute path and export `MODAI_STRATA_CONTROL`. The installer includes neither a model nor the Strata runtime. Do not disable the governor. Test one worker at a time. Budget additional free space for swap and checkpoint data.

```bash
python3 "$KIT/run.py" "$WORK" "$MODAI" "$WORK/model" --mode model --strata-lab "$RUN" --trust-project-commands --allow-write
```

Use `--mode auto` with the same lab for cost-aware routing. This may skip model inference. Add `--case toolz` to run a single case. The model route requires a live verified ranking per case. The model ranks edit families, and Python synthesizes the edits. Compare both the independent verdict and the role before interpreting timings.

The separate `modai lab benchmark` command accepts one or more existing complete Auto Mode deliveries. Supply every interpreter explicitly. Only pass paths to interpreters and projects you trust. It checks the baseline, patched project and sealed external tests in three new copies per case. An ordinary model-assisted Auto Mode delivery with Python-only changes can also be evaluated without the Compact solver. The role is reported separately and cannot prove authorship of a patch.

```bash
modai lab benchmark --require-model --trust-project-commands \
  --case toolz "$WORK/cases/toolz" "$STATE" "$KIT/holdouts/toolz.py" \
  f7fe90c7e5cdf18b964614fa843a6fefbb4c875ad231f2d80863fb56cf261d71 "$WORK/v314/bin/python"
```
