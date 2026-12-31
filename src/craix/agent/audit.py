"""
Auditoria: ¿cuanto acierta la IA? Una muestra de recortes que una persona ya identifico MIRANDOLOS se le muestra a la IA a ciegas, sin
la prediccion ni la respuesta, y se compara.

Cuenta como respuesta correcta solo lo que una persona decidio recorte por recorte. No sirven: lo aceptado en bloque (nadie lo miro), lo
que propuso la IA (se calificaria a si misma), lo aceptado a nombre de la IA ni lo que no llega a especie.

Los casos se guardan fuera de las campañas (~/.craix/lector/auditoria.json): reiniciar una campaña no borra lo medido. Con ellos se
aprende una sola regla: el par de especies en que la IA falla mucho va directo a la persona. Cada regla dice con que datos se tomo, vale
solo para el modelo de IA que se midio y la persona la puede apagar en /agente.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import defaultdict
from pathlib import Path

from ..lector import memoria
from ..storage.detections_json import swap
from . import aids
from .evidence import encode, mosaic
from .mosaics import COLS, NEAR, NEAR_COLS, NO, DOUBT, PER_NEAR, PER_SHEET, TILE, _ranks, group_events, match_taxon
from .policy import AI_PREFIX, AgentError
from .store import AgentStore, now

UNSEEN = {"aceptacion_en_bloque", "recuperada", "propuesta_agente", "confirmacion_rapida"}      # confirmar lo que acepto la IA es calificarla con su respuesta
LEVELS = {"mosaico": (PER_SHEET, "Mosaico (16 por imagen)"), "cerca": (PER_NEAR, "De cerca (4 por imagen)")}
_lock = threading.RLock()


def _path() -> Path:
    return memoria.ROOT / "auditoria.json"


def load() -> dict:
    with _lock:
        data = json.loads(_path().read_text(encoding="utf-8")) if _path().exists() else {}
        return {"casos": {}, "reglas": {}, "historial": [], **data}


def _save(data: dict) -> None:
    _path().parent.mkdir(parents=True, exist_ok=True)
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    swap(tmp, _path())


def pair_key(a: str, b: str) -> str:
    return " | ".join(sorted((a.lower(), b.lower())))


def score(truth, said) -> str:
    """acierto | general (compatible, pero no llego a la especie) | error | no_sabe"""
    if said is None:
        return "no_sabe"
    t, a = _ranks(truth), _ranks(said)
    return "acierto" if a == t else "general" if a and t[:len(a)] == a else "error"


def pairs(cases: list[dict]) -> dict[str, dict]:
    """Por cada par de especies que la IA confundio alguna vez: de los recortes de esas dos en que contesto una de las dos, cuantos acerto."""
    found = {pair_key(c["verdad"], c["dijo"]) for c in cases if c["resultado"] == "error" and c["nivel_dicho"] == "especie"}
    out = {}
    for key in found:
        two = set(key.split(" | "))
        rows = [c for c in cases if c["verdad"].lower() in two and c["dijo"].lower() in two]
        out[key] = {"casos": len(rows), "aciertos": sum(c["resultado"] == "acierto" for c in rows)}
    return out


def blocked_pairs(model: str = "") -> dict[str, dict]:
    """Pares que van directo a la persona con ese modelo de IA."""
    return {r["par"]: r for r in load()["reglas"].values() if r["activa"] and (not model or r["modelo"] == model)}


class Audit:
    def __init__(self, svc):
        self.s = svc

    @property
    def cfg(self) -> dict:
        return self.s.policy.cfg

    # ------------------------------------------------------------------ con que se puede medir
    def usable(self, folder: Path) -> tuple[list[dict], dict]:
        """(recortes que una persona identifico mirandolos, por que no sirven los demas)."""
        tax, good, skip = self.s.engine.taxonomy(), [], defaultdict(int)
        people = {i["id"] for i in self.s.review.list_items(folder)["items"] if i["persona"]}
        for i in self.s.species.list_items(folder)["items"]:
            f = i["final"]
            if not f:
                skip["sin_verificar"] += 1
            elif str(i["reviewer"] or "").startswith(AI_PREFIX):
                skip["aceptados_por_la_ia"] += 1
            elif i["origin"] in UNSEEN:
                skip["propuestos_por_la_ia" if i["origin"] == "propuesta_agente" else "aceptados_en_bloque"] += 1
            elif f["nivel"] != "especie" or tax.geofenced(f["etiqueta"], i["country"]):
                skip["sin_especie_o_fuera_del_pais"] += 1
            elif i["video_id"] in people:
                skip["con_personas"] += 1
            else:
                good.append(i)
        return good, dict(skip)

    def _case(self, folder: Path, crop: str, level: str, model: str, aid: str = "ninguna") -> str:
        return f"{str(folder).rstrip(chr(92) + '/')}|{crop}|{level}|{model}" + ("" if aid == "ninguna" else f"|{aid}")

    def sample(self, folder: Path, n: int, model: str, aid: str = "ninguna") -> list[dict]:
        """Un recorte por evento, repartidos entre especies; primero los que ese modelo aun no ha visto con esa ayuda. Con ayudas, antes que
        nada los que ya vio sin ellas: comparar solo vale con los mismos recortes."""
        good, _ = self.usable(folder)
        done = load()["casos"]
        named = [{**i, "prediction": i["final"]} for i in good]      # evento de la especie confirmada, no de la predicha
        rows = [self.s.mosaics._best(g) for g in group_events(named, float(self.cfg["evento_minutos"]))]
        seen = lambda i, a: self._case(folder, i["id"], "cerca", model, a) in done     # noqa: E731
        rank = lambda i: (seen(i, aid), aid != "ninguna" and not seen(i, "ninguna"), hashlib.sha1(i["id"].encode()).hexdigest())     # noqa: E731
        by = defaultdict(list)
        for i in sorted(rows, key=rank):
            by[i["final"]["etiqueta"]].append(i)
        turns = sorted(((*rank(i)[:2], k, rank(i)[2], i) for group in by.values() for k, i in enumerate(group)), key=lambda x: x[:4])
        return [x[-1] for x in turns[:n]]

    def plan(self, folder: Path, n: int | None = None) -> dict:
        good, skip = self.usable(folder)
        some = len(self.sample(folder, self._size(n), ""))
        return {"recortes_que_sirven": len(good), "no_sirven": skip, "muestra": some,
                "imagenes": sum(-(-some // size) for size, _ in LEVELS.values())}

    def _size(self, n: int | None) -> int:
        n = int(self.cfg["auditoria_muestra"] if n is None else n)
        if not 1 <= n <= 200:
            raise AgentError("La muestra va de 1 a 200 recortes.")
        return n

    # ------------------------------------------------------------------ hacerla
    def start(self, folder: Path, agent: dict, n: int | None = None, aid: str = "") -> dict:
        self.s.policy.require("propuesta", "Auditar a la IA")
        aid = aid or aids.current(self.cfg)
        if aid not in aids.MODES:
            raise AgentError("ayudas: ninguna, fichas, opciones o parecidos.")
        if aid in aids.CARDS:
            aids.cards()                                    # mal escritas: se dice antes de gastar
        model = (agent or {}).get("modelo") or "agente"
        rows = self.sample(folder, self._size(n), model, aid)
        if not rows:
            raise AgentError("Aún no hay con qué medir: hacen falta recortes que una persona haya identificado hasta especie, uno por uno.")
        ids, st = [i["id"] for i in rows], AgentStore(folder)
        sheets = {}
        for level, (size, _) in LEVELS.items():
            for k in range(0, len(ids), size):
                sheets[str(len(sheets) + 1)] = {"nivel": level, "recortes": ids[k:k + size], "hecha": None}
        with st.lock:
            name = f"A-{len(st.table('auditorias')) + 1:03d}"
            st.update_table("auditorias", {name: {"modelo": model, "ayudas": aid, "creada": now(), "terminada": None, "muestra": len(ids), "hojas": sheets}})
        st.log("auditoria", AI_PREFIX + model, auditoria=name, muestra=len(ids), ayudas=aid)
        return {"auditoria": name, "muestra": len(ids), "hojas": len(sheets)}

    def _get(self, folder: Path, aid: str) -> dict:
        a = AgentStore(folder).table("auditorias").get(aid)
        if not a:
            raise AgentError(f"No existe la auditoria {aid}.")
        return a

    def sheet(self, folder: Path, aid: str, number: str | None = None) -> tuple[dict, bytes | None]:
        """Una hoja, sin decir el archivo, la camara, la prediccion ni la respuesta."""
        a = self._get(folder, aid)
        fixed = number is not None                       # varias hojas a la vez: nunca se entrega otra en su lugar
        number = number or next((k for k, h in a["hojas"].items() if not h["hecha"]), None)
        if number is None:
            return {"auditoria": aid, "hoja": None, "terminada": True}, None
        h, listed = a["hojas"][number], {i["id"]: i for i in self.s.species.list_items(folder)["items"]}
        near, tiles, shown = h["nivel"] == "cerca", [], []
        for c in h["recortes"]:
            try:
                if c not in listed:
                    raise AgentError("ya no esta")
                img = self.s.mosaics._near_block(folder, {"ids": [c], "visto": c}, listed) if near else self.s.ev.crop(folder, c)
            except AgentError:
                continue
            shown.append(c)
            tiles.append((img, f" {len(tiles) + 1} "))
        with AgentStore(folder).lock:
            a = self._get(folder, aid)
            a["hojas"][number]["casillas"] = {str(k): c for k, c in enumerate(shown, 1)}
            if not tiles:
                a["hojas"][number]["hecha"] = now()
            AgentStore(folder).update_table("auditorias", {aid: a})
        if not tiles:
            return self.sheet(folder, aid) if not fixed and any(not x["hecha"] for x in a["hojas"].values()) else ({"auditoria": aid, "hoja": None, "terminada": True}, None)
        side, cols = (NEAR, NEAR_COLS) if near else (TILE, COLS)
        kind, extra = a.get("ayudas", "ninguna"), {}
        if near and kind == "parecidos":
            told = {str(k): aids.say(aids.similar(self.s.engine.taxonomy(), folder, listed[c])) for k, c in enumerate(shown, 1)}
            extra["se_parece_a"] = {k: v for k, v in told.items() if v}
        if near and kind in aids.CARDS:
            extra["fichas"] = aids.text()
        if near and kind == "opciones":
            mine = {(str(folder).rstrip("\\/"), c) for x in a["hojas"].values() for c in x["recortes"]}
            extra |= {"especies_ya_confirmadas": aids.zone_species(self.s.engine.taxonomy(), mine),
                      "opciones": {str(k): aids.options(listed[c]) for k, c in enumerate(shown, 1)}}
        jpeg, _, _ = encode(mosaic(tiles, min(cols, len(tiles)), side, side), side * cols, int(self.cfg["jpeg_calidad"]))
        return {"auditoria": aid, "hoja": number, "nivel": h["nivel"], "ayudas": kind, **extra, "casillas": len(tiles), "zona": self.s.mosaics.zone(folder),
                "faltan": sum(not x["hecha"] for x in a["hojas"].values()) - 1,
                "siga": f"Diga la especie de cada casilla, solo por lo que ve. answer_audit(auditoria={aid}, hoja={number}, respuestas={{numero: nombre "
                        "cientifico o ?}, confianza={numero: 0 a 1}). No consulte predicciones ni registros: es una prueba a ciegas."}, jpeg

    def answer(self, folder: Path, aid: str, number: str, answers: dict[str, str], confidence: dict | None = None) -> dict:
        """Registra la hoja sin decir si acerto: lo que falta sigue siendo a ciegas."""
        tax, st, number = self.s.engine.taxonomy(), AgentStore(folder), str(number)
        a = self._get(folder, aid)
        h = a["hojas"].get(number)
        if not h or not h.get("casillas"):
            raise AgentError("Pida primero esa hoja.")
        if h["hecha"]:
            raise AgentError("Esa hoja ya se contesto.")
        answers = {str(k): str(v).strip() for k, v in answers.items()}
        blank = {k for k, v in answers.items() if v.lower() in NO}
        named = {k: match_taxon(tax, v) for k, v in answers.items() if v.lower() not in DOUBT | NO}
        if lost := [f"{k}: {answers[k]}" for k, t in named.items() if t is None]:
            raise AgentError("No reconozco estos nombres: " + "; ".join(lost) + ". Use el nombre cientifico. No se registro nada.")
        good = {i["id"]: i for i in self.usable(folder)[0]}           # la persona pudo cambiar algo mientras tanto
        with _lock:
            data = load()
            for k, crop in h["casillas"].items():
                if crop not in good:
                    continue
                truth, said, model = tax.taxon(good[crop]["final"]["etiqueta"]), named.get(k), good[crop]["prediction"]
                data["casos"][self._case(folder, crop, h["nivel"], a["modelo"], a.get("ayudas", "ninguna"))] = {
                    "ayudas": a.get("ayudas", "ninguna"),
                    "campana": str(folder), "recorte": crop, "nivel": h["nivel"], "modelo": a["modelo"], "auditoria": aid, "fecha": now(),
                    "verdad": truth.nombre_cientifico, "dijo": "vacio" if k in blank else said.nombre_cientifico or said.nombre_comun if said else "?",
                    "nivel_dicho": said.nivel if said else None, "resultado": "error" if k in blank else score(truth, said),
                    "confianza": (confidence or {}).get(k), "speciesnet": score(truth, tax.taxon(model["etiqueta"])) if model else "no_sabe"}
            _save(data)
        with st.lock:
            a = self._get(folder, aid)
            a["hojas"][number]["hecha"] = now()
            left = sum(not x["hecha"] for x in a["hojas"].values())
            a["terminada"] = a["terminada"] or (None if left else now())
            st.update_table("auditorias", {aid: a})
        if left:
            return {"auditoria": aid, "registrada": number, "faltan": left}
        return {"auditoria": aid, "faltan": 0, "cambios_de_reglas": self.learn(folder, a["modelo"], aid), **self.status(folder)}

    # ------------------------------------------------------------------ lo que se aprende
    def learn(self, folder: Path, model: str, aid: str) -> list[dict]:
        """Al terminar una auditoria se revisan las reglas. Todo cambio queda anotado con sus datos."""
        least, floor = int(self.cfg["par_min_casos"]), float(self.cfg["par_acierto_min"])
        good, changes = {i["id"]: i["final"]["nombre_cientifico"] for i in self.usable(folder)[0]}, []
        with _lock:
            data = load()
            here = str(folder)
            for k in [k for k, c in data["casos"].items() if c["campana"] == here and good.get(c["recorte"]) != c["verdad"]]:
                del data["casos"][k]                                 # la persona lo corrigio o lo deshizo: ya no mide nada
            # De cerca es como se decide lo dudoso. El mosaico no suma otro caso del mismo recorte.
            # Y solo como se revisa hoy: lo medido con otras ayudas no dice como falla sin ellas.
            aid = aids.current(self.cfg)
            found = pairs([c for c in data["casos"].values() if c["modelo"] == model and c["nivel"] == "cerca" and c.get("ayudas", "ninguna") == aid])
            for par, n in found.items():
                key, old, bad = f"{model} | {par}", data["reglas"].get(f"{model} | {par}"), n["casos"] >= least and n["aciertos"] / n["casos"] < floor
                if bad and not old:
                    data["reglas"][key] = {"par": par, "modelo": model, "activa": True, "desde": now(), "ayudas": aid}
                    changes.append({"accion": "nueva", "par": par, **n})
                elif old and not bad and n["casos"] >= least:
                    del data["reglas"][key]
                    changes.append({"accion": "retirada", "par": par, **n})
                if key in data["reglas"]:
                    data["reglas"][key] |= {**n, "min_casos": least, "acierto_min": floor, "auditoria": aid}
            changes = [{"fecha": now(), "quien": "crAIX", "modelo": model, "auditoria": aid, "min_casos": least, "acierto_min": floor, **c} for c in changes]
            data["historial"] += changes
            _save(data)
        for c in changes:
            AgentStore(folder).log("regla_aprendida", "crAIX", **{k: v for k, v in c.items() if k not in ("fecha", "quien")})
        return changes

    def use_aids(self, folder: Path, aid: str, who: str) -> dict:
        """La persona decide con que ayudas se revisa, despues de ver las mediciones."""
        from ..config import save_value
        if aid not in aids.MODES:
            raise AgentError("ayudas: ninguna, fichas, opciones o parecidos.")
        if aid in aids.CARDS:
            aids.cards()
        before = aids.current(self.cfg)
        for key, on in (("fichas_de_rasgos", aid in aids.CARDS), ("opciones_cerradas", aid == "opciones"), ("respuesta_corta", aid in aids.CARDS),
                        ("pista_parecidos", aid == "parecidos")):
            save_value(self.s.settings, "agente", key, str(on).lower())      # en el archivo, true/false de YAML
            self.s.settings.raw["agente"][key] = on
        AgentStore(folder).log("ayudas", who, antes=before, ahora=aid)
        return {"ayudas": aids.current(self.cfg)}

    def switch(self, folder: Path, rule: str, on: bool, who: str) -> dict:
        """Solo una persona apaga o enciende una regla."""
        with _lock:
            data = load()
            if rule not in data["reglas"]:
                raise AgentError("Esa regla ya no existe.")
            r = data["reglas"][rule]
            r["activa"] = on
            data["historial"].append({"fecha": now(), "quien": who, "accion": "encendida" if on else "apagada", "par": r["par"], "modelo": r["modelo"],
                                      "casos": r["casos"], "aciertos": r["aciertos"]})
            _save(data)
        AgentStore(folder).log("regla_encendida" if on else "regla_apagada", who, par=r["par"], modelo=r["modelo"])
        return r

    @staticmethod
    def _same(cases: list[dict], model: str, aid: str) -> dict | None:
        """Antes y despues, solo con los recortes que se miraron de cerca de las dos formas."""
        look = lambda a: {(c["campana"], c["recorte"]): c["resultado"] == "acierto" for c in cases     # noqa: E731
                          if c["modelo"] == model and c["nivel"] == "cerca" and c.get("ayudas", "ninguna") == a}
        before, after = look("ninguna"), look(aid)
        both = before.keys() & after.keys()
        return None if aid == "ninguna" or not both else {"recortes": len(both), "sin_ayudas": sum(before[k] for k in both), "con_ayudas": sum(after[k] for k in both)}

    def status(self, folder: Path) -> dict:
        data, st = load(), AgentStore(folder)
        cases, out = list(data["casos"].values()), []
        order = list(aids.MODES)
        for model, aid in sorted({(c["modelo"], c.get("ayudas", "ninguna")) for c in cases}, key=lambda x: (x[0], order.index(x[1]))):
            mine = [c for c in cases if c["modelo"] == model and c.get("ayudas", "ninguna") == aid]
            levels = []
            for level, (_, name) in LEVELS.items():
                rows = [c for c in mine if c["nivel"] == level]
                if rows:
                    tally = lambda k: sum(c["resultado"] == k for c in rows)      # noqa: E731
                    levels.append({"nivel": level, "nombre": name, "casos": len(rows), "aciertos": tally("acierto"), "general": tally("general"),
                                   "errores": tally("error"), "no_sabe": tally("no_sabe"),
                                   "speciesnet_aciertos": sum(c["speciesnet"] == "acierto" for c in rows)})
            two = pairs([c for c in mine if c["nivel"] == "cerca"])
            out.append({"modelo": model, "ayudas": aid, "ayudas_nombre": aids.MODES[aid], "mismos_recortes": self._same(cases, model, aid), "niveles": levels, "campanas": len({c["campana"] for c in mine}),
                        "pares": sorted(({"par": k, **v} for k, v in two.items()), key=lambda p: (p["aciertos"] / p["casos"], -p["casos"]))})
        tests = st.table("auditorias")
        return {**self.plan(folder), "ayudas": aids.current(self.cfg), "modelos": out, "reglas": [{"id": k, **r} for k, r in data["reglas"].items()], "historial": data["historial"][-20:][::-1],
                "min_casos": int(self.cfg["par_min_casos"]), "acierto_min": float(self.cfg["par_acierto_min"]),
                "sin_terminar": [k for k, a in tests.items() if not a["terminada"]],
                "nota": "Se mide a ciegas, sin las pistas que la IA tiene al revisar. Con pocos casos es solo una orientación."}
