#!/usr/bin/env bash
# NOVA Brain — Lanzador 1-clic para Linux
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "==========================================================="
echo "  NOVA Brain — Laboratorio de Redes Neuronales (Linux)"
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

HTML_PATH="$SCRIPT_DIR/dist/nova_brain.html"
if [ -f "$HTML_PATH" ]; then
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$HTML_PATH" >/dev/null 2>&1 &
  elif command -v gio >/dev/null 2>&1; then
    gio open "$HTML_PATH" >/dev/null 2>&1 &
  elif command -v sensible-browser >/dev/null 2>&1; then
    sensible-browser "$HTML_PATH" >/dev/null 2>&1 &
  else
    echo "[NOVA Brain] Abre manualmente en tu navegador: file://$HTML_PATH"
  fi
else
  echo "[ERROR] No se encontró $HTML_PATH" >&2
  exit 1
fi
