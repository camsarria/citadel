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
  * `PlataformaLinux` — esta fase (layouts nativo, Flatpak e Snap).
  * `PlataformaWindows` — fase seguinte; a interface já a prevê
    (ver os comentários «Windows:» em cada método abstrato).
"""

import os
import shlex
import shutil
import subprocess
import sys
from abc import ABC, abstractmethod
from pathlib import Path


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

    #: identificador curto ("linux", "windows")
    nome = "abstrata"

    # -- diretórios -------------------------------------------------------
    @abstractmethod
    def dir_dados(self):
        """Diretório de dados por utilizador (config, recentes, cache…).
        Linux: $XDG_DATA_HOME/citadel ou ~/.local/share/citadel.
        Windows: %LOCALAPPDATA%\\Citadel."""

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


# ---------------------------------------------------------------------------
# Linux
# ---------------------------------------------------------------------------

def _xdg(var, omissao):
    valor = os.environ.get(var, "").strip()
    if valor and os.path.isabs(valor):
        return Path(valor)
    return Path.home() / omissao


class PlataformaLinux(Plataforma):
    nome = "linux"

    FLATPAK_STEAM = "com.valvesoftware.Steam"
    FLATPAK_HEROIC = "com.heroicgameslauncher.hgl"
    FLATPAK_LUTRIS = "net.lutris.Lutris"

    def __init__(self):
        self.home = Path.home()

    # -- diretórios -------------------------------------------------------
    def dir_dados(self):
        return _xdg("XDG_DATA_HOME", ".local/share") / "citadel"

    def pastas_jogos_candidatas(self):
        h = self.home
        return [h / "Games", h / "games", h / "Jogos", h / "jogos"]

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

    def executar(self, acao, registo=None):
        if acao.tipo == "uri":
            abridor = self.encontrar_programa("xdg-open") or self.encontrar_programa("gio")
            if not abridor:
                raise FileNotFoundError("xdg-open")
            argv = [abridor, acao.valor] if abridor.endswith("xdg-open") else [abridor, "open", acao.valor]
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
            )
        finally:
            if fh:
                fh.close()

    def executar_e_esperar(self, argv, timeout=60):
        r = subprocess.run(argv, shell=False, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=timeout)
        return r.returncode

    def imagemagick(self):
        if self.encontrar_programa("magick"):
            return ["magick"]
        if self.encontrar_programa("convert"):  # ImageMagick 6
            return ["convert"]
        return None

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

_instancia = None


def obter_plataforma():
    """Devolve a implementação da plataforma atual (singleton)."""
    global _instancia
    if _instancia is None:
        if sys.platform.startswith("linux"):
            _instancia = PlataformaLinux()
        elif sys.platform == "win32":
            raise NotImplementedError(
                "Windows backend not implemented yet (next phase): "
                "implement Plataforma in plataforma.py")
        else:
            raise NotImplementedError(f"unsupported platform: {sys.platform}")
    return _instancia
