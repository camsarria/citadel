# SPDX-License-Identifier: GPL-3.0-or-later
"""Descoberta das bibliotecas de jogos.

Cada fonte é tolerante: o que não existe é ignorado, um ficheiro estragado
nunca rebenta a biblioteca. Os pontos de partida (pastas, binários, formas
de lançar) vêm todos da camada de plataforma; o utilizador pode acrescentar
pastas e comandos no ecrã Definições.

Cada entrada é um dict com:
  id, title, platform, grupo   — públicos (API)
  _acao                        — Acao de lançamento (interno)
  _capas                       — lista de fontes de arte: caminhos locais ou URLs (interno)
"""

import hashlib
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from .config import ler_json


def _entrada(eid, titulo, plataforma, grupo, acao, capas=None, extra=None):
    e = {"id": eid, "title": str(titulo), "platform": plataforma, "grupo": grupo,
         "_acao": acao, "_capas": [c for c in (capas or []) if c]}
    if extra:
        e.update(extra)
    return e


def _expandir(p):
    return Path(os.path.expanduser(str(p)))


def _unicos(paths):
    vistos, out = set(), []
    for p in paths:
        try:
            chave = p.resolve()
        except OSError:
            chave = p
        if chave not in vistos:
            vistos.add(chave)
            out.append(p)
    return out


# ---------------------------------------------------------------------------
# Steam
# ---------------------------------------------------------------------------

_VDF_PATH_RE = re.compile(r'"path"\s+"((?:[^"\\]|\\.)*)"')
_ACF_APPID_RE = re.compile(r'"appid"\s+"(\d+)"')
_ACF_NAME_RE = re.compile(r'"name"\s+"([^"]+)"')
# Redistribuíveis/ferramentas que não são jogos
_STEAM_IGNORAR = {"228980", "1070560", "1391110", "1628350", "1493710", "2180100", "2348590"}
_STEAM_IGNORAR_NOMES = re.compile(r"^(Proton|Steam Linux Runtime|Steamworks Common)", re.I)


def raizes_steam(cfg, plat):
    cands = list(plat.candidatos_steam()) + [_expandir(p) for p in cfg["steam"]["pastas_extra"]]
    return _unicos([p for p in cands if (p / "steamapps").is_dir()])


def scan_steam(cfg, plat):
    jogos = []
    for raiz in raizes_steam(cfg, plat):
        libs = {raiz / "steamapps"}
        try:
            texto = (raiz / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
            for m in _VDF_PATH_RE.finditer(texto):
                lib = Path(m.group(1).replace("\\\\", "\\")) / "steamapps"
                if lib.is_dir():
                    libs.add(lib)
        except OSError:
            pass
        for steamapps in sorted(_unicos(sorted(libs))):
            try:
                manifestos = sorted(steamapps.glob("appmanifest_*.acf"))
            except OSError:
                continue
            for mf in manifestos:
                try:
                    t = mf.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                m_id, m_nome = _ACF_APPID_RE.search(t), _ACF_NAME_RE.search(t)
                if not m_id or not m_nome:
                    continue
                appid, nome = m_id.group(1), m_nome.group(1)
                if appid in _STEAM_IGNORAR or _STEAM_IGNORAR_NOMES.match(nome):
                    continue
                cache = raiz / "appcache" / "librarycache"
                jogos.append(_entrada(
                    f"steam:{appid}", nome, "Steam", "steam",
                    plat.acao_steam(appid, raiz),
                    capas=[cache / appid / "header.jpg", cache / f"{appid}_header.jpg",
                           f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"],
                ))
    return jogos


# ---------------------------------------------------------------------------
# Heroic (Epic/Legendary, GOG, Amazon/Nile) — nativo e Flatpak
# ---------------------------------------------------------------------------

HEROIC_FONTES = (
    # (runner, plataforma, installed.json relativo, ficheiros de biblioteca p/ títulos e arte)
    ("legendary", "Epic", "legendaryConfig/legendary/installed.json",
     ("store_cache/legendary_library.json",)),
    ("gog", "GOG", "gog_store/installed.json",
     ("store_cache/gog_library.json", "gog_store/library.json")),
    ("nile", "Amazon", "nile_config/nile/installed.json",
     ("store_cache/nile_library.json", "nile_config/nile/library.json")),
)


def raizes_heroic(cfg, plat):
    cands = list(plat.candidatos_heroic()) + [_expandir(p) for p in cfg["heroic"]["pastas_extra"]]
    return _unicos([p for p in cands if p.is_dir()])


def _indice_biblioteca(dados, profundidade=0, out=None):
    """Recolhe {app_name: (title, arte)} de qualquer estrutura JSON do Heroic."""
    if out is None:
        out = {}
    if profundidade > 4:
        return out
    if isinstance(dados, dict):
        chave = dados.get("app_name") or dados.get("appName")
        titulo = dados.get("title")
        if chave and titulo:
            arte = dados.get("art_cover") or dados.get("art_square") or dados.get("art_logo")
            out[str(chave)] = (str(titulo), arte if isinstance(arte, str) else None)
        for v in dados.values():
            if isinstance(v, (dict, list)):
                _indice_biblioteca(v, profundidade + 1, out)
    elif isinstance(dados, list):
        for v in dados:
            _indice_biblioteca(v, profundidade + 1, out)
    return out


def _instalados_heroic(dados):
    """Normaliza installed.json: Legendary (dict), GOG ({"installed": [...]}), Nile (lista)."""
    itens = []
    if isinstance(dados, dict) and isinstance(dados.get("installed"), list):
        dados = dados["installed"]
    if isinstance(dados, dict):
        for k, v in dados.items():
            itens.append((str(k), v if isinstance(v, dict) else {}))
    elif isinstance(dados, list):
        for v in dados:
            if isinstance(v, dict):
                k = v.get("appName") or v.get("app_name") or v.get("id")
                if k:
                    itens.append((str(k), v))
    return itens


def scan_heroic(cfg, plat):
    jogos = []
    for raiz in raizes_heroic(cfg, plat):
        for runner, plataforma, rel, libs in HEROIC_FONTES:
            ficheiro = raiz / rel
            if not ficheiro.is_file():
                continue
            indice = {}
            for lib in libs:
                indice.update(_indice_biblioteca(ler_json(raiz / lib, {})))
            for app, info in _instalados_heroic(ler_json(ficheiro, {})):
                t_lib, arte_lib = indice.get(app, (None, None))
                caminho = info.get("install_path") or info.get("path") or ""
                titulo = (info.get("title") or t_lib or (Path(caminho).name if caminho else "") or app)
                arte = info.get("art_cover") or info.get("art_square") or arte_lib
                jogos.append(_entrada(
                    f"heroic:{runner}:{app}", titulo, plataforma, "heroic",
                    plat.acao_heroic(app, runner, raiz), capas=[arte],
                ))
    return jogos


# ---------------------------------------------------------------------------
# Lutris — nativo e Flatpak
# ---------------------------------------------------------------------------

def bds_lutris(cfg, plat):
    if cfg["lutris"]["bd"]:
        cands = [_expandir(cfg["lutris"]["bd"])]
    else:
        cands = list(plat.candidatos_lutris())
    return _unicos([p for p in cands if p.is_file()])


def scan_lutris(cfg, plat):
    jogos = []
    for bd in bds_lutris(cfg, plat):
        try:
            con = sqlite3.connect(plat.uri_sqlite_leitura(bd), uri=True)  # D6
        except sqlite3.Error:
            continue
        try:
            linhas = con.execute(
                "SELECT id, name, slug, runner FROM games WHERE installed = 1").fetchall()
        except sqlite3.Error:
            linhas = []
        finally:
            con.close()
        capas_dir = bd.parent / "coverart"
        banners_dir = bd.parent / "banners"
        for gid, nome, slug, runner in linhas:
            texto = f"{slug or ''} {nome or ''}".lower()
            plataforma = "Battle.net" if "battle" in texto else "Lutris"
            jogos.append(_entrada(
                f"lutris:{gid}", nome or slug or f"Lutris {gid}", plataforma, "lutris",
                plat.acao_lutris(gid, bd),
                capas=[banners_dir / f"{slug}.jpg", capas_dir / f"{slug}.jpg"] if slug else [],
                extra={"runner": runner} if runner else None,
            ))
    return jogos


# ---------------------------------------------------------------------------
# GOG Galaxy — só Windows (registo); nas outras plataformas fica vazia
# ---------------------------------------------------------------------------

def raizes_gog_galaxy(plat):
    return _unicos([p for p in plat.candidatos_gog_galaxy() if p.is_dir()])


def scan_gog_galaxy(cfg, plat):
    jogos = []
    raizes = raizes_gog_galaxy(plat)
    cliente = raizes[0] if raizes else None
    for j in plat.jogos_gog_galaxy():
        jogos.append(_entrada(f"gog:{j['id']}", j["title"], "GOG", "gog",
                              plat.acao_gog_galaxy(j, cliente)))
    return jogos


# ---------------------------------------------------------------------------
# Emuladores — só aparecem se o programa existir
# ---------------------------------------------------------------------------

def emuladores_ativos(cfg, plat, pasta_jogos):
    """Lista de emuladores cujo programa existe: dicts {name, platform,
    command, rom_dir, extensions, origem}."""
    ativos = []
    if cfg["emuladores_predefinidos"]:
        for p in plat.emuladores_conhecidos():
            cmd = plat.resolver_emulador(p)
            if cmd:
                ativos.append({"name": p["name"], "platform": p["platform"], "command": cmd,
                               "rom_dir": str(pasta_jogos / p["rom_subdir"]),
                               "extensions": p["extensions"], "origem": "predefinido"})
    for e in cfg["emuladores"]:
        try:
            argv = plat.dividir_comando(e["command"])
        except ValueError:
            continue
        if plat.programa_disponivel(argv):
            d = dict(e)
            d["rom_dir"] = e["rom_dir"] or str(pasta_jogos / e["platform"])
            d["origem"] = "utilizador"
            ativos.append(d)
    return ativos


def _roms(pasta, exts):
    try:
        itens = sorted(pasta.iterdir())
    except OSError:
        return
    for f in itens:
        if f.name.startswith("."):
            continue
        if f.is_dir():
            try:
                sub = sorted(f.iterdir())
            except OSError:
                continue
            for g in sub:
                if g.is_file() and (not exts or g.suffix.lower().lstrip(".") in exts):
                    yield g
        elif f.is_file() and (not exts or f.suffix.lower().lstrip(".") in exts):
            yield f


def scan_emuladores(cfg, plat, pasta_jogos):
    from .plataforma import Acao
    encontrados = []  # (emu, rom, pasta, modelo de comando)
    for emu in emuladores_ativos(cfg, plat, pasta_jogos):
        pasta = _expandir(emu["rom_dir"])
        exts = set(emu.get("extensions") or [])
        try:
            modelo = plat.dividir_comando(emu["command"])
        except ValueError:
            continue
        for rom in _roms(pasta, exts):
            encontrados.append((emu, rom, pasta, modelo))
    # O id é `emu:<plataforma>:<nome do ficheiro>` enquanto esse nome for
    # único na plataforma. Havendo colisão (o mesmo nome noutra subpasta —
    # ex.: conjuntos multi-disco), a primeira ROM encontrada fica com o id
    # simples (é para ela que apontam os favoritos/recentes já gravados) e
    # as seguintes ganham um sufixo estável derivado do caminho relativo.
    contagem = {}
    for emu, rom, _pasta, _modelo in encontrados:
        base = f"emu:{emu['platform']}:{rom.name}"
        contagem[base] = contagem.get(base, 0) + 1
    vistos = {}
    jogos = []
    for emu, rom, pasta, modelo in encontrados:
        base = f"emu:{emu['platform']}:{rom.name}"
        eid = base
        if contagem[base] > 1:
            n = vistos.get(base, 0)
            vistos[base] = n + 1
            if n:
                try:
                    rel = rom.relative_to(pasta).as_posix()
                except ValueError:
                    rel = str(rom)
                sufixo = hashlib.sha1(
                    f"{emu['name']}\n{rel}".encode("utf-8")).hexdigest()[:8]
                eid = f"{base}#{sufixo}"
        argv = [t.replace("{rom}", str(rom)) for t in modelo]
        titulo = rom.stem.replace("_", " ").strip() or rom.name
        jogos.append(_entrada(
            eid, titulo, emu["platform"], "emuladores",
            Acao.argv(argv), extra={"emulator": emu["name"]},
        ))
    return jogos


# ---------------------------------------------------------------------------
# Entradas manuais e catálogo público
# ---------------------------------------------------------------------------

def scan_manual(cfg, plat, dados):
    from .plataforma import Acao
    jogos = []
    for item in dados.manual():
        try:
            tipo = item.get("tipo") or ("web" if item.get("url") else "comando")
            if tipo == "web":
                acao = plat.acao_url(item["url"], cfg["browser"])
                grupo = "web"
            else:
                acao = Acao.argv(plat.dividir_comando(item["command"]))
                grupo = "manual"
            jogos.append(_entrada(item["id"], item.get("title") or item["id"],
                                  item.get("platform") or "", grupo, acao,
                                  extra={"manual": True}))
        except (KeyError, ValueError):
            continue
    return jogos


def scan_catalogo(cfg, plat, catalogo):
    jogos = []
    for t in catalogo.tiles():
        jogos.append(_entrada(f"web:{t['url']}", t["title"], t.get("platform") or "Web", "web",
                              plat.acao_url(t["url"], cfg["browser"]), capas=[t.get("cover")]))
    return jogos


# ---------------------------------------------------------------------------
# Biblioteca agregada
# ---------------------------------------------------------------------------

class Biblioteca:
    TTL = 3.0  # s — evita varrer o disco a cada pedido de arte

    def __init__(self, cfg, plat, dados, catalogo):
        self.cfg, self.plat, self.dados, self.catalogo = cfg, plat, dados, catalogo
        self._lock = threading.Lock()
        self._cache = (0.0, [], {})

    def invalidar(self):
        with self._lock:
            self._cache = (0.0, [], {})

    def jogos(self, forcar=False):
        with self._lock:
            quando, lista, _ = self._cache
            if not forcar and time.monotonic() - quando < self.TTL:
                return lista
        lista, erros = self._construir()
        with self._lock:
            self._cache = (time.monotonic(), lista, erros)
        return lista

    def erros(self):
        self.jogos()
        return dict(self._cache[2])

    def procurar(self, eid):
        for j in self.jogos():
            if j["id"] == eid:
                return j
        return None

    def _construir(self):
        cfg, plat = self.cfg, self.plat
        pasta = self.cfg.pasta_jogos()
        fontes = []
        if cfg["steam"]["ativo"]:
            fontes.append(("steam", lambda: scan_steam(cfg, plat)))
        if cfg["heroic"]["ativo"]:
            fontes.append(("heroic", lambda: scan_heroic(cfg, plat)))
        if cfg["lutris"]["ativo"]:
            fontes.append(("lutris", lambda: scan_lutris(cfg, plat)))
        fontes.append(("gog_galaxy", lambda: scan_gog_galaxy(cfg, plat)))
        fontes += [
            ("emuladores", lambda: scan_emuladores(cfg, plat, pasta)),
            ("manual", lambda: scan_manual(cfg, plat, self.dados)),
            ("catalogo", lambda: scan_catalogo(cfg, plat, self.catalogo)),
        ]
        jogos, vistos, erros = [], set(), {}
        for nome, fn in fontes:
            try:
                for j in fn():
                    # o mesmo jogo GOG visto pelo Heroic e pelo registo do Galaxy
                    if j["id"].startswith("gog:") and "heroic:" + j["id"] in vistos:
                        continue
                    if j["id"] not in vistos:
                        vistos.add(j["id"])
                        jogos.append(j)
            except Exception as exc:  # uma fonte partida nunca rebenta a API
                erros[nome] = str(exc)
        jogos.sort(key=lambda g: (g["title"].lower(), g["platform"].lower()))
        return jogos, erros

    def estado(self):
        """Resumo do que foi detetado, para o ecrã Definições."""
        cfg, plat = self.cfg, self.plat
        pasta = cfg.pasta_jogos()
        jogos = self.jogos()
        contar = lambda g: sum(1 for j in jogos if j["grupo"] == g)
        return {
            "steam": {"ativo": cfg["steam"]["ativo"], "contagem": contar("steam"),
                      "detetado": [str(p) for p in raizes_steam(cfg, plat)]},
            "heroic": {"ativo": cfg["heroic"]["ativo"], "contagem": contar("heroic"),
                       "detetado": [str(p) for p in raizes_heroic(cfg, plat)]},
            "lutris": {"ativo": cfg["lutris"]["ativo"], "contagem": contar("lutris"),
                       "detetado": [str(p) for p in bds_lutris(cfg, plat)]},
            "gog_galaxy": {"ativo": True, "contagem": contar("gog"),
                           "detetado": [str(p) for p in raizes_gog_galaxy(plat)]},
            "emuladores": {"contagem": contar("emuladores"),
                           "detetado": [{"name": e["name"], "platform": e["platform"],
                                         "rom_dir": e["rom_dir"], "origem": e["origem"],
                                         "rom_dir_existe": _expandir(e["rom_dir"]).is_dir()}
                                        for e in emuladores_ativos(cfg, plat, pasta)]},
            "pasta_jogos": {"efetiva": str(pasta), "existe": pasta.is_dir(),
                            "automatica": not cfg["pasta_jogos"]},
            "erros": self.erros(),
        }
