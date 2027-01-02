"""
Como se usa crAIX: la misma guia que ve la persona en «?» (api/static/ayuda.json y ayuda_articulos.md). El agente responde solo con lo que esta aqui;
una prueba comprueba que cada boton y cada texto citado existan en la pantalla.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache

from pathlib import Path

from .. import idioma

GUIDE = Path(__file__).parents[1] / "api" / "static" / "ayuda.json"
SKIP = {"donde", "como", "puedo", "puede", "para", "quiero", "hago", "hacer", "esta", "este", "craix", "necesito", "cual", "ver", "una", "las", "los", "del", "con", "que",
        "por", "hay", "programa", "favor", "sirve", "cambiar", "agregar", "agrego", "cambio", "poner", "pongo"}


def topics() -> list[dict]:
    return _topics(idioma.current())


def articles() -> list[dict]:
    return _articles(idioma.current())


@lru_cache(maxsize=4)
def _topics(lang: str) -> list[dict]:
    return json.loads(idioma.help_file("ayuda.json"))


@lru_cache(maxsize=4)
def _articles(lang: str) -> list[dict]:
    out = []
    for part in re.split(r"^# (?=[\w-]+ \|)", idioma.help_file("ayuda_articulos.md"), flags=re.M)[1:]:
        head, _, body = part.partition("\n")
        key, title, section = (x.strip() for x in head.split("|"))
        a = {"id": key, "titulo": title, "seccion": section, "busca": "", "vista": "", "ver": ""}
        while m := re.match(r"(busca|vista|ver): (.*)\n", body):
            a[m[1]], body = m[2], body[m.end():]
        out.append({**a, "cuerpo": body.strip()})
    return out


def _words(text: str) -> list[str]:
    flat = unicodedata.normalize("NFD", text.lower()).encode("ascii", "ignore").decode()
    return [w for w in re.findall(r"[a-z0-9]+", flat) if len(w) > 2]


def _bold(text: str) -> str:
    """En el chat los nombres de la pantalla van en negrita, no entre comillas."""
    return re.sub(r"«([^»]+)»", r"**\1**", text)


def _best(entries: list[dict], ask: set, most: int) -> list[dict]:
    scored = []
    for t in entries:
        title, more = {w[:6] for w in _words(t["titulo"])}, {w[:6] for w in _words(t["busca"])}
        if 2 * len(ask & (title | more)) >= len(ask) > 0:        # una sola palabra parecida no basta: mejor decir que no esta
            scored.append((2 * len(ask & title) + len(ask & more), t))
    scored.sort(key=lambda x: -x[0])
    return [t for n, t in scored if n >= scored[0][0] / 2][:most]


def search(question: str) -> dict:
    ask = {w[:6] for w in _words(question) if w not in SKIP}
    found, read = _best(topics(), ask, 3), _best(articles(), ask, 1)
    if not found and not read:
        return {"temas": [], "titulos_que_existen": [t["titulo"] for t in topics() + articles()],
                "nota": "La guia no trae eso. Si algun titulo sirve, consultelo; si no, digale a la persona que no encontro esa funcion. No invente botones ni pasos."}
    return {"temas": [{"titulo": t["titulo"], "pasos": [_bold(p) for p in t["pasos"]], "enlace": f"[{t['titulo']}](craix:ayuda/{t['id']})",
                       **({"usted_puede_hacerlo_con": t["agente"]} if t.get("agente") else {})} for t in found],
            **({"explicacion": {"titulo": read[0]["titulo"], "texto": _bold(read[0]["cuerpo"]), "enlace": f"[{read[0]['titulo']}](craix:ayuda/{read[0]['id']})"}} if read else {}),
            "nota": "Conteste en una o dos frases, solo con estos pasos o esta explicacion, y copie el enlace tal cual: abre el lugar y señala el boton. Los nombres de la pantalla van en **negrita**. "
                    "Si usted puede hacerlo, ofrezcalo y pida solo el dato que falte."}
