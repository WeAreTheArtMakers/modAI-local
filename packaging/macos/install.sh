#!/bin/bash
# This file is rendered with the exact archive URL and checksum at release time.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
[[ "$(uname -s)" == Darwin ]] || { echo 'MODAI installer requires macOS.' >&2; exit 1; }
tmp="$(mktemp -d "${TMPDIR:-/tmp}/modai.XXXXXXXX")"
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
curl --proto '=https' --proto-redir '=https' -fsSL --connect-timeout 15 --retry 3 --max-time 180 \
  'https://github.com/WeAreTheArtMakers/modAI-local/releases/download/v@VERSION@/modai-macos.zip' -o modai-macos.zip
echo '@SHA256@  modai-macos.zip' | shasum -a 256 -c -
ditto -x -k modai-macos.zip .
/bin/bash "MODAI/Install MODAI.command"
