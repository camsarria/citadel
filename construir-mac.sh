#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Citadel — build para macOS com PyInstaller (NÃO TESTADO em macOS real).
# Requisitos: python3 >= 3.8.
# Resultado: dist/Citadel.app (build não assinado: o Gatekeeper avisa)
set -eu
cd -- "$(dirname -- "$0")"
PY=${PYTHON:-python3}

"$PY" -B -m unittest discover -s tests -v
"$PY" -m pip install --upgrade pyinstaller
"$PY" -m PyInstaller --noconfirm --clean citadel.spec

echo
echo "Citadel construída em dist/Citadel.app"
