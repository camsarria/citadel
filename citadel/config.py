# SPDX-License-Identifier: GPL-3.0-or-later
"""
Configuração e diretório de dados da Citadel.

Tudo o que pertence ao utilizador vive FORA da pasta do programa, num
diretório de dados por utilizador (ver `Plataforma.dir_dados()`), que pode
ser mudado com a variável de ambiente CITADEL_DATA_DIR ou `--dados DIR`:

    <dados>/config.json      definições (gravadas pelo ecrã Definições)
    <dados>/manual.json      entradas adicionadas à mão
    <dados>/recentes.json    últimos lançamentos
    <dados>/favoritos.json   favoritos
    <dados>/cache/           arte e catálogo descarregados (pode apagar-se)
    <dados>/citadel.log      registo do servidor

A configuração só guarda caminhos, comandos e preferências — nunca
palavras-passe, tokens ou sessões.
"""

import copy
import json
import os
import threading
from pathlib import Path

from .plataforma import obter_plataforma

PORTA_OMISSAO = 8799

OMISSOES = {
    "versao": 1,
    "idioma": "pt-PT",
    "porta": PORTA_OMISSAO,
    "pasta_jogos": "",           # vazio = deteção automática
    "steam": {"ativo": True, "pastas_extra": []},
    "heroic": {"ativo": True, "pastas_extra": []},
    "lutris": {"ativo": True, "bd": ""},
    "emuladores_predefinidos": True,
    "emuladores": [],            # [{name, platform, command, rom_dir, extensions}]
    "catalogo_url": "",          # catálogo público opcional de tiles web (JSON, https)
    "browser": "",               # comando para abrir tiles web; vazio = browser do sistema
}

IDIOMAS = ("pt-PT", "en")


class ErroConfig(ValueError):
    """Valor de configuração inválido; `chave` é a chave de i18n do erro."""

    def __init__(self, chave_erro, **kw):
        # o parâmetro não se pode chamar `chave`: os pontos de chamada passam
        # `chave=<campo>` como detalhe para a mensagem («valor inválido em
        # «{chave}»») e isso colidia com o parâmetro, rebentando em TypeError
        super().__init__(chave_erro)
        self.chave = chave_erro
        self.kw = kw


def resolver_dir_dados(argumento=None):
    if argumento:
        return Path(os.path.expanduser(argumento)).resolve()
    env = os.environ.get("CITADEL_DATA_DIR", "").strip()
    if env:
        return Path(os.path.expanduser(env)).resolve()
    return obter_plataforma().dir_dados()


def _lista_str(valor, chave):
    if valor is None:
        return []
    if isinstance(valor, str):
        valor = [v for v in valor.splitlines()]
    if not isinstance(valor, list):
        raise ErroConfig("erro_config_tipo", chave=chave)
    return [str(v).strip() for v in valor if str(v).strip()]


def _bool(valor):
    if isinstance(valor, str):
        return valor.lower() in ("1", "true", "sim", "yes", "on")
    return bool(valor)


def validar(cfg):
    """Normaliza e valida um dicionário de configuração. Ignora chaves
    desconhecidas (nenhuma credencial chega a ser gravada)."""
    if not isinstance(cfg, dict):
        raise ErroConfig("erro_config_tipo", chave="config")
    out = copy.deepcopy(OMISSOES)

    idioma = str(cfg.get("idioma", out["idioma"]))
    if idioma not in IDIOMAS:
        raise ErroConfig("erro_config_idioma", valor=idioma)
    out["idioma"] = idioma

    try:
        porta = int(cfg.get("porta", out["porta"]))
    except (TypeError, ValueError):
        raise ErroConfig("erro_config_porta")
    if not 1024 <= porta <= 65535:
        raise ErroConfig("erro_config_porta")
    out["porta"] = porta

    out["pasta_jogos"] = str(cfg.get("pasta_jogos", "") or "").strip()

    for fonte in ("steam", "heroic"):
        sub = cfg.get(fonte, {}) or {}
        if not isinstance(sub, dict):
            raise ErroConfig("erro_config_tipo", chave=fonte)
        out[fonte]["ativo"] = _bool(sub.get("ativo", True))
        out[fonte]["pastas_extra"] = _lista_str(sub.get("pastas_extra"), fonte)

    lut = cfg.get("lutris", {}) or {}
    if not isinstance(lut, dict):
        raise ErroConfig("erro_config_tipo", chave="lutris")
    out["lutris"]["ativo"] = _bool(lut.get("ativo", True))
    out["lutris"]["bd"] = str(lut.get("bd", "") or "").strip()

    out["emuladores_predefinidos"] = _bool(cfg.get("emuladores_predefinidos", True))

    emus = cfg.get("emuladores", []) or []
    if not isinstance(emus, list):
        raise ErroConfig("erro_config_tipo", chave="emuladores")
    limpos = []
    for emu in emus:
        if not isinstance(emu, dict):
            continue
        nome = str(emu.get("name", "")).strip()
        comando = str(emu.get("command", "")).strip()
        if not nome and not comando:
            continue
        if not nome or not comando:
            raise ErroConfig("erro_config_emulador")
        if "{rom}" not in comando:
            raise ErroConfig("erro_config_emulador_rom", nome=nome)
        try:
            obter_plataforma().dividir_comando(comando)
        except ValueError:
            raise ErroConfig("erro_comando_invalido", detalhe=nome)
        exts = emu.get("extensions", [])
        if isinstance(exts, str):
            exts = exts.replace(",", " ").split()
        if (not isinstance(exts, (list, tuple))
                or any(not isinstance(e, str) for e in exts)):
            raise ErroConfig("erro_config_tipo", chave="extensions")
        limpos.append({
            "name": nome,
            "platform": str(emu.get("platform", "")).strip() or nome,
            "command": comando,
            "rom_dir": str(emu.get("rom_dir", "")).strip(),
            "extensions": [e.strip().lower().lstrip(".") for e in exts if e.strip()],
        })
    out["emuladores"] = limpos

    url = str(cfg.get("catalogo_url", "") or "").strip()
    if url and not url.startswith("https://"):
        raise ErroConfig("erro_config_catalogo")
    out["catalogo_url"] = url

    browser = str(cfg.get("browser", "") or "").strip()
    if browser:
        try:
            obter_plataforma().dividir_comando(browser)
        except ValueError:
            raise ErroConfig("erro_comando_invalido", detalhe="browser")
    out["browser"] = browser
    return out


class Config:
    """Configuração viva, lida/gravada em <dados>/config.json."""

    def __init__(self, dir_dados):
        self.dir_dados = Path(dir_dados)
        self.ficheiro = self.dir_dados / "config.json"
        self.dir_cache = self.dir_dados / "cache"
        self._lock = threading.Lock()
        self.avisos = []
        self.valores = self._ler()

    def _ler(self):
        try:
            with open(self.ficheiro, "r", encoding="utf-8") as fh:
                dados = json.load(fh)
            base = copy.deepcopy(OMISSOES)
            base.update(dados if isinstance(dados, dict) else {})
            return validar(base)
        except FileNotFoundError:
            return copy.deepcopy(OMISSOES)
        except (ValueError, OSError) as exc:
            # config estragada não impede o arranque: usa omissões e avisa
            self.avisos.append(("aviso_config_invalida", {"detalhe": str(exc)}))
            return copy.deepcopy(OMISSOES)

    def __getitem__(self, chave):
        return self.valores[chave]

    def get(self, chave, omissao=None):
        return self.valores.get(chave, omissao)

    def gravar(self, novos):
        """Valida e grava (atomicamente). Devolve os valores gravados."""
        with self._lock:
            base = copy.deepcopy(self.valores)
            base.update(novos if isinstance(novos, dict) else {})
            valores = validar(base)
            escrever_json(self.ficheiro, valores)
            self.valores = valores
            return valores

    # -- derivados ---------------------------------------------------------
    def pasta_jogos(self):
        """Pasta de jogos efetiva: a configurada, ou a primeira candidata
        que exista, ou a primeira candidata (sem a criar)."""
        if self.valores.get("pasta_jogos"):
            return Path(os.path.expanduser(self.valores["pasta_jogos"]))
        cands = obter_plataforma().pastas_jogos_candidatas()
        for c in cands:
            if c.is_dir():
                return c
        # nenhuma candidata existe (ou a plataforma não deu nenhuma):
        # devolve a primeira candidata, ou ~/Games como último recurso
        return cands[0] if cands else Path(os.path.expanduser("~/Games"))


def escrever_json(caminho, dados):
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    # nome temporário com o pid: duas instâncias sobre o mesmo diretório de
    # dados não colidem no ficheiro temporário (a escrita continua atómica)
    tmp = caminho.with_name(f"{caminho.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(dados, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, caminho)


def ler_json(caminho, omissao):
    try:
        with open(caminho, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return omissao
