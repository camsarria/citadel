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
import sys
import time
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True  # não deixa __pycache__ na pasta do programa
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

from citadel import VERSAO, i18n  # noqa: E402
from citadel.config import Config, resolver_dir_dados  # noqa: E402
from citadel.plataforma import Acao, obter_plataforma  # noqa: E402


def _ping(porta):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/api/ping", timeout=1) as r:
            return json.load(r).get("app") == "citadel"
    except Exception:
        return False


def main(argv=None):
    p = argparse.ArgumentParser(prog="citadel", description="Citadel game launcher")
    p.add_argument("--servidor", action="store_true", help="run the server in the foreground")
    p.add_argument("--sem-browser", action="store_true", help="do not open the browser")
    p.add_argument("--dados", metavar="DIR", help="user data directory")
    p.add_argument("--porta", type=int, metavar="N", help="local port (overrides settings)")
    p.add_argument("--versao", action="version", version=f"Citadel {VERSAO}")
    a = p.parse_args(argv)

    dir_dados = resolver_dir_dados(a.dados)
    if a.servidor:
        from citadel.servidor import correr
        return correr(dir_dados, a.porta)

    cfg = Config(dir_dados)
    t = lambda chave, **kw: i18n.t(cfg["idioma"], chave, **kw)  # noqa: E731
    porta = a.porta or cfg["porta"]
    plat = obter_plataforma()

    if not _ping(porta):
        dir_dados.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, str(AQUI / "citadel.py"), "--servidor", "--dados", str(dir_dados)]
        if a.porta:
            cmd += ["--porta", str(a.porta)]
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
