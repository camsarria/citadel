# SPDX-License-Identifier: GPL-3.0-or-later
"""Testes das plataformas Windows e macOS com plataforma SIMULADA.

Correm em Linux (e em qualquer outro sistema): `sys.platform`, o ambiente,
o registo do Windows e o `subprocess.Popen` são falsificados. Provam a
lógica (caminhos, candidatos, comandos de lançamento), NÃO que a Citadel
funciona num Windows ou macOS reais.

    python3 -B -m unittest discover -s tests -v
"""

import ast
import importlib.util
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path, PureWindowsPath
from unittest import mock

sys.dont_write_bytecode = True
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from citadel import plataforma  # noqa: E402
from citadel.plataforma import (  # noqa: E402
    Acao, PlataformaLinux, PlataformaMacOS, PlataformaWindows, dividir_comando_windows)

W = PureWindowsPath
FLAGS_WIN = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


class RegistoFalso:
    """Substitui o winreg: {(hive, chave, nome): valor} e {(hive, chave): [(sub, {valores})]}."""

    def __init__(self, valores=None, subchaves=None):
        self._v = valores or {}
        self._s = subchaves or {}

    def valor(self, hive, chave, nome):
        return self._v.get((hive, chave, nome))

    def subchaves(self, hive, chave):
        return list(self._s.get((hive, chave), []))


class Popen:
    """Regista as chamadas a subprocess.Popen em vez de lançar processos."""

    def __init__(self):
        self.chamadas = []

    def __call__(self, argv, **kw):
        self.chamadas.append((list(argv), kw))
        return mock.Mock()


ENV_WIN = {
    "LOCALAPPDATA": r"C:\Users\Ana\AppData\Local",
    "APPDATA": r"C:\Users\Ana\AppData\Roaming",
    "ProgramFiles(x86)": r"C:\Program Files (x86)",
    "ProgramFiles": r"C:\Program Files",
}


def win(env=ENV_WIN, registo=None):
    return PlataformaWindows(env=dict(env), home=r"C:\Users\Ana", registo=registo or RegistoFalso(),
                             caminho=PureWindowsPath)


# ---------------------------------------------------------------------------

class TesteSelecaoPlataforma(unittest.TestCase):
    def tearDown(self):
        plataforma._instancia = None

    def test_obter_plataforma_por_sys_platform(self):
        for valor, classe in (("win32", PlataformaWindows), ("darwin", PlataformaMacOS),
                              ("linux", PlataformaLinux)):
            plataforma._instancia = None
            with mock.patch.object(plataforma.sys, "platform", valor):
                p = plataforma.obter_plataforma()
            self.assertIsInstance(p, classe, valor)
        self.assertEqual((PlataformaWindows.nome, PlataformaMacOS.nome), ("windows", "macos"))
        with self.assertRaises(NotImplementedError):
            plataforma.criar_plataforma("sunos5")

    def test_windows_sem_winreg_nao_rebenta(self):
        # sem winreg (fora de Windows) o registo devolve vazio e os
        # candidatos caem para os Program Files
        class SemWinreg(plataforma._RegistoWindows):
            def _abrir(self, hive, chave):
                raise ImportError("winreg")
        reg = SemWinreg() if sys.platform == "win32" else None  # None = o verdadeiro
        p = PlataformaWindows(env=ENV_WIN, home=r"C:\Users\Ana", registo=reg, caminho=PureWindowsPath)
        self.assertEqual(p.candidatos_steam(),
                         [W(r"C:\Program Files (x86)\Steam"), W(r"C:\Program Files\Steam")])
        self.assertEqual(p.jogos_gog_galaxy(), [])


class TestePlataformaWindows(unittest.TestCase):

    def test_dir_dados(self):
        self.assertEqual(win().dir_dados(), W(r"C:\Users\Ana\AppData\Local\Citadel"))
        # sem %LOCALAPPDATA% (ou com valor relativo): ~\AppData\Local\Citadel
        self.assertEqual(win(env={}).dir_dados(), W(r"C:\Users\Ana\AppData\Local\Citadel"))
        self.assertEqual(win(env={"LOCALAPPDATA": "relativo"}).dir_dados(),
                         W(r"C:\Users\Ana\AppData\Local\Citadel"))
        self.assertEqual(win(env={"LOCALAPPDATA": r"D:\Dados"}).dir_dados(), W(r"D:\Dados\Citadel"))

    def test_candidatos_steam(self):
        reg = RegistoFalso({
            ("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"): "c:/program files (x86)/steam",
            ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"): r"D:\Steam",
        })
        # o caminho do registo vem primeiro; o mesmo em Program Files (x86)
        # (outra grafia) não é repetido
        self.assertEqual(win(registo=reg).candidatos_steam(),
                         [W("c:/program files (x86)/steam"), W(r"D:\Steam"), W(r"C:\Program Files\Steam")])
        # sem registo e sem variáveis: fallbacks fixos
        self.assertEqual(win(env={}).candidatos_steam(),
                         [W(r"C:\Program Files (x86)\Steam"), W(r"C:\Program Files\Steam")])

    def test_candidatos_heroic_lutris_gog(self):
        self.assertEqual(win().candidatos_heroic(), [W(r"C:\Users\Ana\AppData\Roaming\heroic")])
        self.assertEqual(win(env={}).candidatos_heroic(), [W(r"C:\Users\Ana\AppData\Roaming\heroic")])
        self.assertEqual(win().candidatos_lutris(), [])  # Lutris inativo
        reg = RegistoFalso(
            {("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\GOG.com\GalaxyClient\paths", "client"):
             r"E:\GOG Galaxy"},
            {("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\GOG.com\Games"): [
                ("1207658924", {"gameid": "1207658924", "gamename": "Jogo GOG",
                                "path": r"C:\GOG Games\Jogo GOG", "exe": r"C:\GOG Games\Jogo GOG\j.exe"}),
                ("999", {"path": r"C:\x"}),  # sem nome: ignorado
            ]})
        p = win(registo=reg)
        self.assertEqual(p.candidatos_gog_galaxy(), [W(r"E:\GOG Galaxy"), W(r"C:\Program Files (x86)\GOG Galaxy")])
        jogos = p.jogos_gog_galaxy()
        self.assertEqual([(j["id"], j["title"]) for j in jogos], [("1207658924", "Jogo GOG")])
        # sem cliente nem exe existentes: abre a página do jogo no Galaxy
        a = p.acao_gog_galaxy(jogos[0], None)
        self.assertEqual((a.tipo, a.valor), ("uri", "goggalaxy://openGameView/1207658924"))
        # com o cliente: GalaxyClient.exe /command=runGame
        with mock.patch.object(PlataformaWindows, "_ficheiro_existe", lambda self, c: True):
            a = p.acao_gog_galaxy(jogos[0], W(r"E:\GOG Galaxy"))
        self.assertEqual(a.valor, [r"E:\GOG Galaxy\GalaxyClient.exe", "/command=runGame",
                                   "/gameId=1207658924", r"/path=C:\GOG Games\Jogo GOG"])

    def test_dividir_comando(self):
        d = dividir_comando_windows
        self.assertEqual(d(r'"C:\Program Files\Dolphin\Dolphin.exe" -b -e {rom}'),
                         [r"C:\Program Files\Dolphin\Dolphin.exe", "-b", "-e", "{rom}"])
        self.assertEqual(d(r"C:\RetroArch-Win64\retroarch.exe -f {rom}"),
                         [r"C:\RetroArch-Win64\retroarch.exe", "-f", "{rom}"])
        self.assertEqual(d(r'a\\\"b "c d"  e'), [r'a\"b', "c d", "e"])
        self.assertEqual(d(r'"a\\" b'), ["a\\", "b"])
        self.assertEqual(d('"say ""hi"""'), ['say "hi"'])
        self.assertEqual(d("#jogo --x"), ["#jogo", "--x"])
        self.assertEqual(d('""'), [""])
        self.assertEqual(d("   "), [])
        with self.assertRaises(ValueError):
            d('"C:\\sem fim')
        # coerente com o que o subprocess gera em Windows (list2cmdline)
        for argv in (["C:\\a b\\x.exe", 'q"uote', "tr\\ail\\", ""], ["x", "a\\\\b", 'c\\"d']):
            self.assertEqual(d(subprocess.list2cmdline(argv)), argv)

    def test_lancamento(self):
        p = win()
        pop = Popen()
        with mock.patch.object(plataforma.subprocess, "Popen", pop):
            p.executar(Acao.argv([r"C:\Jogos\jogo.exe", "-windowed"]))
        argv, kw = pop.chamadas[0]
        self.assertEqual(argv, [r"C:\Jogos\jogo.exe", "-windowed"])
        self.assertEqual(kw["creationflags"], FLAGS_WIN)
        self.assertIs(kw["shell"], False)
        self.assertNotIn("start_new_session", kw)
        self.assertEqual(kw["stdin"], subprocess.DEVNULL)
        # URIs de protocolo: associação do Windows (os.startfile)
        aberto = []
        with mock.patch.object(plataforma.os, "startfile", aberto.append, create=True), \
                mock.patch.object(plataforma.webbrowser, "open") as wb:
            p.executar(p.acao_steam("400", W(r"C:\Program Files (x86)\Steam")))
            p.executar(p.acao_heroic("Sugar Bowl", "legendary", None))
            self.assertFalse(wb.called)
            wb.return_value = True
            p.executar(p.acao_url("https://example.org/"))
            wb.assert_called_once_with("https://example.org/")
            wb.return_value = False  # sem browser: erro tratável pelo servidor
            with self.assertRaises(FileNotFoundError):
                p.executar(Acao.uri("https://example.org/"))
        self.assertEqual(aberto, ["steam://rungameid/400",
                                  "heroic://launch?appName=Sugar%20Bowl&runner=legendary"])
        # browser configurado pelo utilizador (caminho com espaços, entre aspas)
        a = p.acao_url("https://x.example/", r'"C:\Program Files\Mozilla Firefox\firefox.exe" --kiosk')
        self.assertEqual(a.valor, [r"C:\Program Files\Mozilla Firefox\firefox.exe", "--kiosk",
                                   "https://x.example/"])
        # utilitários (ImageMagick) sem janela de consola
        with mock.patch.object(plataforma.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertEqual(p.executar_e_esperar(["magick", "-version"]), 0)
        self.assertEqual(run.call_args.kwargs["creationflags"], 0x08000000)

    def test_programa_disponivel_com_exe(self):
        tmp = Path(tempfile.mkdtemp(prefix="citadel-win-"))
        try:
            jogo = tmp / "jogo.exe"
            jogo.write_bytes(b"MZ")
            jogo.chmod(0o755)
            p = win()
            with mock.patch.dict(os.environ, {"PATH": str(tmp)}):
                self.assertEqual(Path(p.encontrar_programa("jogo")), jogo)
                self.assertEqual(Path(p.encontrar_programa("jogo.exe")), jogo)
                self.assertIsNone(p.encontrar_programa("outro"))
                self.assertTrue(p.programa_disponivel(["jogo", "-x"]))
                self.assertFalse(p.programa_disponivel(["outro"]))
                self.assertIsNone(p.imagemagick())
            # caminho explícito, com ou sem .exe
            self.assertEqual(p.encontrar_programa(str(tmp / "jogo")), str(jogo))
            self.assertIsNone(p.encontrar_programa(str(tmp / "nada")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_uri_sqlite_d6(self):
        p = win()
        self.assertEqual(p.uri_sqlite_leitura(r"C:\Users\Ana\100% jogos\#1\pga.db"),
                         "file:///C:/Users/Ana/100%25%20jogos/%231/pga.db?mode=ro")

    def test_emuladores_windows(self):
        p = win()
        for e in p.emuladores_conhecidos():
            for c in e["comandos"]:
                argv = p.dividir_comando(c)
                self.assertIn("{rom}", argv, c)
                self.assertNotIn('"', argv[0], c)


class TestePlataformaMacOS(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="citadel-mac-"))
        self.home = self.tmp / "Users" / "ana"
        self.home.mkdir(parents=True)
        self.p = PlataformaMacOS(home=self.home)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_dir_dados_e_candidatos(self):
        sup = self.home / "Library" / "Application Support"
        self.assertEqual(self.p.dir_dados(), sup / "Citadel")
        self.assertEqual(self.p.candidatos_steam(), [sup / "Steam"])
        self.assertEqual(self.p.candidatos_heroic(), [sup / "heroic"])
        self.assertEqual(self.p.candidatos_lutris(), [])  # Lutris inativo
        self.assertEqual(self.p.candidatos_gog_galaxy(), [])
        self.assertEqual(self.p.pastas_jogos_candidatas()[0], self.home / "Games")

    def test_lancamento_posix(self):
        pop = Popen()
        with mock.patch.object(plataforma.subprocess, "Popen", pop):
            self.p.executar(self.p.acao_steam("400", None))
            self.p.executar(self.p.acao_heroic("Sugar", "gog", None))
            self.p.executar(self.p.acao_url("https://example.org/"))
            self.p.executar(Acao.argv(["/Applications/Jogo.app/Contents/MacOS/Jogo", "-x"]))
        self.assertEqual([c[0] for c in pop.chamadas], [
            ["/usr/bin/open", "steam://rungameid/400"],
            ["/usr/bin/open", "heroic://launch?appName=Sugar&runner=gog"],
            ["/usr/bin/open", "https://example.org/"],
            ["/Applications/Jogo.app/Contents/MacOS/Jogo", "-x"]])
        for _argv, kw in pop.chamadas:
            self.assertIs(kw["start_new_session"], True)
            self.assertIs(kw["shell"], False)
            self.assertNotIn("creationflags", kw)
        # sintaxe POSIX (shlex), como no Linux
        self.assertEqual(self.p.dividir_comando("'/Applications/A B.app/Contents/MacOS/A' -f {rom}"),
                         ["/Applications/A B.app/Contents/MacOS/A", "-f", "{rom}"])

    @unittest.skipIf(os.name == "nt", "bits de execução POSIX")
    def test_homebrew_fora_do_path(self):
        brew = self.tmp / "homebrew" / "bin"
        brew.mkdir(parents=True)
        for nome in ("magick", "retroarch"):
            (brew / nome).write_text("#!/bin/sh\nexit 0\n")
            (brew / nome).chmod(0o755)
        pop = Popen()
        with mock.patch.object(PlataformaMacOS, "PATH_EXTRA", (str(brew),)), \
                mock.patch.dict(os.environ, {"PATH": str(self.tmp / "vazio")}), \
                mock.patch.object(plataforma.subprocess, "Popen", pop):
            self.assertEqual(self.p.imagemagick(), [str(brew / "magick")])
            self.p.executar(Acao.argv(["retroarch", "-f", "x.sfc"]))
        self.assertEqual(pop.chamadas[0][0], [str(brew / "retroarch"), "-f", "x.sfc"])


class TesteBibliotecaSimulada(unittest.TestCase):
    """bibliotecas.py com as plataformas simuladas sobre um HOME temporário."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="citadel-bib-"))
        self._env = dict(os.environ)
        os.environ["CITADEL_DATA_DIR"] = str(self.tmp / "dados")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        plataforma._instancia = None
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _biblioteca(self, plat):
        from citadel.bibliotecas import Biblioteca
        from citadel.catalogo import Catalogo
        from citadel.config import Config, resolver_dir_dados
        from citadel.dados import Dados
        plataforma._instancia = plat
        cfg = Config(resolver_dir_dados())
        cfg.gravar({"emuladores_predefinidos": False})
        return Biblioteca(cfg, plat, Dados(cfg.dir_dados, plat), Catalogo(cfg))

    @staticmethod
    def _steam(raiz, appid, nome):
        (raiz / "steamapps").mkdir(parents=True, exist_ok=True)
        (raiz / f"steamapps/appmanifest_{appid}.acf").write_text(f'"appid" "{appid}"\n"name" "{nome}"\n')

    @staticmethod
    def _heroic(raiz):
        (raiz / "legendaryConfig/legendary").mkdir(parents=True)
        (raiz / "legendaryConfig/legendary/installed.json").write_text(
            json.dumps({"Sugar": {"app_name": "Sugar", "title": "Jogo Epic"}}))
        (raiz / "gog_store").mkdir(parents=True)
        (raiz / "gog_store/installed.json").write_text(
            json.dumps({"installed": [{"appName": "1207", "title": "Jogo GOG"}]}))

    def test_macos(self):
        home = self.tmp / "ana"
        sup = home / "Library" / "Application Support"
        self._steam(sup / "Steam", "400", "Portal")
        self._heroic(sup / "heroic")
        bib = self._biblioteca(PlataformaMacOS(home=home))
        jogos = {j["id"]: j for j in bib.jogos()}
        self.assertEqual(set(jogos), {"steam:400", "heroic:legendary:Sugar", "heroic:gog:1207"})
        self.assertEqual(jogos["steam:400"]["_acao"].valor, "steam://rungameid/400")
        est = bib.estado()
        self.assertEqual(est["lutris"]["detetado"], [])
        self.assertEqual(est["erros"], {})
        self.assertEqual(bib.cfg.pasta_jogos(), home / "Games")

    def test_windows(self):
        # caminhos reais (Path) do sistema anfitrião; registo falso
        steam = self.tmp / "Steam"
        self._steam(steam, "400", "Portal")
        extra = self.tmp / "Biblioteca D"
        self._steam(extra, "620", "Portal 2")
        # libraryfolders.vdf com barras escapadas, como o Steam escreve em Windows
        (steam / "steamapps/libraryfolders.vdf").write_text(
            '"libraryfolders"\n{\n "1" { "path" "%s" }\n}\n' % str(extra).replace("\\", "\\\\"))
        roaming = self.tmp / "Roaming"
        self._heroic(roaming / "heroic")
        reg = RegistoFalso(
            {("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"): str(steam)},
            {("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\GOG.com\Games"): [
                ("1207", {"gameid": "1207", "gamename": "Jogo GOG (Galaxy)"}),   # duplicado do Heroic
                ("555", {"gameid": "555", "gamename": "Outro GOG", "path": r"C:\GOG\Outro"})]})
        env = {"APPDATA": str(roaming), "LOCALAPPDATA": str(self.tmp / "Local"),
               "ProgramFiles(x86)": str(self.tmp / "PF86"), "ProgramFiles": str(self.tmp / "PF")}
        plat = PlataformaWindows(env=env, home=self.tmp / "ana", registo=reg)
        bib = self._biblioteca(plat)
        jogos = {j["id"]: j for j in bib.jogos()}
        self.assertEqual(set(jogos), {"steam:400", "steam:620", "heroic:legendary:Sugar",
                                      "heroic:gog:1207", "gog:555"})
        self.assertEqual(jogos["gog:555"]["_acao"].valor, "goggalaxy://openGameView/555")
        self.assertEqual(jogos["heroic:legendary:Sugar"]["_acao"].tipo, "uri")
        self.assertEqual(bib.estado()["erros"], {})

    def test_lutris_caminho_com_caracteres_especiais_d6(self):
        # D6: '%', '#', '?' e espaço no caminho do pga.db (antes: 'file:{bd}?mode=ro');
        # '?' não é válido em nomes de ficheiro do Windows
        pasta = self.tmp / ("dados 100%#" + ("" if os.name == "nt" else "?")) / "lutris"
        pasta.mkdir(parents=True)
        bd = pasta / "pga.db"
        con = sqlite3.connect(bd)
        con.execute("CREATE TABLE games (id INTEGER, name TEXT, slug TEXT, runner TEXT, installed INTEGER)")
        con.execute("INSERT INTO games VALUES (1, 'SuperTux', 'supertux', 'linux', 1)")
        con.commit()
        con.close()
        from citadel.bibliotecas import scan_lutris
        plat = PlataformaLinux(home=self.tmp / "ana")
        bib = self._biblioteca(plat)
        bib.cfg.gravar({"lutris": {"ativo": True, "bd": str(bd)}})
        self.assertEqual([j["id"] for j in scan_lutris(bib.cfg, plat)], ["lutris:1"])
        uri = plat.uri_sqlite_leitura(bd)
        self.assertTrue(uri.startswith("file:") and uri.endswith("?mode=ro"))
        self.assertNotIn("#", uri)
        # modo só-leitura efetivo
        con = sqlite3.connect(uri, uri=True)
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("DELETE FROM games")
        con.close()


class TesteExecutavelCongelado(unittest.TestCase):
    """citadel.py dentro do PyInstaller relança-se a si próprio com --servidor."""

    def test_comando_servidor(self):
        spec = importlib.util.spec_from_file_location("citadel_entrada", RAIZ / "citadel.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        d = Path(tempfile.gettempdir()) / "dados"
        self.assertEqual(mod.comando_servidor(d, 9000),
                         [sys.executable, str(RAIZ / "citadel.py"), "--servidor",
                          "--dados", str(d), "--porta", "9000"])
        with mock.patch.object(mod, "CONGELADO", True):
            self.assertEqual(mod.comando_servidor(d),
                             [sys.executable, "--servidor", "--dados", str(d)])

    def test_env_programas_externos(self):
        # Fora do PyInstaller: herda o ambiente tal como está.
        self.assertIsNone(plataforma.env_programas_externos({"A": "1"}, congelado=False))
        base = {"PATH": "/usr/bin", "LD_LIBRARY_PATH": "/tmp/_MEI/_internal",
                "APPIMAGE": "/x/Citadel.AppImage", "APPDIR": "/tmp/.mount_x",
                "ARGV0": "./Citadel.AppImage", "OWD": "/home/u"}
        # Sem LD_LIBRARY_PATH original: a variável desaparece.
        env = plataforma.env_programas_externos(base, congelado=True)
        self.assertEqual(env, {"PATH": "/usr/bin"})
        # Com original: é reposto.
        env = plataforma.env_programas_externos(
            dict(base, LD_LIBRARY_PATH_ORIG="/opt/lib"), congelado=True)
        self.assertEqual(env, {"PATH": "/usr/bin", "LD_LIBRARY_PATH": "/opt/lib"})

    def test_env_sem_imagemagick_embutido(self):
        # AppImage com ImageMagick (usr/lib/magick): o AppRun pôs a pasta no
        # PATH/LD_LIBRARY_PATH/MAGICK_*; os programas externos não a herdam.
        m = "/tmp/.mount_x/usr/lib/magick"
        base = {"PATH": f"{m}/bin:/usr/bin:/bin", "LD_LIBRARY_PATH": "/tmp/_MEI/_internal",
                "LD_LIBRARY_PATH_ORIG": f"{m}/lib", "APPDIR": "/tmp/.mount_x",
                "CITADEL_MAGICK_DIR": m, "MAGICK_CONFIGURE_PATH": f"{m}/etc",
                "MAGICK_CODER_MODULE_PATH": f"{m}/modules/coders", "MAGICK_FILTER_MODULE_PATH": f"{m}/x"}
        env = plataforma.env_programas_externos(base, congelado=True)
        self.assertEqual(env, {"PATH": "/usr/bin:/bin"})
        # o LD_LIBRARY_PATH do utilizador (depois da pasta embutida) sobrevive
        env = plataforma.env_programas_externos(
            dict(base, LD_LIBRARY_PATH_ORIG=f"{m}/lib:/opt/lib", MAGICK_CONFIGURE_PATH="/etc/meu"),
            congelado=True)
        self.assertEqual(env, {"PATH": "/usr/bin:/bin", "LD_LIBRARY_PATH": "/opt/lib",
                               "MAGICK_CONFIGURE_PATH": "/etc/meu"})

    def test_appimage_servidor_no_proprio_processo(self):
        spec = importlib.util.spec_from_file_location("citadel_entrada2", RAIZ / "citadel.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertFalse(mod.EM_APPIMAGE)  # testes não correm congelados
        with mock.patch.object(mod, "EM_APPIMAGE", True), \
                mock.patch.object(mod, "_ping", return_value=False), \
                mock.patch.object(mod, "_servidor_em_primeiro_plano", return_value=0) as srv, \
                mock.patch.object(mod, "comando_servidor") as destacado, \
                tempfile.TemporaryDirectory() as d:
            self.assertEqual(mod.main(["--dados", d, "--porta", "18999", "--sem-browser"]), 0)
        srv.assert_called_once()
        destacado.assert_not_called()


class TesteEstruturaFase2(unittest.TestCase):
    def test_webbrowser_e_winreg_so_na_plataforma(self):
        for f in list((RAIZ / "citadel").glob("*.py")) + [RAIZ / "citadel.py"]:
            if f.name == "plataforma.py":
                continue
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(n, (ast.Import, ast.ImportFrom)):
                    nomes = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""]
                    for nome in nomes:
                        self.assertNotIn(nome.split(".")[0], {"webbrowser", "winreg", "nturl2path"}, f.name)

    def test_empacotamento_presente(self):
        for rel in ("citadel.spec", "construir-windows.bat", "construir-mac.sh",
                    ".github/workflows/build.yml"):
            self.assertTrue((RAIZ / rel).is_file(), rel)
        spec = (RAIZ / "citadel.spec").read_text(encoding="utf-8")
        self.assertIn("'web'", spec)
        self.assertIn("idiomas", spec)


def _porta_livre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class TesteFumoNoSistemaAtual(unittest.TestCase):
    """Arranca o servidor no sistema onde os testes correm (no CI: Linux,
    Windows e macOS) com todos os diretórios de utilizador temporários."""

    def test_servidor_arranca(self):
        tmp = Path(tempfile.mkdtemp(prefix="citadel-fumo-"))
        env = dict(os.environ)
        for var in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
                    "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
            env[var] = str(tmp / var.lower())
            Path(env[var]).mkdir()
        env.pop("CITADEL_DATA_DIR", None)
        porta = _porta_livre()
        log = (tmp / "srv.txt").open("wb")
        proc = subprocess.Popen([sys.executable, "-B", str(RAIZ / "citadel.py"), "--servidor",
                                 "--porta", str(porta)], env=env, stdout=log, stderr=subprocess.STDOUT,
                                cwd=str(tmp))
        try:
            dados = None
            for _ in range(100):
                try:
                    req = urllib.request.Request(f"http://127.0.0.1:{porta}/api/definicoes",
                                                 headers={"Host": f"127.0.0.1:{porta}"})
                    with urllib.request.urlopen(req, timeout=2) as r:
                        dados = json.load(r)
                    break
                except Exception:
                    time.sleep(0.1)
            self.assertIsNotNone(dados, (tmp / "srv.txt").read_text(errors="replace"))
            esperado = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
            self.assertEqual(dados["sistema"]["plataforma"], esperado)
            self.assertEqual(dados["sistema"]["versao"], "0.2.2")
            self.assertTrue(dados["sistema"]["dir_dados"].startswith(str(tmp)), dados["sistema"])
            self.assertEqual(dados["estado"]["erros"], {})
        finally:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
            log.close()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
