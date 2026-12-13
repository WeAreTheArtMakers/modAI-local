#!/bin/zsh
set -euo pipefail

cd "${0:A:h}"

if (( $# > 1 )) || [[ -n "${1:-}" && "$1" != "--lmstudio" && "$1" != "--llamacpp" ]]; then
  echo "Usage: ./setup.sh [--lmstudio|--llamacpp]" >&2
  exit 2
fi
if [[ "${1:-}" == "--llamacpp" ]]; then
  if ! command -v "${MODAI_LLAMA_SERVER:-llama-server}" >/dev/null 2>&1; then
    echo "Install llama.cpp first (brew install llama.cpp) or set MODAI_LLAMA_SERVER." >&2
    exit 1
  fi
elif [[ "${1:-}" != "--lmstudio" ]]; then
  echo "==> Checking Ollama..."
  if ! command -v ollama >/dev/null 2>&1; then
    echo "HATA: Ollama bulunamadı. https://ollama.com/download adresinden kurun." >&2
    exit 1
  fi
  ollama --version

  if ! ollama list >/dev/null 2>&1; then
    echo "HATA: Ollama servisine bağlanılamadı. Ollama uygulamasını açın veya 'ollama serve' çalıştırın." >&2
    exit 1
  fi
fi

echo "==> Checking Python..."
python_bin=""
managed_python=""
if command -v uv >/dev/null 2>&1; then
  managed_python="$(uv python find --managed-python 2>/dev/null || true)"
fi
python_candidates=("${MOD_AGENT_PYTHON:-}" .venv/bin/python "$managed_python" python3.13 python3.12 python3.11 python3.10 python3)
for candidate in "${python_candidates[@]}"; do
  [[ -n "$candidate" ]] || continue
  command -v "$candidate" >/dev/null 2>&1 || continue
  if [[ "$candidate" == .venv/bin/python ]] && ! "$candidate" -m pip --version >/dev/null 2>&1; then
    continue
  fi
  if "$candidate" -c 'import sys, ensurepip, venv, xml.parsers.expat; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
    python_bin="$(command -v "$candidate")"
    break
  fi
done
if [[ -z "$python_bin" ]]; then
  echo "HATA: venv, pip ve pyexpat modülleri çalışan Python 3.10+ bulunamadı." >&2
  echo "İpucu: brew install python@3.13" >&2
  exit 1
fi
echo "    $($python_bin --version) ($python_bin)"

if [[ "${python_bin:a}" != "$PWD/.venv/bin/python" ]]; then
  if [[ -e .venv || -L .venv ]]; then
    mkdir -p memory/backups
    backup="$(mktemp -d memory/backups/venv.XXXXXXXX)"
    mv .venv "$backup/venv"
    echo "    Previous environment saved in $backup/venv"
  fi
  echo "==> Creating Python virtual environment..."
  "$python_bin" -m venv .venv
fi

echo "==> Installing Python dependencies..."
source .venv/bin/activate
python -m pip install -r requirements.txt

echo "==> Installing the Playwright Chromium quality-gate browser..."
python -m playwright install chromium

if [[ ! -f config.json ]]; then
  cp config.example.json config.json
fi

if [[ "${1:-}" == "--llamacpp" ]]; then
  echo "Use modai --gguf /path/to/model.gguf doctor or select a GGUF in the model menu."
elif [[ "${1:-}" == "--lmstudio" ]]; then
  echo "LM Studio: modai menüsünde Model ve parametreler üzerinden model seçin."
else
  echo "==> Analyzing hardware and selecting the local model..."
  base_model="${MODAI_BASE_MODEL:-$(python model_advisor.py --model-only)}"
  echo "    Recommended/selected base model: $base_model"
  echo "    Override example: MODAI_BASE_MODEL=qwen3.5:4b ./setup.sh"
  ollama pull "$base_model"
  generated_modelfile=".venv/MODAI.Modelfile"
  python model_advisor.py --base-model "$base_model" --render "$generated_modelfile"

  echo "==> Creating model mod-agent from the selected base..."
  ollama create mod-agent -f "$generated_modelfile"
fi

echo "==> Running local tests..."
python -m pytest -q

echo "==> Installing the global 'modai' command..."
./install-command.sh

echo ""
echo "Setup complete."
echo "Run:"
echo "  cd /path/to/your/project && modai"
echo ""
echo "Or one-shot:"
if [[ "${1:-}" == "--llamacpp" ]]; then
  echo "  modai --gguf /path/to/model.gguf --num-ctx 4096 doctor"
else
  echo "  ./run.sh 'Create a plan for my project'"
fi
