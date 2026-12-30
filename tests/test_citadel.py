# SPDX-License-Identifier: GPL-3.0-or-later
"""Testes da Citadel (só biblioteca padrão).

Correr a partir da raiz do projeto:
    python3 -B -m unittest discover -s tests -v

Cada teste usa um HOME temporário vazio — nunca toca nos dados reais.
"""

import ast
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
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from citadel import i18n  # noqa: E402

# Estes testes usam layouts, scripts sh e o instalador de Linux; em Windows e
# macOS (CI) são saltados — ver tests/test_plataformas.py.
LINUX = sys.platform.startswith("linux")
SO_LINUX = unittest.skipUnless(LINUX, "específico de Linux")

JPEG_MINIMO = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64 + b"\xff\xd9"


STREAMING = [
    ("luna", "https://luna.amazon.com", "disponivel"),
    ("geforce-now", "https://play.geforcenow.com", "disponivel"),
    ("xbox-cloud", "https://www.xbox.com/play", "disponivel"),
]


def porta_livre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def exe(caminho, corpo="#!/bin/sh\nexit 0\n"):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(corpo)
    caminho.chmod(0o755)
    return caminho


class AmbienteLimpo:
    """HOME temporário vazio + PATH controlado."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="citadel-teste-"))
        self.home = self.tmp / "home"
        self.bin = self.tmp / "bin"
        self.home.mkdir()
        self.bin.mkdir()

    def env(self):
        return {"HOME": str(self.home), "PATH": str(self.bin), "LANG": "C.UTF-8"}

    def limpar(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class Servidor:
    def __init__(self, amb, porta=None):
        self.amb = amb
        self.porta = porta or porta_livre()
        self.log = amb.tmp / "servidor.log"
        self._fh = self.log.open("wb")
        self.proc = subprocess.Popen(
            [sys.executable, "-B", str(RAIZ / "citadel.py"), "--servidor", "--porta", str(self.porta)],
            env=amb.env(), stdout=self._fh, stderr=subprocess.STDOUT, cwd=str(amb.tmp))
        for _ in range(60):
            try:
                if self.get("/api/ping")[1].get("app") == "citadel":
                    return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("servidor não arrancou: " + self.log.read_text())

    def pedido(self, metodo, rota, corpo=None, cabecalhos=None, bruto=False):
        h = {"Host": f"127.0.0.1:{self.porta}"}
        dados = None
        if corpo is not None:
            dados = json.dumps(corpo).encode()
            h["Content-Type"] = "application/json"
        h.update(cabecalhos or {})
        req = urllib.request.Request(f"http://127.0.0.1:{self.porta}{rota}", data=dados,
                                     method=metodo, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                b = r.read()
                return r.status, (b if bruto else json.loads(b)), r.headers
        except urllib.error.HTTPError as e:
            b = e.read()
            e.close()
            return e.code, (b if bruto else json.loads(b)), e.headers

    def get(self, rota, **kw):
        s, d, _ = self.pedido("GET", rota, **kw)
        return s, d

    def post(self, rota, corpo, **kw):
        s, d, _ = self.pedido("POST", rota, corpo, **kw)
        return s, d

    def parar(self):
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self._fh.close()


# ---------------------------------------------------------------------------

@SO_LINUX
class TesteArranqueLimpo(unittest.TestCase):
    """A app arranca num HOME vazio, a UI carrega e as Definições gravam
    no diretório de dados novo."""

    def setUp(self):
        self.amb = AmbienteLimpo()
        self.srv = Servidor(self.amb)
        self.dados = self.amb.home / ".local" / "share" / "citadel"

    def tearDown(self):
        self.srv.parar()
        self.amb.limpar()

    def test_ui_e_api(self):
        for rota, tipo in (("/", "text/html"), ("/app.js", "text/javascript"),
                           ("/estilo.css", "text/css"), ("/citadel.svg", "image/svg+xml")):
            s, corpo, h = self.srv.pedido("GET", rota, bruto=True)
            self.assertEqual(s, 200, rota)
            self.assertTrue(h["Content-Type"].startswith(tipo), rota)
            self.assertGreater(len(corpo), 100)
        s, d = self.srv.get("/api/games")
        self.assertEqual((s, d["ok"], d["count"]), (200, True, 0))
        # sem ImageMagick no PATH: avisa, mas funciona
        self.assertTrue(any("ImageMagick" in a for a in d["avisos"]))
        s, d = self.srv.get("/api/definicoes")
        self.assertEqual(s, 200)
        self.assertEqual(d["sistema"]["dir_dados"], str(self.dados))
        self.assertIsNone(d["sistema"]["imagemagick"])
        # streaming ligado: mapa fixo, todos disponíveis, cada um com arte servida localmente
        self.assertEqual([(x["id"], x["url"], x["estado"]) for x in d["streaming"]], STREAMING)
        for x in d["streaming"]:
            s, corpo, h = self.srv.pedido("GET", x["arte"], bruto=True)
            self.assertEqual((s, h["Content-Type"]), (200, "image/png"), x["arte"])
            self.assertTrue(corpo.startswith(b"\x89PNG"), x["arte"])
        log = self.srv.log.read_text()
        self.assertNotIn("Traceback", log)

    def test_definicoes_gravam_no_dir_dados(self):
        s, d = self.srv.get("/api/definicoes")
        novos = d["definicoes"]
        novos.update({"idioma": "en", "porta": 18888, "pasta_jogos": "~/MeusJogos",
                      "steam": {"ativo": False, "pastas_extra": ["~/SteamExtra"]}})
        s, d = self.srv.post("/api/definicoes", {"definicoes": novos})
        self.assertEqual(s, 200, d)
        self.assertTrue(d["reiniciar"])
        f = self.dados / "config.json"
        self.assertTrue(f.is_file())
        gravado = json.loads(f.read_text())
        self.assertEqual(gravado["idioma"], "en")
        self.assertEqual(gravado["porta"], 18888)
        self.assertEqual(gravado["steam"], {"ativo": False, "pastas_extra": ["~/SteamExtra"]})
        # o idioma passa a EN na API
        s, d = self.srv.get("/api/i18n")
        self.assertEqual(d["idioma"], "en")
        s, d = self.srv.post("/api/launch", {"id": "nao-existe"})
        self.assertEqual((s, d["error"]), (404, "game not found"))
        # valores inválidos são recusados com mensagem traduzida
        s, d = self.srv.post("/api/definicoes", {"definicoes": {"porta": 80}})
        self.assertEqual(s, 400)
        self.assertIn("1024", d["error"])
        s, d = self.srv.post("/api/definicoes", {"definicoes": {"catalogo_url": "http://x"}})
        self.assertEqual(s, 400)
        # chaves desconhecidas (ex.: credenciais) nunca são gravadas
        self.srv.post("/api/definicoes", {"definicoes": {"password": "x", "token": "y"}})
        self.assertNotIn("password", (self.dados / "config.json").read_text())
        self.assertNotIn("token", (self.dados / "config.json").read_text())
        # nada foi escrito na pasta do programa
        self.assertFalse((RAIZ / "data").exists())
        self.assertFalse((RAIZ / "config.json").exists())

    def test_manual_favoritos_recentes(self):
        marca = self.amb.tmp / "lancado"
        exe(self.amb.bin / "meujogo", f"#!/bin/sh\n'{shutil.which('touch')}' '{marca}'\n")
        s, d = self.srv.post("/api/manual", {"tipo": "comando", "title": "Meu Jogo",
                                             "valor": f"{self.amb.bin}/meujogo --x"})
        self.assertEqual(s, 200, d)
        eid = d["entry"]["id"]
        s, d = self.srv.post("/api/manual", {"tipo": "web", "title": "Página", "valor": "javascript:alert(1)"})
        self.assertEqual(s, 400)
        s, d = self.srv.post("/api/manual", {"tipo": "web", "title": "Página", "valor": "https://example.org/"})
        self.assertEqual(s, 200)
        s, d = self.srv.get("/api/games")
        self.assertEqual(d["count"], 2)
        s, d = self.srv.post("/api/launch", {"id": eid})
        self.assertTrue(d["ok"], d)
        for _ in range(30):
            if marca.exists():
                break
            time.sleep(0.1)
        self.assertTrue(marca.exists(), "o comando manual não foi executado")
        s, d = self.srv.post("/api/favorito", {"id": eid, "ativo": True})
        self.assertEqual(d["favoritos"], [eid])
        s, d = self.srv.get("/api/games")
        self.assertEqual(d["recentes"], [eid])
        self.assertTrue(next(g for g in d["games"] if g["id"] == eid)["favorito"])
        for nome in ("manual.json", "recentes.json", "favoritos.json"):
            self.assertTrue((self.dados / nome).is_file(), nome)
        # programa inexistente: erro traduzido, sem rebentar
        self.srv.post("/api/manual", {"tipo": "comando", "title": "Fantasma", "valor": "nao-existe-xyz"})
        s, d = self.srv.post("/api/launch", {"id": "manual:fantasma"})
        self.assertFalse(d["ok"])
        self.assertIn("nao-existe-xyz", d["error"])
        s, d = self.srv.post("/api/manual/remover", {"id": eid})
        self.assertTrue(d["ok"])
        s, d = self.srv.get("/api/games")
        self.assertNotIn(eid, [g["id"] for g in d["games"]])

    def test_protecoes(self):
        s, d = self.srv.get("/api/games", cabecalhos={"Host": "evil.example:80"})
        self.assertEqual(s, 403)
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.srv.porta}/api/manual", method="POST",
            data=b"title=x&command=y",
            headers={"Host": f"127.0.0.1:{self.srv.porta}",
                     "Content-Type": "application/x-www-form-urlencoded"})
        with self.assertRaises(urllib.error.HTTPError) as c:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(c.exception.code, 415)
        c.exception.close()
        s, d = self.srv.post("/api/manual", {"tipo": "comando", "title": "x", "valor": "y"},
                             cabecalhos={"Origin": "https://evil.example"})
        self.assertEqual(s, 403)
        s, corpo, h = self.srv.pedido("GET", "/", bruto=True)
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])
        s, d = self.srv.get("/../citadel/config.py")
        self.assertEqual(s, 404)


@SO_LINUX
class TesteStreaming(unittest.TestCase):
    """Serviços de streaming: whitelist fixa, abertos com o abridor de URIs."""

    def setUp(self):
        from unittest import mock
        from http.server import ThreadingHTTPServer
        from citadel import servidor
        self.mock = mock
        self.tmp = Path(tempfile.mkdtemp(prefix="citadel-streaming-"))
        self.app = servidor.App(self.tmp / "dados", porta=porta_livre())
        self.app.log = lambda msg: None  # sem ruído do servidor na saída dos testes
        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.app.porta), servidor.criar_handler(self.app))
        self.httpd.daemon_threads = True
        import threading
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def lancar(self, corpo):
        porta = self.app.porta
        req = urllib.request.Request(
            f"http://127.0.0.1:{porta}/api/launch", data=json.dumps(corpo).encode(), method="POST",
            headers={"Host": f"127.0.0.1:{porta}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_payload_streaming(self):
        porta = self.app.porta
        req = urllib.request.Request(f"http://127.0.0.1:{porta}/api/definicoes",
                                     headers={"Host": f"127.0.0.1:{porta}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.loads(r.read())
        self.assertEqual([(x["id"], x["url"], x["estado"]) for x in d["streaming"]], STREAMING)
        self.assertEqual([x["nome"] for x in d["streaming"]],
                         ["Amazon Luna", "GeForce NOW", "Xbox Cloud Gaming"])

    def test_lancar_servico_abre_url_exata(self):
        from citadel.plataforma import Acao
        with self.mock.patch.object(self.app.plat, "executar") as executar:
            for sid, url, _ in STREAMING:
                s, d = self.lancar({"tipo": "streaming", "id": sid})
                self.assertEqual((s, d["ok"]), (200, True), d)
                acao = executar.call_args.args[0]
                self.assertIsInstance(acao, Acao)
                self.assertEqual((acao.tipo, acao.valor), ("uri", url))
            self.assertEqual(executar.call_count, 3)
        # streaming não entra nos recentes
        self.assertEqual(self.app.dados.recentes(), [])

    @SO_LINUX
    def test_lancar_servico_chama_xdg_open(self):
        # até ao argv: _argv_uri -> [xdg-open, URL], sem shell
        from citadel import plataforma
        with self.mock.patch.object(self.app.plat, "encontrar_programa",
                                    side_effect=lambda n: "/usr/bin/xdg-open" if n == "xdg-open" else None), \
                self.mock.patch.object(plataforma.subprocess, "Popen") as popen:
            for sid, url, _ in STREAMING:
                s, d = self.lancar({"tipo": "streaming", "id": sid})
                self.assertEqual(s, 200, d)
                self.assertEqual(popen.call_args.args[0], ["/usr/bin/xdg-open", url])
                self.assertFalse(popen.call_args.kwargs["shell"])

    def test_id_desconhecido_falha(self):
        with self.mock.patch.object(self.app.plat, "executar") as executar:
            for corpo in ({"tipo": "streaming", "id": "inventado"},
                          {"tipo": "streaming", "id": "https://evil.example/"},
                          {"tipo": "streaming", "id": ["luna"]},
                          {"tipo": "streaming", "id": "LUNA"}):
                s, d = self.lancar(corpo)
                self.assertEqual((s, d["ok"]), (404, False), corpo)
            s, d = self.lancar({"tipo": "streaming"})
            self.assertEqual(s, 400)
            executar.assert_not_called()
        # um campo "url" no pedido é ignorado: abre sempre a URL do mapa
        with self.mock.patch.object(self.app.plat, "executar") as executar:
            s, d = self.lancar({"tipo": "streaming", "id": "luna", "url": "https://evil.example/"})
            self.assertEqual(s, 200)
            self.assertEqual(executar.call_args.args[0].valor, "https://luna.amazon.com")

    @SO_LINUX
    def test_ponta_a_ponta_com_xdg_open_falso(self):
        # servidor real (processo à parte) + xdg-open falso no PATH que regista os argumentos
        amb = AmbienteLimpo()
        registo = amb.tmp / "xdg-open.args"
        exe(amb.bin / "xdg-open", f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{registo}"\n')
        srv = Servidor(amb)
        try:
            for sid, _, _ in STREAMING:
                s, d = srv.post("/api/launch", {"tipo": "streaming", "id": sid})
                self.assertEqual((s, d["ok"]), (200, True), d)
            s, d = srv.post("/api/launch", {"tipo": "streaming", "id": "inventado"})
            self.assertEqual(s, 404)
            for _ in range(50):
                if registo.is_file() and len(registo.read_text().splitlines()) >= 3:
                    break
                time.sleep(0.1)
            time.sleep(0.2)
            self.assertEqual(registo.read_text().splitlines(), [u for _, u, _ in STREAMING])
        finally:
            srv.parar()
            amb.limpar()


class TesteDetecao(unittest.TestCase):
    """Deteção de Steam/Heroic Flatpak, Lutris nativo e emuladores."""

    def setUp(self):
        self.amb = AmbienteLimpo()
        self._env = dict(os.environ)
        for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "CITADEL_DATA_DIR"):
            os.environ.pop(k, None)
        os.environ.update(self.amb.env())
        h = self.amb.home
        # Steam (Flatpak) + biblioteca extra via libraryfolders.vdf
        steam = h / ".var/app/com.valvesoftware.Steam/.local/share/Steam"
        (steam / "steamapps").mkdir(parents=True)
        (steam / "steamapps/appmanifest_400.acf").write_text('"AppState"\n{\n "appid" "400"\n "name" "Portal"\n}\n')
        (steam / "steamapps/appmanifest_228980.acf").write_text('"appid" "228980"\n"name" "Steamworks Common Redistributables"\n')
        extra = h / "Biblioteca2"
        (extra / "steamapps").mkdir(parents=True)
        (extra / "steamapps/appmanifest_620.acf").write_text('"appid" "620"\n"name" "Portal 2"\n')
        (steam / "steamapps/libraryfolders.vdf").write_text(
            f'"libraryfolders"\n{{\n "0" {{ "path" "{steam}" }}\n "1" {{ "path" "{extra}" }}\n}}\n')
        (steam / "appcache/librarycache/400").mkdir(parents=True)
        (steam / "appcache/librarycache/400/header.jpg").write_bytes(JPEG_MINIMO)
        (h / ".local/share/flatpak/app/com.valvesoftware.Steam").mkdir(parents=True)
        exe(self.amb.bin / "flatpak")
        # Heroic (Flatpak)
        her = h / ".var/app/com.heroicgameslauncher.hgl/config/heroic"
        (her / "legendaryConfig/legendary").mkdir(parents=True)
        (her / "legendaryConfig/legendary/installed.json").write_text(
            json.dumps({"Sugar": {"app_name": "Sugar", "title": "Jogo Epic"}}))
        (her / "gog_store").mkdir(parents=True)
        (her / "gog_store/installed.json").write_text(
            json.dumps({"installed": [{"appName": "1207", "install_path": "/x/pasta-gog"}]}))
        (her / "store_cache").mkdir(parents=True)
        (her / "store_cache/gog_library.json").write_text(
            json.dumps({"games": [{"app_name": "1207", "title": "Jogo GOG"}]}))
        (her / "nile_config/nile").mkdir(parents=True)
        (her / "nile_config/nile/installed.json").write_text(
            json.dumps([{"id": "amzn1.x", "path": "/x/Jogo Amazon"}]))
        # Lutris (nativo)
        lut = h / ".local/share/lutris"
        lut.mkdir(parents=True)
        con = sqlite3.connect(lut / "pga.db")
        con.execute("CREATE TABLE games (id INTEGER, name TEXT, slug TEXT, runner TEXT, installed INTEGER)")
        con.executemany("INSERT INTO games VALUES (?,?,?,?,?)", [
            (1, "Overwatch", "overwatch-battlenet", "wine", 1),
            (2, "SuperTux", "supertux", "linux", 1),
            (3, "Removido", "removido", "wine", 0)])
        con.commit()
        con.close()
        # Emuladores: só o RetroArch existe
        exe(self.amb.bin / "retroarch")
        exe(self.amb.bin / "meuemu")
        (h / "Games/Retro").mkdir(parents=True)
        (h / "Games/Retro/Um_Jogo.sfc").write_bytes(b"x")
        (h / "Games/Retro/leia-me.txt").write_text("x")
        (h / "roms").mkdir()
        (h / "roms/a.bin").write_bytes(b"x")

        from citadel import plataforma
        plataforma._instancia = None
        from citadel.bibliotecas import Biblioteca
        from citadel.catalogo import Catalogo
        from citadel.config import Config, resolver_dir_dados
        from citadel.dados import Dados
        self.plat = plataforma.obter_plataforma()
        self.cfg = Config(resolver_dir_dados())
        self.cfg.gravar({"emuladores": [
            {"name": "Fantasma", "platform": "X", "command": "nao-existe {rom}"},
            {"name": "Meu", "platform": "Teste", "command": "meuemu --rom {rom}",
             "rom_dir": "~/roms", "extensions": "bin"}]})
        self.bib = Biblioteca(self.cfg, self.plat, Dados(self.cfg.dir_dados, self.plat), Catalogo(self.cfg))

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        from citadel import plataforma
        plataforma._instancia = None
        self.amb.limpar()

    def test_biblioteca(self):
        jogos = {j["id"]: j for j in self.bib.jogos()}
        self.assertEqual(set(jogos), {
            "steam:400", "steam:620", "heroic:legendary:Sugar", "heroic:gog:1207",
            "heroic:nile:amzn1.x", "lutris:1", "lutris:2", "emu:Retro:Um_Jogo.sfc", "emu:Teste:a.bin"})
        self.assertEqual(jogos["steam:400"]["_acao"].valor,
                         ["flatpak", "run", "com.valvesoftware.Steam", "-applaunch", "400"])
        self.assertEqual(jogos["heroic:gog:1207"]["title"], "Jogo GOG")
        self.assertEqual(jogos["heroic:nile:amzn1.x"]["title"], "Jogo Amazon")
        self.assertEqual(jogos["heroic:legendary:Sugar"]["_acao"].valor,
                         "heroic://launch?appName=Sugar&runner=legendary")
        self.assertEqual(jogos["lutris:1"]["platform"], "Battle.net")
        self.assertEqual(jogos["lutris:2"]["_acao"].tipo, "uri")  # sem binário lutris
        self.assertEqual(jogos["emu:Retro:Um_Jogo.sfc"]["_acao"].valor[0], "retroarch")
        self.assertEqual(jogos["emu:Teste:a.bin"]["_acao"].valor,
                         ["meuemu", "--rom", str(self.amb.home / "roms/a.bin")])
        est = self.bib.estado()
        nomes = [e["name"] for e in est["emuladores"]["detetado"]]
        self.assertEqual(nomes, ["RetroArch", "Meu"])  # Dolphin, PCSX2… e Fantasma não existem
        self.assertEqual(est["pasta_jogos"]["efetiva"], str(self.amb.home / "Games"))
        self.assertEqual(est["erros"], {})

    def test_desativar_fontes(self):
        self.cfg.gravar({"steam": {"ativo": False}, "heroic": {"ativo": False},
                         "lutris": {"ativo": False}, "emuladores_predefinidos": False})
        self.bib.invalidar()
        self.assertEqual([j["id"] for j in self.bib.jogos()], ["emu:Teste:a.bin"])

    def test_arte_local_sem_imagemagick(self):
        from citadel.arte import Arte
        arte = Arte(self.cfg.dir_cache, self.plat)
        self.assertTrue(arte.limitada)
        j = self.bib.procurar("steam:400")
        caminho, mime = arte.obter(j["_capas"])
        self.assertEqual(mime, "image/jpeg")
        self.assertTrue(str(caminho).startswith(str(self.cfg.dir_dados / "cache" / "arte")))


    def test_comando_cardinal_e_vazio(self):
        # D5: '#' não é comentário — o comando não pode virar argv vazio
        self.assertEqual(self.plat.dividir_comando("#jogo --x"), ["#jogo", "--x"])
        self.assertEqual(self.plat.dividir_comando("wine a # b"), ["wine", "a", "#", "b"])
        from citadel.config import ErroConfig
        from citadel.dados import Dados
        dados = Dados(self.cfg.dir_dados, self.plat)
        with self.assertRaises(ErroConfig) as ctx:
            dados.adicionar_manual("X", "comando", '""', "")
        self.assertEqual(ctx.exception.chave, "erro_comando_vazio")
        self.assertIn("command", i18n.textos("en")["erro_comando_vazio"])

    def test_biblioteca_usa_cache(self):
        # /api/games usa a cache TTL da Biblioteca: pedidos repetidos dentro
        # do TTL não voltam a varrer o disco
        from unittest import mock
        with mock.patch.object(self.bib, "_construir", wraps=self.bib._construir) as m:
            self.bib.invalidar()
            self.bib.jogos()
            self.bib.jogos()
            self.assertEqual(m.call_count, 1)


class TesteEmuladoresColisao(unittest.TestCase):
    """ROMs com o mesmo nome de ficheiro em subpastas diferentes não se
    podem engolir uma à outra: ids únicos e estáveis, e a primeira fica
    com o id simples de sempre (favoritos/recentes antigos)."""

    def setUp(self):
        self.amb = AmbienteLimpo()
        self._env = dict(os.environ)
        for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "CITADEL_DATA_DIR"):
            os.environ.pop(k, None)
        os.environ.update(self.amb.env())
        # Em Windows, um ficheiro sem extensão não é um programa executável
        # (resolução por PATHEXT): o emulador falso tem de se chamar
        # meuemu.exe, como um emulador real. O comando configurado continua
        # a ser o nome simples "meuemu", resolvido pelo PATHEXT.
        exe(self.amb.bin / ("meuemu.exe" if sys.platform == "win32" else "meuemu"))
        roms = self.amb.home / "roms"
        (roms / "JogoA").mkdir(parents=True)
        (roms / "JogoB").mkdir(parents=True)
        (roms / "JogoA" / "game.iso").write_bytes(b"a")
        (roms / "JogoB" / "game.iso").write_bytes(b"b")
        (roms / "solo.iso").write_bytes(b"c")
        from citadel import plataforma
        plataforma._instancia = None
        self.plat = plataforma.obter_plataforma()
        self.cfg = {"emuladores_predefinidos": False, "emuladores": [
            {"name": "Meu", "platform": "Teste", "command": "meuemu {rom}",
             "rom_dir": str(roms), "extensions": ["iso"]}]}

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        from citadel import plataforma
        plataforma._instancia = None
        self.amb.limpar()

    def test_roms_mesmo_nome_coexistem(self):
        from citadel.bibliotecas import scan_emuladores
        jogos = scan_emuladores(self.cfg, self.plat, self.amb.home)
        self.assertEqual(len(jogos), 3)
        ids = [j["id"] for j in jogos]
        self.assertEqual(len(set(ids)), 3)
        # sem colisão, o id é o de sempre
        self.assertIn("emu:Teste:solo.iso", ids)
        # na colisão, a primeira (ordem de leitura ordenada: JogoA) fica
        # com o id simples; a segunda ganha sufixo estável
        por_id = {j["id"]: j for j in jogos}
        roms = self.amb.home / "roms"
        self.assertEqual(por_id["emu:Teste:game.iso"]["_acao"].valor,
                         ["meuemu", str(roms / "JogoA" / "game.iso")])
        extra = [j for j in jogos if j["id"].startswith("emu:Teste:game.iso#")]
        self.assertEqual(len(extra), 1)
        self.assertEqual(extra[0]["_acao"].valor,
                         ["meuemu", str(roms / "JogoB" / "game.iso")])
        # determinismo: uma segunda leitura produz exactamente os mesmos ids
        jogos2 = scan_emuladores(self.cfg, self.plat, self.amb.home)
        self.assertEqual([j["id"] for j in jogos2], ids)


class TesteValidarExtensoes(unittest.TestCase):
    """`extensions` com tipo errado dá ErroConfig — não TypeError, nem é
    aceite em silêncio."""

    def _validar(self, exts):
        from citadel.config import validar
        return validar({"emuladores": [{"name": "X", "platform": "P",
                                        "command": "emu {rom}",
                                        "extensions": exts}]})

    def test_extensions_numero(self):
        from citadel.config import ErroConfig
        with self.assertRaises(ErroConfig):
            self._validar(5)

    def test_extensions_dicionario(self):
        from citadel.config import ErroConfig
        with self.assertRaises(ErroConfig):
            self._validar({"iso": True})

    def test_extensions_elemento_nao_texto(self):
        from citadel.config import ErroConfig
        with self.assertRaises(ErroConfig):
            self._validar(["iso", 5])

    def test_extensions_validas(self):
        r = self._validar(["ISO", ".bin", " "])
        self.assertEqual(r["emuladores"][0]["extensions"], ["iso", "bin"])
        r = self._validar("iso, bin")
        self.assertEqual(r["emuladores"][0]["extensions"], ["iso", "bin"])

    def test_erro_tipo_com_campo_nao_rebenta(self):
        # regressão da causa-raiz: ErroConfig(..., chave=<campo>) rebentava
        # em TypeError por colisão com o parâmetro do construtor
        from citadel.config import ErroConfig, validar
        with self.assertRaises(ErroConfig) as ctx:
            validar({"steam": "não é um dict"})
        self.assertEqual(ctx.exception.chave, "erro_config_tipo")
        self.assertEqual(ctx.exception.kw.get("chave"), "steam")


class TesteCatalogoCache(unittest.TestCase):
    """Catalogo.atualizar() cumpre o "nunca lança", mesmo com a cache
    corrompida por edição manual."""

    URL = "https://127.0.0.1:1/catalogo.json"  # porta fechada: falha depressa

    def _catalogo(self, pasta, cache):
        from citadel.catalogo import Catalogo

        class Cfg:
            dir_cache = pasta

            def __getitem__(self, chave):
                return {"catalogo_url": TesteCatalogoCache.URL}[chave]

        cat = Catalogo(Cfg())
        if cache is not None:
            (pasta / "catalogo.json").write_text(json.dumps(cache), encoding="utf-8")
        return cat

    def test_obtido_em_corrompido_nao_lanca(self):
        with tempfile.TemporaryDirectory() as td:
            cat = self._catalogo(Path(td), {"url": self.URL, "obtido_em": "ontem",
                                            "tiles": []})
            self.assertEqual(cat.atualizar(), 0)
            self.assertIsNotNone(cat.ultimo_erro)

    def test_cache_fresca_nao_descarrega(self):
        with tempfile.TemporaryDirectory() as td:
            cat = self._catalogo(Path(td), {"url": self.URL, "obtido_em": time.time(),
                                            "tiles": [{"title": "A",
                                                       "url": "https://a.example"}]})
            self.assertEqual(cat.atualizar(), 1)


@SO_LINUX
@unittest.skipUnless(shutil.which("sh") and shutil.which("install"), "sem sh/install")
class TesteInstalador(unittest.TestCase):
    """instalar.sh / desinstalar.sh num HOME temporário vazio (D1–D4)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="citadel-inst-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env = {"HOME": str(self.home), "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                    "LANG": "C.UTF-8"}
        self.apps = self.home / ".local/share/applications"
        self.desk = self.apps / "citadel.desktop"
        self.lanc = self.home / ".local/bin/citadel"
        self.omissao = self.home / ".local/share/citadel-app"
        self.perso = self.tmp / "pasta com espaços" / "cit$ad"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sh(self, script, prefixo=None):
        env = dict(self.env)
        if prefixo:
            env["CITADEL_PREFIX"] = str(prefixo)
        r = subprocess.run(["sh", str(script)], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def linha(self, chave):
        for l in self.desk.read_text(encoding="utf-8").splitlines():
            if l.startswith(chave + "="):
                return l[len(chave) + 1:]
        self.fail(chave)

    def test_ciclo_duas_instalacoes(self):
        # personalizada (com espaço e '$' no caminho)
        self.sh(RAIZ / "instalar.sh", self.perso)
        self.assertTrue((self.perso / "requirements.txt").is_file())  # D1
        # D4: Icon é texto puro (sem aspas literais); Exec com o caminho citado
        self.assertEqual(self.linha("Icon"), str(self.perso / "web/citadel.svg"))
        self.assertIn(' "' + str(self.perso).replace("$", "\\\\$") + '/citadel.py"', self.linha("Exec"))
        # D3: órfão de uma versão anterior sai; ficheiro alheio fica
        man = self.perso / ".citadel-manifesto"
        man.write_text(man.read_text() + "sync_tiles.py\n../fora\n")
        (self.perso / "sync_tiles.py").write_text("velho")
        (self.perso / "nota-do-utilizador.txt").write_text("meu")
        (self.tmp / "pasta com espaços" / "fora").write_text("intocável")
        self.sh(RAIZ / "instalar.sh", self.perso)
        self.assertFalse((self.perso / "sync_tiles.py").exists())
        self.assertTrue((self.perso / "nota-do-utilizador.txt").exists())
        self.assertTrue((self.tmp / "pasta com espaços" / "fora").exists())
        self.assertTrue((self.perso / "citadel.py").is_file())
        # por omissão (passa a ser a dona do menu e do comando)
        self.sh(RAIZ / "instalar.sh")
        self.assertIn('/citadel-app/citadel.py"', self.linha("Exec"))
        # D2: desinstalar a personalizada não toca no menu/comando da outra
        self.sh(self.perso / "desinstalar.sh", self.perso)
        self.assertFalse(self.perso.exists())
        self.assertTrue(self.desk.is_file())
        self.assertTrue(self.lanc.is_file())
        # desinstalar a por omissão remove os dela
        self.sh(self.omissao / "desinstalar.sh")
        self.assertFalse(self.omissao.exists())
        self.assertFalse(self.desk.exists())
        self.assertFalse(self.lanc.exists())


class TesteEstrutura(unittest.TestCase):
    def test_i18n_paridade_e_chaves_usadas(self):
        pt, en = i18n.textos("pt-PT"), i18n.textos("en")
        self.assertEqual(set(pt), set(en))
        usadas = set()
        import re
        textos_web = [f for f in (RAIZ / "web").glob("*") if f.suffix != ".png"]  # arte é binária
        for f in textos_web + list((RAIZ / "citadel").glob("*.py")) + [RAIZ / "citadel.py"]:
            txt = f.read_text(encoding="utf-8")
            usadas |= set(re.findall(r'data-i18n(?:-ph|-aria|-title)?="([a-z_]+)"', txt))
            usadas |= set(re.findall(r'\bt\("([a-z_]+)"', txt))
            for par in re.findall(r't\([\w.]+ \? "([a-z_]+)" : "([a-z_]+)"\)', txt):
                usadas |= set(par)
            usadas |= set(re.findall(r'(?:_erro\(\d+, |ErroConfig\(|app\.t\(|self\.t\()"([a-z_]+)"', txt))
        em_falta = sorted(k for k in usadas if k not in pt)
        self.assertEqual(em_falta, [])

    def test_posix_so_na_camada_de_plataforma(self):
        proibidos_mod = {"subprocess", "shlex", "shutil", "winreg", "msvcrt"}
        proibidos_attr = {("shutil", "which"), ("os", "startfile"), ("os", "getuid"),
                          ("os", "setsid"), ("os", "fork"), ("os", "system"), ("os", "popen")}
        for f in list((RAIZ / "citadel").glob("*.py")) + [RAIZ / "citadel.py"]:
            if f.name == "plataforma.py":
                continue
            arvore = ast.parse(f.read_text(encoding="utf-8"))
            for n in ast.walk(arvore):
                if isinstance(n, ast.Import):
                    for a in n.names:
                        self.assertNotIn(a.name.split(".")[0], proibidos_mod, f.name)
                elif isinstance(n, ast.ImportFrom):
                    raiz_mod = (n.module or "").split(".")[0]
                    self.assertNotIn(raiz_mod, proibidos_mod, f.name)
                    for a in n.names:  # ex.: from os import system
                        self.assertNotIn((raiz_mod, a.name), proibidos_attr, f.name)
                elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
                    self.assertNotIn((n.value.id, n.attr), proibidos_attr, f.name)
                elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                    self.assertNotIn("xdg-open", n.value, f.name)
                    self.assertNotIn("/.local/", n.value, f.name)
                    self.assertNotIn("/.config/", n.value, f.name)

    def test_arvore_limpa(self):
        maus = []
        for p in RAIZ.rglob("*"):
            nome = p.name
            if (nome == "__pycache__" or nome.endswith((".pyc", ".bak", ".tmp", ".log", ".db"))
                    or ".bak-" in nome or nome in ("data", "config.json", "recentes.json",
                                                   "favoritos.json", "manual.json")):
                maus.append(str(p.relative_to(RAIZ)))
        self.assertEqual(maus, [])

    def test_catalogo_normaliza(self):
        from citadel.catalogo import normalizar
        r = normalizar({"tiles": [
            {"title": "A", "url": "https://a.example/x", "platform": "P", "cover": "http://inseguro"},
            {"title": "B", "url": "javascript:alert(1)"}, {"title": "", "url": "https://c"},
            {"title": "A2", "url": "https://a.example/x"}]})
        self.assertEqual(r, [{"title": "A", "url": "https://a.example/x", "platform": "P", "cover": None}])


@SO_LINUX
@unittest.skipUnless(shutil.which("magick") or shutil.which("convert"), "sem ImageMagick")
class TesteArteComImageMagick(unittest.TestCase):
    """Com ImageMagick, a capa é reduzida e convertida para WebP na cache."""

    def test_conversao_webp(self):
        from citadel.arte import Arte
        from citadel.plataforma import PlataformaLinux
        amb = AmbienteLimpo()
        try:
            plat = PlataformaLinux()
            magick = plat.imagemagick()
            origem = amb.tmp / "capa.png"
            self.assertEqual(plat.executar_e_esperar(magick + ["-size", "920x430", "xc:#204060", str(origem)]), 0)
            arte = Arte(amb.tmp / "cache", plat)
            self.assertFalse(arte.limitada)
            caminho, mime = arte.obter([origem])
            self.assertEqual(mime, "image/webp")
            self.assertEqual(caminho.read_bytes()[8:12], b"WEBP")
        finally:
            amb.limpar()


@SO_LINUX
@unittest.skipUnless(shutil.which("chromium") or shutil.which("google-chrome"), "sem Chromium")
class TesteUINoBrowser(unittest.TestCase):
    """Carrega a UI num Chromium headless (perfil temporário) e verifica que
    o JavaScript correu sem erros e traduziu a página."""

    def test_ui_sem_erros(self):
        amb = AmbienteLimpo()
        srv = Servidor(amb)
        try:
            for idioma, esperado in (("pt-PT", "Biblioteca de jogos"), ("en", "Game library")):
                if idioma == "en":
                    srv.post("/api/definicoes", {"definicoes": {"idioma": "en"}})
                browser = shutil.which("chromium") or shutil.which("google-chrome")
                r = subprocess.run(
                    [browser, "--headless=new", "--disable-gpu", "--no-sandbox",
                     "--disable-dev-shm-usage", "--no-first-run",
                     "--no-default-browser-check", f"--user-data-dir={amb.tmp / 'chromium'}",
                     "--enable-logging=stderr", "--v=0", "--virtual-time-budget=4000",
                     "--dump-dom", f"http://127.0.0.1:{srv.porta}/"],
                    capture_output=True, text=True, timeout=60,
                    env={"HOME": str(amb.home), "PATH": os.environ.get("PATH", "")})
                dom = r.stdout
                self.assertIn(esperado, dom,
                              f"{idioma} — texto ausente no DOM; stderr do browser: {r.stderr[-400:]}")
                self.assertRegex(dom, r'id="contagem"[^>]*>0 (de|of) 0', idioma)
                self.assertIn('class="chip activo"', dom)
                if idioma == "en":
                    # ligação direta às Definições: o diálogo abre e é preenchido
                    r2 = subprocess.run(
                        [browser, "--headless=new", "--disable-gpu", "--no-sandbox",
                         "--disable-dev-shm-usage", "--no-first-run",
                         f"--user-data-dir={amb.tmp / 'chromium'}", "--enable-logging=stderr",
                         "--v=0", "--virtual-time-budget=4000", "--dump-dom",
                         f"http://127.0.0.1:{srv.porta}/#definicoes"],
                        capture_output=True, text=True, timeout=60,
                        env={"HOME": str(amb.home), "PATH": os.environ.get("PATH", "")})
                    self.assertRegex(r2.stdout, r'<dialog id="definicoes" open')
                    self.assertIn("Data directory: " + str(amb.home / ".local/share/citadel"), r2.stdout)
                    self.assertIn("Nothing detected in the usual locations.", r2.stdout)
                    self.assertEqual([l for l in r2.stderr.splitlines()
                                      if "CONSOLE" in l or "Uncaught" in l], [])
                consola = [l for l in r.stderr.splitlines() if "CONSOLE" in l or "Uncaught" in l]
                self.assertEqual(consola, [], idioma)
        finally:
            srv.parar()
            amb.limpar()


if __name__ == "__main__":
    unittest.main()
