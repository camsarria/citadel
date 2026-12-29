@echo off
rem SPDX-License-Identifier: GPL-3.0-or-later
rem Citadel - build para Windows com PyInstaller (NAO TESTADO em Windows real).
rem Requisitos: Python 3.8+ no PATH (py ou python).
rem Resultado: dist\Citadel\Citadel.exe  (build nao assinado: o SmartScreen avisa)
setlocal
cd /d "%~dp0"

where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")

%PY% -B -m unittest discover -s tests -v || goto :erro
%PY% -m pip install --upgrade pyinstaller || goto :erro
%PY% -m PyInstaller --noconfirm --clean citadel.spec || goto :erro

echo.
echo Citadel construida em dist\Citadel\  (executavel: Citadel.exe)
exit /b 0

:erro
echo Falhou a construcao da Citadel. 1>&2
exit /b 1
