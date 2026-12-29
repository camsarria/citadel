#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Citadel — ponto de entrada.

  citadel.py                 arranca o servidor (se ainda não estiver a correr)
                             e abre a interface no browser
  citadel.py --servidor      corre só o servidor, em primeiro plano
  citadel.py --sem-browser   garante o servidor em fundo, sem abrir o browser

Opções comuns: --dados DIR (diretório de dados), --porta N.
"""

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True  # não deixa __pycache__ na pasta do programa
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
# Executável do PyInstaller (Windows/macOS/Linux): ver citadel.spec
CONGELADO = bool(getattr(sys, "frozen", False))
# Dentro de uma AppImage o executável vive num ponto de montagem (ou numa
# extração temporária) que desaparece quando o processo principal termina:
# o servidor não pode ficar destacado, corre neste processo.
EM_APPIMAGE = CONGELADO and bool(os.environ.get("APPIMAGE"))
# Em modo janela (Windows, sem consola) sys.stdout/stderr são None.
for _nome in ("stdout", "stderr"):
    if getattr(sys, _nome) is None:
        setattr(sys, _nome, open(os.devnull, "w", encoding="utf-8"))

from citadel import VERSAO, i18n  # noqa: E402
from citadel.config import Config, resolver_dir_dados  # noqa: E402
from citadel.plataforma import Acao, obter_plataforma  # noqa: E402


def _ping(porta):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/api/ping", timeout=1) as r:
            return json.load(r).get("app") == "citadel"
    except Exception:
        return False


def comando_servidor(dir_dados, porta=None):
    """argv que arranca o servidor em fundo: o próprio executável quando
    congelado (PyInstaller), senão o Python atual com este script."""
    if CONGELADO:
        cmd = [sys.executable, "--servidor"]
    else:
        cmd = [sys.executable, str(AQUI / "citadel.py"), "--servidor"]
    cmd += ["--dados", str(dir_dados)]
    if porta:
        cmd += ["--porta", str(porta)]
    return cmd


def _abrir_interface(porta, sem_browser, plat, cfg, t):
    url = f"http://127.0.0.1:{porta}/"
    if sem_browser:
        print(url, flush=True)
        return
    try:
        plat.executar(plat.acao_url(url, cfg["browser"]))
    except (OSError, ValueError):
        print(t("abrir_manualmente", url=url), flush=True)


def _servidor_em_primeiro_plano(dir_dados, porta_pedida, porta, sem_browser, plat, cfg, t):
    """AppImage: corre o servidor neste processo e abre o browser quando
    estiver a responder (o processo fica vivo enquanto o servidor corre)."""
    import threading
    from citadel.servidor import correr

    def _quando_pronto():
        for _ in range(100):
            if _ping(porta):
                _abrir_interface(porta, sem_browser, plat, cfg, t)
                return
            time.sleep(0.2)

    threading.Thread(target=_quando_pronto, daemon=True).start()
    return correr(dir_dados, porta_pedida)


def main(argv=None):
    p = argparse.ArgumentParser(prog="citadel", description="Citadel game launcher")
    p.add_argument("--servidor", action="store_true", help="run the server in the foreground")
    p.add_argument("--sem-browser", action="store_true", help="do not open the browser")
    p.add_argument("--dados", metavar="DIR", help="user data directory")
    p.add_argument("--porta", type=int, metavar="N", help="local port (overrides settings)")
    p.add_argument("--versao", action="version", version=f"Citadel {VERSAO}")
    if argv is None:
        # macOS antigo passa -psn_X_Y às apps abertas pelo Finder
        argv = [x for x in sys.argv[1:] if not x.startswith("-psn_")]
    a = p.parse_args(argv)

    dir_dados = resolver_dir_dados(a.dados)
    if a.servidor:
        from citadel.servidor import correr
        return correr(dir_dados, a.porta)

    cfg = Config(dir_dados)
    t = lambda chave, **kw: i18n.t(cfg["idioma"], chave, **kw)  # noqa: E731
    porta = a.porta or cfg["porta"]
    plat = obter_plataforma()

    if not _ping(porta) and EM_APPIMAGE:
        return _servidor_em_primeiro_plano(dir_dados, a.porta, porta, a.sem_browser,
                                           plat, cfg, t)
    if not _ping(porta):
        dir_dados.mkdir(parents=True, exist_ok=True)
        cmd = comando_servidor(dir_dados, a.porta)
        registo = dir_dados / "citadel.log"
        registo.write_bytes(b"")  # um registo por arranque
        plat.executar(Acao.argv(cmd), registo=str(registo))
        for _ in range(50):
            if _ping(porta):
                break
            time.sleep(0.2)
        else:
            print(t("erro_arranque_servidor", registo=str(registo)), file=sys.stderr)
            return 1

    url = f"http://127.0.0.1:{porta}/"
    if a.sem_browser:
        print(url)
        return 0
    try:
        plat.executar(plat.acao_url(url, cfg["browser"]))
    except (OSError, ValueError):
        print(t("abrir_manualmente", url=url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
