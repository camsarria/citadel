# SPDX-License-Identifier: GPL-3.0-or-later
"""Cache local de arte (capas).

A arte é obtida em runtime (ficheiros locais do Steam/Heroic/Lutris ou a
CDN indicada pela própria loja) e guardada em <dados>/cache/arte/. Nunca
faz parte do pacote distribuído.

Com ImageMagick (`magick`, ou `convert` do IM6) as capas são reduzidas e
convertidas para WebP. Sem ImageMagick a app funciona na mesma, mas a arte
fica limitada: as imagens são servidas tal como vêm (mais pesadas) e só nos
formatos que o browser já entende (JPEG/PNG/WebP/GIF). O aviso aparece no
arranque e no ecrã Definições.

Só se descarregam capas que um scanner associou a um jogo — o browser não
consegue pedir URLs arbitrários (sem SSRF).
"""

import hashlib
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
FALHA_TTL = 3600
LARGURA = 600

_MAGIC = [
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"GIF87a", "image/gif", ".gif"),
    (b"GIF89a", "image/gif", ".gif"),
]


def tipo_imagem(cabeca):
    for assinatura, mime, ext in _MAGIC:
        if cabeca.startswith(assinatura):
            return mime, ext
    if cabeca[:4] == b"RIFF" and cabeca[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


class Arte:
    def __init__(self, dir_cache, plataforma):
        self.dir = Path(dir_cache) / "arte"
        self.plat = plataforma
        self.magick = plataforma.imagemagick()
        self._falhas = {}
        self._lock = threading.Lock()

    @property
    def limitada(self):
        return self.magick is None

    def obter(self, fontes):
        """Devolve (caminho, mime) da primeira fonte utilizável, ou None."""
        for fonte in fontes:
            r = self._obter_uma(fonte)
            if r:
                return r
        return None

    def _obter_uma(self, fonte):
        s = str(fonte)
        if not s:
            return None
        chave = hashlib.sha1(s.encode("utf-8")).hexdigest()
        for ext, mime in ((".webp", "image/webp"), (".jpg", "image/jpeg"),
                          (".png", "image/png"), (".gif", "image/gif")):
            p = self.dir / (chave + ext)
            if p.is_file():
                return p, mime
        if time.time() - self._falhas.get(chave, 0) < FALHA_TTL:
            return None
        with self._lock:
            try:
                r = self._criar(s, chave)
            except Exception:
                r = None
            if not r:
                self._falhas[chave] = time.time()
            return r

    def _criar(self, s, chave):
        tmpdir = Path(tempfile.mkdtemp(prefix="citadel-arte-"))
        try:
            origem = tmpdir / "origem"
            if s.startswith(("http://", "https://")):
                req = urllib.request.Request(s, headers={"User-Agent": "Citadel/1.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    bruto = resp.read(MAX_BYTES + 1)
                if len(bruto) > MAX_BYTES:
                    return None
                origem.write_bytes(bruto)
            else:
                p = Path(s)
                if not p.is_file() or p.stat().st_size > MAX_BYTES:
                    return None
                self.plat.copiar_ficheiro(p, origem)
            # Segurança: só imagens reais (JPEG/PNG/GIF/WebP pela assinatura)
            # chegam ao ImageMagick — um catálogo malicioso não pode explorar
            # os codificadores com SVG/PostScript disfarçados de capa.
            with open(origem, "rb") as fh:
                if not tipo_imagem(fh.read(16)):
                    return None
            self.dir.mkdir(parents=True, exist_ok=True)
            if self.magick:
                destino = self.dir / (chave + ".webp")
                tmp_out = tmpdir / "saida.webp"
                cod = self.plat.executar_e_esperar(
                    self.magick + [str(origem) + "[0]", "-resize", f"{LARGURA}x>",
                                   "-quality", "82", str(tmp_out)], timeout=30)
                if cod == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 0:
                    self.plat.mover_ficheiro(tmp_out, destino)
                    return destino, "image/webp"
            # sem ImageMagick (ou se a conversão falhar): serve o original se for um formato web
            with open(origem, "rb") as fh:
                t = tipo_imagem(fh.read(16))
            if not t:
                return None
            mime, ext = t
            destino = self.dir / (chave + ext)
            self.plat.mover_ficheiro(origem, destino)
            return destino, mime
        finally:
            self.plat.remover_pasta(tmpdir)
