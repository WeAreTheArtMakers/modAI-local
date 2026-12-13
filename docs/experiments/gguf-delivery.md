# One local edit with llama.cpp and independent delivery checks

13 December 2026 · Apple M1 Pro · 16 GiB · llama.cpp build 10964 · Gemma 4 E4B instruct Q4_K_M · 4,096-token context

## Result

The direct GGUF writer completed a **guided** Python repair in one request and 31.34 seconds of wall time. The model received both the exact source substring and its replacement. This measures tool execution and verification on a known fix. Independent bug discovery and unrestricted overnight coding require separate evaluations.

| Observation | Result |
| --- | --- |
| Real `doctor` probes | Streaming, visible response and native tool calling passed |
| Cold server startup in the successful run | 10.767 seconds |
| Generation | 2,130 input tokens, 39 output tokens, zero cloud tokens |
| In-session verification | Two pytest tests and six fixed acceptance cases passed twice |
| Independent clean clone | Passed in 1.837 seconds, included in wall time |
| Separate `--verify-delivery` replay | Passed in 1.539 seconds without a model request |
| Original repository | Clean, `git apply --check` passed |

The original implementation returned `sum(items[:1])`. The patch returned `sum(items)`. The two tests check a negative discount and an empty cart. The acceptance oracle generated six deterministic cases, including a failure on the original code. Each independent replay also checked the artifact contract, Python quality and protected tests.

[Compact measurement record](gguf-delivery.json) · [Offline regression tests](../../tests/test_direct_delivery.py)

## What failed

- The first catalog scan included a vision projector. The server rejected it. MODAI now filters common projector, draft and secondary shard names. The GGUF header alone cannot prove model compatibility.
- Under active swap pressure, Auto Mode paused without producing a patch. A guided run with automatic layer placement stopped after 87.47 seconds. Limiting GPU placement to 28 layers stopped after 94.38 seconds. Both preserved the original project. A four-thread CPU experiment was interrupted at six minutes without a verified edit. CPU-only operation remains optional.
- Standard solo mode without `--finish-on-pass` made the correct edit, then repeated the obsolete request seven times before the eight-turn limit. Only the first call changed a file. No patch was delivered. Compaction now retains changed paths. For a single reproducible Python contract, an isolated solo writer can also finish directly from two fresh passing rounds.
- The successful trial used **solo mode**. It does not demonstrate that Auto Mode completed under the same load. The installed Gemma 4 E2B was MLX, so the GGUF measurement used E4B. Other applications and test processes shared the Mac. These trials do not establish a throughput advantage over LM Studio or Ollama.

## Reproduce the guided trial

Use a disposable directory and the path of a compatible GGUF. Inspect project scripts before granting command execution. This example creates a new repository and leaves the model file untouched.

```bash
MODEL="$HOME/Models/my-coder.gguf"
DEMO=$(mktemp -d)
cd "$DEMO"
git init -q
printf 'def total(items):\n    return sum(items[:1])\n' > prices.py
cat > test_prices.py <<'PY'
from prices import total

def test_discount():
    assert total([5, -2]) == 3

def test_empty():
    assert total([]) == 0
PY
git add prices.py test_prices.py
git -c user.name=Fixture -c user.email=test@example.org commit -qm cart
MODAI_HARNESS_MAX_TURNS=8 modai --gguf "$MODEL" --num-ctx 4096 --isolate \
  --protect-tests --mode solo --allow-write --trust-project-commands \
  --model-timeout 120 --model-max-output 256 --acceptance prices.py:total \
  --oracle sum --finish-on-pass --language en \
  'Fix prices.py total. First call edit on prices.py with old="sum(items[:1])" and new="sum(items)" exactly. After successful edit, reply Done. Keep tests unchanged. Harness runs tests.'
modai --handoff
git status --short
```

Use the reported run ID with `modai --verify-delivery RUN_ID --trust-project-commands`. Review the output and patch before applying it. Timings vary by model, current system load and available memory.
