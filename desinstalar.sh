#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Citadel — desinstalação. Remove o programa, a entrada de menu e o comando
# 'citadel'. Os dados do utilizador (definições, favoritos, recentes, cache)
# só são apagados com --apagar-dados.
set -eu

DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}
DEST=${CITADEL_PREFIX:-$DATA_HOME/citadel-app}
DADOS=${CITADEL_DATA_DIR:-$DATA_HOME/citadel}
APAGAR_DADOS=0
[ -d "$DEST" ] && DEST=$(CDPATH='' cd -- "$DEST" && pwd)
# mesmo escape que instalar.sh usa no Exec do .desktop
desk_texto() { printf '%s' "$1" | sed 's/\\/\\\\/g'; }
desk_arg() { desk_texto "\"$(printf '%s' "$1" | sed -e 's/[\\"`$]/\\&/g' -e 's/%/%%/g')\""; }
DESK=$DATA_HOME/applications/citadel.desktop
[ "${1:-}" = "--apagar-dados" ] && APAGAR_DADOS=1

if [ -f "$DEST/.citadel-app" ]; then
  # pára o servidor desta instalação, se estiver a correr
  if command -v pkill >/dev/null 2>&1; then
    pkill -f "$DEST/citadel.py --servidor" 2>/dev/null && echo "Servidor da Citadel parado." || true
  fi
  rm -rf "$DEST"
  echo "Removido: $DEST"
else
  echo "Nada a remover em $DEST (não é uma instalação da Citadel)."
fi
# D2: o menu só é removido se o Exec apontar para ESTA instalação
if [ -f "$DESK" ] && grep '^Exec=' "$DESK" | grep -qF " $(desk_arg "$DEST/citadel.py")"; then
  rm -f "$DESK"
  echo "Removido: $DESK"
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
fi
if grep -q "citadel-app-launcher" "$HOME/.local/bin/citadel" 2>/dev/null &&
   grep -qF "\"$DEST/citadel.py\"" "$HOME/.local/bin/citadel"; then
  rm -f "$HOME/.local/bin/citadel"
  echo "Removido: $HOME/.local/bin/citadel"
fi
if [ "$APAGAR_DADOS" = 1 ]; then
  if [ -f "$DADOS/config.json" ] || [ -f "$DADOS/citadel.log" ] || [ -d "$DADOS/cache" ]; then
    rm -rf "$DADOS"
    echo "Dados apagados: $DADOS"
  fi
else
  if [ -d "$DADOS" ]; then
    echo "Os seus dados ficaram em $DADOS (use --apagar-dados para os remover)."
  fi
fi
