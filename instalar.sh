#!/usr/bin/env bash
# crAIX en Linux o macOS (experimental). Uso: bash instalar.sh        (con --cpu no descarga los componentes de NVIDIA)
set -euo pipefail
cd "$(dirname "$0")"

py=""
for c in python3.10 python3.11 python3.12 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(not (3, 10) <= sys.version_info[:2] < (3, 13))'; then py="$c"; break; fi
done
[ -n "$py" ] || { echo "[ERROR] Se necesita Python 3.10, 3.11 o 3.12."; exit 1; }
[ -x .venv/bin/python ] || "$py" -m venv .venv || { echo "[ERROR] Falta el componente venv. En Ubuntu: sudo apt install python3-venv python3-tk"; exit 1; }

req="requirements.txt"
if [ "${1:-}" = "--cpu" ] || [ "$(uname)" = "Darwin" ]; then        # PyTorch sin CUDA
  req="$(mktemp)"; trap 'rm -f "$req"' EXIT
  sed -e '/^--extra-index-url/d' -e 's/+cu128//' requirements.txt > "$req"
  [ "$(uname)" = "Darwin" ] || .venv/bin/python -m pip install torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cpu
fi
.venv/bin/python -m pip install -r "$req"
.venv/bin/python -m pip install -e . --no-deps

[ -f models/md_v5a.0.0.pt ] || echo "[AVISO] Falta models/md_v5a.0.0.pt (ver README)."
ls models/speciesnet/v4.0.3a/*.pt >/dev/null 2>&1 || echo "[AVISO] Falta el clasificador de SpeciesNet en models/speciesnet/v4.0.3a (ver README)."
.venv/bin/python -c 'import tkinter' 2>/dev/null || echo "[AVISO] Sin el selector de carpetas: pegue la ruta a mano, o instale python3-tk."
echo "Listo. Para abrir crAIX: .venv/bin/python -m craix"
