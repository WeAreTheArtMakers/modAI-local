# Persistent Expert Cache · Metal lab for MODAI 6.18

This source-only lab targets one Qwen4-35B-A3B Compact v3 configuration. A normal MODAI installation uses the existing Strata HTTP service. Only a separately built lab engine changes how expert data is read. Keep it separate from working installations. This build accepts one greedy, text-only slot and up to 2,048 tokens. It has no speculative decoding, tool grammar, batching, or numerical parity certification. Do not expose it to a network or use it unattended.

## Inputs

- [Strata source at 1503ce9](https://github.com/Niko1221/Strata/tree/1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2), the [macOS control package and q4_lite resources](https://github.com/Niko1221/Strata/releases/tag/v0.2.35), Metal C++ headers, CMake, Ninja, Xcode command line tools.
- [Pinned Compact v3 and PLE Q4 files](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata/tree/7075570aadec5c33168c9295521d032bc2b83c48). The prepared model folder was about 30 GiB on the test Mac. Leave additional space for conversion and OS swap. The model weights, Apple headers and binaries are separate downloads. Check the original files against these SHA-256 values.

```text
8719b8a8062958b26345759020c6f72317ef1a1acd83df2387ca032cf226cbf7  Qwen4-35B-A3B-Compact.strata
2d98fe1c307fa80497dfc5e10ac47afddee0154a210f420431fe51831cda2c60  Qwen4-35B-A3B-PLE-Q4.gguf
```

Use absolute paths. Set LAB to this directory, SRC to a fresh pinned Strata checkout, CORE to its separately distributed control directory, METAL_CPP to the headers, RESOURCES to the q4_lite metal directory, MODEL to the verified model folder, and RUN to a new directory outside the checkout. For a prepared v6.16 installation keep the existing model path. The converted GGUF refers to the expert file by absolute path.

Only for a fresh conversion, set HF to the upstream tokenizer directory with generation_config.json and tokenizer-compat. Run these commands from a trusted control directory. The helper checks the original converter hash and uses disk spooling and 512-row groups for two large vocabulary matrices. It checks the boundary rows. The experiment has no full-file parity result.

```bash
set -e
cd "$CORE"
OUT="$MODEL/metal/compact"
mkdir -p "$MODEL/metal"
mkdir "$OUT"
PY="$CORE/python/bin/python3"
"$PY" -B "$LAB/metal-compact.py" --strata "$MODEL/Qwen4-35B-A3B-Compact.strata" \
  --ple-gguf "$MODEL/Qwen4-35B-A3B-PLE-Q4.gguf" --hf-dir "$HF" --out "$OUT/Compact.gguf"
"$PY" -B tools/iq_pack.py --gguf "$OUT/Compact.gguf" --out "$OUT/pack" --compat-bf16
"$PY" -B tools/qwen4_strata_pack_fix.py "$OUT/pack"
```

## Build and stage one disposable engine

```bash
set -e
cd "$SRC"
test "$(git rev-parse HEAD)" = 1503ce9f3b2b175c7b1feb74c1f2dd5cf58656e2
git apply --check "$LAB/adaptive.patch"
git apply "$LAB/adaptive.patch"
cp "$LAB/"*.hpp engine/metal/src/engine/
cp "$LAB/solo.inc" engine/metal/probe/
FLAGS="-isystem $(xcrun --show-sdk-path)/usr/include/c++/v1"
cmake -S engine/metal -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DMETAL_CPP_DIR="$METAL_CPP" -DCMAKE_CXX_FLAGS="$FLAGS" -DCMAKE_OBJCXX_FLAGS="$FLAGS" \
  -DSTRATA_BUILD_ID=1503ce9 -DSTRATA_METAL_VERSION=modai-618-q4 -DSTRATA_GEOMETRY=q4_lite
ninja -j 2 -C build window_probe
python3 "$LAB/prepare.py" "$RUN" "$MODEL" "$SRC/build/window_probe" "$RESOURCES"
```

## Run locally with supervision

Save other work first. Check that port 8080 is free. Keep Activity Monitor visible. Stop the test server on sustained swap activity or thermal pressure. The MODAI call guard can cancel a request but cannot stop a server you started. Our lab also used a separate observer of the test process group. Its stop conditions and the sample intervals are in the experiment report.

```bash
cd "$CORE"
mkdir "$RUN/home"
HOME="$RUN/home" OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=2 \
  nice -n 10 ./python/bin/python3 -B -u serve/server.py --engine strata \
  --config "$RUN/compact.json" --host 127.0.0.1 --port 8080 --parallel 1 --offline --strict-model
```

Once loading and paging have settled, use `modai --readiness --model strata:qwen4-35b-a3b-compact` from another terminal. Auto Mode repeats this check on its own. End the server with Ctrl+C after the test.

## What changes

The router runs before each layer. A single Metal window keeps immutable expert rows between tokens and requests for the same model. Two slots per layer are reserved in the tail of the existing 256-row staging buffer. Each route halves that layer’s past scores and adds weight for current selections. A hot miss can displace a colder row that the current route does not need. Every unretained miss uses a temporary slot. A wide route can reclaim the tail. The code invalidates a slot before overwriting it, commits a cache entry only after a complete positional read and waits for synchronous dispatch before reusing buffers.

The tested model uses a 457,179,136-byte staging allocation plus small CPU bookkeeping tables. Dense weights, Metal resources and OS memory are separate. The cache ends when the engine unloads the window. It never saves weights or prompts to MODAI project memory.

To change the per-layer limit, set `MODAI_COMPACT_WAYS` as a string inside the staged `compact.json` object's `env` before starting the server. Use `"0"` for a read-through control, `"2"` for the tested setting or another integer up to six. The native log gives `reads`, `bytes`, `hits` and `saved` for each completed chunk. Compare `saved / (bytes + saved)` on identical routes. This counts avoided expert read calls at the application layer. It cannot establish physical SSD traffic, swap writes or end-to-end speedup.

The reader starts with a 192 MiB/s ceiling. It observes read throughput, a Mach reclaimable-page estimate and active swap at layer boundaries. It lowers the ceiling as low as 96 MiB/s under pressure and increases it by 32 MiB/s after three healthy intervals up to 768 MiB/s. A paging burst also triggers a brief wait. No experts are pruned. These numbers describe software pacing, not measured disk speed or token throughput. Client cancellation can interrupt at read boundaries. See STRATA-LICENSE for upstream attribution.
