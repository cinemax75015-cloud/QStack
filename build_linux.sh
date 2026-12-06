#!/usr/bin/env bash
# ==============================================================================
# QStack — Script de compilation Linux (PyInstaller + archive .tar.gz)
# Usage :
#   ./build_linux.sh [version]
#   VERSION=1.2.0 ./build_linux.sh
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

VERSION="${1:-${VERSION:-1.2.0}}"
ARCH="$(uname -m)"
PYTHON_BIN="${PYTHON_BIN:-python3}"

echo "=== QStack v${VERSION} — Build Linux (${ARCH}) ==="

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

echo "[3/5] Préparation de Extras/Companion..."
"$PY" -c "import companion_profile; companion_profile.ensure_companion_extras_dir(force_update_profile=True, base_dir='${ROOT_DIR}')"

echo "[4/5] Compilation PyInstaller (qstack.spec)..."
QSTACK_ONEFILE="${QSTACK_ONEFILE:-0}" "$PY" -m PyInstaller --clean --noconfirm "${ROOT_DIR}/qstack.spec"

echo "[5/5] Ajout du lanceur .desktop et création de l'archive Linux (.tar.gz)..."
BUNDLE_DIR="${ROOT_DIR}/dist/QStack"
if [[ -d "$BUNDLE_DIR" ]]; then
  if [[ -f "${ROOT_DIR}/qstack_logo.png" ]]; then
    cp "${ROOT_DIR}/qstack_logo.png" "${BUNDLE_DIR}/qstack_logo.png"
  fi
  cat > "${BUNDLE_DIR}/QStack.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=QStack
Comment=Régie Spectacle Hybride QLab + Millumin (OpenGL, OSC, Art-Net, MIDI)
Exec=./QStack %f
Icon=qstack_logo
Terminal=false
Categories=AudioVideo;Audio;Video;
MimeType=application/x-qstack-project;
EOF
  chmod +x "${BUNDLE_DIR}/QStack" || true
fi

ARCHIVE="${ROOT_DIR}/dist/QStack-v${VERSION}-Linux-${ARCH}.tar.gz"
rm -f "$ARCHIVE"
tar -C "${ROOT_DIR}/dist" -czf "$ARCHIVE" "QStack"

echo "Build Linux terminé avec succès : ${ARCHIVE}"
