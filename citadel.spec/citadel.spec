# -*- mode: python ; coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
#
# PyInstaller: build de UMA PASTA (onedir) da Citadel.
#
#     pyinstaller --noconfirm citadel.spec
#
# Resultado: dist/Citadel/ (Windows, Linux) ou dist/Citadel.app (macOS).
#
# Modo janela vs consola (decisão):
#   * A Citadel é um servidor HTTP local (127.0.0.1) + o browser do sistema;
#     não tem janela própria. O executável arranca o servidor em fundo
#     (relançando-se com --servidor), abre o browser e termina.
#   * Windows e macOS: modo janela (console=False) — um duplo clique não
#     deixa uma consola preta aberta; no macOS é o que produz a Citadel.app.
#     Os erros vão para <dados>/citadel.log. citadel.py trata o caso de
#     sys.stdout/sys.stderr serem None neste modo.
#   * Linux: modo consola — o executável é usado a partir de um terminal ou
#     de um .desktop; a instalação recomendada em Linux continua a ser
#     instalar.sh (Python do sistema, sem PyInstaller).
#
# Dados incluídos: web/ (interface) e citadel/idiomas/ (traduções), nos
# mesmos caminhos relativos que no código-fonte, porque servidor.py e
# i18n.py os procuram a partir de __file__.

import sys

from PyInstaller.utils.hooks import collect_submodules

JANELA = sys.platform in ("win32", "darwin")

a = Analysis(
    ['citadel.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('web', 'web'),
        ('citadel/idiomas', 'citadel/idiomas'),
        ('LICENSE', '.'),
        ('README.md', '.'),
    ],
    hiddenimports=collect_submodules('citadel'),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'unittest', 'pydoc'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Citadel',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=not JANELA,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,      # builds NÃO assinados (ver README)
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Citadel',
)

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='Citadel.app',
        icon=None,
        bundle_identifier='org.citadel.launcher',
        info_plist={
            'CFBundleShortVersionString': '0.2.0',
            'NSHighResolutionCapable': True,
        },
    )
