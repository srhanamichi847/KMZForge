#!/usr/bin/env bash
# Compila el manifiesto Flatpak de KMZForge y genera KMZForge.flatpak
#
# Requisitos: flatpak y flatpak-builder
#   sudo apt install flatpak flatpak-builder
set -euo pipefail

APP_ID="io.github.srhanamichi847.KMZForge"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

MANIFEST="${APP_ID}.yml"
BUILD_DIR="build-dir"
REPO_DIR="repo"
BUNDLE="KMZForge.flatpak"
RUNTIME="org.freedesktop.Platform//24.08"
SDK="org.freedesktop.Sdk//24.08"

for cmd in flatpak flatpak-builder; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo "ERROR: falta '$cmd'. Instálalo con: sudo apt install flatpak flatpak-builder" >&2
        exit 1
    fi
done

# 1) Regenerar iconos por si cambió assets/icon.png
if [ -f assets/icon.png ] && command -v python3 >/dev/null 2>&1; then
    if python3 -c "import PIL" >/dev/null 2>&1; then
        python3 scripts/prepare_icons.py || true
    else
        echo "Aviso: Pillow no está instalado; se usan los iconos ya generados en assets/."
    fi
fi

# 2) Comprobar runtime y SDK (instalación de sistema o de usuario)
runtime_installed() {
    flatpak info --system "$1" >/dev/null 2>&1 || flatpak info --user "$1" >/dev/null 2>&1
}

if ! runtime_installed "$RUNTIME" || ! runtime_installed "$SDK"; then
    echo "Instalando $RUNTIME y $SDK desde Flathub (usuario)..."
    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    flatpak install --user -y flathub "$RUNTIME" "$SDK"
fi

# 3) Compilar el manifiesto
echo "Compilando $MANIFEST..."
flatpak-builder --force-clean --repo="$REPO_DIR" "$BUILD_DIR" "$MANIFEST"

# 4) Empaquetar como archivo único instalable (.flatpak)
echo "Generando $BUNDLE..."
flatpak build-bundle "$REPO_DIR" "$BUNDLE" "$APP_ID"

echo
echo "Listo: $ROOT_DIR/$BUNDLE"
echo "Instalar localmente con:  flatpak install --user --reinstall $ROOT_DIR/$BUNDLE"
echo "Ejecutar con:             flatpak run $APP_ID"
