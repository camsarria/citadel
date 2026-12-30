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
# ImageMagick embutido: se o host de build tiver ImageMagick (`magick` ou o
# `convert` do IM6; ou $MAGICK=/caminho), é copiado para usr/lib/magick/:
#   bin/magick|convert  wrapper sh (corre o binário com o loader embutido)
#   libexec/            o binário real
#   lib/                bibliotecas de que depende (ldd), exceto o glibc
#   glibc/              loader + libc/libm/... do próprio host de build — só
#                       usados pelo wrapper (ld.so --library-path), nunca
#                       pela Citadel, para não misturar glibc com o sistema
#   etc/                configuração do IM (*.xml das pastas que ele usa)
#   modules/            coders/filters (quando o IM os tem como módulos)
# O AppRun exporta PATH, LD_LIBRARY_PATH, MAGICK_CONFIGURE_PATH e
# MAGICK_*_MODULE_PATH para essa árvore; env_programas_externos (plataforma.py)
# retira-os outra vez antes de lançar jogos, o xdg-open, etc.
# Sem ImageMagick no host de build: aviso claro e a AppImage vai sem ele.
# Só a AppImage: em Windows/macOS o ImageMagick continua externo e opcional.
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
M="$AQUI/usr/lib/magick"
if [ -d "$M/bin" ]; then
    # ImageMagick embutido: tem prioridade sobre o do sistema
    export CITADEL_MAGICK_DIR="$M"
    export PATH="$M/bin${PATH:+:$PATH}"
    export LD_LIBRARY_PATH="$M/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    export MAGICK_CONFIGURE_PATH="$M/etc"
    export MAGICK_CODER_MODULE_PATH="$M/modules/coders"
    export MAGICK_FILTER_MODULE_PATH="$M/modules/filters"
fi
exec "$AQUI/usr/lib/citadel/Citadel" "$@"
EOF
chmod +x "$APPDIR/AppRun"

# -- ImageMagick embutido --------------------------------------------------
# O glibc e o loader não vão para lib/ (que entra no LD_LIBRARY_PATH da
# Citadel): vão para glibc/ e só o wrapper do magick os usa, com o loader
# explícito — assim o magick corre igual em qualquer distro x86_64.
eh_glibc() {
    case "$(basename "$1")" in
        ld-linux*|libc.so*|libm.so*|libmvec.so*|libpthread.so*|libdl.so*|librt.so*|\
        libresolv.so*|libutil.so*|libanl.so*|libnsl.so*|libBrokenLocale.so*) return 0 ;;
    esac
    return 1
}

valor_configure() {  # chave, texto de `magick -list configure` (IM6 Debian/Ubuntu)
    printf '%s\n' "$2" | awk -v k="$1" '$1 == k { $1 = ""; sub(/^ +/, ""); print; exit }'
}

embutir_magick() {
    local exe real nome dest cfg d coders filters interp ld lista f core
    exe="$1"
    real="$(readlink -f "$exe")"
    nome="$(basename "$exe")"            # magick (IM7) ou convert (IM6)
    dest="$APPDIR/usr/lib/magick"
    mkdir -p "$dest/bin" "$dest/libexec" "$dest/lib" "$dest/glibc" "$dest/etc" \
             "$dest/modules/coders" "$dest/modules/filters"
    cp -L "$real" "$dest/libexec/$nome"

    # configuração (*.xml): as pastas que o próprio IM diz usar ("Path: …"
    # nos -list) + CONFIGURE_PATH/SHARE_PATH quando o build os expõe
    cfg="$(LC_ALL=C "$real" -list configure 2>/dev/null || true)"
    for d in $( { for l in configure policy delegate log type color locale; do
                      LC_ALL=C "$real" -list "$l" 2>/dev/null || true
                  done; } | sed -n 's|^Path: \(/.*\)/[^/]*\.xml$|\1|p' | sort -u ) \
             "$(valor_configure CONFIGURE_PATH "$cfg")" "$(valor_configure SHARE_PATH "$cfg")"; do
        d="${d%/}"
        if [ -n "$d" ] && [ -d "$d" ]; then cp -nL "$d"/*.xml "$dest/etc/" 2>/dev/null || true; fi
    done
    if [ -z "$(ls -A "$dest/etc")" ]; then
        echo "aviso: configuração do ImageMagick não encontrada — o embutido vai sem os *.xml" >&2
    fi

    # módulos (coders/filters), se o IM foi construído com eles (ex.: Debian);
    # o do nix tem os coders embutidos na libMagickCore e não tem módulos
    coders="$(valor_configure CODER_PATH "$cfg")"; coders="${coders%/}"
    filters="$(valor_configure FILTER_PATH "$cfg")"; filters="${filters%/}"
    core="$(LC_ALL=C ldd "$real" | awk '$1 ~ /^libMagickCore/ && $3 ~ /^\// { print $3 }' | head -1 || true)"
    if [ -z "$coders" ] && [ -n "$core" ]; then
        coders="$(ls -d "$(dirname "$core")"/ImageMagick-*/modules-*/coders 2>/dev/null | head -1 || true)"
        filters="$(ls -d "$(dirname "$core")"/ImageMagick-*/modules-*/filters 2>/dev/null | head -1 || true)"
    fi
    if [ -n "$coders" ] && [ -d "$coders" ]; then cp -L "$coders"/* "$dest/modules/coders/"; fi
    if [ -n "$filters" ] && [ -d "$filters" ]; then cp -L "$filters"/* "$dest/modules/filters/"; fi

    # dependências (ldd) do binário e de todos os módulos
    interp="$(LC_ALL=C readelf -lW "$real" | sed -n 's/.*program interpreter: \(.*\)]/\1/p')"
    if [ -z "$interp" ]; then echo "erro: $real sem interpretador ELF" >&2; exit 1; fi
    lista="$( { LC_ALL=C ldd "$real"
                for f in "$dest"/modules/*/*.so; do if [ -e "$f" ]; then LC_ALL=C ldd "$f"; fi; done; } \
              | awk '$2 == "=>" && $3 ~ /^\// { print $3 }' | sort -u)"
    for f in $lista "$interp"; do
        if eh_glibc "$f"; then cp -nL "$f" "$dest/glibc/"; else cp -nL "$f" "$dest/lib/"; fi
    done
    chmod -R u+w "$dest"     # a origem pode ser só de leitura (ex.: /nix/store)
    ld="$(basename "$interp")"
    if [ ! -e "$dest/glibc/$ld" ]; then echo "erro: loader $interp não copiado" >&2; exit 1; fi

    {
        echo '#!/bin/sh'
        echo '# ImageMagick embutido na AppImage da Citadel. Corre com o loader e as'
        echo '# bibliotecas que vieram com ele: não depende do ImageMagick nem das'
        echo '# bibliotecas do sistema, nem do LD_LIBRARY_PATH herdado.'
        echo 'D="$(dirname "$(dirname "$(readlink -f "$0")")")"'
        echo 'export MAGICK_CONFIGURE_PATH="$D/etc"'
        echo 'export MAGICK_CODER_MODULE_PATH="$D/modules/coders"'
        echo 'export MAGICK_FILTER_MODULE_PATH="$D/modules/filters"'
        echo "exec \"\$D/glibc/$ld\" --library-path \"\$D/lib:\$D/glibc\" \"\$D/libexec/$nome\" \"\$@\""
    } > "$dest/bin/$nome"
    chmod +x "$dest/bin/$nome"

    # prova mínima ainda no host de build: o wrapper arranca e converte
    if ! env -u LD_LIBRARY_PATH "$dest/bin/$nome" -size 8x8 xc:red png:- >/dev/null 2>&1; then
        echo "erro: o ImageMagick embutido não arranca ($dest/bin/$nome)" >&2; exit 1
    fi
    echo "ImageMagick embutido: $("$dest/bin/$nome" -version | head -1)"
    echo "  $(ls "$dest/lib" | wc -l) bibliotecas + $(ls "$dest/glibc" | wc -l) do glibc; $(du -sh "$dest" | cut -f1) em usr/lib/magick"
}

MAGICK_HOST="${MAGICK:-}"
if [ -z "$MAGICK_HOST" ]; then
    MAGICK_HOST="$(command -v magick 2>/dev/null || command -v convert 2>/dev/null || true)"
fi
if [ -n "$MAGICK_HOST" ] && "$MAGICK_HOST" -version 2>/dev/null | grep -q ImageMagick; then
    embutir_magick "$MAGICK_HOST"
else
    echo "aviso: ImageMagick não encontrado no host de build — a AppImage vai SEM ImageMagick" >&2
    echo "aviso: (capas sem conversão; instale imagemagick ou defina MAGICK=/caminho/magick)" >&2
fi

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
