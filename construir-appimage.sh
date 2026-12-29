#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Constrói dist/Citadel-x86_64.AppImage a partir do build PyInstaller
# (citadel.spec, uma pasta) que já tem de existir em dist/Citadel/:
#
#     python -m PyInstaller --noconfirm --clean citadel.spec
#     ./construir-appimage.sh
#
# Ferramenta: appimagetool oficial (projeto AppImage/appimagetool, sucessor do
# AppImageKit). Usa $APPIMAGETOOL ou `appimagetool` do PATH; senão descarrega
# o AppImage contínuo para build/. O ícone PNG é gerado a partir de
# web/citadel.svg com rsvg-convert (pacote librsvg2-bin); sem ele só vai o SVG.
#
# Dentro da AppImage o servidor corre no próprio processo (ver EM_APPIMAGE em
# citadel.py); os dados ficam no diretório XDG habitual, fora da AppImage.

set -euo pipefail

AQUI="$(cd "$(dirname "$0")" && pwd)"
cd "$AQUI"

VERSAO="$(sed -n 's/^VERSAO *= *"\(.*\)".*/\1/p' citadel/__init__.py)"
ORIGEM="dist/Citadel"
APPDIR="build/Citadel.AppDir"
SAIDA="dist/Citadel-x86_64.AppImage"
URL_TOOL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"

[ -x "$ORIGEM/Citadel" ] || { echo "Falta $ORIGEM/Citadel — corra primeiro: python -m PyInstaller --noconfirm --clean citadel.spec" >&2; exit 1; }

# -- appimagetool ----------------------------------------------------------
TOOL="${APPIMAGETOOL:-}"
if [ -z "$TOOL" ]; then
    if command -v appimagetool >/dev/null 2>&1; then
        TOOL="$(command -v appimagetool)"
    else
        mkdir -p build
        TOOL="build/appimagetool-x86_64.AppImage"
        [ -x "$TOOL" ] || { curl -fsSL -o "$TOOL" "$URL_TOOL"; chmod +x "$TOOL"; }
    fi
fi

# -- AppDir ----------------------------------------------------------------
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/scalable/apps" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a "$ORIGEM" "$APPDIR/usr/lib/citadel"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# Citadel — ponto de entrada da AppImage.
AQUI="$(dirname "$(readlink -f "$0")")"
exec "$AQUI/usr/lib/citadel/Citadel" "$@"
EOF
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/usr/share/applications/citadel.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Citadel
GenericName=Game Launcher
GenericName[pt]=Lançador de jogos
Comment=Local launcher for your installed games
Comment[pt]=Lançador local dos jogos que já tem instalados
Exec=Citadel
Icon=citadel
Terminal=false
Categories=Game;
Keywords=games;steam;heroic;lutris;emulator;
X-AppImage-Version=$VERSAO
EOF
ln -s usr/share/applications/citadel.desktop "$APPDIR/citadel.desktop"

cp web/citadel.svg "$APPDIR/usr/share/icons/hicolor/scalable/apps/citadel.svg"
if command -v rsvg-convert >/dev/null 2>&1; then
    rsvg-convert -w 256 -h 256 web/citadel.svg \
        -o "$APPDIR/usr/share/icons/hicolor/256x256/apps/citadel.png"
    cp "$APPDIR/usr/share/icons/hicolor/256x256/apps/citadel.png" "$APPDIR/citadel.png"
else
    echo "aviso: rsvg-convert não encontrado — ícone só em SVG" >&2
    rmdir "$APPDIR/usr/share/icons/hicolor/256x256/apps"
    cp web/citadel.svg "$APPDIR/citadel.svg"
fi
ln -s "$(ls "$APPDIR" | grep -m1 '^citadel\.\(png\|svg\)$')" "$APPDIR/.DirIcon"

# -- AppImage --------------------------------------------------------------
rm -f "$SAIDA"
# APPIMAGE_EXTRACT_AND_RUN: o appimagetool corre mesmo sem FUSE (CI, contentores)
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 VERSION="$VERSAO" "$TOOL" --no-appstream "$APPDIR" "$SAIDA"
chmod +x "$SAIDA"
echo "OK: $SAIDA"
