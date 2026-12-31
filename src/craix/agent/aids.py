"""
Ayudas para identificar de cerca: fichas de rasgos (config/rasgos_confusos.yaml) y opciones cerradas (el top-5 y las especies que una persona
ya confirmo). Vienen apagadas: las listas de especies llegaron a inclinar las respuestas, asi que se miden con la auditoria antes de usarlas.

`parecidos` es otra cosa: solo se envia la pista propia de cada recorte, sacada de lo que una persona confirmo en otros encuentros.

Se envian TODAS las fichas, no solo las que parecen tocar: elegirlas segun la prediccion ya seria decirle a la IA que especie espera crAIX.
"""

from __future__ import annotations

import yaml

from ..lector import memoria, parecidos
from .policy import AgentError

FILE = "rasgos_confusos.yaml"
MODES = {"ninguna": "Sin ayudas", "fichas": "Con fichas de rasgos", "opciones": "Con fichas y lista de especies",
         "parecidos": "Con la pista de lo que usted ya confirmó"}
CARDS = ("fichas", "opciones")                             # las que envian las fichas de rasgos


def current(cfg: dict) -> str:
    return "parecidos" if cfg.get("pista_parecidos") else "opciones" if cfg.get("opciones_cerradas") else "fichas" if cfg.get("fichas_de_rasgos") else "ninguna"


def path():
    from ..ecology.service import EcologyService
    return EcologyService.config_dir() / FILE


def cards() -> list[dict]:
    """Las fichas, ya revisadas. Un archivo mal escrito se dice: no se siguen enviando fichas a medias."""
    try:
        data = yaml.safe_load(path().read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        raise AgentError(f"Falta config/{FILE}, con las fichas de rasgos.")
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        line = getattr(getattr(exc, "problem_mark", None), "line", None)
        raise AgentError(f"config/{FILE} no se puede leer" + (f": revise la línea {line + 1}." if line is not None else "."))
    rows = data.get("fichas") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        raise AgentError(f"config/{FILE} no tiene fichas.")
    for k, r in enumerate(rows, 1):
        groups = r.get("grupos") if isinstance(r, dict) else None
        if not isinstance(groups, dict) or len(groups) < 2 or not all(isinstance(v, str) and v.strip() for v in groups.values()):
            raise AgentError(f"config/{FILE}: la ficha {k} necesita dos grupos o más, cada uno con sus rasgos.")
    return rows


def text() -> str:
    """Bloque fijo: igual en todas las consultas de una revision."""
    return "Fichas de rasgos (no son una lista cerrada): " + " ".join(
        f"{r.get('titulo') or 'Ficha ' + str(k)}: " + "; ".join(f"{name} = {' '.join(t.split())}" for name, t in r["grupos"].items())
        + (f". Ojo: {' '.join(str(r['ojo']).split())}." if r.get("ojo") else ".") for k, r in enumerate(cards(), 1))


def zone_species(tax, skip: set[tuple[str, str]] = frozenset()) -> list[str]:
    """Especies que una persona confirmo mirandolas, en cualquier campaña. `skip`: recortes que se estan auditando, para no dar la respuesta."""
    return sorted(memoria.known_species(tax, skip))


def options(item: dict) -> list[str]:
    """Las especies del top-5 que viven en el pais, en orden alfabetico y sin puntaje: que el orden no sugiera cual espera crAIX."""
    return sorted({x["nombre_cientifico"] for x in item["top5"] if x["nivel"] == "especie" and x["en_pais"] and x["nombre_cientifico"]})


def similar(tax, folder, item: dict) -> list[dict]:
    """La pista «se parece a…» de un recorte. Nada si alguna de esas especies es la que ya dice SpeciesNet: que la IA la repitiera pasaria
    por una coincidencia entre dos, y no lo seria. Asi, lo que salga de la pista siempre es una propuesta para la persona."""
    found = parecidos.find(tax, folder, item["id"])
    return [] if any(x["etiqueta"] == (item["prediction"] or {}).get("etiqueta") for x in found) else found


def say(found: list[dict]) -> list[str]:
    return [f"{x['nombre_comun']} ({x['nombre_cientifico']}): parecido {x['parecido']}, {x['confirmados']} confirmado{'' if x['confirmados'] == 1 else 's'}" for x in found]


HINT = ("`se_parece_a`, si aparece, dice a que recortes confirmados por una persona se parece este, segun un calculo. Es una pista, no la respuesta: "
        "puede estar equivocada. Decida primero por lo que ve y diga en rasgos cual la apoya o la contradice. ")
PICK = ("Elija entre `opciones` de la casilla o `especies_ya_confirmadas` si lo que ve corresponde. Si ninguna corresponde, no fuerce: diga el nombre "
        "científico de la que ve, o el género. ")
