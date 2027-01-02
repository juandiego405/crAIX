"""
Plantilla de informe de crAIX: un solo diseño para pagina web interactiva, PDF, Word, imagen y Excel.

La IA solo dice que quiere ver (fechas, camaras, especies, secciones, fotos); los datos, las graficas y el diseño los pone crAIX. Asi un
informe cuesta una llamada corta y las cifras salen de los registros. Lo que no se sabe no se inventa: sin categoria en la lista oficial no
hay etiqueta, una prediccion se cuenta aparte de lo que confirmo una persona, y nunca salen coordenadas ni archivos con personas.
"""

from __future__ import annotations

import base64
import datetime as dt
import functools
import hashlib
import html
import io
import math
import re
import uuid
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import cv2

from .. import __version__, estilo, idioma, organizacion
from ..ecology import taxa
from ..estilo import C
from .policy import AI_PREFIX, AgentError
from .store import AgentStore

SECTIONS = ("indicadores", "mapa", "especies", "actividad", "tendencia", "camaras", "conservacion", "registro_clave", "fotos", "partes", "registros", "analisis", "estatus", "metodos")
DEFAULT = ("indicadores", "especies", "registro_clave", "analisis", "estatus")
LIVE = ("indicadores", "especies", "actividad", "tendencia", "camaras", "registro_clave", "analisis", "estatus")   # la pagina no tiene limite de alto
SCIENCE = ("analisis", "indicadores", "especies", "actividad", "camaras", "registro_clave", "estatus", "metodos")           # cientifica: resumen, resultados y metodos
FREE = ("grafico", "tabla", "texto", "libre")               # bloques que se pueden repetir
SHAPES = ("barras", "columnas", "torta", "linea")
SIZES = {"normal": 3, "grande": 2, "completa": 1}           # fotos por fila
CARDS = ("especies", "confianza", "validados", "registros", "con_animales", "camaras", "dias", "amenazadas")
HIDE = ("obs", "porcentajes", "sin_confirmar", "miniaturas", "actividad_circadiana", "nota", "filtros")
SLICES = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2")   # se distinguen tambien con daltonismo; lo demas va en «Otros»
FORMATS = ("html", "pdf", "docx", "png", "xlsx")
TITLE = "Reporte de monitoreo de fauna silvestre"
TITLES = {"indicadores": "Indicadores", "especies": "Distribución y riqueza de especies detectadas", "actividad": "Actividad por hora del día", "tendencia": "Registros en el tiempo",
          "camaras": "Registros por cámara", "conservacion": "Especies amenazadas", "fotos": "Registro fotográfico", "mapa": "Ubicación de las cámaras", "registros": "Listado de registros", "metodos": "Métodos y fuentes"}
IUCN = {"CR": "En peligro crítico", "EN": "En peligro", "VU": "Vulnerable", "NT": "Casi amenazada", "LC": "Preocupación menor", "DD": "Datos insuficientes"}
CLASSES = {"mammalia": "Mamíferos", "aves": "Aves", "reptilia": "Reptiles", "amphibia": "Anfibios"}
MONTHS = "ene feb mar abr may jun jul ago sep oct nov dic".split()
MAX_PHOTOS, MAX_ROWS = 24, 500
STATIC = Path(__file__).resolve().parents[1] / "api" / "static"


# ------------------------------------------------------------------ util
def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def _pct(part: float, whole: float) -> str:
    return f"{100 * part / whole:.1f}".replace(".", ",") + " %" if whole else "0 %"


def _n(k: int, one: str, many: str) -> str:
    return f"{k} {one if k == 1 else many}"


def _when(stamp) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(stamp)).replace(tzinfo=None)
    except ValueError:
        return None


def _date(d: dt.date) -> str:
    return f"{d.day:02d} {MONTHS[d.month - 1]} {d.year}"


def _period(a: dt.date, b: dt.date) -> str:
    if a == b:
        return _date(a)
    return f"{a.day:02d}–{_date(b)}" if (a.year, a.month) == (b.year, b.month) else f"{_date(a)} – {_date(b)}"


def _day(value, name: str) -> dt.date | None:
    if not value:
        return None
    for shape in ("%Y-%m-%d", "%d/%m/%Y", "%Y-%m"):
        try:
            d = dt.datetime.strptime(str(value).strip()[:10], shape).date()
        except ValueError:
            continue
        if shape == "%Y-%m" and name == "hasta":             # «hasta mayo» incluye todo mayo
            return (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        return d
    raise AgentError(f"{name}: escriba la fecha como AAAA-MM-DD.")


def _fold(text) -> str:
    from ..species.taxonomy import _fold as fold
    return fold(str(text or "")).strip()


def _cameras(names: list[str], asked: list[str] | None) -> set[str]:
    out = set()
    for a in asked or []:
        same = [n for n in names if n.lower() == str(a).strip().lower()]
        if not same and (digits := re.sub(r"\D", "", str(a))):
            same = [n for n in names if (m := re.search(r"(\d+)\D*$", n)) and int(m[1]) == int(digits)]
        if len(same) != 1:
            raise AgentError(f"{'Hay varias camaras' if same else 'No hay una camara'} «{a}». Camaras: {', '.join(names)}.")
        out.add(same[0])
    return out


# ------------------------------------------------------------------ datos
def _by(item: dict) -> str:
    if item["status"] == "pendiente":
        return "prediccion"
    return "ia" if (item["reviewer"] or "").startswith(AI_PREFIX) else "persona"


def _matches(t: dict, words: list[str]) -> bool:
    own = {_fold(t.get(k)) for k in ("nombre_comun", "nombre_cientifico", "clase", "orden", "familia", "genero")} | {_fold(CLASSES.get(t.get("clase"), ""))}
    return any(w and (w in own or w in _fold(t.get("nombre_comun")) or w in _fold(t.get("nombre_cientifico"))) for w in words)


def _peak(hours: list[int]) -> str:
    """Las tres horas seguidas con mas registros. Con pocos registros no se afirma nada."""
    if sum(hours) < 10:
        return ""
    h = max(range(24), key=lambda k: (hours[k] + hours[(k + 1) % 24] + hours[(k + 2) % 24], hours[(k + 1) % 24]))
    return f"{h:02d}:00 – {(h + 3) % 24:02d}:00 h"


def gather(svc, folder: Path, o: dict, agent: dict) -> dict:
    files = svc.review.list_items(folder)["items"]
    people = {f["id"] for f in files if f["persona"]}
    animals = [i for i in svc.species.list_items(folder)["items"]]
    for i in animals:
        i["taxon"] = i["final"] or i["prediction"] or {}
    names = sorted({f["camera"] for f in files} | {i["camera"] for i in animals})
    cams, since, until = _cameras(names, o.get("camaras")), _day(o.get("desde"), "desde"), _day(o.get("hasta"), "hasta")
    if since and until and since > until:
        raise AgentError("La fecha «desde» es posterior a «hasta».")

    def inside(x) -> bool:
        t = _when(x.get("timestamp"))
        x["when"] = t
        return (not cams or x["camera"] in cams) and (not (since or until) or bool(t) and (not since or t.date() >= since) and (not until or t.date() <= until))
    files, animals, notes = [f for f in files if inside(f)], [i for i in animals if inside(i)], []
    all_animals = animals = [i for i in animals if i["taxon"].get("nivel") not in (None, "ninguno")]
    if want := o.get("especies"):
        lost = [w for w in want if not any(_matches(i["taxon"], [_fold(w)]) for i in animals)]
        if len(lost) == len(want):
            raise AgentError(f"No hay registros de {', '.join(lost)} con esos filtros. Hay: {', '.join(sorted({i['taxon']['nombre_comun'] for i in animals})[:40]) or 'ninguna especie'}.")
        if lost:
            notes.append(f"Sin registros de {', '.join(lost)}.")
        animals = [i for i in animals if _matches(i["taxon"], [_fold(w) for w in want])]
    if o.get("solo_confirmadas"):
        animals = [i for i in animals if _by(i) == "persona"]
    if want or o.get("solo_confirmadas"):
        keep = {i["video_id"] for i in animals}
        files = [f for f in files if f["id"] in keep]
    if not files:
        raise AgentError("No hay archivos procesados con esos filtros: revise fechas, cámaras y especies.")

    groups: dict[tuple, dict] = {}
    for i in animals:
        t = i["taxon"]
        g = groups.setdefault((t["nombre_comun"], t["nombre_cientifico"], t["nivel"]), {
            "comun": t["nombre_comun"] or "Sin identificar", "cientifico": t["nombre_cientifico"], "nivel": t["nivel"], "clase": CLASSES.get(t["clase"], "Otros"), "items": []})
        g["items"].append(i)
    species = []
    for g in groups.values():
        by = Counter(map(_by, g["items"]))
        seen = {i["video_id"]: i["when"] for i in g["items"]}
        g.update(registros=len(seen), obs=len(g["items"]), persona=by["persona"], ia=by["ia"], prediccion=by["prediccion"], horas=_hours(seen.values()),
                 camaras=Counter({i["video_id"]: i["camera"] for i in g["items"]}.values()), dias=sorted(t for t in seen.values() if t), estatus="")
        if g["nivel"] == "especie":
            hit = taxa.mads_lookup([g["cientifico"]])
            g["estatus"] = hit["categoria"] if hit.get("estado") == "vigente" else ""
        species.append(g)
    species.sort(key=lambda g: (-g["registros"], g["comun"]))

    stamps = [x["when"].date() for x in files if x["when"]] or [x["when"].date() for x in animals if x["when"]]
    withs = [f for f in files if f["category"] == "con_animales"]
    conf = [float(f["confidence"]) for f in withs if f["confidence"]]
    done = [f for f in files if f["status"] != "pendiente" and not (f["reviewer"] or "").startswith(AI_PREFIX)]
    exact = [g for g in species if g["nivel"] == "especie"]
    seen = {i["video_id"]: i for i in animals}
    trend, step = _trend([i["when"].date() for i in seen.values() if i["when"]])
    first, last = (since or min(stamps, default=None)), (until or max(stamps, default=None))
    pend = sum(p["estado"] == "pendiente" for p in AgentStore(folder).proposals().values())
    R = {"campana": folder.name, "titulo": str(o.get("titulo") or "").strip()[:110] or TITLE, "periodo": _period(first, last) if first and last else "sin fecha", "agente": agent.get("modelo") or "",
         "codigo": f"CAMP-{(first or dt.date.today()).year}-{hashlib.sha1(folder.name.encode()).hexdigest()[:4].upper()}", "proceso": "R-" + uuid.uuid4().hex[:8],
         "creado": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "filtros": [*([f"Cámaras: {', '.join(sorted(cams))}"] if cams else []), *([f"Especies: {', '.join(want)}"] if want else []),
                                                                             *(["Solo confirmadas por una persona"] if o.get("solo_confirmadas") else [])],
         "archivos": files, "con_animales": len(withs), "animales": animals, "todos": all_animals, "personas": people, "especies": species, "exactas": exact, "registros": sum(g["registros"] for g in species),
         "confianza": sum(conf) / len(conf) if conf else None, "medidos": len(conf), "validados": len(done), "corregidos": sum(f["status"] == "corregido" for f in done),
         "revisores": sorted({f["reviewer"] for f in done if f["reviewer"]}), "por_ia": sum(f["status"] != "pendiente" for f in files) - len(done),
         "pendientes": sum(f["status"] == "pendiente" for f in files), "propuestas": pend, "confirmadas": sum(g["persona"] > 0 for g in exact), "horas": _hours(i["when"] for i in seen.values()),
         "camaras": Counter(i["camera"] for i in seen.values()).most_common(), "n_camaras": len({f["camera"] for f in files}), "dias": len(set(stamps)), "tendencia": trend, "paso": step, "notas": notes,
         "seleccion": (cams, since, until)}
    R["pico"] = _peak(R["horas"])
    return R


def _hours(stamps) -> list[int]:
    n = Counter(t.hour for t in stamps if t)
    return [n[h] for h in range(24)]


def _trend(days: list[dt.date]) -> tuple[list, str]:
    """Por dia, semana o mes segun lo largo del periodo, sin saltarse los que no tuvieron registros."""
    if not days:
        return [], "día"
    a, b, n = min(days), max(days), Counter()
    span = (b - a).days
    if span <= 45:
        n.update(days)
        return [(f"{d.day:02d} {MONTHS[d.month - 1]}", n[d]) for k in range(span + 1) for d in [a + dt.timedelta(days=k)]], "día"
    if span <= 320:
        n.update(d - dt.timedelta(days=d.weekday()) for d in days)
        a -= dt.timedelta(days=a.weekday())
        return [(f"{d.day:02d} {MONTHS[d.month - 1]}", n[d]) for k in range((b - a).days // 7 + 1) for d in [a + dt.timedelta(days=7 * k)]], "semana"
    n.update((d.year, d.month) for d in days)
    return [(f"{MONTHS[m % 12]} {m // 12}", n[(m // 12, m % 12 + 1)]) for m in range(a.year * 12 + a.month - 1, b.year * 12 + b.month)], "mes"


# ------------------------------------------------------------------ textos hechos por crAIX
def _state(i: dict) -> str:
    if _by(i) == "prediccion":
        return f"Predicción de SpeciesNet sin verificar ({_pct(float(i['score']), 1)})" if i.get("score") else "Predicción sin verificar"
    return "Identificación confirmada por una persona" if _by(i) == "persona" else "Identificación hecha por la IA, sin confirmar por una persona"


def _cards(R: dict) -> list[dict]:
    exact, cls = R["exactas"], Counter(g["clase"] for g in R["exactas"]).most_common(1)
    more, k, c, n = len(R["especies"]) - len(exact), R["confianza"], R["corregidos"], len(R["archivos"])
    risk = [g for g in exact if g["estatus"] in taxa.THREATENED]
    made = {
        "especies": lambda: {"valor": str(len(exact)), "nombre": "Especies identificadas", "parte": R["confirmadas"] / len(exact) if exact else 0,
                             "nota": (f"{_n(R['confirmadas'], 'confirmada', 'confirmadas')} por una persona" + (f" • Predominan: {cls[0][0].lower()}" if cls and len(exact) > 2 else "")
                                      + (f" • Más {_n(more, 'grupo', 'grupos')} sin llegar a especie" if more else "")) if R["especies"] else "Todavía no hay especies identificadas"},
        "confianza": lambda: {"valor": _pct(k, 1).replace(" ", "") if k is not None else "—", "nombre": "Confianza MegaDetector", "parte": k or 0,
                              "nota": f"Promedio en {_n(R['medidos'], 'archivo', 'archivos')} con animales. Es lo seguro que está el modelo, no su acierto."},
        "validados": lambda: {"valor": str(R["validados"]), "de": str(n), "nombre": "Archivos validados", "parte": R["validados"] / n,
                              "nota": _n(c, "corrección", "correcciones") + " del analista" + (f" • {', '.join(R['revisores'][:3])}" if R["revisores"] else "")},
        "registros": lambda: {"valor": str(R["registros"]), "nombre": "Registros de fauna", "parte": 1 if R["registros"] else 0, "nota": f"{_n(len(R['animales']), 'animal visto', 'animales vistos')} en total; pueden repetirse"},
        "con_animales": lambda: {"valor": str(R["con_animales"]), "de": str(n), "nombre": "Archivos con animales", "parte": R["con_animales"] / n, "nota": f"{n - R['con_animales']} sin animales"},
        "camaras": lambda: {"valor": str(len(R["camaras"])), "de": str(R["n_camaras"]), "nombre": "Cámaras con registros", "parte": len(R["camaras"]) / max(1, R["n_camaras"]),
                            "nota": f"La de más registros: {R['camaras'][0][0]}" if R["camaras"] else "Sin registros"},
        "dias": lambda: {"valor": str(R["dias"]), "nombre": "Días con archivos", "parte": 1 if R["dias"] else 0, "nota": R["periodo"]},
        "amenazadas": lambda: {"valor": str(len(risk)), "nombre": "Especies amenazadas", "parte": len(risk) / len(exact) if exact else 0, "nota": ", ".join(g["comun"] for g in risk[:4]) or "Ninguna en la lista nacional"}}
    return [made[x]() for x in R["tarjetas"]]


def _summary(R: dict) -> str:
    out = [f"{'Se procesó' if len(R['archivos']) == 1 else 'Se procesaron'} {_n(len(R['archivos']), 'archivo', 'archivos')} de {_n(R['n_camaras'], 'cámara', 'cámaras')}: {R['con_animales']} con animales."]
    if R["exactas"]:
        g = R["exactas"][0]
        out.append(f"La especie con más registros es {g['comun']} ({_n(g['registros'], 'registro', 'registros')}, {_pct(g['registros'], R['registros'])}).")
    if R["pico"]:
        out.append(f"La mayor actividad está entre las {R['pico'].replace(' – ', ' y las ')}.")
    if risk := [f"{g['comun']} ({g['estatus']})" for g in R["exactas"] if g["estatus"] in taxa.THREATENED]:
        out.append(f"Especies amenazadas según la lista nacional: {', '.join(risk[:6])}.")
    if loose := sum(g["prediccion"] for g in R["especies"]):
        out.append(f"{_n(loose, 'identificación es una predicción', 'identificaciones son predicciones')} sin verificar.")
    return " ".join(out)


def _status(R: dict) -> str:
    out = f"{_n(R['validados'] - R['corregidos'], 'aprobado', 'aprobados')} • {_n(R['corregidos'], 'corregido', 'corregidos')} • {_n(R['pendientes'], 'pendiente', 'pendientes')} de revisión humana."
    if R["por_ia"]:
        out += f" {_n(R['por_ia'], 'archivo revisado', 'archivos revisados')} solo por la IA."
    if R["propuestas"]:
        out += f" {_n(R['propuestas'], 'propuesta', 'propuestas')} de INGA por decidir en la campaña."
    return out + f" {_n(R['n_camaras'], 'cámara', 'cámaras')} • {_n(R['dias'], 'día', 'días')} con archivos."


NOTE = ("Registro: archivo en que aparece la especie. Obs: cada animal visto en un archivo; sumarlas no da abundancia, porque un animal puede repetirse. "
        "Categorías de la lista nacional de especies amenazadas (MinAmbiente).")


def _loose(g: dict) -> str:
    left = g["obs"] - g["persona"]
    return "" if not left else "sin confirmar" if left == g["obs"] else f"{left} de {g['obs']} obs sin confirmar"


def _tables(R: dict, name: str) -> tuple[list[str], list[list]]:
    if name == "indicadores":
        return ["Indicador", "Valor", "Detalle"], [[c["nombre"], c["valor"] + (f" / {c['de']}" if c.get("de") else ""), c["nota"]] for c in _cards(R)]
    if name in ("especies", "conservacion"):
        rows = [g for g in R["especies"] if name == "especies" or g["estatus"] in taxa.THREATENED]
        return (["Nombre común", "Nombre científico", "Grupo", "Registros", "% de registros", "Obs", "Confirmadas por una persona", "Categoría nacional", "Cámaras"],
                [[g["comun"], g["cientifico"], g["clase"], g["registros"], round(100 * g["registros"] / R["registros"], 1), g["obs"], g["persona"],
                  f"{g['estatus']} · {IUCN.get(g['estatus'], '')}" if g["estatus"] else "", ", ".join(sorted(g["camaras"]))] for g in rows])
    if name == "actividad":
        return ["Hora", "Registros"], [[f"{h:02d}", v] for h, v in enumerate(R["horas"])]
    if name == "tendencia":
        return [R["paso"].capitalize(), "Registros"], [list(x) for x in R["tendencia"]]
    if name == "camaras":
        return ["Cámara", "Registros"], [list(x) for x in R["camaras"]]
    return (["Cámara", "Archivo", "Fecha y hora", "Especie", "Nombre científico", "Estado"],
            [[i["camera"], i["video"], f"{i['when']:%Y-%m-%d %H:%M:%S}" if i["when"] else "", i["taxon"]["nombre_comun"], i["taxon"]["nombre_cientifico"],
              {"persona": "Confirmada", "ia": "Hecha por la IA", "prediccion": "Predicción"}[_by(i)]] for i in sorted(R["animales"], key=lambda i: (str(i["when"] or ""), i["video"]))])


# ------------------------------------------------------------------ fotos
def _worth(i: dict) -> float:
    """Que tan util es la foto: el animal grande se reconoce, y cuenta mas si una persona confirmo la especie."""
    box = i.get("bbox") or [0, 0, .05, .05]
    return {"persona": 1.5, "ia": 1, "prediccion": .7}[_by(i)] * min(box[2] * box[3], .25) ** .5 * (.5 + float(i["score"] or 0) / 2)


class Photos:
    """Fotos ya protegidas. Un archivo con personas nunca entra al informe, ni difuminado."""

    def __init__(self, svc, folder: Path, R: dict):
        self.svc, self.folder, self.R = svc, folder, R

    def _allowed(self, video: str) -> bool:
        return video not in self.R["personas"] and not self.svc.props._has_person(self.folder, video)

    def crop(self, i: dict, width: int = 480) -> bytes | None:
        from .evidence import encode
        try:
            return encode(self.svc.ev.crop(self.folder, i["id"]), width, 84)[0] if self._allowed(i["video_id"]) else None
        except (AgentError, OSError, ValueError):
            return None

    def scene(self, i: dict, width: int = 1100) -> bytes | None:
        """El cuadro completo con el animal enmarcado, como en la revision."""
        from .evidence import draw, encode
        if not self._allowed(i["video_id"]):
            return None
        try:
            path = self.svc.ev.path(self.folder, i["video_id"])
            n = 0 if i["kind"] != "video" else max(1, int(i["frame_number"] or 1))
            img = self.svc.ev.protect(path, self.svc.ev.record(self.folder, path), self.svc.ev.frames(path, [n])[n])
            if img.shape[1] > width:                         # antes de rotular, para que el nombre se lea
                img = cv2.resize(img, (width, round(img.shape[0] * width / img.shape[1])), interpolation=cv2.INTER_AREA)
            if i.get("bbox"):
                sure = f" ({_pct(float(i['score']), 1).replace(' ', '')})" if _by(i) == "prediccion" and i.get("score") else ""
                img = draw(img, [(i["bbox"], f"a{i['animal']}: {i['taxon']['nombre_cientifico'] or 'animal'}{sure}", (120, 150, 30))])
            return encode(img, width, 86)[0]
        except (AgentError, OSError, ValueError, KeyError):
            return self.crop(i, width)

    def best(self, items: list[dict], make=None) -> tuple[dict, bytes] | None:
        order = sorted(items, key=_worth, reverse=True)
        return next(((i, jpeg) for i in order[:8] if (jpeg := (make or self.crop)(i))), None)

    def find(self, asked: str) -> dict | None:
        """Lo que la persona nombra: un recorte, un archivo (con o sin camara) o una especie."""
        text = str(asked).strip().replace("\\", "/")
        low, items = text.lower(), self.R["todos"]
        cam, _, name = low.rpartition("/")
        got = [i for i in items if i["id"].lower() == low or i["video_id"].lower() == low] or [
            i for i in items if i["video"].lower() == name and (not cam or cam.split("/")[0] == i["camera"].lower())] or [
            i for i in items if Path(i["video"]).stem.lower() == name]
        if not got and not re.search(r"\.\w{3,4}$", low):
            got = [i for i in items if _matches(i["taxon"], [_fold(text)])]
        hit = self.best(got, lambda i: b"x" if self._allowed(i["video_id"]) else None)
        return hit[0] if hit else None


def _caption(i: dict) -> str:
    return f"{i['taxon']['nombre_comun']} · {i['camera']} · {i['video']}" + (f" · {_date(i['when'])}, {i['when']:%H:%M}" if i["when"] else "")


def _key(R: dict, P: Photos, asked: str | None) -> dict | None:
    if asked:
        i = P.find(asked)
        shot = P.scene(i) if i else None
        if not shot:
            R["notas"].append(f"No pude usar «{asked}» como registro clave: no está o tiene personas.")
        else:
            return {"item": i, "foto": shot}
    order = sorted(R["especies"], key=lambda g: ("CR EN VU".split().index(g["estatus"]) if g["estatus"] in ("CR", "EN", "VU") and g["persona"] else 3, g["nivel"] != "especie", not g["persona"], -g["registros"]))
    for g in order[:5]:
        if hit := P.best(g["items"], P.scene):
            return {"item": hit[0], "foto": hit[1]}
    return None


def _story(R: dict, i: dict) -> list[str]:
    t = i["taxon"]
    g = next((g for g in R["especies"] if (g["comun"], g["cientifico"]) == (t["nombre_comun"], t["nombre_cientifico"])), None)
    out = [_state(i) + "."]
    if g:
        out.append(f"{_n(g['registros'], 'registro', 'registros')} en {_n(len(g['camaras']), 'cámara', 'cámaras')}.")
        if g["estatus"]:
            out.append(f"Lista nacional de especies amenazadas: {IUCN.get(g['estatus'], g['estatus'])} ({g['estatus']}).")
    return out


# ------------------------------------------------------------------ pagina (web, PDF e imagen)
CSS = """*{box-sizing:border-box}html{background:#fff}body{margin:0 auto;max-width:900px;font:14px/1.45 "Segoe UI",Roboto,Arial,sans-serif;color:%(INK)s;background:#fbfdfc;-webkit-print-color-adjust:exact;print-color-adjust:exact}
h1,h2,.big,.sci{font-family:Cambria,Georgia,serif;font-weight:700}h1{margin:0;font-size:29px;line-height:1.15;text-transform:uppercase}h2{margin:26px 0 12px;font-size:21px;line-height:1.2;break-after:avoid}p{margin:0}
""" + estilo.CSS.replace("%", "%%") + """
.head{background:%(DARK)s;color:#fff;border-bottom:4px solid %(LIGHT)s;padding:22px 44px 20px}.camp{font-size:16.5px;margin:5px 0 11px}
.chips{display:flex;flex-wrap:wrap;gap:8px}.chips span{border:1px solid rgba(255,255,255,.45);border-radius:7px;padding:3px 10px;font-size:13px}main{padding:4px 44px 18px}
.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin-top:18px}.kpi,.key{border:1px solid #c3d2cc;border-radius:12px;background:#f3f8f5;break-inside:avoid}.kpi{padding:12px 18px 14px}.big{font-size:44px;line-height:1.1;display:flex;justify-content:space-between;align-items:center}
.big small{font-size:25px;color:#72857e;font-weight:400}.cap{font-size:12.5px;text-transform:uppercase;margin:2px 0 7px;font-weight:600}.kpi p{font-size:12.5px;margin-top:8px;line-height:1.35}
.bar{height:11px;border-radius:6px;background:%(TRACK)s;position:relative;flex:1}.bar i{display:block;height:100%%;border-radius:6px;background:linear-gradient(90deg,%(DARK)s,%(END)s);min-width:3px}.kpi .bar{height:7px}
.sp{break-inside:avoid;margin:0 0 9px}.sp>summary,.row{display:grid;grid-template-columns:44px 176px 1fr 66px;gap:12px;align-items:center;list-style:none}.sp>summary::-webkit-details-marker{display:none}
.th{width:44px;height:44px;border-radius:7px;background:%(TRACK)s;object-fit:cover;display:block}.nm b{display:block;font-size:14.5px;font-weight:600;line-height:1.25;overflow-wrap:anywhere}.nm span{font-size:12.5px;color:%(MUTED)s}.lab{font-size:13px;margin-bottom:4px}.lab em{font-style:normal;color:%(MUTED)s}
.line{display:flex;align-items:center;gap:0}.pill{border:1px solid #dca970;background:#fbeedc;color:#7a4a12;border-radius:10px;padding:1px 9px;font-size:11px;text-transform:uppercase;white-space:nowrap;margin-left:8px}.ob{text-align:right;font-weight:600;font-size:14.5px;color:%(MID)s;white-space:nowrap}
.mini{display:flex;align-items:center;gap:10px;font-size:13px;margin-top:12px}.note{font-size:11.5px;color:%(MUTED)s;margin-top:8px;line-height:1.4}.key{display:grid;grid-template-columns:1fr 1fr;gap:22px;padding:11px;margin-top:20px}
.shot{position:relative;border-radius:8px;overflow:hidden;background:#111;align-self:start}.shot img{width:100%%;display:block}.shot span{position:absolute;font:12px Consolas,monospace;color:#fff;background:rgba(0,0,0,.6);padding:2px 6px;border-radius:3px}
.key .cap{font-size:14.5px;margin:8px 0}.sci{font-size:25px;font-style:italic;color:%(MID)s;line-height:1.15}.com{font-size:17px;margin-bottom:9px}.key p{font-size:13px;margin-bottom:5px}.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:18px;margin-top:20px}
.box{background:#eff5f2;border-left:4px solid #9fc2b5;border-radius:6px;padding:10px 14px 13px;break-inside:avoid;font-size:13px}.box b{display:block;font-size:14.5px;text-transform:uppercase;margin-bottom:5px;font-weight:600}.box p+p{margin-top:5px}
.ph{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}.p2x{grid-template-columns:1fr 1fr}.p1x{grid-template-columns:1fr}figure{margin:0;break-inside:avoid;font-size:12px;color:%(MUTED)s}figure img{width:100%%;aspect-ratio:16/9;object-fit:contain;background:#10221e;border-radius:8px;display:block;margin-bottom:4px}
.p1x img{aspect-ratio:auto;max-height:640px}.big2 .th{width:78px;height:78px}.big2 .sp>summary,.big2 .row{grid-template-columns:78px 176px 1fr 66px}.big1 .th{width:120px;height:120px}.big1 .sp>summary,.big1 .row{grid-template-columns:120px 170px 1fr 66px}.key.wide{grid-template-columns:1fr}.map{width:100%%;border-radius:10px;border:1px solid #c3d2cc;display:block}
.pie{display:flex;flex-wrap:wrap;gap:28px;align-items:center;break-inside:avoid}.leg{flex:1;min-width:240px}.leg div{display:grid;grid-template-columns:14px 1fr auto 62px;gap:9px;align-items:center;font-size:13px;padding:4px 0;border-bottom:1px solid #e3ebe7}.leg i{width:14px;height:14px;border-radius:3px}.leg b{font-weight:600}.leg em{font-style:normal;text-align:right;color:%(MUTED)s}section{break-inside:auto}section>svg{break-inside:avoid}
.h{display:grid;grid-template-columns:minmax(90px,210px) 1fr 46px;gap:12px;align-items:center;margin-bottom:7px;font-size:13px;break-inside:avoid}.h b{text-align:right;font-weight:600}svg{display:block;max-width:100%%}svg text{font:11px "Segoe UI",Arial,sans-serif;fill:%(MUTED)s}svg .v{fill:%(INK)s}
.tb{overflow-x:auto}table{border-collapse:collapse;width:100%%;font-size:12px}th{background:%(DARK)s;color:#fff;text-align:left;font-weight:600}td,th{padding:5px 8px;border-bottom:1px solid #dbe5e1;overflow-wrap:break-word;vertical-align:top}tr{break-inside:avoid}.n{text-align:right}
footer{margin:22px 44px 0;border-top:1px solid #c3d2cc;padding:10px 0 20px;text-align:center;font-size:12.5px}footer small{display:block;font-size:11px;color:%(MUTED)s;margin-top:2px}
.in{padding:10px 0 6px 56px;display:grid;gap:10px;font-size:13px}.pick{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 12px}.pick label{border:1px solid #b9cbc4;border-radius:14px;padding:3px 12px;font-size:13px;cursor:pointer;background:#fff}.r{position:absolute;opacity:0;pointer-events:none}.pan{display:none}
.zoom{cursor:zoom-in;display:block}.zoom input{position:absolute;opacity:0;pointer-events:none}
@media screen{.live summary{cursor:pointer;border-radius:8px}.live summary:hover{background:#eaf3ef}.live .nm b::after{content:" ▾";color:%(LIGHT)s;font-size:12px}.live [open]>summary .nm b::after{content:" ▴"}svg g:hover rect{opacity:.72}
.zoom input:checked+img{position:fixed;inset:0;width:100vw;height:100vh;object-fit:contain;background:rgba(5,20,17,.93);z-index:9;border-radius:0;margin:0;cursor:zoom-out}summary:focus-visible,.r:focus-visible+label,.zoom input:focus-visible+img{outline:2px solid %(LIGHT)s;outline-offset:2px}}
@media (max-width:640px){.mast,.head,main{padding-left:16px;padding-right:16px}.kpis,.key{grid-template-columns:1fr}.ph{grid-template-columns:1fr 1fr}.sp>summary{grid-template-columns:44px 1fr 60px}.sp .mid{grid-column:1/-1}.ob{grid-row:1;grid-column:3}h1{font-size:23px}footer{margin:16px}.in{padding-left:0}}
@page{size:A4;margin:11mm 0 7mm}@page:first{margin-top:0}@media print{body{max-width:none;background:#fff;zoom:.82}.pick{display:none}h2{margin:19px 0 10px}.key,.two{margin-top:15px}footer{margin-top:12px;padding:6px 0 0;break-inside:avoid}.sp{margin-bottom:7px}}"""


def _src(raw: bytes, kind: str = "jpeg") -> str:
    return f"data:image/{kind};base64,{base64.b64encode(raw).decode()}"


def _ring(part: float) -> str:
    c = 2 * 3.14159 * 19
    return (f'<svg width="48" height="48" viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="19" fill="none" stroke="{C.TRACK}" stroke-width="6"/>'
            f'<circle cx="24" cy="24" r="19" fill="none" stroke="{C.MID}" stroke-width="6" stroke-dasharray="{c * max(0, min(1, part)):.1f} {c:.1f}" transform="rotate(-90 24 24)"/></svg>')


def _bar(part: float) -> str:
    return f'<div class="bar"><i style="width:{100 * max(0, min(1, part)):.1f}%"></i></div>'


def _columns(rows: list[tuple], what: str = "registros", height: int = 150) -> str:
    """Columnas con su valor encima; al pasar el mouse dice cual es."""
    top, w, n = max([v for _, v in rows] or [1]) or 1, 810, max(1, len(rows))
    step, out = w / n, []
    every, wide = -(-n // max(1, int(w / 52))) if n != 24 else 1, min(step * .72, 46)
    for k, (name, v) in enumerate(rows):
        x, hgt = k * step + (step - wide) / 2, v / top * (height - 20)
        out.append(f'<g><title>{_e(name)}: {v} {what}</title><rect x="{k * step:.1f}" y="0" width="{step:.1f}" height="{height}" fill="transparent"/>'
                   + (f'<rect x="{x:.1f}" y="{height - hgt:.1f}" width="{wide:.1f}" height="{hgt:.1f}" rx="{min(3, wide / 3):.1f}" fill="{C.MID}"/>' if v else "")
                   + (f'<text class="v" x="{x + wide / 2:.1f}" y="{height - hgt - 5:.1f}" text-anchor="middle">{v}</text>' if v and n <= 31 else "")
                   + (f'<text x="{x + wide / 2:.1f}" y="{height + 15}" text-anchor="middle">{_e(name)}</text>' if k % every == 0 else "") + "</g>")
    return f'<svg viewBox="-12 0 {w + 24} {height + 20}" width="100%" role="img" aria-label="Gráfica de {what}">{"".join(out)}<line x1="0" x2="{w}" y1="{height}" y2="{height}" stroke="#b9cbc4"/></svg>'


def _spark(hours: list[int]) -> str:
    top = max(hours) or 1
    return ('<svg width="98" height="22" viewBox="0 0 98 22" aria-hidden="true">'
            + "".join(f'<rect x="{h * 4 + 1}" y="{20 - 18 * v / top:.1f}" width="3" height="{max(1, 18 * v / top):.1f}" fill="{C.LIGHT if v < top * .6 else C.MID}"/>' for h, v in enumerate(hours)) + "</svg>")


def _share(rows: list[tuple]) -> list[tuple]:
    """Una torta con muchas tajadas no se lee: las siete mayores y «Otros»."""
    rows = sorted(((a, v) for a, v in rows if v > 0), key=lambda r: -r[1])
    return rows if len(rows) <= len(SLICES) else [*rows[:len(SLICES) - 1], (f"Otros ({len(rows) - len(SLICES) + 1})", sum(v for _, v in rows[len(SLICES) - 1:]))]


def _pie(rows: list[tuple], what: str = "registros") -> str:
    rows, out, at = _share(rows), [], 0.0
    total = sum(v for _, v in rows)
    if not total:
        return "<p>No hay datos.</p>"
    for (name, v), color in zip(rows, SLICES):
        part = v / total
        (x0, y0), (x1, y1) = ((110 + 100 * math.sin(2 * math.pi * q), 110 - 100 * math.cos(2 * math.pi * q)) for q in (at, at + part))
        shape = '<circle cx="110" cy="110" r="100"' if part > .9999 else f'<path d="M110 110L{x0:.2f} {y0:.2f}A100 100 0 {int(part > .5)} 1 {x1:.2f} {y1:.2f}Z"'
        out.append(f'<g><title>{_e(name)}: {v:g} {_e(what)} ({_pct(v, total)})</title>{shape} fill="{color}" stroke="#fff" stroke-width="2"/></g>')
        at += part
    key = "".join(f'<div><i style="background:{c}"></i><span>{_e(a)}</span><b>{v:g}</b><em>{_pct(v, total)}</em></div>' for (a, v), c in zip(rows, SLICES))
    return f'<div class="pie"><svg viewBox="0 0 220 220" width="220" role="img" aria-label="Gráfica de torta">{"".join(out)}</svg><div class="leg">{key}</div></div>'


def _line(rows: list[tuple], what: str = "registros", height: int = 150) -> str:
    top, w, n = max([v for _, v in rows] or [1]) or 1, 810, max(1, len(rows))
    step, every = w / n, -(-n // 15) if n != 24 else 1
    dots = [(k * step + step / 2, height - v / top * (height - 22)) for k, (_, v) in enumerate(rows)]
    marks = "".join(f'<g><title>{_e(a)}: {v:g} {_e(what)}</title><rect x="{x - step / 2:.1f}" y="0" width="{step:.1f}" height="{height}" fill="transparent"/><circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{C.MID}" stroke="#fff" stroke-width="2"/>'
                    + (f'<text class="v" x="{x:.1f}" y="{y - 8:.1f}" text-anchor="middle">{v:g}</text>' if v and n <= 31 else "")
                    + (f'<text x="{x:.1f}" y="{height + 15}" text-anchor="middle">{_e(a)}</text>' if k % every == 0 else "") + "</g>" for k, ((a, v), (x, y)) in enumerate(zip(rows, dots)))
    return (f'<svg viewBox="-12 0 {w + 24} {height + 20}" width="100%" role="img" aria-label="Gráfica de {_e(what)}"><line x1="0" x2="{w}" y1="{height}" y2="{height}" stroke="#b9cbc4"/>'
            f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in dots)}" fill="none" stroke="{C.MID}" stroke-width="2"/>{marks}</svg>')


def _chart(rows: list[tuple], shape: str, what: str = "registros") -> str:
    if not any(v for _, v in rows):
        return "<p>No hay datos.</p>"
    return {"torta": _pie, "linea": _line, "columnas": _columns}.get(shape, lambda r, w: _hbars(r))(rows, what)


def figure(title: str, rows: list[tuple], shape: str) -> bytes:
    """Torta o linea como imagen, para Word, Excel y el chat."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.ticker import MaxNLocator
    pie = shape == "torta"
    fig = Figure(figsize=(9, 4), dpi=130, facecolor="white", layout=None if pie else "constrained")
    FigureCanvasAgg(fig)
    ax = fig.add_axes((.01, .04, .4, .84)) if pie else fig.add_subplot()
    if pie:
        rows = _share(rows)
        total = sum(v for _, v in rows) or 1
        wedges = ax.pie([v for _, v in rows], colors=SLICES[:len(rows)], startangle=90, counterclock=False, wedgeprops={"edgecolor": "white", "linewidth": 1.6})[0]
        ax.legend(wedges, [f"{a[:34]}: {v:g} ({_pct(v, total)})" for a, v in rows], loc="center left", bbox_to_anchor=(1.06, .5), frameon=False, fontsize=11, labelcolor=C.INK)
    else:
        ax.plot(range(len(rows)), [v for _, v in rows], color=C.MID, linewidth=2, marker="o", markersize=6, markeredgecolor="white")
        every = -(-len(rows) // 15) if len(rows) != 24 else 1
        ax.set_xticks(range(0, len(rows), every), [a for a, _ in rows][::every], fontsize=9, color=C.MUTED)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
        ax.yaxis.grid(True, color="#e1e8eb", linewidth=.8)
        ax.set_ylim(bottom=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=C.MUTED, length=0)
    if title:
        ax.set_title(title, loc="left", color=C.INK, fontsize=13, fontweight="bold")
    out = io.BytesIO()
    fig.savefig(out, format="png")
    return out.getvalue()


def _hbars(rows: list[tuple]) -> str:
    top = max([v for _, v in rows] or [1]) or 1
    return "".join(f'<div class="h" title="{_e(a)}: {v:g}"><span>{_e(a)}</span>{_bar(v / top)}<b>{v:g}</b></div>' for a, v in rows)


def _grid(cols: list[str], rows: list[list]) -> str:
    if not rows:
        return "<p>No hay datos.</p>"
    num = [all(isinstance(r[k], (int, float)) or r[k] == "" for r in rows) for k in range(len(cols))]
    cell = lambda tag, v, k: f'<{tag}{" class=n" if num[k] else ""}>{_e(v)}</{tag}>'                                          # noqa: E731
    more = f'<p class="note">Se muestran {MAX_ROWS} de {len(rows)} filas. Pida la versión en Excel para tenerlas todas.</p>' if len(rows) > MAX_ROWS else ""
    return ('<div class="tb"><table><thead><tr>' + "".join(cell("th", c, k) for k, c in enumerate(cols)) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(cell("td", v, k) for k, v in enumerate(r)) + "</tr>" for r in rows[:MAX_ROWS]) + f"</tbody></table></div>{more}")


def _figures(pics: list[tuple[bytes, str]], live: bool, per: int = 3) -> str:
    img = lambda j, t: f'<img src="{_src(j)}" alt="{_e(t)}">'                                                                # noqa: E731
    return f'<div class="ph p{per}x">' + "".join(f'<figure>{f"""<label class="zoom"><input type="checkbox" aria-label="Ampliar foto">{img(j, t)}</label>""" if live else img(j, t)}'
                                                 f'<figcaption>{_e(t)}</figcaption></figure>' for j, t in pics) + "</div>"


def _species_html(R: dict, live: bool) -> str:
    hide, big = R["ocultar"], SIZES[R["tamano"]]
    share = lambda g: "" if "porcentajes" in hide else f" ({_pct(g['registros'], R['registros'])})"                       # noqa: E731
    if not R["especies"]:
        return "<p>Todavía no hay especies identificadas con esos filtros.</p>"
    shown, rest, total, out = R["mostradas"], R["resto"], R["registros"], []
    top = max([g["registros"] for g in shown] + [sum(g["registros"] for g in rest)])

    def row(g, img, extra=""):
        pill = f'<span class="pill">{_e(g["estatus"])} • {_e(IUCN.get(g["estatus"], ""))}</span>' if g.get("estatus") else ""
        name = (g["cientifico"], g["comun"]) if g["cientifico"] else (g["comun"], "")
        return (f'{img}<div class="nm"><b>{_e(name[0])}</b><span>{_e(name[1])}</span></div><div class="mid"><div class="lab">{_n(g["registros"], "registro", "registros")}{share(g)}'
                f'{f" <em>· {_e(extra)}</em>" if extra else ""}</div><div class="line">{_bar(g["registros"] / top)}{pill}</div></div><div class="ob">{"" if "obs" in hide else str(g["obs"]) + " obs"}</div>')
    classes = sorted({g["clase"] for g in shown})
    if live and len(classes) > 1:
        rule = "".join(f'#cl{k}:checked~.rows>.sp:not(.c{k}){{display:none}}' for k in range(len(classes)))
        lit = "".join(f'#cl{k}:checked~.pick>[for=cl{k}],' for k in range(len(classes))) + "#cla:checked~.pick>[for=cla]"
        out.append(f'<style>{rule}{lit}{{background:{C.MID};color:#fff}}</style><input class="r" type="radio" name="cl" id="cla" checked>'
                   + "".join(f'<input class="r" type="radio" name="cl" id="cl{k}">' for k in range(len(classes)))
                   + '<div class="pick"><label for="cla">Todas</label>' + "".join(f'<label for="cl{k}">{_e(c)}</label>' for k, c in enumerate(classes)) + "</div>")
    out.append(f'<div class="rows{" live" if live else ""}">')
    for g in shown:
        img = f'<img class="th" src="{_src(g["mini"])}" alt="">' if g.get("mini") else '<span class="th"></span>'
        inner = ""
        if live:
            days = f"Del {_date(g['dias'][0])} al {_date(g['dias'][-1])}. " if g["dias"] else ""
            inner = (f'<div class="in"><p>{_e(days)}{_e(_n(g["persona"], "obs confirmada", "obs confirmadas"))} por una persona, {g["ia"]} por la IA y {g["prediccion"]} por confirmar.</p>'
                     f'<div><p class="note">Registros por hora del día</p>{_columns([(f"{h:02d}", v) for h, v in enumerate(g["horas"])], height=70)}</div>'
                     f'<div><p class="note">Registros por cámara</p>{_hbars(g["camaras"].most_common(12))}</div>{_figures(g["fotos"], True, big) if g.get("fotos") else ""}</div>')
        body = row(g, "<span></span>" if "miniaturas" in hide else img, "" if "sin_confirmar" in hide else _loose(g))
        out.append(f'<details class="sp c{classes.index(g["clase"])}"><summary>{body}</summary>{inner}</details>' if live else f'<div class="sp"><div class="row">{body}</div></div>')
    out.append("</div>")
    if rest:
        other = {"cientifico": "", "comun": f"Otras {len(rest)}", "registros": sum(g["registros"] for g in rest), "obs": sum(g["obs"] for g in rest)}
        body = row(other, '<span class="th"></span>', "" if live else ", ".join(g["comun"] for g in rest[:3]) + ("…" if len(rest) > 3 else ""))
        out.append(f'<div class="live"><details class="sp"><summary>{body}</summary><div class="in">{_hbars([(g["comun"], g["registros"]) for g in rest])}</div></details></div>' if live
                   else f'<div class="sp"><div class="row">{body}</div></div>')
    if any(R["horas"]) and "actividad_circadiana" not in hide:
        out.append(f'<div class="mini">{_spark(R["horas"])}<span>Actividad circadiana: {"pico " + R["pico"] if R["pico"] else "aún hay pocos registros para hablar de un pico"}</span></div>')
    return f'<div class="big{big}">{"".join(out)}</div>' + ("" if "nota" in hide else f'<p class="note">{NOTE}</p>')


def _activity_html(R: dict, live: bool) -> str:
    if not any(R["horas"]):
        return "<p>Los archivos no tienen hora de captura.</p>"
    views = [("Todas", R["horas"]), *([(g["comun"], g["horas"]) for g in R["mostradas"]] if live else [])]
    draw = lambda h: _columns([(f"{k:02d}", v) for k, v in enumerate(h)])                                                    # noqa: E731
    note = f'<p class="note">Hora local de la cámara. {"Mayor actividad: " + R["pico"] + "." if R["pico"] else ""}</p>'
    if len(views) < 3:
        return draw(R["horas"]) + note
    ids = range(len(views))
    css = "".join(f"#ac{k}:checked~.p{k}{{display:block}}" for k in ids) + ",".join(f"#ac{k}:checked~.pick>[for=ac{k}]" for k in ids) + f"{{background:{C.MID};color:#fff}}@media print{{.pan{{display:none!important}}.p0{{display:block!important}}}}"
    return (f"<div><style>{css}</style>" + "".join(f'<input class="r" type="radio" name="ac" id="ac{k}"{" checked" if not k else ""}>' for k in ids) + '<div class="pick">'
            + "".join(f'<label for="ac{k}">{_e(v[0])}</label>' for k, v in enumerate(views)) + "</div>" + "".join(f'<div class="pan p{k}">{draw(v[1])}</div>' for k, v in enumerate(views)) + f"</div>{note}")


def _part_html(p: dict, live: bool) -> str:
    head = f'<h2>{_e(p["titulo"])}</h2>' if p["titulo"] else ""
    if p["tipo"] == "texto":
        return head + "".join(f"<p>{_e(t)}</p>" for t in p["texto"].split("\n") if t.strip())
    if p["tipo"] == "libre":
        return f'{head}<div class="free">{p["html"]}</div>'
    if p["tipo"] == "tabla" or not p["filas"]:
        return head + _grid(p["columnas"], p["filas"])
    return head + _chart(*_shape(p), p["columnas"][-1].lower())


def _shape(p: dict) -> tuple[list[tuple], str]:
    rows = [(str(r[0]) or "sin dato", _number(r[-1])) for r in p["filas"]]
    return rows, p.get("forma") or ("columnas" if _is_time(rows) else "barras")


TAGS = set("div span p b strong i em u small br hr h3 h4 ul ol li table thead tbody tr th td svg g path rect circle ellipse line polyline polygon text tspan title defs lineargradient stop".split())
ATTRS = set("style class width height viewbox x y x1 y1 x2 y2 cx cy r rx ry d points fill stroke stroke-width stroke-dasharray stroke-linecap opacity transform text-anchor font-size font-weight colspan rowspan offset stop-color id role aria-label".split())


class _Clean(HTMLParser):
    """Lo que dibuja la IA en un bloque libre: solo figuras, textos y tablas. Ni programas, ni enlaces, ni nada de fuera."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.open, self.mute = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "iframe", "object", "template"):
            self.mute += 1
        if self.mute or tag not in TAGS:
            return
        bad = re.compile(r"(?i)url\s*\(|expression|@import|position\s*:|javascript:|\\\\")
        good = "".join(f' {k}="{_e(v)}"' for k, v in attrs if k in ATTRS and v is not None and not bad.search(v))
        self.out.append(f"<{'linearGradient' if tag == 'lineargradient' else tag}{good.replace(' viewbox=', ' viewBox=')}>")
        if tag not in ("br", "hr"):
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "iframe", "object", "template"):
            self.mute = max(0, self.mute - 1)
        elif not self.mute and tag in self.open:
            while True:
                last = self.open.pop()
                self.out.append(f"</{'linearGradient' if last == 'lineargradient' else last}>")
                if last == tag:
                    break

    def handle_data(self, data):
        if not self.mute:
            self.out.append(_e(data))


def clean(text: str) -> str:
    c = _Clean()
    c.feed(str(text or "")[:60000])
    c.close()
    return "".join(c.out) + "".join(f"</{t}>" for t in reversed(c.open))


def _number(v):
    from .files import _num
    n = _num(v) or 0
    return int(n) if float(n).is_integer() else round(n, 2)


def _is_time(rows: list[tuple]) -> bool:
    return len(rows) > 2 and all(re.fullmatch(r"\d{1,2}|\d{4}-\d{2}(-\d{2})?", a) for a, _ in rows)


def _camp(R: dict) -> str:
    return " • ".join(x for x in (f"Campaña: {R['campana']}", organizacion.label()) if x)


def _tech(R: dict) -> str:
    return f"crAIX v{__version__} • MegaDetector y SpeciesNet" + (f" • {R['agente']}" if R["agente"] else "") + f" • ID proceso: {R['proceso']} • {R['creado']}"


def _chips(R: dict) -> list[str]:
    return [f"ID: {R['codigo']}", f"Período: {R['periodo']}", *([] if "filtros" in R["ocultar"] else R["filtros"])]


def _said(R: dict) -> tuple[str, str]:
    return ("Análisis de INGA (IA)", R["analisis"]) if R["analisis"] else ("Resumen de los datos", _summary(R))


def _methods(R: dict) -> list[str]:
    """Con que se hizo, para poder repetirlo o citarlo. Solo lo que crAIX sabe que hizo."""
    m, num = R["metodo"], lambda v: f"{v:g}".replace(".", ",")
    return [f"Detección: MegaDetector v5a, con puntaje mínimo de {num(m['deteccion'])}. Cada archivo cuenta el máximo de animales visibles a la vez.",
            f"Identificación: SpeciesNet {m['version']}, con puntaje mínimo de {num(m['especies'])} y geocerca de {m['pais']}. Por debajo de ese puntaje se informa el género, la familia o el orden.",
            f"Verificación: {R['validados']} de {len(R['archivos'])} archivos revisados por una persona. Las predicciones sin confirmar se señalan aparte.",
            "Registro: archivo en que aparece una especie. No equivale a un individuo ni a un evento independiente, y no estima abundancia ni densidad.",
            "Beery, S., Morris, D. y Yang, S. (2019). Efficient Pipeline for Camera Trap Image Review. arXiv:1907.06772.",
            "Gadot, T. et al. (2024). To crop or not to crop: Comparing whole-image and cropped classification on a large dataset of camera trap images. IET Computer Vision."]


def _name(R: dict, b: dict) -> str:
    return b.get("titulo") or TITLES[b["tipo"]] + (f" (por {R['paso']})" if b["tipo"] == "tendencia" else "")


def _rows(R: dict, s: str) -> list[tuple]:
    return {"especies": lambda: [(g["comun"], g["registros"]) for g in R["especies"]], "actividad": lambda: [(f"{h:02d}", v) for h, v in enumerate(R["horas"])],
            "tendencia": lambda: R["tendencia"], "camaras": lambda: R["camaras"]}[s]()


# Cientifica: papel blanco, letra con remates, secciones numeradas y tablas de tres lineas, como en una revista.
PAPER = """body{font:14.5px/1.55 Cambria,Georgia,"Times New Roman",serif;background:#fff;counter-reset:s}.head{background:none;color:%(INK)s;border:0;border-top:1.5px solid %(INK)s;border-bottom:.75px solid %(INK)s;margin:0 44px;padding:16px 0 14px}
h1{text-transform:none;font-size:27px}h2{font-size:18px;border:0}h2::before,.box>b::before,.key .cap::before{counter-increment:s;content:counter(s) ". "}.camp{font-size:14.5px}.chips{gap:4px 22px}.chips span{border:0;padding:0;font-size:13px;color:%(MUTED)s}
.kpi,.key{background:none;border-radius:0;border:0;border-top:1px solid %(INK)s}.kpi{padding:10px 2px}.kpi svg,.kpi .bar{display:none}.big{font-size:32px}.cap,.box b{text-transform:none;font-size:14px}.bar,.bar i{border-radius:0}.bar i{background:%(MID)s}.key{padding:12px 0}
.two{display:block}.box{background:none;border:0;padding:0;margin-top:18px;font-size:14.5px}.box b,.key .cap{font-size:18px;font-weight:700;margin-bottom:6px}.th,.shot,figure img,.map{border-radius:0}.pill{background:none;border-radius:0}
table{border-top:1.5px solid %(INK)s;border-bottom:1.5px solid %(INK)s}th{background:none;color:%(INK)s;border-bottom:.75px solid %(INK)s}td{border:0}.refs p{font-size:12.5px;margin-bottom:5px}"""

# La pagina nunca trae nada de afuera ni ejecuta programas, aunque un bloque libre lo intente.
LOCKED = "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none';img-src data:;style-src 'unsafe-inline'\">"


def _css() -> str:
    return CSS % C + (PAPER % C if estilo.scientific() else "")


def page(R: dict, live: bool) -> str:
    out, boxes = [], []
    for b in R["bloques"]:
        s = b["tipo"]
        if s == "indicadores":
            cards = _cards(R)
            out.append((f"<h2>{_e(b['titulo'])}</h2>" if b.get("titulo") else "") + f'<div class="kpis"{f""" style="grid-template-columns:repeat({len(cards)},1fr)" """ if len(cards) < 3 else ""}>' + "".join(
                f'<div class="kpi"><div class="big"><span>{_e(c["valor"])}{f"""<small> / {_e(c["de"])}</small>""" if c.get("de") else ""}</span>{_ring(c["parte"])}</div>'
                f'<div class="cap">{_e(c["nombre"])}</div>{_bar(c["parte"])}<p>{_e(c["nota"])}</p></div>' for c in cards) + "</div>")
        elif s == "registro_clave":
            if not R["clave"]:
                continue
            i, t = R["clave"]["item"], R["clave"]["item"]["taxon"]
            img = f'<img src="{_src(R["clave"]["foto"])}" alt="{_e(_caption(i))}">'
            wide = " wide" if SIZES[b.get("tamano") or R["tamano"]] < 3 else ""
            out.append(f'<div class="key{wide}"><div class="shot">{f"""<label class="zoom"><input type="checkbox" aria-label="Ampliar foto">{img}</label>""" if live else img}<span style="right:6px;top:6px">{_e(i["camera"])}</span>'
                       + (f'<span style="left:6px;top:6px">{_date(i["when"])} {i["when"]:%H:%M:%S}</span>' if i["when"] else "") + f'</div><div><div class="cap">{_e(b.get("titulo") or "Registro clave")}</div>'
                       f'<div class="sci">{_e(t["nombre_cientifico"] or t["nombre_comun"])}</div><div class="com">{_e(t["nombre_comun"]) if t["nombre_cientifico"] else ""}</div>{"".join(f"<p>{_e(x)}</p>" for x in _story(R, i))}<p class="note">{_e(i["camera"])} · {_e(i["video"])}</p></div></div>')
        elif s in ("analisis", "estatus"):
            name, text = _said(R) if s == "analisis" else ("Estatus de la campaña", _status(R))
            box = f'<div class="box"><b>{_e(b.get("titulo") or name)}</b>{"".join(f"<p>{_e(x)}</p>" for x in text.splitlines() if x.strip())}</div>'
            if boxes and out[-1] is boxes[-1]:               # seguidas: van lado a lado
                out[-1] = boxes[-1] = boxes[-1][:-6] + box + "</div>"
            else:
                boxes.append(f'<div class="two">{box}</div>')
                out.append(boxes[-1])
        elif s == "metodos":
            out.append(f'<section class="refs"><h2>{_e(_name(R, b))}</h2>{"".join(f"<p>{_e(x)}</p>" for x in _methods(R))}</section>')
        elif s in FREE:
            out.append(f"<section>{_part_html(b['listo'], live)}</section>")
        elif s == "fotos":
            out.append(f'<section><h2>{_e(_name(R, b))}</h2>{_figures(b["listo"], live, SIZES[b.get("tamano") or R["tamano"]])}</section>' if b["listo"] else "")
        elif s == "mapa":
            m = b["listo"]
            body = f'<img class="map" src="{_src(m["imagen"])}" alt="Mapa de las cámaras">' if m["imagen"] else ""
            out.append(f'<div class="box" style="background:none;border:0;padding:0"><h2>{_e(_name(R, b))}</h2>{body}<p class="note">{_e(m["nota"])}</p></div>')
        else:
            if b.get("forma") and s in ("especies", "actividad", "tendencia", "camaras") and (s, b["forma"]) not in (("especies", "barras"), ("actividad", "columnas")):
                body = _chart(_rows(R, s), b["forma"])
            else:
                body = {"especies": lambda: _species_html(R, live), "actividad": lambda: _activity_html(R, live), "camaras": lambda: _hbars(R["camaras"]) or "<p>No hay registros.</p>",
                        "tendencia": lambda: _columns(R["tendencia"]) if R["tendencia"] else "<p>Los archivos no tienen fecha de captura.</p>"}.get(s, lambda: _grid(*_tables(R, s)))()
            out.append(f"<section><h2>{_e(_name(R, b))}</h2>{body}</section>")
    chips = "".join(f"<span>{_e(c)}</span>" for c in _chips(R))
    return idioma.page(estilo.recolor(
            f'<!doctype html><html lang="es"><head><meta charset="utf-8">{LOCKED}<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(R["titulo"])}</title><style>{_css()}</style></head><body>'
            f'{estilo.mast()}<div class="head"><h1>{_e(R["titulo"])}</h1><p class="camp">{_e(_camp(R))}</p><div class="chips">{chips}</div></div><main>{"".join(out)}</main>'
            f"<footer>{estilo.signature()}<small>{_e(_tech(R))}</small></footer></body></html>"))


# ------------------------------------------------------------------ Word
def _paint(kind: str, part: float, size: tuple[int, int]) -> bytes:
    """Barra o anillo del diseño como imagen: Word no sabe dibujarlos."""
    from PIL import Image, ImageDraw
    k, (w, h) = 4, size
    im = Image.new("RGBA", (w * k, h * k), (255, 255, 255, 0))
    d, part = ImageDraw.Draw(im), max(0.0, min(1.0, part))
    if kind == "ring":
        box = (3 * k, 3 * k, (w - 3) * k, (h - 3) * k)
        d.arc(box, 0, 360, C.TRACK, 6 * k)
        if part:
            d.arc(box, -90, -90 + 360 * part, C.MID, 6 * k)
    else:
        d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), h * k // 2, C.TRACK)
        if part:
            a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (C.DARK, C.DARK if estilo.scientific() else C.END))
            long = max(h * k, int(w * k * part))
            strip = Image.new("RGB", (long, 1))
            strip.putdata([tuple(round(x + (y - x) * p / long) for x, y in zip(a, b)) for p in range(long)])
            mask = Image.new("L", (long, h * k), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, long - 1, h * k - 1), h * k // 2, 255)
            im.paste(strip.resize((long, h * k)), (0, 0), mask)
    out = io.BytesIO()
    im.resize((w * 2, h * 2), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()


def _docx(R: dict, out: Path) -> None:
    from . import reports
    from .stats import _bars
    W = 9906                                                 # ancho util de la hoja, en veinteavos de punto
    pics: list[tuple[str, bytes]] = []
    hx = lambda c: c.lstrip("#").upper()                                                                                   # noqa: E731

    def run(text, size=20, bold=False, color="", font="", italic=False, caps=False):
        font = font or serif
        face = f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>' if font else ""
        return (f'<w:r><w:rPr>{face}{"<w:b/>" if bold else ""}{"<w:i/>" if italic else ""}{"<w:caps/>" if caps else ""}<w:color w:val="{hx(color or C.INK)}"/><w:sz w:val="{size}"/></w:rPr>'
                f'<w:t xml:space="preserve">{reports.xml(text)}</w:t></w:r>')

    def para(*runs, after=60, align="", keep=False, before=0):
        return (f'<w:p><w:pPr>{"<w:keepNext/>" if keep else ""}<w:spacing w:before="{before}" w:after="{after}"/>{f"""<w:jc w:val="{align}"/>""" if align else ""}<w:rPr><w:sz w:val="8"/></w:rPr></w:pPr>{"".join(runs)}</w:p>')

    def pic(raw, ext, cm):
        return f"<w:r>{reports.picture(pics, raw, ext, cm)}</w:r>"

    def cell(inner, width, fill="", mid=False, pad=None):
        edge = f'<w:tcMar><w:top w:w="{pad}" w:type="dxa"/><w:left w:w="{pad}" w:type="dxa"/><w:bottom w:w="{pad}" w:type="dxa"/><w:right w:w="{pad}" w:type="dxa"/></w:tcMar>' if pad is not None else ""
        shade = f'<w:shd w:val="clear" w:color="auto" w:fill="{hx(fill)}"/>' if fill else ""
        return f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}{edge}{"<w:vAlign w:val=" + chr(34) + "center" + chr(34) + "/>" if mid else ""}</w:tcPr>{inner}</w:tc>'

    def table(rows, widths, line="", indent=0, gap=True, head=False, only=""):
        sides = ("top", "left", "bottom", "right", "insideH", "insideV")
        edge = "".join(f'<w:{s} w:val="{"single" if line and (not only or s in only.split()) else "nil"}" w:sz="{24 if only else 4}" w:space="0" w:color="{hx(line or "#ffffff")}"/>' for s in sides)
        body = "".join(f'<w:tr><w:trPr><w:cantSplit/>{"<w:tblHeader/>" if head and not k else ""}</w:trPr>{r}</w:tr>' for k, r in enumerate(rows))
        return (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:tblInd w:w="{indent}" w:type="dxa"/><w:tblBorders>{edge}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr>'
                f'<w:tblGrid>{"".join(f"""<w:gridCol w:w="{w}"/>""" for w in widths)}</w:tblGrid>{body}</w:tbl>' + (para(run("", 8), after=0) if gap else ""))
    paper, count = estilo.scientific(), iter(range(1, 200))
    serif, soft = ("Cambria", "") if paper else ("", "#f3f8f5")
    title = lambda t: para(run(f"{next(count)}. {t}" if paper else t, 26 if paper else 28, True, font="Cambria"), before=160, after=100, keep=True)           # noqa: E731
    small = lambda t, **k: para(run(t, 16, color=C.MUTED), **k)                                                               # noqa: E731

    def hbars(rows):
        top = max([v for _, v in rows] or [1]) or 1
        return table([cell(para(run(a, 18), after=20), 2900, mid=True) + cell(para(pic(_paint("bar", v / top, (420, 11)), "png", 10.2), after=20), 6100, mid=True)
                      + cell(para(run(f"{v:g}", 18, True), align="right", after=20), 906, mid=True) for a, v in rows], [2900, 6100, 906])

    def grid(cols, rows):
        if not rows:
            return para(run("No hay datos."))
        w, size = W // len(cols), 17 if len(cols) <= 6 else 14
        made = [("".join(cell(para(run(c, size, True, "" if paper else "#ffffff"), after=0), w, "" if paper else C.DARK) for c in cols))] + ["".join(cell(para(run(v, size), after=0), w) for v in r) for r in rows[:MAX_ROWS]]
        return table(made, [w] * len(cols), "#c9d8d2", head=True, only="top bottom insideH" if paper else "") + (small(f"Se muestran {MAX_ROWS} de {len(rows)} filas. Pida la versión en Excel para tenerlas todas.") if len(rows) > MAX_ROWS else "")

    def photos(items, per=3):
        w = W // per
        cells = [cell(para(pic(j, "jpeg", {3: 5.4, 2: 8.3, 1: 16.9}[per]), after=20) + small(t), w) for j, t in items]
        cells += [cell(para(), w)] * (-len(cells) % per)
        return table(["".join(cells[k:k + per]) for k in range(0, len(cells), per)], [w] * per) if items else para(run("No hay fotos para mostrar."))

    def columns(name, rows, note=""):
        return para(pic(_bars(idioma.t(name), idioma.t(note), [(a, v) for a, v in rows], False, C.MID), "png", 17), after=80)

    on = "" if paper else "#ffffff"
    intro = (para(run(R["titulo"], 36, True, on, "Cambria", caps=not paper), before=60, after=40) + para(run(_camp(R), 22, color=on), after=80)
             + para(run("   |   ".join(_chips(R)), 18, color=C.MUTED if paper else on), after=60))
    body = [table([cell(intro, W, "" if paper else C.DARK, pad=40 if paper else 160)], [W], C.INK if paper else "", only="top bottom" if paper else "")]
    boxes: list[str] = []

    def flush():
        if boxes:
            w = W // len(boxes)
            body.append(table(["".join(boxes)], [w] * len(boxes), "#9fc2b5", only="left insideV"))
            boxes.clear()
    texts = [b for b in R["bloques"] if b["tipo"] in ("analisis", "estatus")]

    def chart(rows, shape):
        if not any(v for _, v in rows):
            return para(run("No hay datos."))
        return para(pic(figure("", rows, shape), "png", 17), after=80) if shape in ("torta", "linea") else columns("", rows) if shape == "columnas" else hbars(rows)
    for b in R["bloques"]:
        s = b["tipo"]
        if s not in ("analisis", "estatus"):
            flush()
        if s == "indicadores":
            cards = _cards(R)
            body.append(title(b["titulo"]) if b.get("titulo") else "")
            for at in range(0, len(cards), 3):
              trio = cards[at:at + 3]
              w = W // len(trio)
              body.append(table(["".join(cell(table([cell(para(run(c["valor"], 56, True, font="Cambria"), *([run(f" / {c['de']}", 30, color=C.MUTED, font="Cambria")] if c.get("de") else []), after=0), 2250, soft, True, 0)
                                                         + cell(para(pic(_paint("ring", c["parte"], (48, 48)), "png", 1.1), align="right", after=0), 750, soft, True, 0)], [2250, 750], gap=False)
                                                  + para(run(c["nombre"], 18, True, caps=not paper), after=50) + para(pic(_paint("bar", c["parte"], (260, 7)), "png", 5.2), after=60) + para(run(c["nota"], 17), after=20),
                                                  w, soft, pad=140) for c in trio)], [w] * len(trio), "#c3d2cc"))
        elif b.get("forma") and s in ("especies", "actividad", "tendencia", "camaras") and (s, b["forma"]) != ("especies", "barras"):
            body += [title(_name(R, b)), chart(_rows(R, s), b["forma"])]
        elif s == "mapa":
            body += [title(_name(R, b)), para(pic(b["listo"]["imagen"], "jpeg", 17), after=40) if b["listo"]["imagen"] else "", small(b["listo"]["nota"], after=120)]
        elif s == "especies":
            body.append(title(_name(R, b)))
            hide, (cm, tw) = R["ocultar"], {3: (1.15, 820), 2: (2, 1300), 1: (3, 1850)}[SIZES[R["tamano"]]]
            rest, rows = R["resto"], [*R["mostradas"]]
            if rest:
                rows.append({"cientifico": f"Otras {len(rest)}", "comun": ", ".join(g["comun"] for g in rest[:3]) + ("…" if len(rest) > 3 else ""), "registros": sum(g["registros"] for g in rest), "obs": sum(g["obs"] for g in rest), "persona": None, "estatus": ""})
            top = max([g["registros"] for g in rows] or [1])
            made = [cell(para(pic(g["mini"], "jpeg", cm), after=0) if g.get("mini") and "miniaturas" not in hide else para(after=0), tw, "" if g.get("mini") or "miniaturas" in hide else "#eef4f1", True, 40)
                    + cell(para(run(g["cientifico"] or g["comun"], 20, True), after=0) + para(run(g["comun"] if g["cientifico"] else "", 17, color=C.MUTED), after=0), 2350, mid=True)
                    + cell(para(run(f"{_n(g['registros'], 'registro', 'registros')}" + ("" if "porcentajes" in hide else f" ({_pct(g['registros'], R['registros'])})"), 18), *([run(f"  · {_loose(g)}", 16, color=C.MUTED)] if g["persona"] is not None and "sin_confirmar" not in hide and _loose(g) else []), after=30)
                           + para(pic(_paint("bar", g["registros"] / top, (330, 11)), "png", 8 - (tw - 820) / 567), after=0), 5570 - tw, mid=True)
                    + cell((para(run(f"{g['estatus']} • {IUCN.get(g['estatus'], '')}", 14, True, "#7a4a12", caps=True), align="right", after=0) if g["estatus"] else "") + para(run("" if "obs" in hide else f"{g['obs']} obs", 20, True, C.MID), align="right", after=0), 1986, mid=True) for g in rows]
            body.append(table(made, [tw, 2350, 5570 - tw, 1986]) if made else para(run("Todavía no hay especies identificadas con esos filtros.")))
            body.append(small((f"Actividad circadiana: pico {R['pico']}. " if R["pico"] and "actividad_circadiana" not in hide else "") + ("" if "nota" in hide else NOTE), after=140))
        elif s == "registro_clave" and R["clave"]:
            i, t = R["clave"]["item"], R["clave"]["item"]["taxon"]
            words = para(run(b.get("titulo") or "Registro clave", 20, True, caps=not paper), after=80) + para(run(t["nombre_cientifico"] or t["nombre_comun"], 32, True, C.MID, "Cambria", True), after=20) + (
                para(run(t["nombre_comun"], 22), after=100) if t["nombre_cientifico"] else "") + "".join(para(run(x, 18)) for x in _story(R, i))
            words += small(" · ".join([i["camera"], *([f"{_date(i['when'])}, {i['when']:%H:%M:%S}"] if i["when"] else []), i["video"]]))
            if SIZES[b.get("tamano") or R["tamano"]] < 3:
                body.append(table([cell(para(pic(R["clave"]["foto"], "jpeg", 16.9), after=80) + words, W, soft, pad=120)], [W]))
                continue
            body.append(table([cell(para(pic(R["clave"]["foto"], "jpeg", 8.6), after=0), 5160, soft, pad=120) + cell(words, 4746, soft, pad=120)], [5160, 4746]))
        elif s in ("analisis", "estatus"):
            name, text = _said(R) if s == "analisis" else ("Estatus de la campaña", _status(R))
            if paper:
                body += [title(b.get("titulo") or name), *(para(run(x)) for x in text.splitlines() if x.strip())]
                continue
            boxes.append(cell(para(run(b.get("titulo") or name, 20, True, caps=True), after=50) + "".join(para(run(x, 18)) for x in text.splitlines() if x.strip()), W // len(texts), "#eff5f2", pad=140))
        elif s == "actividad":
            body.append((title(_name(R, b)) if paper else "") + columns("" if paper else _name(R, b), [(f"{h:02d}", v) for h, v in enumerate(R["horas"])], "Hora local de la cámara." + (f" Mayor actividad: {R['pico']}." if R["pico"] else "")) if any(R["horas"]) else "")
        elif s == "tendencia":
            body.append((columns if len(R["tendencia"]) <= 16 else lambda n, r: title(n) + grid([R["paso"].capitalize(), "Registros"], [x for x in r if x[1]]))(_name(R, b), R["tendencia"]) if R["tendencia"] else "")
        elif s == "camaras":
            body += [title(_name(R, b)), hbars(R["camaras"])]
        elif s == "fotos":
            body += [title(_name(R, b)), photos(b["listo"], SIZES[b.get("tamano") or R["tamano"]])] if b["listo"] else []
        elif s == "metodos":
            body += [title(_name(R, b)), *(para(run(x, 18)) for x in _methods(R))]
        elif s in TITLES:
            body += [title(_name(R, b)), grid(*_tables(R, s))]
        elif s in FREE:
            p = b["listo"]
            body.append(title(p["titulo"]) if p["titulo"] else "")
            if s == "texto":
                body += [para(run(t)) for t in p["texto"].split("\n") if t.strip()]
            elif s == "libre":
                body.append(para(pic(_free_image(p["html"]), "png", 17), after=80))
            else:
                body.append(grid(p["columnas"], p["filas"]) if s == "tabla" or not p["filas"] else chart(*_shape(p)))
    flush()
    extra = estilo.active()["pie"]
    body.append(small(_tech(R), align="center", before=160, after=0))
    shown, pics = pics, []
    logo = estilo.logo()
    from PIL import Image
    with Image.open(io.BytesIO(logo)) as im:
        wide = min(6.5, 2 * im.width / im.height)            # 2 cm de alto, sin pasar de 6,5 de ancho
    words = estilo.active()["lema"]
    band = table([cell(para(pic(logo, "png", wide), after=0), 4200, mid=True) + cell(para(run(words, 18), align="right", after=0), W - 4200, mid=True)], [4200, W - 4200])
    top, pics = (band, pics), []
    foot = (para(run(extra, 16, color=C.MUTED), align="center", after=20) if extra else "") + para(
        run(estilo.MADE + " ", 15, color=C.MUTED), pic(estilo.mark(), "png", .42), run(" crAIX", 15, True, C.MUTED), align="center", after=0)
    reports.pack_docx(out, idioma.word(estilo.recolor("".join(body))), shown, head=top, foot=(idioma.word(estilo.recolor(foot)), pics))


# ------------------------------------------------------------------ crear
def _shoot(text: str, wide: int = 900) -> tuple[bytes, bool]:
    """Una pagina como imagen PNG, recortada donde termina, y si quedo completa."""
    from PIL import Image
    from . import reports
    text = text.replace("</style></head>", "html{background:#ff00ff}</style></head>")
    for tall, zoom in ((3200, 2), (9000, 1.5)):
        raw = reports.browser(text, "png", f"--window-size={wide},{tall}", f"--force-device-scale-factor={zoom}", "--hide-scrollbars")
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        edge = im.crop((2, 0, 3, im.height)).tobytes()       # la primera columna: donde empieza el fondo termina el informe
        end = next((y for y in range(im.height) if edge[3 * y:3 * y + 3] == b"\xff\x00\xff"), 0)
        if end:
            break
    out = io.BytesIO()
    im.crop((0, 0, im.width, end or im.height)).save(out, "PNG", optimize=True)
    return out.getvalue(), bool(end)


def _picture(R: dict, out: Path) -> None:
    raw, whole = _shoot(page(R, False))
    out.write_bytes(raw)
    if not whole:
        R["notas"].append("La imagen quedó cortada por larga: pida PDF o página web, o menos secciones.")


def _free_image(body: str) -> bytes:
    return _shoot(f"<!doctype html><html><head><meta charset=\"utf-8\">{LOCKED}<style>{_css()} body{{background:#fff}}</style></head><body><div>{body}</div></body></html>")[0]


def _excel(R: dict, out: Path) -> None:
    from . import reports
    ready = [{"tipo": "texto", "titulo": "", "texto": " · ".join(_chips(R))}]
    for b in R["bloques"]:
        s = b["tipo"]
        if s in ("analisis", "estatus"):
            name, text = _said(R) if s == "analisis" else ("Estatus de la campaña", _status(R))
            ready.append({"tipo": "texto", "titulo": b.get("titulo") or name, "texto": text})
        elif s == "indicadores":
            ready.append({"tipo": "texto", "titulo": b.get("titulo") or "Indicadores", "texto": "\n".join(f"{x}: {y}. {z}" for x, y, z in _tables(R, s)[1])})
        elif s == "fotos":
            ready += [{"tipo": "fotos", "titulo": b.get("titulo") or "Fotos", "fotos": b["listo"]}] if b["listo"] else []
        elif s == "registro_clave":
            ready += [{"tipo": "fotos", "titulo": "Registro clave", "fotos": [(R["clave"]["foto"], _caption(R["clave"]["item"]))]}] if R["clave"] else []
        elif s == "mapa":
            ready.append({"tipo": "fotos", "titulo": "Mapa", "fotos": [(b["listo"]["imagen"], b["listo"]["nota"])], "ancho": 900} if b["listo"]["imagen"] else {"tipo": "texto", "titulo": "Mapa", "texto": b["listo"]["nota"]})
        elif s == "metodos":
            ready.append({"tipo": "texto", "titulo": _name(R, b), "texto": "\n".join(_methods(R))})
        elif s == "libre":
            R["notas"].append("El bloque libre no va en Excel.")
        elif s in FREE:
            ready.append(b["listo"])
        else:
            cols, rows = _tables(R, s)
            if s == "especies":
                ready.append({"tipo": "grafico", "titulo": "Registros por especie", "columnas": ["Especie", "Registros"], "filas": [list(r) for r in _rows(R, s)[:30]], "forma": b.get("forma")})
            ready.append({"tipo": "grafico" if s in ("actividad", "tendencia", "camaras") else "tabla", "titulo": {"especies": "Especies"}.get(s, _name(R, b)), "columnas": cols, "filas": rows, "forma": b.get("forma")})
    ready.append({"tipo": "texto", "titulo": "", "texto": "\n".join(x for x in (estilo.active()["pie"], f"{estilo.MADE} crAIX") if x)})
    reports._xlsx(R["titulo"], f"{_camp(R)} · {_tech(R)}", ready, out, True)


# ------------------------------------------------------------------ bloques: que lleva el reporte y en que orden
ALIAS = {"estado": "estatus", "status": "estatus", "foto": "fotos", "graficos": "grafico", "graficas": "grafico", "grafica": "grafico", "tablas": "tabla", "resumen": "analisis", "ubicacion": "mapa", "ubicaciones": "mapa"}


def _is(b: dict, word: str) -> bool:
    w = _fold(word)
    w = ALIAS.get(w, w)
    return bool(w) and (w == b["tipo"] or w == ALIAS.get(b["tipo"]) or (len(w) > 3 and w in _fold(b.get("titulo") or TITLES.get(b["tipo"], ""))))


def _block(x) -> dict:
    b = {"tipo": x} if isinstance(x, str) else {k: v for k, v in dict(x).items() if v not in (None, "", [])}
    b["tipo"] = ALIAS.get(_fold(b.get("tipo")), b.get("tipo"))
    if b["tipo"] not in (*SECTIONS, *FREE):
        raise AgentError(f"No hay un bloque «{b['tipo']}». Hay: {', '.join((*SECTIONS, *FREE))}.")
    for key, among in (("forma", SHAPES), ("tamano", SIZES)):
        if b.get(key) and b[key] not in among:
            raise AgentError(f"{key}: {', '.join(among)}.")
    return b


def _put(blocks: list[dict], new: dict) -> None:
    """Agrega un bloque o, si ya estaba, lo cambia donde esta conservando lo demas."""
    same = next((b for b in blocks if b["tipo"] == new["tipo"] and (new["tipo"] not in (*FREE, "fotos") or new["tipo"] == "fotos" and not new.get("titulo") or _fold(b.get("titulo")) == _fold(new.get("titulo")))), None)
    after = new.pop("despues_de", None)
    if same:
        same.update(new)
        if not after:
            return
        blocks.remove(same)
        new = same
    at = next((k + 1 for k, b in enumerate(blocks) if after and _is(b, after)), None)
    if at is None:                                           # antes de los textos y listados finales
        at = next((k for k, b in enumerate(blocks) if b["tipo"] in ("registros", "analisis", "estatus") and all(c["tipo"] in ("registros", "analisis", "estatus") for c in blocks[k:])), len(blocks))
    blocks.insert(at, new)


def plan(o: dict, fmt: str, notes: list[str]) -> dict:
    """Las opciones completas del reporte, con los bloques ya en su orden. Es lo que se guarda para poder cambiarlo despues."""
    o = {k: v for k, v in o.items() if v is not None}
    parts = [_block(p) for p in o.pop("partes", None) or []]
    blocks = []
    for x in o.pop("secciones", None) or (SCIENCE if estilo.scientific() else LIVE if fmt == "html" else DEFAULT):
        if x == "partes":
            blocks += parts
            parts = []
        else:
            blocks.append(_block(x))
    if o.get("foto_clave") and not any(b["tipo"] == "registro_clave" for b in blocks):
        _put(blocks, {"tipo": "registro_clave", "despues_de": "especies"})
    if photos := o.pop("fotos", None):
        _put(blocks, {"tipo": "fotos", "archivos": photos})
    hide, cards = list(o.get("ocultar") or []), list(o.get("indicadores") or CARDS[:3])
    for word in o.pop("quitar", None) or []:
        w = _fold(word).replace(" ", "_")
        kept = [b for b in blocks if not _is(b, word)]
        if len(kept) < len(blocks):
            blocks = kept
        elif w in HIDE:
            hide.append(w)
        elif found := [c for c in cards if c in w or w in c]:
            cards = [c for c in cards if c not in found]
        else:
            notes.append(f"No había «{word}» para quitar. El reporte lleva: {', '.join(b.get('titulo') or b['tipo'] for b in blocks)}.")
    for x in [*parts, *map(_block, o.pop("agregar", None) or [])]:
        _put(blocks, x)
    if not cards:
        blocks = [b for b in blocks if b["tipo"] != "indicadores"]
    if not blocks:
        raise AgentError("El reporte quedaría vacío: deje al menos un bloque.")
    for name, given, among in (("ocultar", hide, HIDE), ("indicadores", cards, CARDS)):
        if bad := [x for x in given if x not in among]:
            raise AgentError(f"{name}: «{bad[0]}» no existe. Hay: {', '.join(among)}.")
    return {**o, "secciones": blocks, "ocultar": list(dict.fromkeys(hide)), "indicadores": cards}


def _photos(svc, folder: Path, R: dict, P: Photos, b: dict, cache) -> list[tuple[bytes, str]]:
    from . import reports
    size = b.get("tamano") or R["tamano"]
    width, by_id = {"normal": 640, "grande": 1000, "completa": 1400}[size], {i["id"]: i for i in R["animales"]}
    if b.get("archivos"):
        items = []
        for asked in b["archivos"][:MAX_PHOTOS]:
            if i := P.find(asked):
                items.append(i)
            else:
                R["notas"].append(f"No incluí «{asked}»: no está en la campaña, no tiene un animal o tiene personas.")
    elif b.get("filtros"):
        rows = reports.query(svc, folder, {"fuente": "identificaciones", "columnas": ["recorte"], "filtros": b["filtros"]}, cache())[1]
        items = sorted((by_id[r[0]] for r in rows if r[0] in by_id), key=_worth, reverse=True)[:min(int(b.get("limite") or 12), MAX_PHOTOS)]
    else:                                                    # sin decir cuales: las mejores de cada especie
        each, items = max(1, min(int(b.get("por_especie") or 1), 6)), []
        for g in R["especies"]:
            once = list({i["video_id"]: i for i in sorted(g["items"], key=_worth)}.values())
            items += sorted(once, key=_worth, reverse=True)[:each]
        items = items[:min(int(b.get("limite") or 12), MAX_PHOTOS)]
    # La escena del registro clave ya sale en grande: aqui ese animal se muestra de cerca, no la misma foto dos veces.
    key = R["clave"]["item"]["id"] if R["clave"] and not (b.get("archivos") or b.get("filtros") or b.get("vista")) else ""

    def shot(i):
        return P.crop(i, width) if b.get("vista") == "recorte" else _wide(P.crop(i, width)) if i["id"] == key else P.scene(i, width)
    return [(j, _caption(i)) for i in items if (j := shot(i))]


SIMULATED = re.compile(r"\b(simulad|fictici|inventad)[oa]s?\b", re.I)          # lo que el agente escribe en el sitio cuando la coordenada no es de campo


def cameras_map(svc, folder: Path, R: dict, b: dict) -> dict:
    """Las camaras del reporte en el mapa. La imagen es para la persona: nunca se le entrega a la IA."""
    from . import mapa
    from .acciones import _project
    project = _project(folder)
    home = {e["id"]: e.get("carpeta") or e.get("nombre") for e in project["equipos"]}
    mine, count = sorted({f["camera"] for f in R["archivos"]}), dict(R["camaras"])
    kinds = {c: len({g["comun"] for g in R["exactas"] if c in g["camaras"]}) for c in mine}
    by, points, fake = b.get("valor") or "registros", [], []
    for row in svc.eco._camera_rows(project, []):
        cam = home.get(row["equipo_id"])
        if cam in mine and row["lat"] is not None and row["lon"] is not None:
            v = {"registros": count.get(cam, 0), "especies": kinds[cam]}.get(by, 0)
            text = "" if by == "ninguno" else _n(v, *(("registro", "registros") if by == "registros" else ("especie", "especies")))
            if SIMULATED.search(f"{row['localidad']} {row['estacion']}"):
                fake.append(cam)
            points.append({"camara": cam, "sitio": row["localidad"] or (row["estacion"] if row["estacion"] != cam else ""), "lat": float(row["lat"]), "lon": float(row["lon"]), "valor": v, "texto": text})
    lost = [c for c in mine if c not in {p["camara"] for p in points}]
    if not points:
        R["notas"].append("El mapa salió vacío: ninguna cámara del reporte tiene ubicación guardada y aprobada. Ofrezca guardarlas con set_camera_locations.")
        return {"imagen": None, "nota": "Ninguna cámara de este reporte tiene su ubicación guardada todavía."}
    if lost:
        R["notas"].append(f"Sin ubicación guardada: {', '.join(lost)}.")
    raw, source = mapa.draw(points, svc.eco.base_maps(project), b.get("base") or "")
    if not source and b.get("base") != "ninguno":
        R["notas"].append("Sin conexión con el mapa de fondo: las cámaras salen en su posición, sobre fondo neutro.")
    real = "Muestra la ubicación real de las cámaras: documento de uso interno."
    if fake:
        which = "Las ubicaciones son simuladas" if len(fake) == len(points) else f"Ubicación simulada: {', '.join(fake)}"
        real = f"{which}: son de prueba, no se midieron en campo." + ("" if len(fake) == len(points) else " Las demás son reales: documento de uso interno.")
        R["notas"].append(real)
    size = f"El tamaño del punto es el número de {by}. " if by != "ninguno" and len(points) > 1 else ""
    return {"imagen": raw, "nota": f"{size}{'Sin ubicación guardada: ' + ', '.join(lost) + '. ' if lost else ''}{real}"}


def create(svc, folder: Path, o: dict, agent: dict) -> dict:
    with estilo.use(), idioma.use(o.pop("idioma", None) if "idioma" in (o := dict(o)) else None):
        return _create(svc, folder, o, agent)


def _country(code) -> str:
    import json
    rows = json.loads((Path(__file__).resolve().parents[1] / "species" / "paises.json").read_text(encoding="utf-8"))
    return next((c["nombre"] for c in rows if c["codigo"] == code), code or "ningún país")


def _method(svc) -> dict:
    det, sp = svc.settings.section("detector"), svc.settings.section("species")
    return {"deteccion": float(det.get("confidence_threshold", .5)), "especies": float(sp.get("threshold", .5)), "pais": _country(sp.get("country")),
            "version": svc.engine.taxonomy().version}


def _create(svc, folder: Path, o: dict, agent: dict) -> dict:
    from . import reports
    store, notes = AgentStore(folder), []
    o, before = {k: v for k, v in o.items() if v not in (None, "", [])}, {}
    if o.pop("sobre_el_anterior", False):
        before = next((r["opciones"] for name, r in reversed(list(store.table("reportes").items())) if (folder / name).is_file()), {})
        if not before:
            notes.append("No había un reporte anterior: salió con los bloques de siempre.")
    o = {**before, **o}
    fmt = str(o.get("formato") or "pdf").lower().strip(".")
    fmt = {"excel": "xlsx", "word": "docx", "imagen": "png", "web": "html"}.get(fmt, fmt)
    if fmt not in FORMATS:
        raise AgentError(f"formato: {', '.join(FORMATS)}.")
    o = plan({**o, "formato": fmt}, fmt, notes)
    if (size := o.get("tamano_fotos") or "normal") not in SIZES:
        raise AgentError(f"tamano_fotos: {', '.join(SIZES)}.")
    R = gather(svc, folder, o, agent)
    blocks = [dict(b) for b in o["secciones"]]
    kinds = [b["tipo"] for b in blocks]
    R["notas"] += notes
    R["metodo"] = _method(svc) if "metodos" in kinds else None
    R.update(bloques=blocks, tarjetas=o["indicadores"], ocultar=o["ocultar"], tamano=size, analisis=str(o.get("analisis") or "").strip()[:3000], clave=None)
    top = max(1, min(int(o.get("max_especies") or (12 if fmt == "html" else 4)), 60))
    R["mostradas"], R["resto"] = (R["especies"], []) if len(R["especies"]) <= top + 1 else (R["especies"][:top], R["especies"][top:])
    P, cache = Photos(svc, folder, R), functools.lru_cache(1)(lambda: _scope(svc, folder, R))
    if "especies" in kinds and fmt != "xlsx":
        for g in R["mostradas"]:
            if hit := P.best(g["items"], lambda i: _square(P.crop(i, 600))):
                g["mini"] = hit[1]
            if fmt == "html":
                once = list({i["video_id"]: i for i in sorted(g["items"], key=_worth)}.values())
                once = sorted(once, key=_worth, reverse=True)[:3]
                g["fotos"] = [(j, _caption(i)) for i in once if (j := P.crop(i, 640))]
    if "registro_clave" in kinds:
        R["clave"] = _key(R, P, o.get("foto_clave"))
    for b in blocks:
        s = b["tipo"]
        if s == "fotos":
            b["listo"] = _photos(svc, folder, R, P, b, cache)
        elif s == "mapa":
            b["listo"] = cameras_map(svc, folder, R, b)
        elif s == "libre":
            b["listo"] = {"tipo": s, "titulo": b.get("titulo") or "", "html": clean(b.get("html") or b.get("texto") or "")}
        elif s in FREE:
            b["listo"] = reports._parts(svc, folder, [b], cache())[0]
    out = reports.free_name(folder, R["titulo"] if o.get("titulo") else f"Reporte {folder.name}", fmt)
    if fmt == "html":
        out.write_text(page(R, True), encoding="utf-8")
    elif fmt == "pdf":
        reports._pdf(page(R, False), out)
    else:
        {"docx": _docx, "png": _picture, "xlsx": _excel}[fmt](R, out)
    rel = out.relative_to(folder).as_posix()
    store.update_table("reportes", {rel: {"opciones": o}})
    store.log("documento_creado", AI_PREFIX + (agent.get("modelo") or "agente"), archivo=rel)
    i = R["clave"]["item"] if R["clave"] else None
    return {"archivo": rel, "bloques": [f"{b['tipo']}: {b['titulo']}" if b.get("titulo") else b["tipo"] for b in blocks],
            "cifras": {"archivos": len(R["archivos"]), "con_animales": R["con_animales"], "especies": len(R["exactas"]), "validados": R["validados"], "periodo": R["periodo"],
                       "principales": [[g["comun"], g["registros"]] for g in R["especies"][:5]], "pico": R["pico"] or "pocos registros"},
            **({"registro_clave": _caption(i)} if i else {}), **({"avisos": R["notas"]} if R["notas"] else {}),
            "nota": "La persona ya lo ve en crAIX con el boton Descargar. No le de rutas ni repita el contenido. Para cambiarlo: sobre_el_anterior=true y solo lo que cambia."}


def _wide(jpeg: bytes | None) -> bytes | None:
    """El recorte en un marco apaisado como el de las demas fotos, sin cortar al animal."""
    if not jpeg:
        return None
    from PIL import Image, ImageOps
    img, out = Image.open(io.BytesIO(jpeg)).convert("RGB"), io.BytesIO()
    ImageOps.pad(img, (round(img.height * 16 / 9), img.height), color="#EEF4F1").save(out, "JPEG", quality=86)
    return out.getvalue()


def _square(jpeg: bytes | None) -> bytes | None:
    if not jpeg:
        return None
    from PIL import Image, ImageOps
    out = io.BytesIO()
    ImageOps.fit(Image.open(io.BytesIO(jpeg)).convert("RGB"), (240, 240), Image.LANCZOS).save(out, "JPEG", quality=86)
    return out.getvalue()


def _scope(svc, folder: Path, R: dict) -> dict:
    """Las tablas y graficas pedidas aparte respetan las mismas fechas, camaras y especies del informe."""
    from . import reports
    cams, since, until = R["seleccion"]
    ids, crops, cache = {f["id"] for f in R["archivos"]}, {i["id"] for i in R["animales"]}, {}
    for source, keep in (("archivos", lambda r: r["id"] in ids), ("identificaciones", lambda r: r["recorte"] in crops), ("camaras", lambda r: not cams or r["camara"] in cams)):
        cols, rows = reports._load(svc, folder, source)
        cache[source] = cols, [r for r in rows if keep(r)]
    return cache



# ------------------------------------------------------------------ muestra para la ventana «Plantilla de informes»
def sample(d: dict | None = None) -> str:
    """El informe con datos inventados: para ver los cambios sin esperar y sin abrir una campaña."""
    made = [("Pecari tajacu", "Pecarí de collar", "Mamíferos", 46, 61, ""), ("Leopardus pardalis", "Ocelote", "Mamíferos", 21, 21, ""), ("Crax alberti", "Paujil de pico azul", "Aves", 14, 19, "CR"),
            ("Cuniculus paca", "Lapa", "Mamíferos", 11, 11, "")]
    cams = [("CAM-03", 41), ("CAM-01", 30), ("CAM-02", 21)]
    groups = [{"cientifico": a, "comun": b, "clase": c, "registros": n, "obs": o, "persona": o, "ia": 0, "prediccion": 0, "nivel": "especie", "estatus": s, "camaras": dict(cams), "horas": [0] * 24, "dias": [], "items": []}
              for a, b, c, n, o, s in made]
    hours = [6, 5, 4, 3, 5, 9, 11, 7, 4, 2, 1, 1, 0, 1, 1, 2, 3, 6, 9, 8, 6, 5, 4, 3]
    with estilo.use(d):
        R = {"campana": "Campaña de ejemplo", "titulo": TITLE, "periodo": "3 mar – 28 abr 2026", "agente": "", "codigo": "CAMP-2026-EJEM", "proceso": "R-ejemplo", "creado": "2026-05-04 09:30", "filtros": [], "ocultar": [],
             "tarjetas": list(CARDS[:3]), "tamano": "normal", "analisis": "", "archivos": [None] * 128, "con_animales": 92, "animales": [None] * 112, "especies": groups, "exactas": groups, "mostradas": groups, "resto": [], "registros": 92,
             "confianza": .91, "medidos": 92, "validados": 128, "corregidos": 7, "revisores": ["Ana Ruiz"], "por_ia": 0, "pendientes": 0, "propuestas": 0, "confirmadas": 4, "horas": hours, "pico": _peak(hours), "camaras": cams, "n_camaras": 3,
             "dias": 56, "tendencia": [], "paso": "semana", "clave": None, "metodo": {"deteccion": .5, "especies": .5, "pais": "Colombia", "version": "4.0.3a"}}
        kinds = SCIENCE if estilo.scientific() else (*DEFAULT[:2], "actividad", *DEFAULT[3:])
        R["bloques"] = [{"tipo": k} for k in kinds if k != "registro_clave"]
        return page(R, False)
