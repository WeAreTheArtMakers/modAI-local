# MODAI 6.42 · Reusing verified CLI programs across commits

[Release](https://github.com/WeAreTheArtMakers/modAI-local/releases/tag/v6.42.0) · [Download the measurements](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.42.0/results.json) · [Previous measurements](graph641.md)

## What can be reused?

Run an offline predictive Metal CLI job with project memory enabled. MODAI first checks the exact receipt. A second pointer can locate the same task on an ancestor commit in the same workspace. Both pointers refer to the original tested program. No copy of the weights or of the generated code is added to the index. Rechecking a program cannot extend the seven-day lifetime of the original evidence.

The cross-commit path is limited to an argv contract that creates one top-level Python program. It requires the same model and worker fingerprint, context, Python, target, task examples and protected test snapshot. New tests and changes to build configuration, dependency locks, package initializers, and unrecognized files trigger fresh generation. The comparison admits a small set of documentation edits and modifications of existing Python files. It stops at 64 changed paths and requires an ancestor relation in the original Git repository. Keep the source clean and retain the old commit and run directory.

A bounded AST walk follows local Python imports, including package initializers, under the repository root and `src`. It checks at most 96 files, 2 MB of dependency source and 2,048 import paths. On a simple named import from one function-only leaf module, MODAI can compare the imported functions and the local functions they reference. For more complex modules it compares the complete parsed module. Unsupported dynamic imports, wildcard imports and unresolvable evidence can disable cross-commit reuse. Static analysis is conservative and cannot describe every behavior of Python code.

A match only supplies a candidate. The program bytes, recorded patch and receipt must pass their integrity checks. The candidate must again pass public examples, test integrity and independent project verification on the **new** revision. A mismatch blocks export. Use `--fresh-inference` to request new generation, or remove `--expert-trace` and add `--no-project-memory` to disable memory. An explicit resume still requires the original commit.

## How the three storage levels work

1. The existing device cache keeps selected experts ready for computation. The 6.41 graph still governs eviction, so the route replay policy remains `641`.
2. The 6.42 worker can retain recurrent aligned ranges in host memory after the lossless compression probe chooses bypass. It trades part of the staging queue for a bounded payload budget. A small frequency sketch ages every 16,384 requests. A hash collision may affect admission. Only exact file descriptor, offset, size and CRC matches can serve bytes. A failed integrity check disables this tier and falls back to normal reads.
3. Misses go through the original aligned file reader. No model file is rewritten. Host ranges disappear when the worker closes.

| Reader threads | Former low-memory staging | 6.42 staging | Maximum uncompressed host payload |
| ---: | ---: | ---: | ---: |
| 2 | 8 MiB | 6 MiB | 2 MiB |
| 4 | 16 MiB | 12 MiB | 4 MiB |
| 8 | 32 MiB | 24 MiB | 8 MiB |

These limits are per reader object. Active tensors, the context, graph, metadata, and temporary buffers still require RAM. Host and Metal allocations share memory on Apple Silicon. A worker can instead use the previous lossless compressed tier when the probe justifies it. Host hits count serviced ranges rather than expert selections. A report under `metal.expert_learning.host_tier` contains sampled counters, which may omit the tail of a run. Bytes served do not establish an equal reduction in physical SSD reads.

## How MODAI chooses a request

The `economy` receipt separates exact rechecks, dependency rechecks, checkpoints and actual model requests. It records worker reads, elapsed seconds, token count, model calls and passed tests. Missing worker counters on an active generation stay unknown. A zero-start repeat cannot teach a zero generation cost.

For eligible low-memory DeepSeek CLI work MODAI can choose between requesting an expression with a generic entry point and requesting a complete program. Failure feedback, pressure and explicit read limits take precedence. It looks at the last 250 local runs, up to eight measured attempts per route for the same project, contract kind and engine. A route needs at least two verified deliveries and at least 50% success. Higher success comes first, followed by lower reads, fewer tokens and shorter time per delivery. Failures with observed costs add to the numerator. Two consecutive rejected generations for the same contract can prompt a suggestion to review the task or model. No other model or cloud service is started automatically.

Inspect the local project summary with `modai --expert-history argv`. That summary includes eligible measurements across engines in the workspace. Decision making is restricted to the selected engine.

## Reproduce on an Apple Silicon Mac

Install MODAI, download the [6.42 worker kit](https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v6.42.0/predictive-ssd-kit.zip), and build it once from the extracted root. This is a separate build of pinned llama.cpp b13513. A custom `MODAI_LLAMA_SERVER` takes priority. Older workers can still serve requests but lack the new host tier.

```bash
bash scripts/predictive/build.sh
modai storage pin "/path/to/model.gguf" --as deepseek-agent
modai --ssd-plan @deepseek-agent --num-ctx 1024 --expert-cache-mib auto
modai --calibrate --metal --ssd --gguf @deepseek-agent --predictive-cache \
  --expert-cache-mib auto --num-ctx 1024 --no-internet --model-timeout 600
```

Create the two pinned lab projects with the [6.40 setup](io640.md#reproduce-on-apple-silicon). Read the project and tests before allowing them to run. A clean Git copy does not sandbox arbitrary commands. Use the following shell function from each trusted project.

```bash
run_cli() {
  modai --auto-mode --cli-contract task.json --gguf @deepseek-agent \
    --low-memory --metal --ssd --predictive-cache --expert-cache-mib auto \
    --expert-trace --io-budget-gib 256 --num-ctx 1024 --no-internet \
    --allow-write --trust-project-commands --cycles 2 --model-timeout 600 \
    --max-hours 0.25 "$@"
}
run_cli --fresh-inference
```

Keep the patch outside the source checkout. Make and commit a small unrelated change in the disposable local repository. For example, add a sentence to the tracked `README.rst` in toolz. Run `run_cli` without `--fresh-inference`. Inspect `verified_reuse.match`, `metal.starts`, `economy`, and `delivery.sha256` in the new receipt. Unchanged patch bytes and new test results are required. A repeat may use Git and run tests even when the model never starts. The cumulative per-worker read budget is sampled and can overshoot.
