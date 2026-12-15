#!/bin/bash
# Per-user, versioned macOS installer. Install in the final venv path before activation.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV
cd "$(dirname "$0")"
src="$PWD"
[ "$(uname -s)" = Darwin ] || { echo 'This package requires macOS.' >&2; exit 1; }
case "$(uname -m)" in
  arm64)
    arch=aarch64
    uv_sha=c729adb365114e844dd7f9316313a7ed6443b89bb5681d409eebac78b0bd06c8
    rg_sha=378e973289176ca0c6054054ee7f631a065874a352bf43f0fa60ef079b6ba715 ;;
  x86_64)
    arch=x86_64
    uv_sha=c59d73bf34b58bc8e33a11629f7a255c11789fd00f03cd3e68ab2d1603645de9
    rg_sha=64811cb24e77cac3057d6c40b63ac9becf9082eedd54ca411b475b755d334882 ;;
  *) echo 'Unsupported Mac architecture.' >&2; exit 1 ;;
esac
root="$HOME/.local/share/modai"
bin="$HOME/.local/bin"
launch="$bin/modai"
if [[ -e "$launch" || -L "$launch" ]]; then
  if [[ ! -L "$launch" || "$(readlink "$launch")" != "$root/current/run.sh" ]]; then
    echo "Existing command left untouched: $launch. Move it aside before installing." >&2
    exit 1
  fi
fi
mkdir -p "$root/releases" "$root/data/memory" "$root/cache" "$bin"
mkdir "$root/install.lock" || { echo "Installation already in progress: $root/install.lock" >&2; exit 1; }
trap 'rmdir "$root/install.lock"' EXIT
version='@VERSION@'
echo "Installing MODAI $version for $arch"
shasum -a 256 --check --quiet FILES.sha256
download() {
  local url="$1" hash="$2" out="$3"
  if [[ ! -f "$out" || "$(shasum -a 256 "$out" | cut -d' ' -f1)" != "$hash" ]]; then
    curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --connect-timeout 15 --max-time 300 "$url" -o "$out.part"
    [[ "$(shasum -a 256 "$out.part" | cut -d' ' -f1)" == "$hash" ]] || { echo "Download checksum mismatch" >&2; exit 1; }
    mv -f "$out.part" "$out"
  fi
}
app="$(mktemp -d "$root/releases/$version.XXXXXXXX")"
cp -R "$src/app/." "$app/"
cd "$app"
uv_name="uv-$arch-apple-darwin"
rg_name="ripgrep-15.1.0-$arch-apple-darwin"
download "https://github.com/astral-sh/uv/releases/download/0.11.8/$uv_name.tar.gz" "$uv_sha" "$root/cache/$uv_sha"
download "https://github.com/BurntSushi/ripgrep/releases/download/15.1.0/$rg_name.tar.gz" "$rg_sha" "$root/cache/$rg_sha"
tar -xzf "$root/cache/$uv_sha" --strip-components 1 "$uv_name/uv"
tar -xzf "$root/cache/$rg_sha" --strip-components 1 "$rg_name/rg"
echo 'Setting up isolated Python 3.12 and checked dependencies…'
export UV_PYTHON_INSTALL_DIR="$root/python" UV_CACHE_DIR="$root/cache/uv"
./uv --no-config venv --managed-python --python 3.12 .venv
./uv --no-config pip install --python .venv/bin/python --require-hashes --only-binary :all: -r requirements.lock
mv rg .venv/bin/rg
ln -s "$root/data/memory" memory
if [[ ! -f "$root/data/config.json" ]]; then
  cp config.example.json "$root/data/config.json"
fi
touch .modai-managed
.venv/bin/rg --version >/dev/null
.venv/bin/python -I -c 'import ollama, yaml, playwright, httpx, pytest, xdist, segno'
./run.sh --version
# Both links are replaced atomically on the same filesystem. The previous tree stays usable.
.venv/bin/python -I - "$root" "$app" "$launch" <<'PY'
import os, sys
from pathlib import Path
root, app, launch = map(Path, sys.argv[1:])
current = root / "current"
def activate(link, target):
    tmp = link.with_name(f".{link.name}.{os.getpid()}")
    tmp.symlink_to(target)
    os.replace(tmp, link)
if current.is_symlink():
    previous = current.resolve(strict=True)
    if previous.parent != app.parent.resolve():
        raise SystemExit("Unrecognized MODAI installation")
    activate(root / "previous", previous)
elif current.exists():
    raise SystemExit("Existing directory at current, installation stopped")
activate(current, app)
if not launch.is_symlink():
    launch.symlink_to(current / "run.sh")
PY
case "${SHELL:-/bin/zsh}" in
  */bash) profile="$HOME/.bash_profile" ;;
  *) profile="${ZDOTDIR:-$HOME}/.zshrc" ;;
esac
if [[ "${MODAI_NO_PROFILE:-0}" != 1 ]] && ! grep -Fq '# MODAI user command' "$profile" 2>/dev/null; then
  cat >> "$profile" <<'PATHCONFIG'

# MODAI user command
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) export PATH="$HOME/.local/bin:$PATH" ;;
esac
PATHCONFIG
fi
echo "Installed MODAI $version. Open a new terminal in your project and type modai."
echo 'For this shell run: export PATH="$HOME/.local/bin:$PATH"'
echo 'Use modai --check-update or modai --update. No models were downloaded.'
