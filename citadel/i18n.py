# SPDX-License-Identifier: GPL-3.0-or-later
"""Internacionalização: um dicionário JSON por idioma em citadel/idiomas/.

Todas as strings visíveis (UI web, API, linha de comandos) passam por aqui.
PT-PT é o idioma por omissão e a referência; chaves em falta caem para
PT-PT e, em último caso, para a própria chave.
"""

import json
from pathlib import Path

DIR = Path(__file__).resolve().parent / "idiomas"
OMISSAO = "pt-PT"
_cache = {}


def disponiveis():
    out = []
    for f in sorted(DIR.glob("*.json")):
        d = textos(f.stem)
        out.append({"codigo": f.stem, "nome": d.get("_nome_idioma", f.stem)})
    return out


def textos(idioma):
    if idioma not in _cache:
        try:
            with open(DIR / f"{idioma}.json", "r", encoding="utf-8") as fh:
                _cache[idioma] = json.load(fh)
        except (OSError, ValueError):
            _cache[idioma] = {}
    return _cache[idioma]


def t(idioma, chave, **kw):
    s = textos(idioma).get(chave) or textos(OMISSAO).get(chave) or chave
    if kw:
        try:
            return s.format(**kw)
        except (KeyError, IndexError, ValueError):
            return s
    return s
