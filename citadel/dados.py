# SPDX-License-Identifier: GPL-3.0-or-later
"""Dados do utilizador: entradas manuais, recentes e favoritos.

Ficheiros JSON pequenos no diretório de dados (nunca na pasta do programa),
gravados de forma atómica e protegidos por um lock comum.
"""

import re
import threading
import time
from urllib.parse import urlparse

from .config import ErroConfig, escrever_json, ler_json

MAX_RECENTES = 50


class Dados:
    def __init__(self, dir_dados, plataforma):
        self.dir = dir_dados
        self.plat = plataforma
        self.f_manual = dir_dados / "manual.json"
        self.f_recentes = dir_dados / "recentes.json"
        self.f_favoritos = dir_dados / "favoritos.json"
        self._lock = threading.Lock()

    # -- manual ------------------------------------------------------------
    def manual(self):
        d = ler_json(self.f_manual, [])
        return [e for e in d if isinstance(e, dict)] if isinstance(d, list) else []

    def adicionar_manual(self, titulo, tipo, valor, plataforma):
        titulo = str(titulo or "").strip()
        valor = str(valor or "").strip()
        plataforma = str(plataforma or "").strip() or ("Web" if tipo == "web" else "Manual")
        if not titulo or not valor:
            raise ErroConfig("erro_manual_obrigatorios")
        if tipo == "web":
            u = urlparse(valor)
            if u.scheme not in ("http", "https") or not u.netloc:
                raise ErroConfig("erro_url_invalido")
        elif tipo == "comando":
            try:
                argv = self.plat.dividir_comando(valor)
            except ValueError as exc:
                raise ErroConfig("erro_comando_invalido", detalhe=str(exc))
            if not argv or not argv[0]:
                raise ErroConfig("erro_comando_vazio")
        else:
            raise ErroConfig("erro_manual_tipo")
        with self._lock:
            entradas = self.manual()
            slug = re.sub(r"[^a-z0-9]+", "-", titulo.lower()).strip("-") or "jogo"
            base = f"manual:{slug}"
            ids = {e.get("id") for e in entradas}
            novo_id, n = base, 2
            while novo_id in ids:
                novo_id = f"{base}-{n}"
                n += 1
            novo = {"id": novo_id, "title": titulo, "tipo": tipo, "platform": plataforma}
            novo["url" if tipo == "web" else "command"] = valor
            entradas.append(novo)
            escrever_json(self.f_manual, entradas)
            return novo

    def remover_manual(self, entrada_id):
        with self._lock:
            entradas = self.manual()
            restantes = [e for e in entradas if e.get("id") != entrada_id]
            if len(restantes) == len(entradas):
                return False
            escrever_json(self.f_manual, restantes)
            return True

    # -- recentes ----------------------------------------------------------
    def recentes(self):
        d = ler_json(self.f_recentes, [])
        return [r for r in d if isinstance(r, dict) and "id" in r] if isinstance(d, list) else []

    def registar_lancamento(self, entrada_id):
        with self._lock:
            lista = [r for r in self.recentes() if r.get("id") != entrada_id]
            lista.insert(0, {"id": entrada_id, "quando": int(time.time())})
            escrever_json(self.f_recentes, lista[:MAX_RECENTES])

    # -- favoritos ---------------------------------------------------------
    def favoritos(self):
        d = ler_json(self.f_favoritos, [])
        return [str(x) for x in d] if isinstance(d, list) else []

    def definir_favorito(self, entrada_id, ativo):
        with self._lock:
            fav = [f for f in self.favoritos() if f != entrada_id]
            if ativo:
                fav.append(entrada_id)
            escrever_json(self.f_favoritos, fav)
            return fav
