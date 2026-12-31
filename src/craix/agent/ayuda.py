"""
Como se usa crAIX: la misma guia que ve la persona en «?» (api/static/ayuda.json). El agente responde solo con lo que esta aqui;
una prueba comprueba que cada boton y cada texto citado existan en la pantalla.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

GUIDE = Path(__file__).parents[1] / "api" / "static" / "ayuda.json"
SKIP = {"donde", "como", "puedo", "puede", "para", "quiero", "hago", "hacer", "esta", "este", "craix", "necesito", "cual", "ver", "una", "las", "los", "del", "con", "que",
        "por", "hay", "programa", "favor", "sirve", "cambiar", "agregar", "agrego", "cambio", "poner", "pongo"}


@lru_cache(maxsize=1)
def topics() -> list[dict]:
    return json.loads(GUIDE.read_text(encoding="utf-8"))


def _words(text: str) -> list[str]:
    flat = unicodedata.normalize("NFD", text.lower()).encode("ascii", "ignore").decode()
    return [w for w in re.findall(r"[a-z0-9]+", flat) if len(w) > 2]


def search(question: str) -> dict:
    ask = {w[:6] for w in _words(question) if w not in SKIP}
    scored = []
    for t in topics():
        title, more = {w[:6] for w in _words(t["titulo"])}, {w[:6] for w in _words(t["busca"])}
        if 2 * len(ask & (title | more)) >= len(ask) > 0:        # una sola palabra parecida no basta: mejor decir que no esta
            scored.append((2 * len(ask & title) + len(ask & more), t))
    scored.sort(key=lambda x: -x[0])
    found = [t for n, t in scored if n >= scored[0][0] / 2][:3]
    if not found:
        return {"temas": [], "titulos_que_existen": [t["titulo"] for t in topics()],
                "nota": "La guia no trae eso. Si algun titulo sirve, consultelo; si no, digale a la persona que no encontro esa funcion. No invente botones ni pasos."}
    return {"temas": [{"titulo": t["titulo"], "pasos": t["pasos"], "enlace": f"[{t['titulo']}](craix:ayuda/{t['id']})",
                       **({"usted_puede_hacerlo_con": t["agente"]} if t.get("agente") else {})} for t in found],
            "nota": "Conteste en una o dos frases, solo con estos pasos, y copie el enlace tal cual: abre el lugar y señala el boton. "
                    "Si usted puede hacerlo, ofrezcalo y pida solo el dato que falte."}
