#!/usr/bin/env bash
# ==============================================================================
# QStack — Script de compilation macOS (.app + archive .zip)
# Usage :
#   ./build_macos.sh [version]
#   VERSION=1.2.0 ./build_macos.sh
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

VERSION="${1:-${VERSION:-1.2.0}}"
ARCH="$(uname -m)"
PYTHON_BIN="${PYTHON_BIN:-python3}"

echo "=== QStack v${VERSION} — Build macOS (${ARCH}) ==="

if [[ "${SKIP_VENV:-0}" != "1" ]]; then
  BUILD_VENV="${ROOT_DIR}/.venv_build"
  if [[ ! -d "$BUILD_VENV" ]]; then
    echo "[1/5] Création de l'environnement de build (.venv_build)..."
    "$PYTHON_BIN" -m venv "$BUILD_VENV"
  fi
  PY="${BUILD_VENV}/bin/python"
else
  PY="$PYTHON_BIN"
fi

echo "[2/5] Installation des dépendances et de PyInstaller..."
"$PY" -m pip install --upgrade pip
"$PY" -m pip install -r "${ROOT_DIR}/requirements.txt" pyinstaller

echo "[3/5] Préparation de Extras/Companion et de l'icône macOS (.icns)..."
"$PY" -c "import companion_profile; companion_profile.ensure_companion_extras_dir(force_update_profile=True, base_dir='${ROOT_DIR}')"

if [[ -f "${ROOT_DIR}/qstack_logo.png" ]] && command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  ICONSET="${ROOT_DIR}/build/qstack.iconset"
  rm -rf "$ICONSET"
  mkdir -p "$ICONSET"
  for sz in 16 32 128 256 512; do
    sips -z "$sz" "$sz" "${ROOT_DIR}/qstack_logo.png" --out "${ICONSET}/icon_${sz}x${sz}.png" >/dev/null
    sz2=$((sz * 2))
    sips -z "$sz2" "$sz2" "${ROOT_DIR}/qstack_logo.png" --out "${ICONSET}/icon_${sz}x${sz}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o "${ROOT_DIR}/qstack.icns" || true
fi

echo "[4/5] Compilation PyInstaller (QStack.app)..."
QSTACK_ONEFILE=0 "$PY" -m PyInstaller --clean --noconfirm "${ROOT_DIR}/qstack.spec"

echo "[5/5] Création de l'archive macOS (.zip)..."
ARCHIVE="${ROOT_DIR}/dist/QStack-v${VERSION}-macOS-${ARCH}.zip"
rm -f "$ARCHIVE"
(
  cd "${ROOT_DIR}/dist"
  ditto -c -k --sequesterRsrc --keepParent "QStack.app" "$ARCHIVE"
)

echo "Build macOS terminé avec succès : ${ARCHIVE}"
