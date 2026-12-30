#!/usr/bin/env bash
# NOVA Brain — Lanzador 1-clic para macOS
set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "==========================================================="
echo "  NOVA Brain — Laboratorio de Redes Neuronales (macOS)"
echo "==========================================================="

PYTHON_CMD=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_CMD="python3"
elif command -v python >/dev/null 2>&1; then
  if python -c 'import sys; raise SystemExit(0 if sys.version_info[0] >= 3 else 1)' >/dev/null 2>&1; then
    PYTHON_CMD="python"
  fi
fi

if [ -n "$PYTHON_CMD" ] && [ -f "$SCRIPT_DIR/launch_nova_brain.py" ]; then
  echo "[NOVA Brain] Iniciando aplicación de escritorio con $PYTHON_CMD..."
  if "$PYTHON_CMD" "$SCRIPT_DIR/launch_nova_brain.py" "$@"; then
    exit 0
  fi
  echo "[NOVA Brain] Reintentando en modo autónomo (navegador predeterminado)..."
else
  echo "[NOVA Brain] Python 3 no detectado. Abriendo dist/nova_brain.html..."
fi

if [ -f "$SCRIPT_DIR/dist/nova_brain.html" ]; then
  open "$SCRIPT_DIR/dist/nova_brain.html"
else
  echo "[ERROR] No se encontró $SCRIPT_DIR/dist/nova_brain.html" >&2
  exit 1
fi
