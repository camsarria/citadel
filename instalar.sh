#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Citadel — instalação por utilizador (Linux). Idempotente: pode correr-se
# de novo para atualizar. Não precisa de root e nunca toca nos dados do
# utilizador (ficam em ${XDG_DATA_HOME:-~/.local/share}/citadel).
#
#   ./instalar.sh            instala/atualiza em ~/.local/share/citadel-app
#   CITADEL_PREFIX=DIR ./instalar.sh   instala noutra pasta
set -eu

SRC=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}
DEST=${CITADEL_PREFIX:-$DATA_HOME/citadel-app}
APPS=$DATA_HOME/applications
BIN=$HOME/.local/bin
MARCA=".citadel-app"
MANIFESTO=".citadel-manifesto"
# ficheiros de topo que pertencem à instalação (D3: limpos antes de atualizar)
TOPO="citadel.py LICENSE README.md requirements.txt desinstalar.sh"

falha() { echo "Citadel: $*" >&2; exit 1; }
# Escapes da especificação Desktop Entry: valor de texto (\ -> \\) e
# argumento de Exec entre aspas (\ " ` $ escapados, % -> %%).
desk_texto() { printf '%s' "$1" | sed 's/\\/\\\\/g'; }
desk_arg() { desk_texto "\"$(printf '%s' "$1" | sed -e 's/[\\"`$]/\\&/g' -e 's/%/%%/g')\""; }

# --- dependências -----------------------------------------------------------
PY=$(command -v python3 || true)
[ -n "$PY" ] || falha "python3 não encontrado / python3 not found (>= 3.8)."
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' \
  || falha "é preciso Python >= 3.8 / Python >= 3.8 is required."
if ! command -v magick >/dev/null 2>&1 && ! command -v convert >/dev/null 2>&1; then
  echo "Aviso / Warning: ImageMagick não encontrado — a Citadel funciona, mas a arte fica limitada."
  echo "                 ImageMagick not found — Citadel works, but artwork is limited."
fi
command -v xdg-open >/dev/null 2>&1 || echo "Aviso / Warning: xdg-open não encontrado (xdg-utils) — necessário para Heroic e ligações web."

# --- cópia ------------------------------------------------------------------
if [ -e "$DEST" ] && [ ! -f "$DEST/$MARCA" ]; then
  falha "$DEST existe e não é uma instalação da Citadel; nada foi alterado."
fi
mkdir -p "$DEST"
DEST=$(CDPATH='' cd -- "$DEST" && pwd)
echo "Citadel instalada por instalar.sh" > "$DEST/$MARCA"
# D3: remove o que uma versão anterior instalou (manifesto) + os ficheiros de
# topo conhecidos; só nomes simples dentro de $DEST, nunca nada alheio.
{ [ -f "$DEST/$MANIFESTO" ] && cat "$DEST/$MANIFESTO"; echo $TOPO | tr ' ' '\n'; } |
  while IFS= read -r f; do
    case "$f" in ''|.|..|*/*|"$MARCA"|"$MANIFESTO") continue ;; esac
    rm -f -- "$DEST/$f"
  done
rm -rf "$DEST/citadel" "$DEST/web"
mkdir -p "$DEST/citadel/idiomas" "$DEST/web"
install -m 0644 "$SRC/citadel/"*.py "$DEST/citadel/"
install -m 0644 "$SRC/citadel/idiomas/"*.json "$DEST/citadel/idiomas/"
install -m 0644 "$SRC/web/index.html" "$SRC/web/app.js" "$SRC/web/estilo.css" "$SRC/web/citadel.svg" "$DEST/web/"
install -m 0755 "$SRC/citadel.py" "$DEST/citadel.py"
install -m 0644 "$SRC/LICENSE" "$SRC/README.md" "$SRC/requirements.txt" "$DEST/"
install -m 0755 "$SRC/desinstalar.sh" "$DEST/desinstalar.sh"
echo $TOPO | tr ' ' '\n' > "$DEST/$MANIFESTO"

# --- comando 'citadel' ------------------------------------------------------
mkdir -p "$BIN"
if [ ! -e "$BIN/citadel" ] || grep -q "citadel-app-launcher" "$BIN/citadel" 2>/dev/null; then
  cat > "$BIN/citadel" <<LAUNCH
#!/bin/sh
# citadel-app-launcher (gerado por instalar.sh)
exec "$PY" -B "$DEST/citadel.py" "\$@"
LAUNCH
  chmod 0755 "$BIN/citadel"
else
  echo "Aviso: $BIN/citadel já existe e não é da Citadel; não foi alterado."
fi

# --- entrada de menu (caminhos resolvidos agora) ----------------------------
mkdir -p "$APPS"
cat > "$APPS/citadel.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Citadel
GenericName=Game Launcher
GenericName[pt]=Launcher de jogos
GenericName[pt_PT]=Launcher de jogos
Comment=Steam, Heroic, Lutris and emulators in one local library
Comment[pt]=Steam, Heroic, Lutris e emuladores numa biblioteca local
Comment[pt_PT]=Steam, Heroic, Lutris e emuladores numa biblioteca local
Exec=$(desk_arg "$PY") -B $(desk_arg "$DEST/citadel.py")
Icon=$(desk_texto "$DEST/web/citadel.svg")
Terminal=false
Categories=Game;
Keywords=games;launcher;steam;heroic;lutris;emulator;jogos;
DESK
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" >/dev/null 2>&1 || true

echo "Citadel instalada em $DEST"
echo "  menu:     $APPS/citadel.desktop"
echo "  comando:  $BIN/citadel"
echo "  dados:    ${CITADEL_DATA_DIR:-$DATA_HOME/citadel} (criado no primeiro arranque)"
