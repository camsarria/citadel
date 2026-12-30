# SPDX-License-Identifier: GPL-3.0-or-later
"""
Camada de plataforma da Citadel.

TODO o código dependente do sistema operativo vive aqui: localização de
diretórios por utilizador, descoberta de programas, divisão de comandos,
lançamento destacado de processos, abertura de URIs/URLs e os pontos de
partida para procurar as bibliotecas (Steam, Heroic, Lutris, emuladores).

O resto da aplicação só fala com a interface `Plataforma` (obtida com
`obter_plataforma()`). Nenhum outro módulo chama `subprocess`, `shlex`,
`shutil.which`, `xdg-open` ou caminhos POSIX diretamente.

Implementações:
  * `PlataformaLinux`   — testada (layouts nativo, Flatpak e Snap).
  * `PlataformaWindows` — fase 2; NÃO testada em Windows real (só com
    plataforma simulada nos testes unitários).
  * `PlataformaMacOS`   — fase 2; NÃO testada em macOS real (idem).
Linux e macOS partilham a base `_PlataformaPOSIX`.
"""

import os
import shlex
import shutil
import subprocess
import sys
import urllib.request
import webbrowser
from abc import ABC, abstractmethod
from pathlib import Path, PureWindowsPath


class Acao:
    """Como lançar uma entrada da biblioteca, de forma independente do SO.

    tipo "argv": executar um programa com argumentos (sem shell).
    tipo "uri":  pedir ao sistema que abra um URI (steam://, heroic://, https://…).
    """

    __slots__ = ("tipo", "valor")

    def __init__(self, tipo, valor):
        if tipo not in ("argv", "uri"):
            raise ValueError(tipo)
        self.tipo = tipo
        self.valor = valor

    @classmethod
    def argv(cls, argv):
        return cls("argv", [str(a) for a in argv])

    @classmethod
    def uri(cls, uri):
        return cls("uri", str(uri))

    def descrever(self):
        return " ".join(self.valor) if self.tipo == "argv" else self.valor


class Plataforma(ABC):
    """Interface única entre a Citadel e o sistema operativo."""

    #: identificador curto ("linux", "windows", "macos")
    nome = "abstrata"

    # -- diretórios -------------------------------------------------------
    @abstractmethod
    def dir_dados(self):
        """Diretório de dados por utilizador (config, recentes, cache…).
        Linux: $XDG_DATA_HOME/citadel ou ~/.local/share/citadel.
        Windows: %LOCALAPPDATA%\\Citadel.
        macOS: ~/Library/Application Support/Citadel."""

    @abstractmethod
    def pastas_jogos_candidatas(self):
        """Pastas onde é sensato procurar ROMs/jogos soltos, por ordem."""

    # -- ficheiros ----------------------------------------------------------
    # (operações de ficheiros ficam aqui para que só esta camada use shutil)
    def copiar_ficheiro(self, origem, destino):
        shutil.copyfile(origem, destino)

    def mover_ficheiro(self, origem, destino):
        shutil.move(str(origem), str(destino))

    def remover_pasta(self, pasta):
        shutil.rmtree(pasta, ignore_errors=True)

    # -- programas e comandos ---------------------------------------------
    @abstractmethod
    def encontrar_programa(self, nome):
        """Caminho do executável (ou None). Aceita nome simples ou caminho."""

    @abstractmethod
    def dividir_comando(self, comando):
        """Parte uma linha de comando escrita pelo utilizador em argv.
        Lança ValueError se não for analisável.
        Linux: sintaxe POSIX (shlex). Windows: regras de CommandLineToArgvW."""

    @abstractmethod
    def executar(self, acao, registo=None):
        """Lança uma Acao destacada da Citadel (não espera por ela).
        Lança FileNotFoundError se o programa não existir.
        Linux: Popen(start_new_session=True) / xdg-open.
        Windows: DETACHED_PROCESS|CREATE_NEW_PROCESS_GROUP / os.startfile."""

    @abstractmethod
    def executar_e_esperar(self, argv, timeout=60):
        """Corre um utilitário (ex.: ImageMagick) e devolve o código de saída."""

    @abstractmethod
    def imagemagick(self):
        """argv-prefixo para o ImageMagick, ou None se não existir.
        Windows: só `magick` (convert.exe é um utilitário do sistema)."""

    # -- bibliotecas de jogos ---------------------------------------------
    @abstractmethod
    def candidatos_steam(self):
        """Pastas raiz possíveis do Steam (com steamapps/ dentro).
        Windows: registo HKCU\\Software\\Valve\\Steam + Program Files (x86)."""

    @abstractmethod
    def candidatos_heroic(self):
        """Pastas de configuração possíveis do Heroic.
        Windows: %APPDATA%\\heroic."""

    @abstractmethod
    def candidatos_lutris(self):
        """Caminhos possíveis do pga.db do Lutris (Windows: nenhum)."""

    @abstractmethod
    def acao_steam(self, appid, raiz):
        """Acao para lançar um jogo Steam (raiz = pasta onde foi encontrado)."""

    @abstractmethod
    def acao_heroic(self, app_name, runner, raiz):
        """Acao para lançar um jogo do Heroic (runner: legendary/gog/nile)."""

    @abstractmethod
    def acao_lutris(self, game_id, db_path):
        """Acao para lançar um jogo do Lutris."""

    @abstractmethod
    def emuladores_conhecidos(self):
        """Lista de predefinições de emuladores para esta plataforma:
        dicts {id, name, platform, extensions, rom_subdir, comandos} em que
        `comandos` é uma lista de modelos de comando candidatos (com {rom}).
        Só são usados os que `resolver_emulador()` encontrar."""

    def resolver_emulador(self, predef):
        """Devolve o primeiro modelo de comando cujo programa exista, ou None."""
        for modelo in predef.get("comandos", []):
            try:
                partes = self.dividir_comando(modelo)
            except ValueError:
                continue
            if partes and self.programa_disponivel(partes):
                return modelo
        return None

    def programa_disponivel(self, argv):
        """True se o programa de um argv existir (inclui `flatpak run <id>`)."""
        return bool(argv) and self.encontrar_programa(argv[0]) is not None

    def acao_url(self, url, browser=""):
        """Acao para abrir um URL web: browser configurado ou o do sistema."""
        if browser:
            argv = self.dividir_comando(browser)
            if argv:
                return Acao.argv(argv + [url])
        return Acao.uri(url)

    # -- SQLite (D6) ----------------------------------------------------------
    def _pathname2url(self, caminho):
        return urllib.request.pathname2url(caminho)

    def uri_sqlite_leitura(self, caminho):
        """URI `file:` para abrir uma base de dados SQLite só em leitura.
        O caminho é convertido com pathname2url (escapa espaços, '%', '?',
        '#' e, em Windows, barras invertidas e letra de unidade), em vez de
        ser colado tal e qual em `file:{bd}?mode=ro`."""
        return "file:" + self._pathname2url(str(caminho)) + "?mode=ro"

    # -- GOG Galaxy (só Windows; nas outras plataformas a fonte fica vazia) --
    def candidatos_gog_galaxy(self):
        """Pastas de instalação possíveis do cliente GOG Galaxy."""
        return []

    def jogos_gog_galaxy(self):
        """Jogos instalados pelo GOG Galaxy: dicts {id, title, path, exe}."""
        return []

    def acao_gog_galaxy(self, jogo, cliente):
        """Acao para lançar um jogo do GOG Galaxy (cliente = pasta ou None)."""
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Base POSIX (Linux e macOS)
# ---------------------------------------------------------------------------

# Variáveis que o PyInstaller (bootloader) e o runtime da AppImage definem só
# para a própria Citadel; não devem chegar aos jogos nem ao xdg-open.
_VARS_APPIMAGE = ("APPIMAGE", "APPDIR", "ARGV0", "OWD")
#: exportada pelo AppRun quando a AppImage traz ImageMagick (usr/lib/magick)
VAR_MAGICK_EMBUTIDO = "CITADEL_MAGICK_DIR"
_VARS_MAGICK = ("MAGICK_CONFIGURE_PATH", "MAGICK_CODER_MODULE_PATH", "MAGICK_FILTER_MODULE_PATH")


def _sem_entradas_de(valor, raiz):
    """Lista PATH-like (POSIX, separada por ':') sem as entradas dentro de `raiz`."""
    raiz = raiz.rstrip("/")
    partes = [p for p in valor.split(":")
              if p and p != raiz and not p.startswith(raiz + "/")]
    return ":".join(partes)


def env_programas_externos(env=None, congelado=None):
    """Ambiente para lançar programas externos (POSIX). Num executável do
    PyInstaller repõe o LD_LIBRARY_PATH original (LD_LIBRARY_PATH_ORIG) — senão
    as bibliotecas embutidas sobrepõem-se às do sistema no Steam, no Heroic,
    no xdg-open... — e retira as variáveis do runtime da AppImage.
    Se a AppImage trouxer ImageMagick, retira também o PATH, o
    LD_LIBRARY_PATH e as MAGICK_* que o AppRun lhe apontou (o próprio
    `magick` embutido é um wrapper que não depende delas).
    Fora do PyInstaller devolve None (herda o ambiente sem alterações)."""
    if congelado is None:
        congelado = bool(getattr(sys, "frozen", False))
    if not congelado:
        return None
    novo = dict(os.environ if env is None else env)
    for var in ("LD_LIBRARY_PATH",):
        orig = novo.pop(var + "_ORIG", None)
        if orig is None:
            novo.pop(var, None)
        else:
            novo[var] = orig
    for var in _VARS_APPIMAGE:
        novo.pop(var, None)
    magick = novo.pop(VAR_MAGICK_EMBUTIDO, None)
    if magick:
        for var in ("PATH", "LD_LIBRARY_PATH"):
            if var in novo:
                limpo = _sem_entradas_de(novo[var], magick)
                if limpo or var == "PATH":
                    novo[var] = limpo
                else:
                    del novo[var]
        for var in _VARS_MAGICK:
            if _sem_entradas_de(novo.get(var, ""), magick) == "":
                novo.pop(var, None)
    return novo


def _xdg(var, omissao):
    valor = os.environ.get(var, "").strip()
    if valor and os.path.isabs(valor):
        return Path(valor)
    return Path.home() / omissao


class _PlataformaPOSIX(Plataforma):
    """O que Linux e macOS têm genuinamente em comum: procura de programas
    no PATH, sintaxe de comandos POSIX (shlex) e lançamento destacado com
    `start_new_session`. Cada subclasse diz como abrir um URI."""

    def __init__(self, home=None):
        self.home = Path(home) if home is not None else Path.home()

    def pastas_jogos_candidatas(self):
        h = self.home
        return [h / "Games", h / "games", h / "Jogos", h / "jogos"]

    @abstractmethod
    def _argv_uri(self, uri):
        """argv que pede ao sistema para abrir um URI (FileNotFoundError se
        não houver forma de o fazer)."""

    # -- programas e comandos ---------------------------------------------
    def encontrar_programa(self, nome):
        if not nome:
            return None
        nome = os.path.expanduser(str(nome))
        if os.sep in nome:
            return nome if os.path.isfile(nome) and os.access(nome, os.X_OK) else None
        return shutil.which(nome)

    def dividir_comando(self, comando):
        # comments=False explícito ('#' é texto, não comentário; já é a omissão)
        partes = shlex.split(str(comando), comments=False)
        return [os.path.expanduser(p) if p.startswith("~") else p for p in partes]

    def executar(self, acao, registo=None):
        if acao.tipo == "uri":
            argv = self._argv_uri(acao.valor)
        else:
            argv = list(acao.valor)
            if not argv:
                raise FileNotFoundError("")
        saida = subprocess.DEVNULL
        fh = None
        if registo:
            fh = open(registo, "ab")
            saida = fh
        try:
            subprocess.Popen(
                argv,
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=saida,
                stderr=saida,
                start_new_session=True,
                close_fds=True,
                env=env_programas_externos(),
            )
        finally:
            if fh:
                fh.close()

    def executar_e_esperar(self, argv, timeout=60):
        r = subprocess.run(argv, shell=False, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=timeout, env=env_programas_externos())
        return r.returncode

    def imagemagick(self):
        # caminho absoluto: o ambiente dos utilitários (env_programas_externos)
        # pode já não ter no PATH a pasta do ImageMagick embutido na AppImage
        for nome in ("magick", "convert"):  # convert = ImageMagick 6
            caminho = self.encontrar_programa(nome)
            if caminho:
                return [caminho]
        return None


# ---------------------------------------------------------------------------
# Linux
# ---------------------------------------------------------------------------

class PlataformaLinux(_PlataformaPOSIX):
    nome = "linux"

    FLATPAK_STEAM = "com.valvesoftware.Steam"
    FLATPAK_HEROIC = "com.heroicgameslauncher.hgl"
    FLATPAK_LUTRIS = "net.lutris.Lutris"

    # -- diretórios -------------------------------------------------------
    def dir_dados(self):
        return _xdg("XDG_DATA_HOME", ".local/share") / "citadel"

    # -- programas e comandos ---------------------------------------------
    def _argv_uri(self, uri):
        abridor = self.encontrar_programa("xdg-open") or self.encontrar_programa("gio")
        if not abridor:
            raise FileNotFoundError("xdg-open")
        return [abridor, uri] if abridor.endswith("xdg-open") else [abridor, "open", uri]

    def _flatpak_instalado(self, app_id):
        locais = [
            _xdg("XDG_DATA_HOME", ".local/share") / "flatpak" / "app" / app_id,
            Path("/var/lib/flatpak/app") / app_id,
        ]
        return any(p.is_dir() for p in locais) and self.encontrar_programa("flatpak")

    def programa_disponivel(self, argv):
        if not argv:
            return False
        if Path(argv[0]).name == "flatpak" and len(argv) >= 3 and argv[1] == "run":
            app_id = next((a for a in argv[2:] if not a.startswith("-")), "")
            return bool(app_id) and bool(self._flatpak_instalado(app_id))
        return self.encontrar_programa(argv[0]) is not None

    # -- bibliotecas -------------------------------------------------------
    def candidatos_steam(self):
        h = self.home
        return [
            h / ".steam" / "steam",
            h / ".local" / "share" / "Steam",
            h / ".var" / "app" / self.FLATPAK_STEAM / ".local" / "share" / "Steam",
            h / ".var" / "app" / self.FLATPAK_STEAM / ".steam" / "steam",
            h / "snap" / "steam" / "common" / ".local" / "share" / "Steam",
        ]

    def candidatos_heroic(self):
        return [
            _xdg("XDG_CONFIG_HOME", ".config") / "heroic",
            self.home / ".var" / "app" / self.FLATPAK_HEROIC / "config" / "heroic",
        ]

    def candidatos_lutris(self):
        return [
            _xdg("XDG_DATA_HOME", ".local/share") / "lutris" / "pga.db",
            self.home / ".var" / "app" / self.FLATPAK_LUTRIS / "data" / "lutris" / "pga.db",
        ]

    def _e_flatpak(self, caminho, app_id):
        return f"/.var/app/{app_id}/" in str(caminho) + "/"

    def acao_steam(self, appid, raiz):
        if self._e_flatpak(raiz, self.FLATPAK_STEAM) and self._flatpak_instalado(self.FLATPAK_STEAM):
            return Acao.argv(["flatpak", "run", self.FLATPAK_STEAM, "-applaunch", appid])
        if self.encontrar_programa("steam"):
            return Acao.argv(["steam", "-applaunch", appid])
        return Acao.uri(f"steam://rungameid/{appid}")

    def acao_heroic(self, app_name, runner, raiz):
        # O protocolo heroic:// é registado tanto pelo pacote nativo como
        # pelo Flatpak; é a forma suportada de lançar a partir de fora.
        from urllib.parse import quote
        return Acao.uri(f"heroic://launch?appName={quote(app_name, safe='')}&runner={runner}")

    def acao_lutris(self, game_id, db_path):
        uri = f"lutris:rungameid/{game_id}"
        if self._e_flatpak(db_path, self.FLATPAK_LUTRIS) and self._flatpak_instalado(self.FLATPAK_LUTRIS):
            return Acao.argv(["flatpak", "run", self.FLATPAK_LUTRIS, uri])
        if self.encontrar_programa("lutris"):
            return Acao.argv(["lutris", uri])
        return Acao.uri(uri)

    def emuladores_conhecidos(self):
        return [
            {"id": "retroarch", "name": "RetroArch", "platform": "Retro", "rom_subdir": "Retro",
             "extensions": ["sfc", "smc", "nes", "gba", "gb", "gbc", "z64", "n64", "md", "chd"],
             "comandos": ["retroarch -f {rom}",
                          "flatpak run org.libretro.RetroArch -f {rom}"]},
            {"id": "dolphin", "name": "Dolphin", "platform": "GameCube/Wii", "rom_subdir": "GameCube",
             "extensions": ["iso", "gcm", "gcz", "rvz", "wbfs", "wad"],
             "comandos": ["dolphin-emu -b -e {rom}",
                          "flatpak run org.DolphinEmu.dolphin-emu -b -e {rom}"]},
            {"id": "pcsx2", "name": "PCSX2", "platform": "PS2", "rom_subdir": "PS2",
             "extensions": ["iso", "chd", "cso", "bin"],
             "comandos": ["pcsx2-qt -fullscreen {rom}",
                          "flatpak run net.pcsx2.PCSX2 -fullscreen {rom}"]},
            {"id": "duckstation", "name": "DuckStation", "platform": "PS1", "rom_subdir": "PS1",
             "extensions": ["cue", "chd", "pbp", "m3u"],
             "comandos": ["duckstation-qt -fullscreen {rom}",
                          "flatpak run org.duckstation.DuckStation -fullscreen {rom}"]},
            {"id": "ppsspp", "name": "PPSSPP", "platform": "PSP", "rom_subdir": "PSP",
             "extensions": ["iso", "cso", "pbp"],
             "comandos": ["PPSSPPSDL --fullscreen {rom}", "ppsspp --fullscreen {rom}",
                          "flatpak run org.ppsspp.PPSSPP --fullscreen {rom}"]},
            {"id": "eden", "name": "Eden", "platform": "Switch", "rom_subdir": "Switch",
             "extensions": ["nsp", "xci"],
             "comandos": ["eden -f -g {rom}"]},
        ]


# ---------------------------------------------------------------------------
# Comum a macOS e Windows
# ---------------------------------------------------------------------------

def _acao_heroic_uri(app_name, runner):
    # heroic:// é registado pelo Heroic em todas as plataformas.
    from urllib.parse import quote
    return Acao.uri(f"heroic://launch?appName={quote(app_name, safe='')}&runner={runner}")


# ---------------------------------------------------------------------------
# macOS (NÃO testado em macOS real)
# ---------------------------------------------------------------------------

class PlataformaMacOS(_PlataformaPOSIX):
    nome = "macos"

    ABRIR = "/usr/bin/open"
    # Uma app aberta pelo Finder recebe um PATH mínimo (/usr/bin:/bin:…);
    # o Homebrew (ImageMagick, emuladores de linha de comandos) fica fora dele.
    PATH_EXTRA = ("/opt/homebrew/bin", "/usr/local/bin")

    def _suporte(self):
        return self.home / "Library" / "Application Support"

    def dir_dados(self):
        return self._suporte() / "Citadel"

    def _argv_uri(self, uri):
        # `open` existe sempre em macOS e abre http(s):// no browser
        # predefinido e steam://, heroic://… na app que registou o esquema.
        return [self.ABRIR, uri]

    def encontrar_programa(self, nome):
        encontrado = super().encontrar_programa(nome)
        if encontrado or not nome or os.sep in str(nome):
            return encontrado
        return shutil.which(str(nome), path=os.pathsep.join(self.PATH_EXTRA))

    def executar(self, acao, registo=None):
        if acao.tipo == "argv" and acao.valor and os.sep not in acao.valor[0]:
            # nome simples encontrado só no PATH_EXTRA: usar o caminho completo
            completo = self.encontrar_programa(acao.valor[0])
            if completo:
                acao = Acao.argv([completo] + list(acao.valor[1:]))
        return super().executar(acao, registo)

    def imagemagick(self):
        for nome in ("magick", "convert"):
            caminho = self.encontrar_programa(nome)
            if caminho:
                return [caminho]
        return None

    def candidatos_steam(self):
        return [self._suporte() / "Steam"]

    def candidatos_heroic(self):
        return [self._suporte() / "heroic"]

    def candidatos_lutris(self):
        return []  # o Lutris não existe em macOS: fonte inativa

    def acao_steam(self, appid, raiz):
        return Acao.uri(f"steam://rungameid/{appid}")

    def acao_heroic(self, app_name, runner, raiz):
        return _acao_heroic_uri(app_name, runner)

    def acao_lutris(self, game_id, db_path):
        # só alcançável se o utilizador indicar um pga.db à mão
        return Acao.uri(f"lutris:rungameid/{game_id}")

    def emuladores_conhecidos(self):
        app = "/Applications/{0}.app/Contents/MacOS/{1}"
        return [
            {"id": "retroarch", "name": "RetroArch", "platform": "Retro", "rom_subdir": "Retro",
             "extensions": ["sfc", "smc", "nes", "gba", "gb", "gbc", "z64", "n64", "md", "chd"],
             "comandos": [app.format("RetroArch", "RetroArch") + " -f {rom}", "retroarch -f {rom}"]},
            {"id": "dolphin", "name": "Dolphin", "platform": "GameCube/Wii", "rom_subdir": "GameCube",
             "extensions": ["iso", "gcm", "gcz", "rvz", "wbfs", "wad"],
             "comandos": [app.format("Dolphin", "Dolphin") + " -b -e {rom}"]},
            {"id": "pcsx2", "name": "PCSX2", "platform": "PS2", "rom_subdir": "PS2",
             "extensions": ["iso", "chd", "cso", "bin"],
             "comandos": [app.format("PCSX2", "PCSX2") + " -fullscreen {rom}"]},
            {"id": "duckstation", "name": "DuckStation", "platform": "PS1", "rom_subdir": "PS1",
             "extensions": ["cue", "chd", "pbp", "m3u"],
             "comandos": [app.format("DuckStation", "DuckStation") + " -fullscreen {rom}"]},
            {"id": "ppsspp", "name": "PPSSPP", "platform": "PSP", "rom_subdir": "PSP",
             "extensions": ["iso", "cso", "pbp"],
             "comandos": [app.format("PPSSPPSDL", "PPSSPPSDL") + " --fullscreen {rom}"]},
        ]


# ---------------------------------------------------------------------------
# Windows (NÃO testado em Windows real)
# ---------------------------------------------------------------------------

# Valores documentados da API Win32; o módulo subprocess só os define em Windows.
DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


class _RegistoWindows:
    """Leitura mínima do registo do Windows. `winreg` só existe em Windows;
    noutro sistema (ou com uma chave em falta) devolve sempre vazio."""

    def _abrir(self, hive, chave):
        import winreg
        return winreg, winreg.OpenKey(getattr(winreg, hive), chave)

    def valor(self, hive, chave, nome):
        try:
            winreg, k = self._abrir(hive, chave)
            with k:
                v, _tipo = winreg.QueryValueEx(k, nome)
        except (ImportError, OSError, AttributeError):
            return None
        return str(v) if v not in (None, "") else None

    def subchaves(self, hive, chave):
        """[(nome_da_subchave, {nome_valor: valor})] — valores com nomes em minúsculas."""
        out = []
        try:
            winreg, k = self._abrir(hive, chave)
        except (ImportError, OSError, AttributeError):
            return out
        with k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                valores = {}
                try:
                    with winreg.OpenKey(k, sub) as ks:
                        j = 0
                        while True:
                            try:
                                n, v, _t = winreg.EnumValue(ks, j)
                            except OSError:
                                break
                            valores[str(n).lower()] = v
                            j += 1
                except OSError:
                    continue
                out.append((sub, valores))
        return out


def dividir_comando_windows(comando):
    """Divide uma linha de comando segundo as regras de CommandLineToArgvW /
    MSVCRT: espaços separam argumentos fora de aspas; 2n barras invertidas
    antes de '"' dão n barras e abrem/fecham aspas; 2n+1 dão n barras e uma
    aspa literal; barras noutros sítios são literais (C:\\Jogos\\x.exe);
    dentro de aspas, '""' é uma aspa literal. Aspas por fechar: ValueError."""
    s = str(comando)
    args, atual, em_arg, aspas, i, n = [], [], False, False, 0, len(s)
    while i < n:
        c = s[i]
        if c in " \t" and not aspas:
            if em_arg:
                args.append("".join(atual))
                atual, em_arg = [], False
            i += 1
            continue
        em_arg = True
        if c == "\\":
            j = i
            while j < n and s[j] == "\\":
                j += 1
            nb = j - i
            if j < n and s[j] == '"':
                atual.append("\\" * (nb // 2))
                if nb % 2:
                    atual.append('"')
                    i = j + 1
                else:
                    i = j
            else:
                atual.append("\\" * nb)
                i = j
            continue
        if c == '"':
            if aspas and i + 1 < n and s[i + 1] == '"':
                atual.append('"')
                i += 2
                continue
            aspas = not aspas
            i += 1
            continue
        atual.append(c)
        i += 1
    if aspas:
        raise ValueError("No closing quotation")
    if em_arg:
        args.append("".join(atual))
    return args


class PlataformaWindows(Plataforma):
    nome = "windows"

    STEAM_HKCU = r"Software\Valve\Steam"
    STEAM_HKLM = r"SOFTWARE\WOW6432Node\Valve\Steam"
    GOG_CLIENTE = r"SOFTWARE\WOW6432Node\GOG.com\GalaxyClient"
    GOG_JOGOS = r"SOFTWARE\WOW6432Node\GOG.com\Games"

    def __init__(self, env=None, home=None, registo=None, caminho=Path):
        # caminho/env/home/registo são injetáveis para os testes correrem
        # em Linux (caminho=PureWindowsPath, registo falso).
        self.P = caminho
        self.env = os.environ if env is None else env
        self.home = self.P(home) if home is not None else self.P(Path.home())
        self.reg = registo or _RegistoWindows()

    # -- auxiliares ---------------------------------------------------------
    def _pasta_env(self, var, *omissao):
        valor = str(self.env.get(var, "") or "").strip()
        if valor and self.P(valor).is_absolute():
            return self.P(valor)
        return self.home.joinpath(*omissao) if omissao else None

    def _program_files(self, x86=True):
        var = "ProgramFiles(x86)" if x86 else "ProgramFiles"
        valor = str(self.env.get(var, "") or "").strip()
        return self.P(valor) if valor else self.P("C:\\" + ("Program Files (x86)" if x86 else "Program Files"))

    def _unicos(self, caminhos):
        vistos, out = set(), []
        for c in caminhos:
            chave = str(c).replace("/", "\\").rstrip("\\").lower()
            if chave not in vistos:
                vistos.add(chave)
                out.append(c)
        return out

    def _ficheiro_existe(self, caminho):
        return os.path.isfile(str(caminho))

    def _pathname2url(self, caminho):
        if sys.platform == "win32":
            return urllib.request.pathname2url(caminho)
        # fora de Windows (só nos testes): o conversor do Windows
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            import nturl2path
        return nturl2path.pathname2url(caminho)

    # -- diretórios -------------------------------------------------------
    def dir_dados(self):
        return self._pasta_env("LOCALAPPDATA", "AppData", "Local") / "Citadel"

    def pastas_jogos_candidatas(self):
        h = self.home  # o NTFS não distingue maiúsculas: Games == games
        return [h / "Games", h / "Jogos"]

    # -- programas e comandos ---------------------------------------------
    def encontrar_programa(self, nome):
        if not nome:
            return None
        nome = os.path.expanduser(str(nome))
        if "\\" in nome or "/" in nome:
            for c in (nome, nome + ".exe"):
                if self._ficheiro_existe(c):
                    return c
            return None
        # em Windows, shutil.which já aplica o PATHEXT (.exe, .bat…); o
        # segundo pedido cobre `nome` sem extensão fora desse mecanismo.
        encontrado = shutil.which(nome)
        if not encontrado and not nome.lower().endswith(".exe"):
            encontrado = shutil.which(nome + ".exe")
        return encontrado

    def dividir_comando(self, comando):
        partes = dividir_comando_windows(comando)
        return [os.path.expanduser(p) if p.startswith("~") else p for p in partes]

    def argumentos_popen(self):
        """kwargs do Popen para lançar destacado (sem start_new_session, que é POSIX)."""
        return {"shell": False, "creationflags": DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                "close_fds": True}

    def executar(self, acao, registo=None):
        if acao.tipo == "uri":
            uri = acao.valor
            if uri.lower().startswith(("http://", "https://")):
                if not webbrowser.open(uri):
                    raise FileNotFoundError("webbrowser")
                return
            # steam://, heroic://, goggalaxy://… → associação do Windows
            abrir = getattr(os, "startfile", None)
            if abrir is None:
                raise FileNotFoundError("os.startfile")
            abrir(uri)
            return
        argv = list(acao.valor)
        if not argv:
            raise FileNotFoundError("")
        saida = subprocess.DEVNULL
        fh = None
        if registo:
            fh = open(registo, "ab")
            saida = fh
        try:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=saida, stderr=saida,
                             **self.argumentos_popen())
        finally:
            if fh:
                fh.close()

    def executar_e_esperar(self, argv, timeout=60):
        r = subprocess.run(argv, shell=False, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return r.returncode

    def imagemagick(self):
        # só `magick`: convert.exe do Windows é o conversor de FAT para NTFS
        return ["magick"] if self.encontrar_programa("magick") else None

    # -- bibliotecas -------------------------------------------------------
    def candidatos_steam(self):
        cands = []
        for hive, chave, nome in (("HKEY_CURRENT_USER", self.STEAM_HKCU, "SteamPath"),
                                  ("HKEY_LOCAL_MACHINE", self.STEAM_HKLM, "InstallPath")):
            v = self.reg.valor(hive, chave, nome)
            if v:
                cands.append(self.P(v))
        cands += [self._program_files(True) / "Steam", self._program_files(False) / "Steam"]
        return self._unicos(cands)

    def candidatos_heroic(self):
        # inclui legendaryConfig/legendary (o Legendary que vem com o Heroic)
        return [self._pasta_env("APPDATA", "AppData", "Roaming") / "heroic"]

    def candidatos_lutris(self):
        return []  # o Lutris não existe em Windows: fonte inativa (sem erro)

    def candidatos_gog_galaxy(self):
        cands = []
        v = self.reg.valor("HKEY_LOCAL_MACHINE", self.GOG_CLIENTE + r"\paths", "client")
        if v:
            cands.append(self.P(v))
        cands.append(self._program_files(True) / "GOG Galaxy")
        return self._unicos(cands)

    def jogos_gog_galaxy(self):
        """Jogos GOG instalados, lidos de HKLM\\SOFTWARE\\WOW6432Node\\GOG.com\\Games
        (escrito pelo Galaxy e pelos instaladores offline da GOG)."""
        jogos = []
        for sub, v in self.reg.subchaves("HKEY_LOCAL_MACHINE", self.GOG_JOGOS):
            gid = str(v.get("gameid") or sub)
            titulo = v.get("gamename") or v.get("game_name")
            if not titulo:
                continue
            jogos.append({"id": gid, "title": str(titulo),
                          "path": str(v.get("path") or ""), "exe": str(v.get("exe") or "")})
        return jogos

    def acao_gog_galaxy(self, jogo, cliente):
        if cliente is not None:
            exe = self.P(cliente) / "GalaxyClient.exe"
            if self._ficheiro_existe(exe):
                argv = [str(exe), "/command=runGame", f"/gameId={jogo['id']}"]
                if jogo.get("path"):
                    argv.append(f"/path={jogo['path']}")
                return Acao.argv(argv)
        if jogo.get("exe") and self._ficheiro_existe(jogo["exe"]):
            return Acao.argv([jogo["exe"]])
        return Acao.uri(f"goggalaxy://openGameView/{jogo['id']}")

    def acao_steam(self, appid, raiz):
        return Acao.uri(f"steam://rungameid/{appid}")

    def acao_heroic(self, app_name, runner, raiz):
        return _acao_heroic_uri(app_name, runner)

    def acao_lutris(self, game_id, db_path):
        return Acao.uri(f"lutris:rungameid/{game_id}")

    def emuladores_conhecidos(self):
        pf = str(self._program_files(False))
        return [
            {"id": "retroarch", "name": "RetroArch", "platform": "Retro", "rom_subdir": "Retro",
             "extensions": ["sfc", "smc", "nes", "gba", "gb", "gbc", "z64", "n64", "md", "chd"],
             "comandos": ["retroarch -f {rom}", r'"C:\RetroArch-Win64\retroarch.exe" -f {rom}']},
            {"id": "dolphin", "name": "Dolphin", "platform": "GameCube/Wii", "rom_subdir": "GameCube",
             "extensions": ["iso", "gcm", "gcz", "rvz", "wbfs", "wad"],
             "comandos": ["Dolphin -b -e {rom}", f'"{pf}\\Dolphin\\Dolphin.exe" -b -e {{rom}}']},
            {"id": "pcsx2", "name": "PCSX2", "platform": "PS2", "rom_subdir": "PS2",
             "extensions": ["iso", "chd", "cso", "bin"],
             "comandos": ["pcsx2-qt -fullscreen {rom}", f'"{pf}\\PCSX2\\pcsx2-qt.exe" -fullscreen {{rom}}']},
            {"id": "duckstation", "name": "DuckStation", "platform": "PS1", "rom_subdir": "PS1",
             "extensions": ["cue", "chd", "pbp", "m3u"],
             "comandos": ["duckstation-qt-x64-ReleaseLTCG -fullscreen {rom}"]},
            {"id": "ppsspp", "name": "PPSSPP", "platform": "PSP", "rom_subdir": "PSP",
             "extensions": ["iso", "cso", "pbp"],
             "comandos": ["PPSSPPWindows64 --fullscreen {rom}",
                          f'"{pf}\\PPSSPP\\PPSSPPWindows64.exe" --fullscreen {{rom}}']},
            {"id": "eden", "name": "Eden", "platform": "Switch", "rom_subdir": "Switch",
             "extensions": ["nsp", "xci"],
             "comandos": ["eden -f -g {rom}"]},
        ]


# ---------------------------------------------------------------------------

_instancia = None


def criar_plataforma(nome_sistema=None):
    """Instancia a implementação para um valor de `sys.platform`."""
    nome_sistema = sys.platform if nome_sistema is None else nome_sistema
    if nome_sistema.startswith("linux"):
        return PlataformaLinux()
    if nome_sistema == "win32":
        return PlataformaWindows()
    if nome_sistema == "darwin":
        return PlataformaMacOS()
    raise NotImplementedError(f"unsupported platform: {nome_sistema}")


def obter_plataforma():
    """Devolve a implementação da plataforma atual (singleton)."""
    global _instancia
    if _instancia is None:
        _instancia = criar_plataforma()
    return _instancia
