#!/bin/bash
# Build a separate native server. Never replace an existing engine or fetch weights.
set -euo pipefail
umask 077
[[ "$(uname -sm)" == "Darwin arm64" ]] || { echo 'Apple Silicon macOS required' >&2; exit 1; }
for tool in curl cmake ninja python3 xcrun; do command -v "$tool" >/dev/null; done
here="$(cd "$(dirname "$0")" && pwd)"
dest="${1:-$HOME/.local/share/modai/runtimes/llama-b13513-modai641}"
[[ ! -e "$dest" && ! -L "$dest" ]] || { echo "Choose an unused destination" >&2; exit 1; }
work="$(mktemp -d "${TMPDIR:-/tmp}/modai-build.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
curl -fsSL --proto '=https' --proto-redir '=https' --max-time 300 \
    https://codeload.github.com/ggml-org/llama.cpp/tar.gz/refs/tags/b13513 -o "$work/source.tgz"
echo "e32e94c19f613449c37b4c89cd42660214f696cf67986a823110e079cffc3f77  $work/source.tgz" | shasum -a 256 -c -
tar -xzf "$work/source.tgz" -C "$work"
src="$work/llama.cpp-b13513"
python3 "$here/prepare.py" "$src"
export SDKROOT="$(xcrun --sdk macosx --show-sdk-path)"
export CPLUS_INCLUDE_PATH="$SDKROOT/usr/include/c++/v1"
cmake -G Ninja -S "$src" -B "$work/native" -DCMAKE_BUILD_TYPE=Release \
    -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF \
    -DLLAMA_BUILD_UI=OFF -DLLAMA_OPENSSL=OFF -DGGML_METAL=ON -DGGML_CCACHE=OFF \
    -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON -DCMAKE_INSTALL_RPATH=@loader_path
nice -n 15 cmake --build "$work/native" -j 2 --target llama-server llama-fit-params
"$work/native/bin/llama-server" --version
xcrun clang++ -std=c++17 -O2 -I "$src/src" "$here/replay.cpp" -o "$work/native/bin/modai-expert-replay"
python3 "$here/verify_replay.py" "$work/native/bin/modai-expert-replay"
xcrun clang++ -std=c++17 -O2 "$here/verify_cache.cpp" -lcompression -lz -o "$work/verify-cache"
(cd "$work" && ./verify-cache)
mkdir -p "$(dirname "$dest")"
mkdir "$dest"
cp -RP "$work/native/bin/." "$dest/"
cp "$src/LICENSE" "$dest/"
echo "Built $dest/llama-server"
