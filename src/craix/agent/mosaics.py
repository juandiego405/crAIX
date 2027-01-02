"""
Revision austera: ver mucho con pocas imagenes.

  1. Regla (sin imagenes): predicciones de especie muy confiables y sin nada raro van en una sola propuesta.
  2. Evento: los recortes de la misma camara, con la misma prediccion y a menos de `evento_minutos` se miran una vez.
  3. Mosaico: lo que SpeciesNet ve claro, hasta 16 eventos en una imagen; lo dudoso, 4 por imagen, con mas tomas y pistas.
     El agente responde por numero y crAIX arma las propuestas.
  4. Solo lo dudoso o lo que no coincide con el modelo se mira despues de cerca, tambien agrupado: 4 archivos por imagen.

Nada de esto aprueba: todo termina en propuestas que decide una persona. Las reglas se midieron con una campaña
verificada por personas (docs/mcp.md, «Cuanto se ahorra»).
"""

from __future__ import annotations

import datetime as dt
import math
import threading
import time
from pathlib import Path

import cv2
import numpy as np

from ..detection.tracking import iou
from ..species.taxonomy import BLANK
from ..review.service import WITH, WITHOUT, ReviewError, ReviewService
from . import aids
from .evidence import NEW_BGR, draw, encode, mosaic
from .policy import AI_PREFIX, AgentError, conservation_reasons
from .store import AgentStore, now
from .triage import sampled

TILE, COLS, PER_SHEET = 336, 4, 16
SHEET_TOKENS = math.ceil(TILE * COLS / 28) ** 2            # una imagen cuesta (ancho/28) x (alto/28) tokens
def _cells(n: int, cols: int, side: int) -> int:
    """Tokens de las casillas de n elementos: una hoja a medio llenar tambien cuesta menos."""
    return (n if n < cols else math.ceil(n / cols) * cols) * math.ceil(side / 28) ** 2


COUNT, COUNT_COLS, MOMENTS = 1024, 2, 4                    # contar individuos: un solo archivo por imagen, sus 4 momentos con mas animales
SINGLE_TOKENS = math.ceil(1280 / 28) * math.ceil(720 / 28)
NEAR, NEAR_COLS, PER_NEAR = 672, 2, 4                      # segunda mirada: 4 eventos grandes en una imagen del mismo costo
UNKNOWN = "Dijo un nombre que no está en el diccionario:"
VAGUE = {None, "ninguno", "reino", "filo", "clase", "orden"}     # un biologo no registra «mamifero»: no se propone
# Primero mirar y despues comparar. Nada de listas de «especies de la zona» ni de la hora: inclinaban la respuesta (el reloj de una
# camara puede estar mal y «de noche» convertia agutis en pacas).
LOOK = ("Mire ANTES de leer las pistas y describa lo que ve: silueta, lomo, cuello, patas, hocico o pico, cola, manchas. Con eso decida; "
        "despues compare con SpeciesNet, que aqui tiene POCA confianza y falla hasta de familia. No use la hora ni la fecha: el reloj de la "
        "camara puede estar mal. No nombre un rasgo que no se vea, y si falta el rasgo que define a una especie no la diga. Diferencias utiles "
        "(no es una lista cerrada): aguti (Dasyprocta) pelaje liso SIN manchas, lomo arqueado, patas finas; paca (Cuniculus) solo si se ven "
        "hileras de manchas blancas en el costado. Pava (Penelope) esbelta, cuello largo y fino, cabeza pequeña, cola larga; paujil (Crax) "
        "robusto, cresta de plumas rizadas y base del pico abultada; chachalaca (Ortalis) menor y parda. Mapache (Procyon) patas largas, lomo "
        "encorvado, cola gruesa y peluda con anillos, suele andar en el agua; zarigüeya (Didelphis) hocico muy puntudo, patas cortas, cola "
        "delgada sin pelo. Pecari de collar: banda clara en el cuello. Nunca repita lo que la persona ya descarto. "
        "Una hoja, un tronco o una sombra no es un animal: responda vacio.")
GUIDE = LOOK[LOOK.index("Diferencias utiles"):LOOK.index("Nunca repita")]      # lo que reemplazan las fichas, cuando estan encendidas


def look(aid: str, base: str = LOOK) -> str:
    if aid == "parecidos":
        return base + " " + aids.HINT
    return base if aid == "ninguna" else base.replace(GUIDE, aids.text() + " ") + (" " + aids.PICK if aid == "opciones" else "")


LEASE_S = 360                                              # un revisor que no contesta en este tiempo devuelve sus casillas
IN_A_ROW = 4                                               # mosaicos que mira un revisor: mas, y volveria a cargar con lo anterior
YES, NO, DOUBT = {"animal", "si", "sí"}, {"vacio", "vacío", "no", "nada"}, {"?", "duda", "dudoso", ""}


def _time(value) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(value))
    except ValueError:
        return None


def group_events(items: list[dict], minutes: float) -> list[list[dict]]:
    """Misma camara, misma prediccion y sin pausas mayores a `minutes`. Sin hora, cada recorte va solo."""
    out, last = [], {}
    for i in sorted(items, key=lambda x: (x["camera"], str(x["timestamp"] or ""), x["id"])):
        t, key = _time(i["timestamp"]), (i["camera"], (i["prediction"] or {}).get("etiqueta"))
        prev = last.get(key)
        if t and prev and (t - prev[0]).total_seconds() <= minutes * 60:
            prev[1].append(i)
            prev[0] = t
        else:
            group = [i]
            out.append(group)
            if t:
                last[key] = [t, group]
    return out


def match_taxon(tax, text: str):
    """Taxon que nombra exactamente el texto (cientifico, comun, local o uuid). None si no hay uno claro."""
    from ..species.taxonomy import HUMAN, _fold
    text = (text or "").strip()
    if text in tax.by_uuid or (";" in text and text.split(";", 1)[0] in tax.by_uuid):
        return tax.taxon(text)
    sci = tax.find_scientific(text)
    if sci:
        return tax.taxon(sci)
    q = _fold(text)
    if q in ("humano", "persona", "homo sapiens") and HUMAN in tax.by_uuid:      # no es fauna y por eso no esta en las busquedas
        return tax.taxon(HUMAN)
    hits = {t.uuid: t for t, common, _ in tax._index if q and q in (common, _fold(t.nombre_cientifico))}
    return next(iter(hits.values())) if len(hits) == 1 else None


def _ranks(t) -> list[str]:
    return [x for x in (t.clase, t.orden, t.familia, t.genero, t.especie) if x]


def relation(agent, model) -> str:
    """igual | agente_general (el modelo es mas preciso y compatible) | agente_preciso | distinto"""
    a, m = _ranks(agent), _ranks(model)
    if a == m:
        return "igual"
    if a and m[:len(a)] == a:
        return "agente_general"
    if a[:len(m)] == m:
        return "agente_preciso"
    return "distinto"


def brighten(img: np.ndarray) -> np.ndarray:
    """Aclara los recortes nocturnos muy oscuros, como haria una persona para verlos."""
    mean = float(img.mean())
    if mean >= 80 or mean < 1:
        return img
    gamma = max(0.45, math.log(110 / 255) / math.log(mean / 255))
    return cv2.LUT(img, (np.linspace(0, 1, 256) ** gamma * 255).astype(np.uint8))


class Mosaics:
    def __init__(self, svc):
        self.s = svc
        self.flying: dict[str, set[str]] = {}               # «fase|id» que una IA esta mirando ahora: no se le envia a otra
        self._leases: dict[tuple[str, str], tuple[float, set[str], int]] = {}      # (carpeta, mosaico) -> (hasta cuando, «fase|id», cuantos lleva): varios revisores a la vez
        self._turn = threading.RLock()                       # armar y resolver, de a uno: el numero del mosaico y lo pendiente no se cruzan

    @property
    def cfg(self) -> dict:
        return self.s.policy.cfg

    # ------------------------------------------------------------------ que hay por mirar
    @staticmethod
    def _next(st: AgentStore) -> str:
        """No se cuenta cuantos hay: al restablecer solo las especies se quitan unos y quedan otros."""
        return f"M-{max([int(k[2:]) for k in st.table('mosaicos')] or [0]) + 1:04d}"

    def _busy(self, st: AgentStore, phase: str) -> set[str]:
        live = [p for p in st.proposals().values() if p["estado"] in ("pendiente", "aprobada")]
        out = {k.split("|", 1)[1] for k, v in st.table("revisados").items() if v and k.startswith(phase + "|")}
        out |= {k.split("|", 1)[1] for k in self._held(st.root.parent) if k.startswith(phase + "|")}
        for p in live:
            d = p["datos"]
            if phase == "especies":
                out |= set(d.get("recortes") or []) | ({d["recorte"]} if d.get("recorte") else set())
            elif p["tipo"] != "especie":
                out |= set(d.get("archivos") or []) | ({p["archivo"]} if p["archivo"] else set())
        return out

    def by_rule(self, item: dict, verified: set[str]) -> bool:
        """Prediccion que se propone aceptar sin gastar una imagen."""
        p, tax = item["prediction"] or {}, self.s.engine.taxonomy()
        if item["status"] != "pendiente" or self._blank(item) or p.get("nivel") != "especie" or item["animals_in_file"] != 1 \
                or (item["score"] or 0) < float(self.cfg["regla_especie"]) or item["source"] != "clasificador":
            return False
        if p.get("nombre_cientifico", "").lower() in {s.lower() for s in self.cfg.get("especies_confusas") or []}:
            return False
        taxon = tax.taxon(p["etiqueta"])
        return taxon.uuid in verified and not conservation_reasons(taxon) and not tax.geofenced(taxon.label, item["country"])

    def _hard(self, model: str = "") -> dict[str, dict]:
        """Pares de especies en que la auditoria midio que esa IA falla: los decide la persona (audit.py)."""
        from .audit import blocked_pairs
        return blocked_pairs(model)

    @staticmethod
    def _rivals(item: dict) -> str:
        """Las dos especies entre las que duda SpeciesNet, como par."""
        from .audit import pair_key
        two = [x["nombre_cientifico"] for x in item["top5"] if x["nivel"] == "especie" and x["nombre_cientifico"]][:2]
        return pair_key(*two) if len(two) == 2 else ""

    def for_person(self, folder: Path, cameras=None, model: str = "") -> list[dict]:
        """Eventos dudosos que no se le muestran a la IA, cada uno con su motivo."""
        hard = self._hard(model)
        return [] if not hard else [{"ids": e["ids"], "camara": e["camara"], "motivo": self._why(hard[e["par"]])}
                                    for e in self._species(folder, cameras, model, keep=True)[2] if e.get("par") in hard]

    @staticmethod
    def _why(rule: dict) -> str:
        return f"La IA confunde {rule['par'].replace(' | ', ' y ')}: acertó {rule['aciertos']} de {rule['casos']} en la auditoría."

    def _species(self, folder: Path, cameras, model: str = "", keep: bool = False) -> tuple[list[dict], list[list[dict]], list[dict]]:
        """(por regla, eventos claros para el mosaico grande, eventos dudosos para verlos en detalle)."""
        st = AgentStore(folder)
        busy, verified = self._busy(st, "especies"), self.s.props._verified_uuids(folder)
        items = [i for i in self.s.species.list_items(folder)["items"] if i["status"] == "pendiente" and i["prediction"]
                 and i["id"] not in busy and (not cameras or i["camera"] in cameras)]
        waiting = {c for e in st.table("acercar").values() if not e["hecho"] for c in e["ids"]}
        items = [i for i in items if i["id"] not in waiting]
        # Si coincidir ya basta, se miran en el mosaico (cuesta muy poco) en vez de pedirle a la persona que las acepte sin verlas.
        rule = [] if self.cfg.get("aceptar_coincidencias", True) else [i for i in items if self.by_rule(i, verified)]
        ids = {i["id"] for i in rule if not sampled(i["id"], float(self.cfg["muestreo_aleatorio"]))}
        blank = [[i] for i in items if i["id"] not in ids and self._blank(i)]
        groups = group_events([i for i in items if i["id"] not in ids and not self._blank(i)], float(self.cfg["evento_minutos"]))
        clear = [g for g in groups if self._sure(self._best(g))]
        weak = [{"ids": [i["id"] for i in g], "camara": g[0]["camera"], "visto": self._best(g)["id"], "antes": ""} for g in groups if not self._sure(self._best(g))]
        if hard := self._hard(model):
            for e, best in zip(weak, (self._best(g) for g in groups if not self._sure(self._best(g)))):
                e["par"] = self._rivals(best)
            weak = [e for e in weak if keep or e["par"] not in hard]
        return [i for i in rule if i["id"] in ids], clear + blank, weak

    def _second(self, folder: Path, cameras=None) -> list[dict]:
        """Eventos que en la primera vuelta no llegaron a especie, o que contradicen a SpeciesNet."""
        st = AgentStore(folder)
        rows = [e for e in st.table("acercar").values() if not e["hecho"] and (not cameras or e["camara"] in cameras)]
        if not rows:
            return []
        busy = self._busy(st, "especies")
        free = {i["id"] for i in self.s.species.list_items(folder)["items"] if i["status"] == "pendiente"} - busy
        return [{**e, "ids": ids} for e in rows if (ids := [c for c in e["ids"] if c in free])]

    def _queue(self, st: AgentStore, rows: list[dict]) -> None:
        st.update_table("acercar", {e["visto"]: {**e, "hecho": None} for e in rows})

    # ------------------------------------------------------------------ pistas
    def _name(self, x: dict) -> str:
        return f"{x['nombre_comun']} ({x['nombre_cientifico']})" if x.get("nombre_cientifico") else x["nombre_comun"]

    def clues(self, folder: Path, item: dict, listed: dict, detail: bool) -> dict:
        """Lo que crAIX ya sabe de un recorte: las 5 predicciones de SpeciesNet, lo de su mismo evento y lo que la persona descarto."""
        out = {"speciesnet": self._top(item)}
        if herd := self._herd(item, listed, detail):
            out["mismo_video"] = herd
        if not detail:
            return out
        t, told, near = _time(item["timestamp"]), {}, {}
        for o in listed.values() if t else ():
            other = _time(o["timestamp"])
            if o["id"] == item["id"] or o["camera"] != item["camera"] or not other or abs((other - t).total_seconds()) > 60 * float(self.cfg["evento_minutos"]):
                continue
            by_ai = (o["reviewer"] or "").startswith(AI_PREFIX)
            x, box = (o["final"], told) if o["final"] and not by_ai else (o["prediction"], near) if self._sure(o) else (None, None)
            if x:
                box[self._name(x)] = box.get(self._name(x), 0) + 1
        if told:
            out["la_persona_confirmo_en_este_evento"] = told
        if near:
            out["speciesnet_seguro_en_este_evento"] = near
        if no := AgentStore(folder).table("descartadas").get(item["id"]):
            out["la_persona_ya_descarto"] = no
        return out

    def _herd(self, item: dict, listed: dict, detail: bool) -> dict:
        """Los que salen a la vez en el mismo video casi siempre son de la misma especie. En el mosaico grande solo se dice si SpeciesNet los llamo distinto."""
        if not self.cfg.get("manada_misma_especie", True) or (item["count"] or 0) < 2:
            return {}
        told, near = {}, {}
        for o in listed.values():
            if o["video_id"] != item["video_id"] or o["id"] == item["id"]:
                continue
            human = o["final"] and not (o["reviewer"] or "").startswith(AI_PREFIX)
            x, box = (o["final"], told) if human else (o["prediction"], near)
            if x and x["nivel"] not in VAGUE:
                box[self._name(x)] = box.get(self._name(x), 0) + 1
        if not told and not near or not detail and not set(told) | set(near) - {self._name(item["prediction"])}:
            return {}
        return {"animales_a_la_vez": item["count"], **({"la_persona_dijo_de_los_demas": told} if told else {}), **({"speciesnet_dijo_de_los_demas": near} if near else {}),
                "nota": "Suelen ir en grupo de una sola especie. Si este se ve igual a los demas, es la misma; si de verdad es distinto, digalo."}

    def _by_herd(self, folder: Path, listed: dict, fix: dict, sure: dict, unsure: dict) -> dict[str, list[str]]:
        """{etiqueta: recortes} de los que la IA no pudo decir solos y salen a la vez con otros que si se saben, todos de una misma especie.
        Nunca se aceptan solos: van en la misma propuesta que sus compañeros. `unsure`: {recorte: lo que dijo la IA, o vacio}."""
        if not self.cfg.get("manada_misma_especie", True):
            return {}
        st, tax, videos, out = AgentStore(folder), self.s.engine.taxonomy(), {}, {}
        no, seen = st.table("descartadas"), st.table("revisados")
        known = {c: p["datos"]["etiqueta"] for p in st.proposals().values() if p["estado"] in ("pendiente", "aprobada") and p["tipo"] in ("especie", "especie_lote")
                 for c in self._crops(p)} | sure | {c: label for label, rows in fix.items() for _, c in rows}
        for c, i in listed.items():
            if (i["count"] or 0) >= 2:
                videos.setdefault(i["video_id"], []).append(c)
        for crops in videos.values():
            loose = {}
            for c in crops:
                old = seen.get(f"especies|{c}") or {}
                if listed[c]["status"] == "pendiente" and c not in known and not self._blank(listed[c]) and (c in unsure or old.get("sin_especie") and not old.get("regla")):
                    loose[c] = unsure.get(c, old.get("dijo") or "")
            if not loose:
                continue
            others = [tax.taxon(x) for c in crops if c not in loose and (x := known.get(c) or (listed[c]["final"] or {}).get("etiqueta"))]
            names = {t.label for t in others if t.nivel == "especie"}
            if len(names) != 1:
                continue
            t = tax.taxon(names.pop())
            if any(relation(x, t) == "distinto" for x in others):
                continue
            for c, said in loose.items():
                if not (said and relation(tax.taxon(said), t) == "distinto") and (t.nombre_cientifico or t.nombre_comun) not in no.get(c, []) \
                        and (listed[c]["prediction"] or {}).get("etiqueta") != t.label:
                    out.setdefault(t.label, []).append(c)
        return out

    def _top(self, item: dict) -> list[str]:
        """Las 5 predicciones. Una especie que no vive en el pais se dice por su genero: orienta sin invitar a repetirla."""
        out = {"en blanco: no ve un animal": item["blank"]} if item["blank"] >= 0.1 and not any(x["uuid"] == BLANK for x in item["top5"]) else {}
        for x in item["top5"]:
            name = "en blanco: no ve un animal" if x["uuid"] == BLANK else self._name(x) if x["en_pais"] or not x["genero"] \
                else f"algo parecido a {x['genero'].capitalize()}"
            out[name] = out.get(name, 0) + x["puntaje"]
        return [f"{k} {round(100 * v)} %" for k, v in out.items()]

    def context(self, folder: Path) -> dict:
        return {"zona": zone} if (zone := self.zone(folder)) else {}

    @staticmethod
    def _blank(i: dict) -> bool:
        """SpeciesNet no ve un animal en ese recorte: se mira aparte, nunca se da por igual a los demas de su evento."""
        return i["blank"] >= 0.5

    def zone(self, folder: Path) -> str:
        return AgentStore(folder).table("contexto").get("zona") or ""

    def _sure(self, i: dict) -> bool:
        """SpeciesNet llega a especie, con confianza y sin nada raro: basta comprobarla en un mosaico."""
        p = i["prediction"] or {}
        return p.get("nivel") == "especie" and (i["score"] or 0) >= float(self.cfg["confianza_dudosa"]) and \
            (p.get("nombre_cientifico") or "").lower() not in {s.lower() for s in self.cfg.get("especies_confusas") or []} and \
            not self.s.engine.taxonomy().geofenced(p["etiqueta"], i["country"])

    # ------------------------------------------------------------------ lo que la persona rechaza
    @staticmethod
    def _crops(p: dict) -> list[str]:
        """Recortes sobre los que decide una propuesta de especie; vacio si es de detecciones."""
        d = p["datos"]
        return list(d.get("recortes") or [d["recorte"]]) if p["tipo"] in ("especie", "especie_lote", "aceptar_especies", "no_es_animal") else []

    def rejected(self, folder: Path, ids: list[str]) -> None:
        """No se vuelve a proponer lo mismo ni se gasta otra mirada, salvo que la persona la pida."""
        st = AgentStore(folder)
        no, seen, tax = st.table("descartadas"), {}, self.s.engine.taxonomy()
        for p in (self.s.props.get(folder, i) for i in ids):
            d, crops = p["datos"], self._crops(p)
            if p["tipo"] != "no_es_animal" and self._one_file(crops):
                for c in crops:
                    x = tax.taxon(p["huella"][c][0]) if p["tipo"] == "aceptar_especies" else None
                    name = x.nombre_cientifico or x.nombre_comun if x else d.get("nombre_cientifico") or d.get("nombre_comun")
                    no[c] = list(dict.fromkeys([*no.get(c, []), name]))
            for c in crops:
                no.setdefault(c, [])                          # aunque no se sepa cual falla, no se acepta en bloque
            seen |= {f"especies|{c}": {"fecha": now(), "rechazada": p["id"]} for c in crops}
            if not crops and p["tipo"] != "especie_nueva":
                seen |= {f"deteccion|{k}": {"fecha": now(), "rechazada": p["id"]} for k in d.get("archivos") or [p["archivo"]]}
        st.update_table("descartadas", no)
        st.update_table("revisados", seen)

    @staticmethod
    def _one_file(crops: list[str]) -> bool:
        """Al rechazar un grupo de varios videos no se sabe cual estaba mal: no se descarta la especie en todos."""
        return len({c.rsplit("/", 1)[-1].split("_f")[0] for c in crops}) == 1

    def repair(self, folder: Path) -> int:
        """Predicciones hechas con un pais mal escrito: se recalculan, y lo que la IA contesto con esas pistas se puede volver a mirar."""
        n = self.s.stage3.repair(folder)
        if n:
            st = AgentStore(folder)
            crops = [c for p in st.proposals().values() if p["estado"] == "rechazada" for c in self._crops(p)]
            st.update_table("revisados", {k: None for k in st.table("revisados") if k.startswith("especies|")})
            st.update_table("descartadas", {c: [] for c in crops})
            self.rejected_names(folder)
            st.log("pais_corregido", "crAIX", recortes=n)
        return n

    def rejected_names(self, folder: Path) -> None:
        st = AgentStore(folder)
        no = {}
        for p in st.proposals().values():
            crops = self._crops(p)
            if p["estado"] == "rechazada" and p["tipo"] in ("especie", "especie_lote") and self._one_file(crops):
                for c in crops:
                    no[c] = list(dict.fromkeys([*no.get(c, []), p["datos"].get("nombre_cientifico") or p["datos"].get("nombre_comun")]))
        st.update_table("descartadas", no)

    def deepen(self, folder: Path, ids: list[str], who: str, note: str = "") -> dict:
        """La persona rechaza y pide mirar mas a detalle: cada evento se vera solo, en varios momentos y sabiendo que no es."""
        st, found = AgentStore(folder), [self.s.props.get(folder, i) for i in ids]
        if any(p["estado"] not in ("pendiente", "rechazada") or p["tipo"] == "especie_nueva" for p in found):
            raise AgentError("Solo se mira a detalle una propuesta pendiente o rechazada.")
        if wait := [p["id"] for p in found if p["estado"] == "pendiente"]:
            self.s.props.reject(folder, wait, who, note or "Mirar mas a detalle", human=True)
        self.rejected(folder, ids)                          # tambien las que rechazo antes
        note, n = note.strip()[:300], 0
        crops = [c for p in found for c in self._crops(p)]
        if crops:
            listed = {i["id"]: i for i in self.s.species.list_items(folder)["items"]}
            groups = group_events([listed[c] for c in dict.fromkeys(crops) if listed.get(c, {}).get("status") == "pendiente"], float(self.cfg["evento_minutos"]))
            self._queue(st, [{"ids": [i["id"] for i in g], "camara": g[0]["camera"], "visto": self._best(g)["id"], "antes": "", "fondo": True, "nota": note} for g in groups])
            n += len(groups)
        again = {p["archivo"]: p for p in found if p["tipo"] == "conteo"}
        st.update_table("conteos", {k: {"persona": True, "listo": False, "vistas": [], "nota": note} for k in again})
        files = {k: p for p in found if not self._crops(p) and p["tipo"] != "conteo" for k in p["datos"].get("archivos") or [p["archivo"]]}
        open_ = {i["id"] for i in self.s.review.list_items(folder)["items"] if i["status"] == "pendiente"} if files else set()
        files = {k: p for k, p in files.items() if k in open_}
        st.update_table("dudas", {k: {"fecha": now(), "persona": True, "motivo": f"la persona no acepto «{p['titulo']}»" + (f": {note}" if note else "")} for k, p in files.items()})
        st.update_table("revisados", {f"especies|{c}": None for c in crops} | {f"deteccion|{k}": None for k in files})
        return {"por_mirar": n + len(files) + len(again), "especies": n, "detecciones": len(files) + len(again)}

    def _deep_block(self, folder: Path, e: dict, listed: dict) -> np.ndarray:
        """Un solo evento: la escena, sus mejores recortes y el animal ampliado en varios momentos del video."""
        ev, (_, rec, a) = self.s.ev, self.s.props.find_crop(folder, e["visto"])
        path, box = ev.path(folder, listed[e["visto"]]["video_id"]), a.get("megadetector_bbox")
        info = ev.info(path)
        video, f = info["tipo"] == "video", int(a.get("frame_number") or 0)
        f = f if video else 0
        order = sorted(e["ids"], key=lambda c: (c != e["visto"], -((listed[c]["bbox"] or [0, 0, 0, 0])[2] * (listed[c]["bbox"] or [0, 0, 0, 0])[3])))
        views = [brighten(ev.crop(folder, c)) for c in order[:3]]
        first, last = int(a.get("primer_frame") or f), int(a.get("ultimo_frame") or f)
        times = sorted({round(first + (last - first) * (k + 0.5) / 5) for k in range(5)}) if video and last > first else []
        got = ev.frames(path, sorted({f, *times}))
        for k in times:
            b = next((b for n, b in ev.known_boxes(rec, info, k) if n == a.get("animal_id", 1)), None)
            if b and k in got:
                img = ev.protect(path, rec, got[k])
                h, w = img.shape[:2]
                side = int(min(max(1.5 * max(b[2] * w, b[3] * h), 48), h, w))
                x, y = (int(min(max(c - side / 2, 0), m - side)) for c, m in (((b[0] + b[2] / 2) * w, w), ((b[1] + b[3] / 2) * h, h)))
                views.append(brighten(img[y:y + side, x:x + side]))
        scene = ev.protect(path, rec, got[f])
        views.append(brighten(draw(scene, [(box, "", NEW_BGR)]) if box else scene))
        cols = 2 if len(views) <= 4 else 3
        return mosaic([(v, "") for v in views], cols, NEAR * 2 // cols, NEAR * 2 // cols)

    def _near_block(self, folder: Path, e: dict, listed: dict) -> np.ndarray:
        """Un evento en grande: el mejor recorte, la escena donde estaba y otra toma del mismo animal."""
        ev, (_, rec, a) = self.s.ev, self.s.props.find_crop(folder, e["visto"])
        main = brighten(ev.crop(folder, e["visto"], rec))
        path, box = ev.path(folder, listed[e["visto"]]["video_id"]), a.get("megadetector_bbox")
        info, f = ev.info(path), int(a.get("frame_number") or 0)
        video = info["tipo"] == "video"
        f = f if video else 0
        scene = ev.protect(path, rec, ev.frames(path, [f])[f])
        small = [(brighten(draw(scene, [(box, "", NEW_BGR)]) if box else scene), "")]
        other, step = next((c for c in e["ids"] if c != e["visto"]), None), round(0.8 * (info.get("fps") or 25))
        later = f + step if f + step <= int(a.get("ultimo_frame") or f) else f - step
        if other:
            small.append((brighten(ev.crop(folder, other)), ""))
        elif video and box and later >= int(a.get("primer_frame") or f):      # el mismo sitio, ampliado, un momento despues o antes
            pose = ev.protect(path, rec, ev.frames(path, [later])[later])
            h, w = pose.shape[:2]
            bw, bh = min(1.0, max(2.4 * box[2], 0.12)), min(1.0, max(2.4 * box[3], 0.12))
            x, y = min(max(box[0] + box[2] / 2 - bw / 2, 0), 1 - bw), min(max(box[1] + box[3] / 2 - bh / 2, 0), 1 - bh)
            small.append((brighten(pose[int(y * h):int((y + bh) * h), int(x * w):int((x + bw) * w)]), ""))
        top = mosaic([(main, "")], 1, NEAR, NEAR * 5 // 8)
        return np.vstack([top, mosaic((small + [(np.full((9, 16, 3), 32, np.uint8), "")])[:2], 2, NEAR // 2, NEAR - NEAR * 5 // 8)])

    def _near_sheet(self, folder: Path, rows: list[dict], cameras=None) -> tuple[dict, bytes | None]:
        aid = aids.current(self.cfg)
        guide = look(aid)                                  # antes de armar nada: si las fichas estan mal escritas, se dice ya
        deep = bool(rows[0].get("fondo"))                  # pedido por la persona: una imagen entera para cada evento
        st, listed = AgentStore(folder), {i["id"]: i for i in self.s.species.list_items(folder)["items"]}
        tiles, entries, info, blocked = [], {}, {}, []
        for e in rows:
            if len(tiles) == (1 if deep else PER_NEAR):
                break
            try:
                img = self._deep_block(folder, e, listed) if deep else self._near_block(folder, e, listed)
            except AgentError as exc:
                blocked.append({"id": e["visto"], "motivo": str(exc)[:120]})
                continue
            n = str(len(tiles) + 1)
            tiles.append((img, f" {n} "))
            like = aids.similar(self.s.engine.taxonomy(), folder, listed[e["visto"]]) if aid == "parecidos" else []
            entries[n] = {"ids": e["ids"], "camara": e["camara"], "visto": e["visto"], **({"pista": [x["etiqueta"] for x in like]} if like else {})}
            info[n] = {**self.clues(folder, listed[e["visto"]], listed, True), **({"se_parece_a": aids.say(like)} if like else {}), **({"opciones": aids.options(listed[e["visto"]])} if aid == "opciones" else {}), **({"primera_respuesta": e["antes"]} if e["antes"] else {}),
                       **({"la_persona_dice": e["nota"]} if e.get("nota") else {})}
        if blocked:
            self._leave(st, [c for e in rows if e["visto"] in {b["id"] for b in blocked} for c in e["ids"]], [b["id"] for b in blocked])
        if not tiles:
            return {"mosaico": None, "nota": "No queda nada por mirar en mosaico.", "no_mostrados": blocked}, None
        mid = self._next(st)
        st.update_table("mosaicos", {mid: {"fase": "especies", "ronda": 2, "entradas": entries, "camaras": cameras, "creado": now(), "resuelto": None}})
        page = tiles[0][0] if deep else mosaic(tiles, min(NEAR_COLS, len(tiles)), NEAR, NEAR)
        jpeg, _, _ = encode(page, NEAR * NEAR_COLS, int(self.cfg["jpeg_calidad"]))
        return {"mosaico": mid, "segunda_mirada": True, "a_fondo": deep, **self.context(folder),
                **({"especies_ya_confirmadas": aids.zone_species(self.s.engine.taxonomy())} if aid == "opciones" else {}), "casillas": len(tiles), "representan": sum(len(e["ids"]) for e in entries.values()),
                "quedan_eventos": max(0, len(rows) - len(tiles) - len(blocked)), "no_mostrados": blocked, "detalle": info,
                "siga": ("Un solo animal, en varios momentos. " if deep else "Cada casilla: el recorte en grande, la escena y otra toma. ")
                        + f"{guide} resolve_review_mosaic(mosaico={mid}, respuestas="
                        "{numero: especie}, rasgos={numero: lo que ve}, confianza={numero: 0 a 1}). Genero o familia solo si de verdad no "
                        "se distingue; ? si no se ve el animal."}, jpeg

    def _leave(self, st: AgentStore, ids: list[str], seen: list[str], said: dict | None = None, ruled: set = frozenset()) -> None:
        """Ni de cerca se pudo: queda para la persona, sin proponerle algo que no sirve."""
        st.update_table("revisados", {f"especies|{c}": {"fecha": now(), "sin_especie": True, **({"dijo": said[c]} if (said or {}).get(c) else {}),
                                                        **({"regla": True} if c in ruled else {})} for c in ids})
        old = st.table("acercar")
        st.update_table("acercar", {v: {**old[v], "hecho": now()} for v in seen if v in old})

    def vague(self, folder: Path) -> list[dict]:
        """Propuestas sin decidir que no llegaron a especie y nunca se miraron de cerca."""
        return [p for p in AgentStore(folder).proposals().values() if p["estado"] == "pendiente" and not p["datos"].get("de_cerca")
                and (p["tipo"] == "especie_lote" and p["datos"].get("nivel") != "especie" or p["tipo"] == "aceptar_especies")
                and self._vague_crops(p)]

    def _vague_crops(self, p: dict) -> list[str]:
        if p["tipo"] == "especie_lote":
            return p["datos"]["recortes"]
        tax = self.s.engine.taxonomy()
        return [c for c in p["datos"]["recortes"] if (x := tax.taxon(p["huella"][c][0])) and x.nivel != "especie"]

    def refine(self, folder: Path, who: str) -> dict:
        """La persona pide llegar a la especie: esas propuestas se retiran y sus recortes van a la segunda mirada."""
        st, listed = AgentStore(folder), {i["id"]: i for i in self.s.species.list_items(folder)["items"]}
        rows = [(p, self._vague_crops(p)) for p in self.vague(folder)]
        total = 0
        for p, crops in rows:
            self.s.props.reject(folder, [p["id"]], who, "Se vuelve a mirar de cerca para llegar a la especie.", human=True)
            keep = [c for c in p["datos"]["recortes"] if c not in crops and listed.get(c, {}).get("status") == "pendiente"]
            if keep:
                self.s.props.accept_species(folder, p["agente"], keep, p["justificacion"], p["confianza"])
            groups = group_events([listed[c] for c in crops if listed.get(c, {}).get("status") == "pendiente"], float(self.cfg["evento_minutos"]))
            self._queue(st, [{"ids": [i["id"] for i in g], "camara": g[0]["camera"], "visto": self._best(g)["id"],
                              "antes": p["datos"].get("nombre_cientifico") or "?"} for g in groups])
            total += sum(map(len, groups))
        return {"propuestas": len(rows), "recortes": total}

    @staticmethod
    def _best(group: list[dict]) -> dict:
        return max(group, key=lambda i: ((i["bbox"] or [0, 0, 0, 0])[2] * (i["bbox"] or [0, 0, 0, 0])[3], i["score"] or 0))

    def full(self, folder: Path) -> bool:
        """La persona autorizo que la IA mire todos los archivos de esta campaña (gasto alto)."""
        return bool(AgentStore(folder).table("permisos").get("revision_completa"))

    def _cap(self, key: str, share: float, total: int) -> int:
        return max(int(self.cfg[key]), math.ceil(share * total))

    def _detection(self, folder: Path, cameras, full: bool | None = None) -> tuple[list[dict], list[dict], dict]:
        """(para mosaico, para mirar de cerca, conteos). Sin permiso de la persona, solo lo dudoso y hasta un tope:
        lo claro no lo mira la IA, lo confirma la persona."""
        full = self.full(folder) if full is None else full
        st = AgentStore(folder)
        busy, signals, opened, doubts = self._busy(st, "deteccion"), st.table("senales"), st.table("miradas"), st.table("dudas")
        everything = self.s.review.list_items(folder)["items"]
        counting = {i["id"] for i in self._groups(folder, cameras, True)} - set(doubts)
        sheet, close, clear, n = [], [], [], {"con_personas": 0, "claros": 0, "vacios_sin_reanalisis": 0, "fuera_del_tope": 0}
        for i in everything:
            if i["status"] != "pendiente" or i["id"] in busy or (cameras and i["camera"] not in cameras):
                continue
            if i["persona"]:
                n["con_personas"] += 1
                continue
            if i["id"] in counting:                          # se cuenta aparte y sin tope
                continue
            new = (signals.get(i["id"]) or {}).get("sin_registrar") or []
            rank = new[0]["confianza_max"] if new else 0
            audit = sampled(i["id"], float(self.cfg["muestreo_aleatorio"]))
            if i["id"] in doubts:                            # en el mosaico no se vio bien
                close.append((100, {"id": i["id"], "motivos": [doubts[i["id"]]["motivo"]], "_nuevo": new[0] if new else None}))
                continue
            if i["category"] == WITHOUT:
                n["vacios_sin_reanalisis"] += i["id"] not in signals
                if new:
                    sheet.append((1 + rank, {**i, "_nuevo": new[0]}))
                elif full and i["kind"] == "video":          # un solo cuadro no dice si un video esta vacio
                    close.append((0, {"id": i["id"], "motivos": ["revision completa"]}))
                elif full or audit:
                    sheet.append((0, i))
                else:
                    n["claros"] += 1
                continue
            weak = max(0.0, float(self.cfg["confianza_dudosa"]) - (i["confidence"] if i["confidence"] is not None else 1))
            if weak or full or audit:
                sheet.append((weak and 3 + weak, i))                # antes que las señales de vacios, que son muchas mas
            else:
                clear.append(i)
        extra = self._spots(clear, st)
        sheet += extra
        n["claros"] += len(clear) - len(extra)
        sheet.sort(key=lambda x: -x[0])
        close.sort(key=lambda x: -x[0])
        if not full:
            # Lo que ya se envio cuenta una vez, y no contra si mismo si quedo sin responder.
            shown = {e["visto"] for m in st.table("mosaicos").values() if m["fase"] == "deteccion" and m.get("ronda", 1) == 1
                     for e in m["entradas"].values()} - {i["id"] for _, i in sheet}
            near = set(opened) - {i["id"] for _, i in close}
            for rows, room in ((sheet, self._cap("dudas_max", 0.10, len(everything)) - len(shown)),
                               (close, self._cap("cerca_max", 0.02, len(everything)) - len(near))):
                n["fuera_del_tope"] += max(0, len(rows) - max(0, room))
                del rows[max(0, room):]
        return [i for _, i in sheet], [i for _, i in close], n

    def _groups(self, folder: Path, cameras, asked: bool = False) -> list[dict]:
        """Archivos donde hay que CONTAR: varios animales (o varios recortes) y los de esa misma camara en los minutos cercanos, porque la
        manada sigue pasando. Tambien los que solo dio por buenos la IA: antes contaba viendo el numero de crAIX."""
        st, minutes = AgentStore(folder), float(self.cfg["evento_minutos"])
        done, signals, old = st.table("conteos"), st.table("senales"), {k.split("|", 1)[1] for k, v in st.table("revisados").items() if v and k.startswith("deteccion|")}
        live = {k for p in st.proposals().values() if p["estado"] in ("pendiente", "aprobada") and p["tipo"] != "especie"
                for k in [*(p["datos"].get("archivos") or []), p["archivo"]] if k}
        items = [i for i in self.s.review.list_items(folder)["items"] if i["category"] == WITH and (not cameras or i["camera"] in cameras)]
        many = lambda i: max(i["count_model"] or 1, len(i["animals"])) > 1 or bool((signals.get(i["id"]) or {}).get("sin_registrar"))     # noqa: E731

        def when(i):
            try:
                return dt.datetime.fromisoformat(i["timestamp"] or "")
            except ValueError:
                return None
        herd = [(i["camera"], when(i)) for i in items if many(i)]
        near = lambda i: (t := when(i)) is not None and any(c == i["camera"] and h and abs((h - t).total_seconds()) <= 60 * minutes for c, h in herd)     # noqa: E731
        out = []
        for i in items:
            d = done.get(i["id"]) or {}
            if i["id"] in live or f"deteccion|{i['id']}" in self._held(folder) or i["persona"] or d.get("listo") or (asked and not d.get("persona")):
                continue
            if not d.get("persona"):
                by_ai = i["status"] != "pendiente" and str(i["reviewer"] or "").startswith(AI_PREFIX)
                if not by_ai and (i["status"] != "pendiente" or i["id"] in old) or not (many(i) or near(i)):
                    continue
            out.append(i)
        return sorted(out, key=lambda i: (i["camera"], i["timestamp"] or "", i["id"]))

    def _moments(self, path: Path, rec: dict | None, info: dict, skip: set[int]) -> tuple[list[int], int]:
        """(los cuadros con mas animales, el mejor). Los busca MegaDetector en este computador, repartidos por el video; no gasta tokens."""
        ev = self.s.ev
        if info["tipo"] != "video":
            return [0], 0
        known = [a.get("frame_number") for a in ReviewService.animals_of(rec or {})] + [((rec or {}).get("conteo") or {}).get("frame_max_simultaneo")]
        times = {ev.frame_of(info, info["duracion_s"] * (k + 0.5) / 16) for k in range(16)} | {int(f) for f in known if f}
        gap = max(1, round(info["duracion_s"] * (info.get("fps") or 25) / 14))
        times = sorted(f for f in times if all(abs(f - s) >= gap // 2 for s in skip)) or sorted(times)
        score = {}
        try:
            ev.require_idle("Contar")
            for f in times:
                for n, img in ev.frames(path, [f]).items():
                    score[n] = len(ev.detect_animals(img, 0.2))
        except Exception:                                    # noqa: BLE001 - sin detector se cuenta igual, con lo ya registrado
            score = {f: len(ev.known_boxes(rec, info, f)) for f in times}
        picked = []
        for space in (gap, 1):
            for f in sorted(score, key=lambda f: (-score[f], f)):
                if len(picked) < MOMENTS and all(abs(f - p) >= space for p in picked):
                    picked.append(f)
        if not picked:
            raise AgentError("No se pudo leer el video.")
        return sorted(picked), picked[0]

    def _count_sheet(self, folder: Path, rows: list[dict], cameras) -> tuple[dict, bytes | None]:
        """Un solo archivo en grande, sin recuadros y sin decir cuantos conto crAIX: con el numero a la vista la IA solo lo repetia."""
        ev, st, blocked = self.s.ev, AgentStore(folder), []
        for k, i in enumerate(rows):
            before = st.table("conteos").get(i["id"]) or {}
            try:
                path = ev.path(folder, i["id"])
                rec, info = ev.record(folder, path), ev.info(path)
                frames, best = self._moments(path, rec, info, {f for v in before.get("vistas") or [] for f in v["cuadros"]})
                got = ev.frames(path, frames)
                flagged = (st.table("senales").get(i["id"]) or {}).get("persona", 0) >= 0.3
                tiles = [(brighten(ev.protect(path, rec, got[f], flagged)), f" momento {n} ") for n, f in enumerate(frames, 1) if f in got]
            except AgentError as exc:                        # personas o archivo ilegible: lo ve una persona
                blocked.append({"id": i["id"], "motivo": str(exc)[:120]})
                st.update_table("conteos", {i["id"]: {**before, "listo": True, "motivo": str(exc)[:120]}})
                continue
            mid = self._next(st)
            entry = {"ids": [i["id"]], "camara": i["camera"], "visto": i["id"], "cuadros": frames, "cuadro": best}
            st.update_table("mosaicos", {mid: {"fase": "deteccion", "ronda": 2, "conteo": True, "entradas": {"1": entry}, "camaras": cameras, "creado": now(), "resuelto": None}})
            w, cols = (COUNT, COUNT_COLS) if len(tiles) > 1 else (COUNT * COUNT_COLS, 1)
            jpeg, _, _ = encode(mosaic(tiles, cols, w, w * 9 // 16), COUNT * COUNT_COLS, int(self.cfg["jpeg_calidad"]))
            told = {"id": i["id"], **({"momentos": [f"{ev.second_of(info, f):.0f} s" for f in frames]} if info["tipo"] == "video" else {}),
                    **({"indicacion": before["nota"]} if before.get("nota") else {})}
            return {"mosaico": mid, "conteo": True, "casillas": 1, "representan": 1, "quedan_eventos": len(rows) - k - 1, "no_mostrados": blocked, "detalle": {"1": told},
                    "siga": "Un solo archivo (casilla 1) en varios momentos. Cuente los animales de CADA momento por separado, tambien los tapados o cortados por el "
                            f"borde, y responda el mayor: no los sume. resolve_review_mosaic(mosaico={mid}, respuestas={{1: numero}}, rasgos={{1: 'momento 1: …'}}); ? si no se distingue."}, jpeg
        return {"mosaico": None, "nota": "No queda nada por contar.", "no_mostrados": blocked}, None

    def _resolve_count(self, folder: Path, mid: str, e: dict, answer: str, agent: dict, feature: str, trust: float | None) -> dict:
        """Coincide a ciegas con crAIX: queda. No coincide o duda: otra mirada en otros momentos antes de proponer. Vale el mayor de los dos,
        porque el conteo es el maximo a la vez."""
        a = answer.lower()
        v = 0 if a in NO else 1 if a in YES else None if a in DOUBT else int(a) if a.isdecimal() else -1
        if v is not None and not 0 <= v <= 200:
            raise AgentError(f"Responda cuantos animales hay a la vez (0, 1, 2…) o ?. No entiendo: {answer}")
        st, k = AgentStore(folder), e["visto"]
        item = next((i for i in self.s.review.list_items(folder)["items"] if i["id"] == k), None)
        out = {"propuestas": [], "confirmados": 0, "coinciden": 0, "acuerdo": None, "mirar_de_cerca": [], "para_la_persona": 0, "errores": []}
        if not item:
            return out
        old = st.table("conteos").get(k) or {}
        looks = [*(old.get("vistas") or []), {"n": v, "cuadros": e["cuadros"], "cuadro": e["cuadro"], "rasgos": feature[:400], "confianza": trust}]
        base = item["count_final"] or item["count_model"] or 1
        if item["kind"] == "video" and len(looks) == 1 and (v != base or (trust is not None and trust < 0.6)):
            st.update_table("conteos", {k: {**old, "vistas": looks, "listo": False}})
            return {**out, "otra_mirada": True}
        seen = [x for x in looks if x["n"] is not None]
        top = max(seen, key=lambda x: x["n"]) if seen else None
        made, errors = out["propuestas"], out["errores"]
        if top is None:
            out["para_la_persona"] = 1
        elif top["n"] == base:
            out["confirmados"] = 1
            if item["status"] == "pendiente":
                pid = self._try(errors, "aprobar", lambda: self.s.props.approve_detections(
                    folder, agent, [k], f"La IA conto {base} sin saber el numero de crAIX, y coincide con el conteo de crAIX ({mid})."))
                if self._agree(folder, pid, made, errors):
                    out |= {"coinciden": 1, "acuerdo": pid}
        else:
            told = " y ".join(str(x["n"]) for x in seen)
            conf = [x["confianza"] for x in seen if x["confianza"] is not None]
            twice = f" Lo miró dos veces, en momentos distintos, y contó {told}; vale el mayor." if len(seen) > 1 else ""
            why = f"La IA ve {top['n']} a la vez y crAIX había contado {base}; contó sin conocer ese número.{twice} {top['rasgos']} ({mid})"
            info = self.s.ev.info(self.s.ev.path(folder, k))
            made.append(self._try(errors, k, lambda: self.s.props.count(folder, agent, k, top["n"], why, self.s.ev.second_of(info, top["cuadro"]), min(conf) if conf else None)
                                  if top["n"] else self.s.props.false_positive(folder, agent, k, why, min(conf) if conf else None)))
        out["propuestas"] = [p for p in made if p]
        st.update_table("conteos", {k: {"vistas": looks, "listo": True, "fecha": now(), "crAIX": base}})
        st.update_table("revisados", {f"deteccion|{k}": {"fecha": now(), "sin_decidir": top is None or bool(errors)}})
        return out

    @staticmethod
    def _spots(clear: list[dict], st: AgentStore) -> list[tuple[float, dict]]:
        """Una rama o una sombra fija se detecta siempre en el mismo punto. De cada punto repetido de una camara se mira UN archivo;
        si ahi no habia animal, tambien se miran los demas de ese punto. (Los animales tambien repiten sitio: no basta para descartar.)"""
        false, seen = [], []
        for m in st.table("mosaicos").values():
            if m["fase"] == "deteccion" and m["resuelto"]:
                for k, e in m["entradas"].items():
                    if e.get("caja"):
                        is_false = str(m["respuestas"].get(k, "?")).strip().lower() in NO
                        (false if is_false else seen).append((e["camara"], e["caja"]))
        same = lambda i, rows: any(c == i["camera"] and iou(b, i["animals"][0]["bbox"]) >= 0.5 for c, b in rows)      # noqa: E731
        out, groups = [], []
        for i in sorted((i for i in clear if i["animals"] and i["animals"][0].get("bbox")), key=lambda i: i["confidence"] or 0):
            if same(i, false):
                out.append((3, i))
                continue
            home = next((g for g in groups if g[0]["camera"] == i["camera"] and iou(g[0]["animals"][0]["bbox"], i["animals"][0]["bbox"]) >= 0.5), None)
            home.append(i) if home else groups.append([i])
        return out + [(2.5, g[0]) for g in groups if len(g) >= 4 and not same(g[0], seen)]

    def glance(self, folder: Path, item: str | None) -> None:
        """Abrir de a uno archivos sin revisar tambien gasta: tiene tope mientras la persona no autorice la revision completa."""
        if not item or self.full(folder):
            return
        st = AgentStore(folder)
        opened = st.table("miradas")
        if item in opened:
            return
        items = self.s.review.list_items(folder)["items"]
        if not any(i["id"] == item and i["status"] == "pendiente" for i in items):
            return
        if len(opened) >= self._cap("cerca_max", 0.02, len(items)):
            raise AgentError(f"Tope de archivos sin revisar que la IA abre uno por uno: {len(opened)}. Lo que falta lo revisa la "
                             "persona en «Revisar», o ella pulsa «Revisión completa con IA» en el panel de INGA (alto gasto). "
                             "No busque otra via: siga con las especies.")
        st.update_table("miradas", {item: now()})

    def plan(self, folder: Path, phase: str, cameras=None, full: bool | None = None) -> dict:
        """Cuanto costaria revisar, sin mirar nada."""
        if phase == "conteo":
            n = len(self._groups(folder, cameras))
            return {"fase": phase, "contar_individuos": n, "mosaicos": n, "imagenes_estimadas": n,
                    "tokens_de_imagen_estimados": n * _cells(MOMENTS, COUNT_COLS, COUNT) * 9 // 16, "nota": "Una imagen por archivo; las dudas llevan una segunda."}
        if phase == "especies":
            rule, groups, weak = self._species(folder, cameras)
            hard = self.for_person(folder, cameras)
            second = self._second(folder, cameras) + weak
            deep = sum(bool(e.get("fondo")) for e in second)
            crops = sum(map(len, groups)) + len(rule) + sum(len(e["ids"]) for e in second)
            tiles, detail = len(groups), {"recortes": crops, "por_regla_sin_imagen": len(rule), "claros_en_mosaico": len(groups),
                                          "segunda_mirada": len(second) - deep, "a_fondo": deep}
            if hard:
                detail["directo_a_la_persona"] = {"recortes": sum(len(e["ids"]) for e in hard), "motivos": sorted({e["motivo"] for e in hard})}
        else:
            full = self.full(folder) if full is None else full
            sheet, close, n = self._detection(folder, cameras, full)
            count = len(self._groups(folder, cameras, True))     # solo los que la persona pidio contar otra vez
            tiles = len(sheet)
            crops = len(sheet) + len(close) + count + n["claros"] + n["fuera_del_tope"]
            detail = {"alcance": "completa" if full else "solo lo dudoso", "archivos": crops, "en_mosaico": len(sheet), "mirar_de_cerca": len(close), "contar_individuos": count,
                      "ejemplos_de_cerca": [{"id": c["id"], "motivos": c["motivos"]} for c in close[:10]], **n}
            if n["vacios_sin_reanalisis"]:
                detail["sugerencia"] = "Se procesaron con una version anterior. start_recheck busca omitidos en ellos sin gastar tokens, pero tarda como la deteccion: pregunte antes si son muchos."
        near = detail.get("segunda_mirada", 0) + detail.get("mirar_de_cerca", 0)
        deep, count = detail.get("a_fondo", 0), detail.get("contar_individuos", 0)
        sheets = math.ceil(tiles / PER_SHEET) + math.ceil(near / PER_NEAR) + deep + count
        cost = _cells(tiles, COLS, TILE) + _cells(near, NEAR_COLS, NEAR) + deep * _cells(4, NEAR_COLS, NEAR) + count * _cells(MOMENTS, COUNT_COLS, COUNT) * 9 // 16
        one = crops * SINGLE_TOKENS
        return {"fase": phase, **detail, "mosaicos": sheets, "imagenes_estimadas": sheets,
                "tokens_de_imagen_estimados": cost, "tokens_si_mirara_uno_por_uno": one,
                "ahorro_estimado_pct": round(100 * (1 - cost / one)) if one else 0,
                "nota": "Solo cuenta imagenes; el texto y el contexto se suman aparte."}

    # ------------------------------------------------------------------ mosaico
    def _detection_tile(self, folder: Path, i: dict) -> tuple[np.ndarray, int, list | None]:
        ev = self.s.ev
        path = ev.path(folder, i["id"])
        rec, info, new = ev.record(folder, path), ev.info(path), i.get("_nuevo")
        frame = new["cuadro"] if new else i["frame_number"] if i["frame_number"] and info["tipo"] == "video" else ev.frame_of(info, None)
        frame = 0 if info["tipo"] == "imagen" else frame
        flagged = (AgentStore(folder).table("senales").get(i["id"]) or {}).get("persona", 0) >= 0.3
        img = ev.protect(path, rec, ev.frames(path, [frame])[frame], flagged)
        box = new["recuadro"] if new else (i["animals"][0].get("bbox") if i["animals"] else None)
        return self._zoom(draw(img, [(box, "", NEW_BGR)]), box) if box else img, frame, box

    @staticmethod
    def _zoom(img: np.ndarray, box: list) -> np.ndarray:
        """El animal con contexto: un cuadrado de al menos 40 % del alto."""
        h, w = img.shape[:2]
        side = int(min(max(2.2 * max(box[2] * w, box[3] * h), 0.4 * h), h, w))
        cx, cy = (box[0] + box[2] / 2) * w, (box[1] + box[3] / 2) * h
        x, y = int(min(max(cx - side / 2, 0), w - side)), int(min(max(cy - side / 2, 0), h - side))
        return img[y:y + side, x:x + side]

    def _look_block(self, folder: Path, i: dict, new: dict | None, doubt: bool) -> tuple[np.ndarray, dict]:
        """Un archivo en grande. Si la duda es si hay animal, la zona ampliada en varios momentos (lo vivo se mueve, la rama no);
        si es cuantos hay, el cuadro con mas individuos y el resto del video."""
        ev = self.s.ev
        path = ev.path(folder, i["id"])
        rec, info = ev.record(folder, path), ev.info(path)
        flagged = (AgentStore(folder).table("senales").get(i["id"]) or {}).get("persona", 0) >= 0.3
        video, last = info["tipo"] == "video", max(1, int(info.get("cuadros") or 1))
        box = new["recuadro"] if new else (i["animals"][0].get("bbox") if i["animals"] else None)
        if not video:
            main = 0
        elif new:
            main = new["cuadro"]
        elif i["animals"]:
            starts = [a["frame_number"] for a in rec.get("animales") or [] if a.get("frame_number")] or [i["frame_number"] or 1]
            main = starts[0] if doubt else max(starts, key=lambda f: len(ev.known_boxes(rec, info, f)))
        else:
            main = ev.frame_of(info, None)
        zoom, step = bool(doubt and box), round(info.get("fps") or 25)
        around = [min(max(main + d * step, 1), last) for d in (-1, 1, 2)] if zoom else []
        spread = [ev.frame_of(info, info["duracion_s"] * (k + 0.5) / (6 - len(around))) for k in range(6 - len(around))] if video else []
        got = ev.frames(path, sorted({main, *around, *spread})) if video else ev.frames(path, [0])
        if main not in got:
            raise AgentError("No se pudo leer el cuadro.")

        def view(f, close):
            img = ev.protect(path, rec, got[f], flagged)
            marks = [(b, f"a{k}", NEW_BGR) for k, b in ev.known_boxes(rec, info, f)]
            if f == main and new:
                marks.append((box, "", NEW_BGR))
            return self._zoom(draw(img, marks) if f == main else img, box) if close else draw(img, marks)
        seen = {"cuadro": main, "recuadro": box if new else None, "caja": box if i["category"] == WITH else None}
        if not video:
            return brighten(view(0, zoom)), seen
        small = [(brighten(view(f, True)), "") for f in around if f in got] \
            + [(brighten(view(f, False)), f"{ev.second_of(info, f):.0f}s") for f in spread if f in got]
        top = NEAR * 9 // 16
        return np.vstack([mosaic([(brighten(view(main, zoom)), "")], 1, NEAR, top),
                          mosaic(small + [(np.full((9, 16, 3), 32, np.uint8), "")] * (6 - len(small)), 3, NEAR // 3, (NEAR - top) // 2)]), seen

    def _look_sheet(self, folder: Path, rows: list[dict], cameras) -> tuple[dict, bytes | None]:
        """Detecciones de cerca: 4 archivos por imagen, en vez de abrirlos de a uno."""
        st, listed = AgentStore(folder), {i["id"]: i for i in self.s.review.list_items(folder)["items"]}
        doubts, tiles, entries, info, blocked = st.table("dudas"), [], {}, {}, []
        for c in rows:
            if len(tiles) == PER_NEAR:
                break
            i = listed[c["id"]]
            new = c.get("_nuevo") or next(iter((st.table("senales").get(i["id"]) or {}).get("sin_registrar") or []), None)
            try:
                img, seen = self._look_block(folder, i, new if i["category"] == WITHOUT else None, c["id"] in doubts)
            except AgentError as exc:                        # personas o archivo ilegible: lo ve una persona
                blocked.append({"id": i["id"], "motivo": str(exc)[:120]})
                continue
            n = str(len(tiles) + 1)
            tiles.append((img, f" {n} "))
            entries[n] = {"ids": [i["id"]], "camara": i["camera"], "visto": i["id"], **seen}
            info[n] = {"id": i["id"], "motivos": c["motivos"]}
        if blocked:
            st.update_table("revisados", {f"deteccion|{b['id']}": {"fecha": now(), "sin_decidir": b["motivo"]} for b in blocked})
        if not tiles:
            return {"mosaico": None, "nota": "No queda nada por mirar en mosaico.", "no_mostrados": blocked}, None
        mid = self._next(st)
        st.update_table("mosaicos", {mid: {"fase": "deteccion", "ronda": 2, "entradas": entries, "camaras": cameras, "creado": now(), "resuelto": None}})
        st.update_table("miradas", {e["visto"]: now() for e in entries.values()})
        jpeg, _, _ = encode(mosaic(tiles, min(NEAR_COLS, len(tiles)), NEAR, NEAR), NEAR * NEAR_COLS, int(self.cfg["jpeg_calidad"]))
        return {"mosaico": mid, "de_cerca": True, "casillas": len(tiles), "representan": len(tiles),
                "quedan_eventos": max(0, len(rows) - len(tiles) - len(blocked)), "no_mostrados": blocked, "detalle": info,
                "siga": "Cada casilla es un archivo: arriba el mejor momento y abajo otros instantes del mismo video. Diga si hay un animal. "
                        f"resolve_review_mosaic(mosaico={mid}, respuestas={{numero: animal, vacio o ?}})."}, jpeg

    # ------------------------------------------------------------------ varios revisores a la vez
    def _held(self, folder: Path) -> set[str]:
        """Lo que alguna IA esta mirando ahora."""
        t, out = time.monotonic(), set(self.flying.get(str(folder), ()))
        for (where, _), (until, ids, _) in list(self._leases.items()):
            if where == str(folder) and until > t:
                out |= ids
        return out

    def sheet(self, folder: Path, phase: str, cameras=None, asked: bool = False, model: str = "", reserve: int = 0) -> tuple[dict, bytes | None]:
        """`reserve`: el numero que hace este mosaico para su revisor (0: sin reservar). Lo de este mosaico no se le entrega a otro revisor hasta que se resuelva o pase LEASE_S."""
        with self._turn:
            meta, jpeg = self._sheet(folder, phase, cameras, asked, model)
            if reserve and meta.get("mosaico"):
                m = AgentStore(folder).table("mosaicos")[meta["mosaico"]]
                key = "especies" if m["fase"] == "especies" else "deteccion"
                self._leases[str(folder), meta["mosaico"]] = time.monotonic() + LEASE_S, {f"{key}|{i}" for e in m["entradas"].values() for i in e["ids"]}, reserve
        return meta, jpeg

    def reserved(self, folder: Path, mid: str) -> int:
        """Cuantos lleva el revisor que lo tiene; 0 si nadie lo reservo."""
        return self._leases.get((str(folder), mid), (0, set(), 0))[2]

    def _sheet(self, folder: Path, phase: str, cameras=None, asked: bool = False, model: str = "") -> tuple[dict, bytes | None]:
        """Siguiente mosaico por resolver. En especies van primero las que SpeciesNet ve claras (16 por imagen) y despues, en detalle,
        las demas. `asked`: solo lo que la persona pidio mirar mas a detalle."""
        self.s.policy.require("propuesta", "Preparar mosaicos")
        if phase == "conteo":
            return self._count_sheet(folder, self._groups(folder, cameras, asked), cameras)
        st, tiles, entries, blocked, rows, info = AgentStore(folder), [], {}, [], [], {}
        busy = self._held(folder)
        wait = {"mosaico": None, "espera": True, "nota": "Esperando respuestas."}, None            # mejor llenar la hoja que mandarla a medias
        if phase == "especies":
            _, clear, weak = self._species(folder, cameras, model)
            second = self._second(folder, cameras)
            rows = [e for e in second if e.get("fondo")] or ([] if asked else second + weak)
            pool = [(g[0]["camera"], g) for g in clear] if not asked and not (rows and rows[0].get("fondo")) else []
            listed = {i["id"]: i for i in self.s.species.list_items(folder)["items"]}
        else:
            some, close, _ = self._detection(folder, cameras)
            if asked:
                mine = {k for k, d in st.table("dudas").items() if d.get("persona")}
                some, close = [], [c for c in close if c["id"] in mine]
            count = self._groups(folder, cameras, True)
            count = [i for i in count if i["id"] not in {c["id"] for c in close}]
            if not some and busy and close and len(close) < PER_NEAR:
                return wait
            if not some and close:
                meta, jpeg = self._look_sheet(folder, close, cameras)
                if jpeg is not None or not count:
                    return {**meta, "quedan_eventos": meta.get("quedan_eventos", 0) + len(count)}, jpeg
            if not some and count:
                return self._count_sheet(folder, count, cameras)
            pool = [(i["camera"], [i]) for i in some]
        for cam, group in pool:
            if len(tiles) == PER_SHEET:
                break
            try:
                if phase == "especies":
                    best = self._best(group)
                    img, extra = self.s.ev.crop(folder, best["id"], self.s.ev.record(folder, folder / best["video_id"])), {"visto": best["id"]}
                else:
                    img, frame, box = self._detection_tile(folder, group[0])
                    extra = {"visto": group[0]["id"], "cuadro": frame, "recuadro": box if group[0].get("_nuevo") else None,
                             "caja": box if group[0]["category"] == WITH else None}
            except AgentError as exc:            # personas o archivo ilegible: lo ve una persona
                blocked.append({"id": group[0]["id"], "motivo": str(exc)[:120]})
                continue
            n = len(tiles) + 1
            tiles.append((img, f" {n} "))
            entries[str(n)] = {"ids": [i["id"] for i in group], "camara": cam, **extra}
            if phase == "especies":
                info[str(n)] = self.clues(folder, best, listed, False)
        left = max(0, len(pool) - len(tiles) - len(blocked))
        if not tiles and rows and busy and len(rows) < PER_NEAR and not rows[0].get("fondo"):
            return wait
        if not tiles and rows:
            return self._near_sheet(folder, rows, cameras)
        if not tiles:
            return {"mosaico": None, "nota": "No queda nada por mirar en mosaico." + (" Lo demás es claro o pasa el tope: lo confirma la persona." if phase != "especies" else ""), "no_mostrados": blocked}, None
        mid = self._next(st)
        st.update_table("mosaicos", {mid: {"fase": phase, "entradas": entries, "camaras": cameras, "creado": now(), "resuelto": None}})
        jpeg, _, _ = encode(mosaic(tiles, min(COLS, len(tiles)), TILE, TILE), TILE * COLS, int(self.cfg["jpeg_calidad"]))
        ask = "la ESPECIE que ve (p. ej. pecari tajacu), sea o no la de SpeciesNet; vacio si no hay animal; ? si no se ve bien" \
            if phase == "especies" else "animal, vacio o ?"
        return {"mosaico": mid, "casillas": len(tiles), "representan": sum(len(e["ids"]) for e in entries.values()),
                "quedan_eventos": left + len(rows), "no_mostrados": blocked, **({"detalle": info, "zona": self.zone(folder)} if info else {}),
                "siga": f"resolve_review_mosaic(mosaico={mid}, respuestas={{numero: {ask}}})"}, jpeg

    # ------------------------------------------------------------------ respuestas
    def resolve(self, folder: Path, mid: str, answers: dict[str, str], agent: dict, features: dict | None = None,
                confidence: dict | None = None) -> dict:
        with self._turn:
            until, mine, _ = self._leases.get((str(folder), mid), (0, set(), 0))
            if mine and until <= time.monotonic() and mine & self._held(folder):
                raise AgentError(f"{mid} tardó demasiado y sus casillas ya las mira otro revisor. No se registró nada.")
            out = self._resolve(folder, mid, answers, agent, features, confidence)
            self._leases.pop((str(folder), mid), None)           # con un error sigue reservado: el revisor corrige y contesta otra vez
        return out

    def _resolve(self, folder: Path, mid: str, answers: dict[str, str], agent: dict, features: dict | None, confidence: dict | None) -> dict:
        st = AgentStore(folder)
        m = st.table("mosaicos").get(mid)
        if not m:
            raise AgentError(f"No existe el mosaico {mid}.")
        if m["resuelto"]:
            raise AgentError(f"{mid} ya se resolvio.")
        unknown = set(answers) - set(m["entradas"])
        if unknown:
            raise AgentError(f"El mosaico no tiene las casillas {', '.join(sorted(unknown))}.")
        told = {n: str(answers.get(n, "?")).strip() for n in m["entradas"]}
        out = self._resolve_species(folder, mid, m["entradas"], told, agent, m.get("ronda", 1) == 2, features or {}, confidence or {}) \
            if m["fase"] == "especies" else self._resolve_count(folder, mid, m["entradas"]["1"], told["1"], agent, str((features or {}).get("1", "")), (confidence or {}).get("1")) \
            if m.get("conteo") else self._resolve_look(folder, mid, m["entradas"], told, agent) if m.get("ronda", 1) == 2 \
            else self._resolve_detection(folder, mid, m["entradas"], told, agent)
        st.update_table("mosaicos", {mid: {**m, "resuelto": now(), "respuestas": answers, "rasgos": features or {}, "confianza": confidence or {},
                                            "quien": (agent or {}).get("modelo") or "", "propuestas": out.get("propuestas") or []}})
        return {"mosaico": mid, **out}

    def index(self, folder: Path, mid: str = "", find: str = "", limit: int = 30) -> dict:
        """Lo que la IA ya reviso, sin imagenes: un renglon por mosaico, o las casillas de uno. Asi la conversacion no carga con la revision."""
        rows = {k: m for k, m in AgentStore(folder).table("mosaicos").items() if m.get("resuelto")}
        says = lambda m, n: str((m.get("respuestas") or {}).get(n, "?"))                                     # noqa: E731
        if mid:
            m = rows.get(mid)
            if not m:
                raise AgentError(f"{mid} no existe o aún no se ha resuelto.")
            return {"mosaico": mid, "fase": m["fase"], "fecha": m["resuelto"], "quien": m.get("quien", ""), "propuestas": m.get("propuestas", []), "casillas": {
                n: {"visto": e["visto"], "camara": e["camara"], "representa": len(e["ids"]), "respuesta": says(m, n), "rasgos": (m.get("rasgos") or {}).get(n, ""),
                    "confianza": (m.get("confianza") or {}).get(n)} for n, e in m["entradas"].items()}}
        out, want = [], find.strip().lower()
        for k, m in sorted(rows.items(), key=lambda x: (x[1]["resuelto"], x[0]), reverse=True):
            cells = [(n, e) for n, e in m["entradas"].items() if not want or want in " ".join([e["camara"], *e["ids"], says(m, n), *m.get("propuestas", [])]).lower()]
            if not cells:
                continue
            tally: dict[str, int] = {}
            for n, _ in cells:
                tally[says(m, n)] = tally.get(says(m, n), 0) + 1
            out.append({"mosaico": k, "fase": m["fase"], "fecha": m["resuelto"], "camaras": sorted({e["camara"] for _, e in cells}), "dijo": tally,
                        **({"casillas": [n for n, _ in cells]} if want else {}), "propuestas": m.get("propuestas", [])})
        return {"total": len(out), "mosaicos": out[:max(1, min(int(limit), 100))], "nota": "Para el detalle de uno: get_review_index(mosaico=…)."}

    def _try(self, errors: list, what: str, fn):
        try:
            return fn()["id"]
        except (AgentError, FileNotFoundError) as exc:
            errors.append(f"{what}: {str(exc)[:160]}")

    def _resolve_species(self, folder: Path, mid: str, entries: dict, answers: dict, agent: dict, near: bool,
                         features: dict, confidence: dict) -> dict:
        """Primera vuelta: solo se propone lo que llega a especie; lo demas pasa a la segunda mirada. En la segunda vale un genero
        o una familia si de verdad no se distingue mas, pero nunca «mamifero» o «ave»: eso queda para la persona."""
        from .audit import pair_key
        tax, st = self.s.engine.taxonomy(), AgentStore(folder)
        listed = {i["id"]: i for i in self.s.species.list_items(folder)["items"]}
        named = {n: match_taxon(tax, a) for n, a in answers.items() if a.lower() not in DOUBT | NO}
        lost = [f"{n}: {answers[n]}" for n, t in named.items() if t is None]
        if lost:
            raise AgentError("No reconozco estos nombres: " + "; ".join(lost) + ". Use search_species_taxonomy, un nivel "
                             "mas general o propose_new_species si no esta en el diccionario. No se registro nada.")
        accept, fix, close, person, errors, no, empty, same = [], {}, [], [], [], st.table("descartadas"), [], []
        trust, hard, why_person = self.cfg.get("aceptar_coincidencias", True), self._hard((agent or {}).get("modelo") or "agente"), []
        said, ruled = {}, set()
        for n, e in entries.items():
            ids = [c for c in e["ids"] if c in listed and listed[c]["status"] == "pendiente"]
            if not ids:
                continue
            t, model = named.get(n), tax.taxon(listed[ids[0]]["prediction"]["etiqueta"])
            rel = relation(t, model) if t else "duda"
            useful = t is not None and t.nivel not in VAGUE and (t.nombre_cientifico or t.nombre_comun) not in no.get(e["visto"], [])
            blank = self._blank(listed[ids[0]])
            said |= {c: t.label if t else "" for c in ids}
            if str(features.get(n) or "").startswith(UNKNOWN):
                ruled |= set(ids)                          # vio otra cosa: no se le pega el nombre de sus compañeros
            if t and rel == "distinto" and hard and (rule := hard.get(pair_key(t.nombre_cientifico or "", model.nombre_cientifico or ""))):
                person += ids                             # justo el par que esa IA confunde: su palabra no basta para proponer el cambio
                ruled |= set(ids)
                why_person.append(self._why(rule))
                if not near:
                    self._leave(st, ids, [], said, ruled)
                continue
            if (near or blank) and answers[n].lower() in NO and e["visto"] in ids:      # crAIX lo dio por animal y no lo es
                empty.append(e["visto"])
            elif trust and useful and rel == "igual" and (near or model.nivel == "especie") and (confidence.get(n) is None or float(confidence[n]) >= 0.6):
                for c in ids:
                    (accept if self.s.props.alone(folder, listed[c]) else same).append((n, c))
            elif not trust and useful and rel in ("igual", "agente_general") and (model.nivel == "especie" or near):
                accept += [(n, c) for c in ids]
            elif trust and near and rel in ("igual", "agente_general"):
                person += ids                             # igual sin seguridad, o solo el genero: no es otra respuesta que proponer
            elif useful and (near or t.nivel == "especie" and (rel == "agente_preciso" or not trust and rel != "distinto" or blank and (confidence.get(n) is None or float(confidence[n]) >= 0.6))):
                fix.setdefault(t.label, []).extend((n, c) for c in ids)
            elif near:
                person += ids
            else:
                close.append({"ids": ids, "camara": e["camara"], "visto": e["visto"], "antes": answers[n], "casilla": n})
        st.update_table("revisados", {f"especies|{c}": {"fecha": now(), "sin_animal": True} for c in empty})
        herd = self._by_herd(folder, listed, fix, {c: listed[c]["prediction"]["etiqueta"] for _, c in same + accept}, {c: said[c] for c in person if c not in ruled})
        for label, crops in herd.items():
            fix.setdefault(label, []).extend((None, c) for c in crops)
        together = {c for crops in herd.values() for c in crops}
        person = [c for c in person if c not in together]
        if near:
            self._leave(st, person + empty, [e["visto"] for e in entries.values()], said, ruled)
        self._queue(st, [{k: v for k, v in c.items() if k != "casilla"} for c in close])
        made = []
        seen = f"Mirado de cerca en {mid}, con la escena y otros momentos." if near else \
            f"Comprobado en el mosaico {mid}: un recorte por evento (misma camara, prediccion y hora cercana)."

        def sure(rows):
            given = [float(confidence[n]) for n in {n for n, _ in rows} if confidence.get(n) is not None]
            return min(given) if given and all(0 <= x <= 1 for x in given) else None

        def traits(rows):
            return "; ".join(dict.fromkeys(str(features[n]).strip() for n, _ in rows if features.get(n)))[:600]
        agreed, pid = 0, None
        if same:
            why = traits(same)
            pid = self._try(errors, "coinciden", lambda: self.s.props.accept_species(
                folder, agent, [c for _, c in same], f"{seen} Coincide con SpeciesNet." + (f" {why}" if why else ""), sure(same), near))
            agreed += len(same) if self._agree(folder, pid, made, errors) else 0
        by_file = {}
        for c in empty:
            by_file.setdefault(listed[c]["video_id"], []).append(c)
        whole = {v for v, cs in by_file.items() if len(cs) >= listed[cs[0]]["animals_in_file"]}      # ninguno es un animal: una sola decision
        for c in [c for v, cs in by_file.items() for c in (cs[:1] if v in whole else cs)]:
            why = f"Mirado en {mid}, al identificar la especie: ahi no se ve ningun animal."
            made.append(self._try(errors, c, lambda x=listed[c]: self.s.props.not_animal(folder, agent, x["id"], why)
                                  if x["video_id"] not in whole else self.s.props.false_positive(folder, agent, x["video_id"], why)))
        if accept:
            why = traits(accept)
            made.append(self._try(errors, "aceptar", lambda: self.s.props.accept_species(
                folder, agent, [c for _, c in accept], f"{seen} Coincide con SpeciesNet." + (f" {why}" if why else ""), sure(accept), near)))
        for label, rows in fix.items():
            rel = {relation(tax.taxon(label), tax.taxon(listed[c]["prediction"]["etiqueta"])) for _, c in rows}
            say = " No coincide con SpeciesNet." if "distinto" in rel else " Precisa la prediccion de SpeciesNet."
            if k := sum(n is None for n, _ in rows):
                say += f" {k} no se {'distingue' if k == 1 else 'distinguen'} bien solo{'' if k == 1 else 's'}: se {'incluye' if k == 1 else 'incluyen'} porque {'sale' if k == 1 else 'salen'} a la vez con los demas, en el mismo video."
            if any(n and label in entries[n].get("pista", ()) for n, _ in rows):
                say += " crAIX le habia dado esta especie como pista, por parecido con recortes ya confirmados: no son dos opiniones independientes."
            made.append(self._try(errors, label.split(";")[-1], lambda lb=label, r=rows, s=say: self.s.props.species_batch(
                folder, agent, [c for _, c in r], lb, seen + s, traits(r), sure(r), near=near)))
        return {"propuestas": [p for p in made if p], "coinciden": agreed, "acuerdo": pid if agreed else None, "sin_animal": len(empty), "aceptados": len(accept) + agreed, "corregidos": sum(map(len, fix.values())),
                "mirar_de_cerca": [{"casilla": c["casilla"], "representa": len(c["ids"]), "usted_dijo": c["antes"]} for c in close],
                "para_la_persona": len(person), **({"motivos_para_la_persona": sorted(set(why_person))} if why_person else {}), "errores": errors,
                "nota": "Lo que no llego a especie sale en grande al terminar esta vuelta: siga con get_review_mosaic." if close else ""}

    def _resolve_detection(self, folder: Path, mid: str, entries: dict, answers: dict, agent: dict) -> dict:
        bad = [f"{n}: {a}" for n, a in answers.items() if a.lower() not in YES | NO | DOUBT]
        if bad:
            raise AgentError("Responda animal, vacio o ?. No entiendo: " + "; ".join(bad))
        listed = {i["id"]: i for i in self.s.review.list_items(folder)["items"]}
        approve, made, close, errors, quiet = [], [], [], [], []
        for n, e in entries.items():
            item, a = listed.get(e["ids"][0]), answers[n].lower()
            if not item or item["status"] != "pendiente":
                continue
            has = item["category"] == WITH
            if a in DOUBT:
                close.append({"casilla": n, "id": item["id"]})
            elif (a in YES) == has:                          # dos que no ven nada no prueban que este vacio: eso lo cierra la persona
                (approve if has else quiet).append(item["id"])
            elif has:
                made.append(self._try(errors, item["id"], lambda i=item: self.s.props.false_positive(
                    folder, agent, i["id"], f"En el mosaico {mid} no se ve ningun animal dentro del recuadro de MegaDetector.")))
            elif e.get("recuadro"):
                made.append(self._try(errors, item["id"], lambda i=item, x=e: self.s.props.missing(
                    folder, agent, i["id"], x["cuadro"], [x["recuadro"]], f"MegaDetector lo vio con poca confianza y la IA lo confirmó al mirarlo (mosaico {mid}).")))
            else:
                close.append({"casilla": n, "id": item["id"], "motivo": "vio un animal en un archivo vacio: falta el recuadro"})
        agreed, pid0 = 0, None
        if approve:
            pid0 = self._try(errors, "aprobar", lambda: self.s.props.approve_detections(
                folder, agent, approve, f"La IA miró estos archivos y coincide con MegaDetector (mosaico {mid})."))
            agreed = len(approve) if self._agree(folder, pid0, made, errors) else 0
        AgentStore(folder).update_table("dudas", {c["id"]: {"fecha": now(), "motivo": c.get("motivo", "no se distingue en el mosaico")} for c in close})
        self._unseen(folder, quiet)
        return {"propuestas": [p for p in made if p], "confirmados": len(approve), "coinciden": agreed, "acuerdo": pid0 if agreed else None, "mirar_de_cerca": close,
                "para_la_persona": len(quiet), "errores": errors,
                "nota": "Lo dudoso sale en grande, agrupado, al terminar esta vuelta: no lo abra de a uno." if close else ""}

    def _resolve_look(self, folder: Path, mid: str, entries: dict, answers: dict, agent: dict) -> dict:
        """Segunda vuelta de detecciones: hay o no un animal. El conteo de crAIX no se toca. Lo que ni asi se distingue queda para la persona."""
        num = {n: 0 if a.lower() in NO else 1 if a.lower() in YES else None if a.lower() in DOUBT else int(a) if a.isdecimal() else -1 for n, a in answers.items()}
        bad = [f"{n}: {answers[n]}" for n, v in num.items() if v is not None and not 0 <= v <= 200]
        if bad:
            raise AgentError("Responda animal, vacio o ?. No entiendo: " + "; ".join(bad))
        st, listed = AgentStore(folder), {i["id"]: i for i in self.s.review.list_items(folder)["items"]}
        approve, made, person, box, errors, lost, quiet = [], [], [], [], [], [], []
        for n, e in entries.items():
            item, v = listed.get(e["visto"]), num[n]
            if not item or item["status"] != "pendiente":
                continue
            k, has = item["id"], item["category"] == WITH
            pid = "-"
            if v is None:
                person.append(k)
            elif bool(v) == has:
                (approve if has else quiet).append(k)
            elif has and v == 0:
                pid = self._try(errors, k, lambda i=k: self.s.props.false_positive(folder, agent, i, f"Mirado de cerca en {mid}, en varios momentos: no se ve ningun animal."))
            elif e.get("recuadro"):
                pid = self._try(errors, k, lambda i=k, x=e: self.s.props.missing(folder, agent, i, x["cuadro"], [x["recuadro"]],
                                f"MegaDetector lo vio con poca confianza y la IA lo confirmo de cerca, en varios momentos ({mid})."))
            elif found := self._locate(folder, k):           # se le escapo a crAIX: se busca donde esta, sin gastar otra imagen
                pid = self._try(errors, k, lambda i=k, x=found: self.s.props.missing(folder, agent, i, x[0], [x[1]],
                                f"La IA vio un animal en un archivo dado por vacio ({mid}) y MegaDetector, con mas sensibilidad, ubico donde."))
            else:
                lost.append(k)
                box.append({"casilla": n, "id": k, "motivo": "vio un animal sin recuadro: ubiquelo con get_video_frames y propose_missing_individual"})
            if pid is None:                                  # no se pudo registrar: que no vuelva a gastar otra imagen
                person.append(k)
            elif pid != "-":
                made.append(pid)
        agreed, pid0 = 0, None
        if approve:
            pid0 = self._try(errors, "aprobar", lambda: self.s.props.approve_detections(
                folder, agent, approve, f"La IA miro de cerca estos archivos y coincide con crAIX ({mid})."))
            agreed = len(approve) if self._agree(folder, pid0, made, errors) else 0
        done = [e["visto"] for e in entries.values()]         # una sola mirada de cerca por archivo
        st.update_table("revisados", {f"deteccion|{k}": {"fecha": now(), "sin_decidir": k in person + lost, "posible_animal": k in lost} for k in done})
        self._unseen(folder, quiet)
        return {"propuestas": [p for p in made if p], "confirmados": len(approve), "coinciden": agreed, "acuerdo": pid0 if agreed else None, "mirar_de_cerca": box, "para_la_persona": len(person) + len(lost) + len(quiet), "errores": errors}

    @staticmethod
    def _unseen(folder: Path, ids: list[str]) -> None:
        """Ni MegaDetector ni la IA vieron un animal: no se vuelve a gastar otra mirada, pero el archivo sigue pendiente."""
        AgentStore(folder).update_table("revisados", {f"deteccion|{k}": {"fecha": now(), "vacio": True} for k in ids})

    def _agree(self, folder: Path, pid: str | None, made: list, errors: list) -> bool:
        try:
            if pid and self.s.props.agree(folder, pid):
                return True
        except (ReviewError, OSError) as exc:
            errors.append(f"{pid}: {str(exc)[:160]}")
        made.append(pid)                                     # no se pudo, o la persona prefiere decidirlo
        return False

    def settle(self, folder: Path) -> int:
        """Coincidencias que una version anterior dejo como propuestas pendientes."""
        self.repair(folder)
        if self.s.policy.mode == "consulta" or not self.cfg.get("aceptar_coincidencias", True):
            return 0
        rows = [p["id"] for p in AgentStore(folder).proposals().values() if p["estado"] == "pendiente" and p["tipo"] == "aprobar_deteccion"
                and any(x in p["justificacion"] for x in ("coincide con MegaDetector (mosaico M-", "coincide con el conteo de crAIX (M-"))]
        return sum(self._agree(folder, i, [], []) for i in rows) + self._drop_matches(folder)

    def _drop_matches(self, folder: Path) -> int:
        """Tarjetas «Coincide con SpeciesNet» de una version anterior: la IA solo dijo el genero o no estaba segura. No hay otra respuesta
        que decidir: se retiran y sus recortes siguen sin verificar, para la persona. Las amenazadas o fuera de rango se conservan."""
        st = AgentStore(folder)
        rows = [p for p in st.proposals().values() if p["estado"] == "pendiente" and p["tipo"] == "aceptar_especies" and "Coincide con SpeciesNet." in p["justificacion"]]
        if not rows:
            return 0
        listed = {i["id"]: i for i in self.s.species.list_items(folder)["items"]}
        rows = [p for p in rows if not any(c in listed and listed[c]["prediction"] and self.s.props.alone(folder, listed[c]) for c in p["datos"]["recortes"])]
        for p in rows:
            self.s.props.reject(folder, [p["id"]], "crAIX", "Coincide con crAIX: no hay nada que decidir.", human=False)
            st.update_table("revisados", {f"especies|{c}": {"fecha": now(), "sin_especie": True} for c in p["datos"]["recortes"]})
        return len(rows)

    def _locate(self, folder: Path, item: str) -> tuple[int, list] | None:
        """(cuadro, recuadro) del animal que MegaDetector no registro, con umbral bajo y por partes. Trabajo local; None si no aparece."""
        ev = self.s.ev
        try:
            ev.require_idle("Buscar el animal")
            path = ev.path(folder, item)
            rec, info = ev.record(folder, path), ev.info(path)
            at = [ev.frame_of(info, info["duracion_s"] * (k + 0.5) / 8) for k in range(8)] if info["tipo"] == "video" else [0]
            best = None
            for f, img in ev.frames(path, sorted(set(at))).items():
                for d in ev.detect_animals(ev.protect(path, rec, img), 0.05, tiled=True)[:1]:
                    if best is None or d["conf"] > best[0]:
                        best = (d["conf"], f, d["bbox"])
            return best and best[1:]
        except (ReviewError, OSError):
            return None

    def crops_of(self, folder: Path, mid: str, tiles: list) -> list[str]:
        m = AgentStore(folder).table("mosaicos").get(mid)
        if not m or m["fase"] != "especies":
            raise AgentError("Indique un mosaico de especies.")
        try:
            return [c for n in tiles for c in m["entradas"][str(n)]["ids"]]
        except KeyError as exc:
            raise AgentError(f"{mid} no tiene la casilla {exc}.")

    def rule_acceptance(self, folder: Path, cameras, agent: dict) -> dict:
        rule = self._species(folder, cameras)[0]
        if not rule:
            raise AgentError("Ninguna prediccion pendiente cumple la regla. Solo aplica a especies que una persona ya "
                             "verifico al menos una vez en esta campaña; siga con get_review_mosaic.")
        return self.s.props.accept_species(folder, agent, [i["id"] for i in rule],
                                           f"Por regla, SIN que INGA las mirara: especie ya verificada en la campaña, puntaje de "
                                           f"SpeciesNet >= {self.cfg['regla_especie']}, un solo individuo, esperada en el pais y no amenazada.")
