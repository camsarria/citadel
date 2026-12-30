#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Gera a arte dos tiles de streaming (web/streaming-*.png) localmente, só com
# ImageMagick: gradiente nas cores do serviço + nome renderizado. NÃO usa
# logótipos nem imagens descarregadas. Uso:
#
#     FONTE=/caminho/DejaVuSans-Bold.ttf ferramentas/gerar-arte-streaming.sh
#
# Sem $FONTE tenta `fc-match "DejaVu Sans:bold"`.
set -euo pipefail
cd "$(dirname "$0")/.."
MAGICK="$(command -v magick || command -v convert)" || { echo "falta ImageMagick" >&2; exit 1; }
FONTE="${FONTE:-$(fc-match -f '%{file}' 'DejaVu Sans:bold' 2>/dev/null || true)}"
[ -f "$FONTE" ] || { echo "falta fonte TTF (defina FONTE=...)" >&2; exit 1; }

gerar() {  # id cor1 cor2 nome subtítulo
    "$MAGICK" -size 460x215 -define gradient:angle=135 "gradient:$2-$3" \
        \( -size 460x215 radial-gradient:'rgba(255,255,255,0.18)'-none \) -compose screen -composite \
        -font "$FONTE" -fill white -gravity west \
        -pointsize 38 -annotate +28-14 "$4" \
        -fill 'rgba(255,255,255,0.75)' -pointsize 16 -annotate +30+30 "$5" \
        -depth 8 -strip -define png:compression-level=9 "web/streaming-$1.png"
    echo "web/streaming-$1.png"
}
gerar luna        '#2a0d5e' '#8a3ffc' 'Amazon Luna'  'CLOUD GAMING · BROWSER'
gerar geforce-now '#0b1f00' '#76b900' 'GeForce NOW'  'CLOUD GAMING · BROWSER'
gerar xbox-cloud  '#052e05' '#107c10' 'Xbox Cloud'   'CLOUD GAMING · BROWSER'
