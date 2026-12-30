# SPDX-License-Identifier: GPL-3.0-or-later
"""Servidor HTTP local da Citadel (só 127.0.0.1, só biblioteca padrão).

Rotas:
  GET  /                      interface web
  GET  /app.js /estilo.css /citadel.svg
  GET  /api/ping              identificação (usada pelo lançador)
  GET  /api/i18n              textos do idioma atual
  GET  /api/games             biblioteca (+ favoritos e recentes)
  GET  /api/arte?id=…         capa em cache de um jogo
  GET  /api/definicoes        definições + estado da deteção
  POST /api/definicoes        grava definições
  POST /api/launch            {id} (jogo) ou {tipo: "streaming", id} (serviço)
  GET  /api/manual            entradas manuais
  POST /api/manual            {title, tipo: comando|web, valor, platform}
  POST /api/manual/remover    {id}
  POST /api/favorito          {id, ativo}

Proteções: só escuta em 127.0.0.1; valida o cabeçalho Host (anti DNS
rebinding); POST exige JSON e Origin local (anti CSRF) — importante porque
as entradas manuais executam comandos.
"""

import json
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from . import VERSAO, i18n
from .arte import Arte
from .bibliotecas import Biblioteca
from .catalogo import Catalogo
from .config import Config, ErroConfig
from .dados import Dados
from .plataforma import Acao, obter_plataforma

DIR_WEB = Path(__file__).resolve().parent.parent / "web"
ESTATICOS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/estilo.css": ("estilo.css", "text/css; charset=utf-8"),
    "/citadel.svg": ("citadel.svg", "image/svg+xml"),
    "/streaming-luna.png": ("streaming-luna.png", "image/png"),
    "/streaming-geforce-now.png": ("streaming-geforce-now.png", "image/png"),
    "/streaming-xbox-cloud.png": ("streaming-xbox-cloud.png", "image/png"),
}
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
# Serviços de streaming: mapa FIXO e fechado (whitelist). O pedido só escolhe
# o id; a URL vem sempre daqui — o servidor nunca abre URLs vindas do browser.
# Abrem no browser predefinido (como na box); a conta é a do browser.
SERVICOS_STREAMING = (
    {"id": "luna", "nome": "Amazon Luna", "url": "https://luna.amazon.com"},
    {"id": "geforce-now", "nome": "GeForce NOW", "url": "https://play.geforcenow.com"},
    {"id": "xbox-cloud", "nome": "Xbox Cloud Gaming", "url": "https://www.xbox.com/play"},
)
URL_STREAMING = {s["id"]: s["url"] for s in SERVICOS_STREAMING}
MAX_CORPO = 256 * 1024


class App:
    """Estado partilhado do servidor."""

    def __init__(self, dir_dados, porta=None):
        self.plat = obter_plataforma()
        self.cfg = Config(dir_dados)
        self.dados = Dados(self.cfg.dir_dados, self.plat)
        self.catalogo = Catalogo(self.cfg)
        self.arte = Arte(self.cfg.dir_cache, self.plat)
        self.biblioteca = Biblioteca(self.cfg, self.plat, self.dados, self.catalogo)
        self.porta = int(porta or self.cfg["porta"])
        self.registo = self.cfg.dir_dados / "citadel.log"
        self.parar = threading.Event()

    def t(self, chave, **kw):
        return i18n.t(self.cfg["idioma"], chave, **kw)

    def avisos(self):
        out = []
        if self.arte.limitada:
            out.append(self.t("aviso_sem_imagemagick"))
        for chave, kw in self.cfg.avisos:
            out.append(self.t(chave, **kw))
        return out

    def log(self, msg):
        linha = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
        print(linha, file=sys.stderr, flush=True)


def _publico(j, favoritos):
    d = {k: v for k, v in j.items() if not k.startswith("_")}
    d["cover"] = f"/api/arte?id={quote(j['id'], safe='')}" if j.get("_capas") else None
    d["favorito"] = j["id"] in favoritos
    return d


def criar_handler(app):
    hosts = {f"127.0.0.1:{app.porta}", f"localhost:{app.porta}"}
    origens = {f"http://{h}" for h in hosts}

    class Handler(BaseHTTPRequestHandler):
        server_version = f"Citadel/{VERSAO}"
        sys_version = ""

        # -- respostas -----------------------------------------------------
        def _cabecalhos_comuns(self):
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")

        def _json(self, obj, status=200):
            corpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self._cabecalhos_comuns()
            self.end_headers()
            self.wfile.write(corpo)

        def _erro(self, status, chave, **kw):
            return self._json({"ok": False, "error": app.t(chave, **kw)}, status)

        def _ficheiro(self, caminho, mime, cache="no-cache"):
            try:
                corpo = Path(caminho).read_bytes()
            except OSError:
                return self._erro(404, "erro_nao_encontrado")
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", cache)
            if mime.startswith("text/html"):
                self.send_header("Content-Security-Policy", CSP)
            self._cabecalhos_comuns()
            self.end_headers()
            self.wfile.write(corpo)

        def _corpo_json(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            if n <= 0 or n > MAX_CORPO:
                return {}
            try:
                d = json.loads(self.rfile.read(n).decode("utf-8"))
                return d if isinstance(d, dict) else {}
            except (ValueError, UnicodeDecodeError):
                return {}

        def log_message(self, fmt, *args):
            app.log("[http] " + (fmt % args))

        # -- proteções -----------------------------------------------------
        def _host_ok(self):
            if (self.headers.get("Host") or "") not in hosts:
                self._erro(403, "erro_host")
                return False
            return True

        def _post_ok(self):
            tipo = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if tipo != "application/json":
                self._erro(415, "erro_json")
                return False
            origem = self.headers.get("Origin")
            if origem is not None and origem not in origens:
                self._erro(403, "erro_origem")
                return False
            return True

        # -- GET -----------------------------------------------------------
        def do_GET(self):
            if not self._host_ok():
                return
            url = urlparse(self.path)
            rota = url.path
            if rota in ESTATICOS:
                nome, mime = ESTATICOS[rota]
                return self._ficheiro(DIR_WEB / nome, mime)
            if rota == "/api/ping":
                return self._json({"ok": True, "app": "citadel", "versao": VERSAO})
            if rota == "/api/i18n":
                idioma = app.cfg["idioma"]
                return self._json({"ok": True, "idioma": idioma, "textos": i18n.textos(idioma),
                                   "idiomas": i18n.disponiveis()})
            if rota == "/api/games":
                fav = set(app.dados.favoritos())
                jogos = [_publico(j, fav) for j in app.biblioteca.jogos()]
                ids = {j["id"] for j in jogos}
                recentes = [r["id"] for r in app.dados.recentes() if r["id"] in ids]
                return self._json({"ok": True, "count": len(jogos), "games": jogos,
                                   "recentes": recentes, "avisos": app.avisos()})
            if rota == "/api/arte":
                eid = (parse_qs(url.query).get("id") or [""])[0]
                jogo = app.biblioteca.procurar(eid)
                r = app.arte.obter(jogo["_capas"]) if jogo else None
                if not r:
                    return self._erro(404, "erro_nao_encontrado")
                return self._ficheiro(r[0], r[1], cache="max-age=86400")
            if rota == "/api/definicoes":
                return self._json(self._definicoes())
            if rota == "/api/manual":
                return self._json({"ok": True, "manual": app.dados.manual()})
            return self._erro(404, "erro_rota")

        def _definicoes(self):
            return {
                "ok": True,
                "definicoes": app.cfg.valores,
                "estado": app.biblioteca.estado(),
                "sistema": {
                    "versao": VERSAO,
                    "plataforma": app.plat.nome,
                    "dir_dados": str(app.cfg.dir_dados),
                    "imagemagick": " ".join(app.arte.magick) if app.arte.magick else None,
                    "porta_ativa": app.porta,
                    "catalogo_erro": app.catalogo.ultimo_erro,
                },
                "streaming": [dict(s, estado="disponivel", arte=f"/streaming-{s['id']}.png")
                              for s in SERVICOS_STREAMING],
                "avisos": app.avisos(),
            }

        # -- POST ----------------------------------------------------------
        def do_POST(self):
            if not self._host_ok() or not self._post_ok():
                return
            rota = urlparse(self.path).path
            d = self._corpo_json()
            try:
                if rota == "/api/launch":
                    return self._lancar(d)
                if rota == "/api/manual":
                    novo = app.dados.adicionar_manual(d.get("title"), d.get("tipo", "comando"),
                                                      d.get("valor") or d.get("command") or d.get("url"),
                                                      d.get("platform"))
                    app.biblioteca.invalidar()
                    return self._json({"ok": True, "entry": novo})
                if rota == "/api/manual/remover":
                    if not app.dados.remover_manual(str(d.get("id", ""))):
                        return self._erro(404, "erro_jogo_nao_encontrado")
                    app.biblioteca.invalidar()
                    return self._json({"ok": True})
                if rota == "/api/favorito":
                    eid = str(d.get("id", ""))
                    if not eid:
                        return self._erro(400, "erro_falta_id")
                    fav = app.dados.definir_favorito(eid, bool(d.get("ativo")))
                    return self._json({"ok": True, "favoritos": fav})
                if rota == "/api/definicoes":
                    return self._gravar_definicoes(d)
            except ErroConfig as exc:
                return self._erro(400, exc.chave, **exc.kw)
            except OSError as exc:
                return self._erro(500, "erro_gravar", detalhe=str(exc))
            return self._erro(404, "erro_rota")

        def _gravar_definicoes(self, d):
            antes = app.cfg["catalogo_url"]
            app.cfg.gravar(d.get("definicoes", d))
            app.biblioteca.invalidar()
            if app.cfg["catalogo_url"] != antes:
                threading.Thread(target=lambda: (app.catalogo.atualizar(forcar=True),
                                                 app.biblioteca.invalidar()),
                                 daemon=True).start()
            resp = self._definicoes()
            resp["reiniciar"] = app.cfg["porta"] != app.porta
            return self._json(resp)

        def _lancar(self, d):
            eid = d.get("id")
            if not eid:
                return self._erro(400, "erro_falta_id")
            if d.get("tipo") == "streaming":
                # só ids do mapa fixo; a URL nunca vem do pedido
                url = URL_STREAMING.get(eid) if isinstance(eid, str) else None
                if url is None:
                    return self._erro(404, "erro_servico_desconhecido")
                nome = next(s["nome"] for s in SERVICOS_STREAMING if s["id"] == eid)
                return self._executar(Acao.uri(url), nome)
            jogo = app.biblioteca.procurar(eid)
            if jogo is None:
                return self._erro(404, "erro_jogo_nao_encontrado")
            return self._executar(jogo["_acao"], jogo["title"], eid)

        def _executar(self, acao, titulo, eid=None):
            try:
                app.plat.executar(acao)
            except FileNotFoundError as exc:
                return self._json({"ok": False, "error": app.t(
                    "erro_programa_nao_encontrado", programa=str(exc.filename or exc) or acao.descrever())})
            except OSError as exc:
                return self._json({"ok": False, "error": app.t("erro_lancar", detalhe=str(exc))})
            app.log(f"[launch] {titulo} -> {acao.descrever()}")
            if eid is not None:  # serviços de streaming não entram nos recentes
                try:
                    app.dados.registar_lancamento(eid)
                except OSError:
                    pass
            return self._json({"ok": True, "title": titulo})

    return Handler


def _sigterm(_sinal, _quadro):
    raise KeyboardInterrupt


def correr(dir_dados, porta=None):
    """Arranca o servidor em primeiro plano. Devolve o código de saída."""
    app = App(dir_dados, porta)
    try:
        app.cfg.dir_dados.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        app.log(app.t("erro_dir_dados", caminho=str(app.cfg.dir_dados), detalhe=str(exc)))
        return 2
    for aviso in app.avisos():
        app.log("[" + app.t("aviso") + "] " + aviso)
    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", app.porta), criar_handler(app))
    except OSError as exc:
        app.log(app.t("erro_porta_ocupada", porta=app.porta, detalhe=str(exc)))
        return 2
    servidor.daemon_threads = True
    threading.Thread(target=app.catalogo.ciclo, args=(app.parar,), daemon=True).start()
    app.log(app.t("servidor_a_ouvir", url=f"http://127.0.0.1:{app.porta}/",
                  dados=str(app.cfg.dir_dados)))
    if threading.current_thread() is threading.main_thread():
        # SIGTERM (fim de sessão, kill, AppImage) encerra como o Ctrl+C
        signal.signal(signal.SIGTERM, _sigterm)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        app.log(app.t("servidor_a_encerrar"))
    finally:
        app.parar.set()
        servidor.server_close()
    return 0
