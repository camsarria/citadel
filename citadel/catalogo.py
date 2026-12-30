# SPDX-License-Identifier: GPL-3.0-or-later
"""Catálogo público opcional de tiles web.

Substitui o antigo `sync_tiles.py`: a Citadel NÃO lê o histórico de nenhum
browser. Os tiles web vêm só de duas fontes explícitas:
  1. entradas que o utilizador adiciona à mão (ver dados.py);
  2. um catálogo público cujo URL (https) o utilizador configura nas
     Definições — vazio por omissão.

Formato do catálogo (JSON, máx. 2 MB):
    [{"title": "...", "url": "https://...", "platform": "...", "cover": "https://..."}]
ou  {"tiles": [ ...o mesmo... ]}

O resultado fica em cache (<dados>/cache/catalogo.json) durante 24 h; em
caso de falha de rede usa-se a última cópia boa.
"""

import json
import threading
import time
import urllib.request
from urllib.parse import urlparse

from .config import escrever_json, ler_json

TTL = 24 * 3600
MAX_BYTES = 2 * 1024 * 1024
MAX_TILES = 2000
USER_AGENT = "Citadel/1.0 (+catalogo)"


def _valido(url):
    u = urlparse(str(url or ""))
    return u.scheme in ("http", "https") and bool(u.netloc)


def normalizar(dados):
    if isinstance(dados, dict):
        dados = dados.get("tiles", [])
    if not isinstance(dados, list):
        return []
    out, vistos = [], set()
    for t in dados[:MAX_TILES]:
        if not isinstance(t, dict):
            continue
        titulo, url = str(t.get("title", "")).strip(), str(t.get("url", "")).strip()
        if not titulo or not _valido(url) or url in vistos:
            continue
        vistos.add(url)
        capa = str(t.get("cover", "") or "")
        out.append({"title": titulo[:200], "url": url,
                    "platform": str(t.get("platform", "") or "Web")[:60],
                    "cover": capa if capa.startswith("https://") else None})
    return out


class Catalogo:
    def __init__(self, cfg):
        self.cfg = cfg
        self.ficheiro = cfg.dir_cache / "catalogo.json"
        self._lock = threading.Lock()
        self.ultimo_erro = None

    def tiles(self):
        url = self.cfg["catalogo_url"]
        if not url:
            return []
        cache = ler_json(self.ficheiro, {})
        if isinstance(cache, dict) and cache.get("url") == url:
            return normalizar(cache.get("tiles", []))
        return []

    def atualizar(self, forcar=False):
        """Descarrega o catálogo se estiver desatualizado. Nunca lança."""
        url = self.cfg["catalogo_url"]
        if not url:
            return 0
        with self._lock:
            cache = ler_json(self.ficheiro, {})
            # uma cache editada/corrompida não pode rebentar o método (a
            # promessa é "nunca lança"): um `obtido_em` ilegível conta como
            # expirado e tenta-se descarregar outra vez
            try:
                obtido_em = float(cache.get("obtido_em", 0)) if isinstance(cache, dict) else 0.0
            except (TypeError, ValueError):
                obtido_em = 0.0
                self.ultimo_erro = "cache do catálogo com 'obtido_em' inválido"
            if (not forcar and isinstance(cache, dict) and cache.get("url") == url
                    and time.time() - obtido_em < TTL):
                tiles = cache.get("tiles", [])
                return len(tiles) if isinstance(tiles, list) else 0
            try:
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                           "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    bruto = resp.read(MAX_BYTES + 1)
                if len(bruto) > MAX_BYTES:
                    raise ValueError("catalogue too large")
                tiles = normalizar(json.loads(bruto.decode("utf-8")))
                escrever_json(self.ficheiro, {"url": url, "obtido_em": time.time(), "tiles": tiles})
                self.ultimo_erro = None
                return len(tiles)
            except Exception as exc:
                self.ultimo_erro = str(exc)
                return 0

    def ciclo(self, parar):
        """Thread de fundo: atualiza ao arrancar e a cada 6 h."""
        while not parar.is_set():
            self.atualizar()
            parar.wait(6 * 3600)
