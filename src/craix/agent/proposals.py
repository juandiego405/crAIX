"""
Propuestas de correccion del agente: se crean con su evidencia, las aprueba una persona (o una politica configurada)
y se aplican con los MISMOS servicios de la interfaz (ReviewService y SpeciesReview).

  estados: pendiente -> aprobada -> aplicada -> deshecha
                     -> rechazada | retirada | obsoleta (el registro cambio despues de proponerla)

Una propuesta nunca toca video_detections.json; solo cambia algo al aplicarse. Si la aprobo una persona, queda como
revisora ella y el comentario dice que agente y modelo la propusieron; si la aprobo una politica, el revisor es
«IA · modelo», para que nunca parezca una validacion humana.
"""

from __future__ import annotations

import base64
import copy
import time
from pathlib import Path

from ..detection.tracking import iou
from ..logging_setup import get_logger
from ..review.service import WITH, WITHOUT, ReviewError, ReviewService
from ..storage import detections_json
from .evidence import NEW_BGR, Evidence, draw, encode, mosaic
from .policy import AI_PREFIX, AgentError, Policy, conservation_reasons
from .store import AgentStore, now

logger = get_logger(__name__)

KINDS = {"individuo_faltante": "Agregar individuo no detectado", "duplicado": "Quitar individuo repetido",
         "no_es_animal": "Quitar un recorte que no es un animal",
         "recorte": "Reemplazar recorte deficiente", "conteo": "Corregir el conteo",
         "falso_positivo": "Pasar a sin animales", "aprobar_deteccion": "Confirmar detecciones",
         "especie": "Corregir la especie", "aceptar_especies": "Aceptar predicciones de especie",
         "especie_lote": "Asignar una especie a varios recortes", "especie_nueva": "Agregar una especie al diccionario",
         "accion": "Cambio en crAIX"}             # los demas botones de la pantalla (acciones.py)
LIVE = ("pendiente", "aprobada")
AGREED = ("aprobar_deteccion", "aceptar_especies")       # dejan el registro como esta: es lo unico que vale por coincidencia
GROUPED = ("aprobar_deteccion", "aceptar_especies", "especie_lote", "especie_nueva", "accion")     # cada elemento lleva su propia huella

BULK = ("especie_lote", "aceptar_especies")              # solo cambian nombres: varias caben en una sola escritura


def _twice(fn):
    """OneDrive o el antivirus pueden tener el archivo ocupado un momento."""
    try:
        return fn()
    except FileNotFoundError:
        raise
    except OSError:
        time.sleep(1)
        return fn()


class Proposals:
    def __init__(self, policy: Policy, evidence: Evidence, review: ReviewService, species, engine):
        self.policy, self.ev, self.review, self.species, self.engine = policy, evidence, review, species, engine

    # ------------------------------------------------------------------ lectura del estado
    def _animal(self, rec: dict | None, crop: Path) -> dict | None:
        return next((a for a in ReviewService.animals_of(rec)
                     if detections_json._norm(a.get("roi_filepath", "")) == detections_json._norm(crop)), None)

    def find_crop(self, folder: Path, crop_id: str) -> tuple[Path, dict, dict]:
        path = self.ev.path(folder, crop_id, crop=True)
        for rec in detections_json.load(folder / self.review.settings.output["detections_json"]):
            a = self._animal(rec, path)
            if a:
                return path, rec, a
        raise AgentError("Ese recorte no corresponde a un individuo vigente.")

    def _media_id(self, folder: Path, rec: dict) -> str:
        return self.review._rel(folder, Path(rec["video_filepath"]))

    def _last_decision(self, folder: Path, path: Path) -> dict | None:
        return self.review._log(folder).latest_by_file().get((path.parent.parent.name, path.name))

    def _file_state(self, folder: Path, path: Path, log: dict | None = None, recs: dict | None = None) -> list:
        """Huella de lo que una propuesta de deteccion da por cierto; si cambia, la propuesta queda obsoleta."""
        rec = recs.get(detections_json._norm(path)) if recs is not None else self.ev.record(folder, path)
        last = (log.get((path.parent.parent.name, path.name)) if log is not None
                else self._last_decision(folder, path)) or {}
        return [path.parent.name, (last.get("decision"), last.get("fecha_hora")),
                ((rec or {}).get("conteo") or {}).get("individuos_revisado"),
                [(a.get("animal_id"), Path(a.get("roi_filepath", "")).name) for a in ReviewService.animals_of(rec)]]

    @staticmethod
    def _species_state(a: dict) -> list:
        i = a.get("identificacion") or {}
        return [(i.get("modelo") or {}).get("etiqueta"), (i.get("revision") or {}).get("etiqueta")]

    def _state_of(self, folder: Path, p: dict):
        if p["tipo"] == "especie":
            return self._species_state(self.find_crop(folder, p["datos"]["recorte"])[2])
        return self._file_state(folder, self.ev.path(folder, p["archivo"]))

    @staticmethod
    def _same(a, b) -> bool:
        import json
        return json.dumps(a) == json.dumps(b)      # tuplas y listas son lo mismo tras guardarse

    # ------------------------------------------------------------------ creacion
    def _create(self, folder: Path, kind: str, agent: dict, reason: str, *, item: str, camera: str, data: dict,
                original: dict, state, confidence: float | None = None, critical: list[str] = (),
                images: dict[str, bytes] | None = None, frame: int | None = None, second: float | None = None,
                boxes: list | None = None, warnings: list[str] = (), title: str = "") -> dict:
        self.policy.require("propuesta", "Registrar propuestas")
        if len((reason or "").strip()) < 10:
            raise AgentError("Explique la justificacion: que se ve en la evidencia y por que cambia el registro.")
        if not agent.get("modelo"):
            raise AgentError("Falta la identidad del modelo: abra el proyecto con open_project(modelo=…).")
        if confidence is not None and not 0 <= float(confidence) <= 1:
            raise AgentError("La confianza va de 0 a 1.")
        st = AgentStore(folder)
        with st.lock:
            pid = st.next_id()
            files = {k: st.save_evidence(f"{pid}_{k}.jpg", v) for k, v in (images or {}).items()}
            p = {"id": pid, "tipo": kind, "titulo": title or KINDS[kind], "estado": "pendiente", "creada": now(),
                 "archivo": item, "camara": camera, "agente": agent, "prediccion_original": original, "datos": data,
                 "justificacion": reason.strip(), "confianza": confidence, "evidencia": files, "cuadro": frame,
                 "segundo": second, "recuadros": boxes, "critica": bool(critical), "motivos_criticos": list(critical),
                 "advertencias": list(warnings), "huella": state, "validacion": None, "resultado": None}
            if self.policy.auto_approves(kind, bool(critical)):
                p["estado"] = "aprobada"
                p["validacion"] = {"responsable": "politica agente.auto_aprobar", "medio": "politica",
                                   "fecha": now(), "humana": False}
            st.save_proposal(p)
            st.log("propuesta", AI_PREFIX + agent["modelo"], propuesta=pid, tipo=kind, archivo=item, datos=data,
                   justificacion=p["justificacion"], estado=p["estado"])
        return p

    def _human_note(self, folder: Path, path: Path) -> list[str]:
        last = self._last_decision(folder, path)
        if last and last["decision"] in ("aprobado", "corregido") and not last["revisor"].startswith(AI_PREFIX):
            return [f"contradice una decision humana previa ({last['revisor']}, {last['fecha_hora']})"]
        return []

    def _original_file(self, path: Path, rec: dict | None) -> dict:
        c = (rec or {}).get("conteo") or {}
        return {"modelo": "MegaDetector", "clasificacion": self.review.category_dirs[path.parent.name][1],
                "individuos_modelo": c.get("individuos_modelo"), "individuos_revisado": c.get("individuos_revisado"),
                "recortes": len(ReviewService.animals_of(rec))}

    def missing(self, folder: Path, agent: dict, item: str, frame: int, boxes: list[list[float]], reason: str,
                confidence: float | None = None, count: int | None = None, force: bool = False) -> dict:
        path = self.ev.path(folder, item)
        rec, info = self.ev.record(folder, path), self.ev.info(path)
        img = self.ev.frames(path, [frame])[frame]
        self.ev.protect(path, rec, img)                    # misma regla de personas que al mirar
        if not boxes or len(boxes) > 20:
            raise AgentError("Indique entre 1 y 20 recuadros, uno por individuo que falta.")
        for i, b in enumerate(boxes):
            if any(iou(b, o) > 0.5 for o in boxes[:i]):
                raise AgentError("Dos de los recuadros son casi el mismo: cada individuo va una sola vez.")
        known = self.ev.known_boxes(rec, info, frame)
        for aid, kb in known:
            if any(iou(b, kb) >= 0.4 for b in boxes) and not force:
                raise AgentError(f"Ese recuadro coincide con el individuo a{aid}, ya registrado en ese cuadro.")
        for o in AgentStore(folder).proposals().values():
            if o["tipo"] == "individuo_faltante" and o["archivo"] == item and o["estado"] in LIVE and \
                    any(iou(b, k) >= 0.4 for b in boxes for k in o["recuadros"]) and not force:
                raise AgentError(f"Ya hay una propuesta para ese individuo: {o['id']}.")
        warn = []
        if ReviewService.animals_of(rec) and info["tipo"] == "video" and not known:
            warn.append("En este cuadro no se ve ninguno de los individuos registrados: podria ser uno de ellos que "
                        "salio y volvio. El conteo es el maximo visto A LA VEZ.")
        crops = [encode(self.ev.new_crop(img, b), 4096, 95)[0] for b in boxes]
        ctx = draw(img, [(b, f"a{i}", (120, 120, 120)) for i, b in known]
                   + [(b, f"nuevo {i}", NEW_BGR) for i, b in enumerate(boxes, 1)])
        images = {"contexto": encode(ctx, int(self.ev.cfg["imagen_max"]), int(self.ev.cfg["jpeg_calidad"]))[0],
                  **{f"recorte_{i}": c for i, c in enumerate(crops, 1)}}
        category = self.review.category_dirs[path.parent.name][1]
        shown = ((rec or {}).get("conteo") or {}).get("individuos_revisado") \
            or ((rec or {}).get("conteo") or {}).get("individuos_modelo") or 0
        final = max(int(self.review._valid_count(count) or 0), len(boxes) + len(ReviewService.animals_of(rec)), shown)
        return self._create(folder, "individuo_faltante", agent, reason, item=item, camera=path.parent.parent.name,
                            data={"conteo_propuesto": final, "clasificacion_final": WITH,
                                  "cambia_clasificacion": category == WITHOUT},
                            original=self._original_file(path, rec), state=self._file_state(folder, path),
                            confidence=confidence, critical=self._human_note(folder, path) if category == WITHOUT else (),
                            images=images, frame=frame, second=self.ev.second_of(info, frame), boxes=boxes, warnings=warn)

    def recrop(self, folder: Path, agent: dict, crop_id: str, frame: int, box: list[float], reason: str,
               confidence: float | None = None) -> dict:
        _, rec, a = self.find_crop(folder, crop_id)
        item = self._media_id(folder, rec)
        path = self.ev.path(folder, item)
        info = self.ev.info(path)
        img = self.ev.frames(path, [frame])[frame]
        old = self.ev.crop(folder, crop_id, rec)
        self.ev.protect(path, rec, img)
        crop = self.ev.new_crop(img, box)
        q = int(self.ev.cfg["jpeg_calidad"])
        images = {"contexto": encode(draw(img, [(box, "nuevo", NEW_BGR)]), int(self.ev.cfg["imagen_max"]), q)[0],
                  "comparacion": encode(mosaic([(old, "actual"), (crop, "propuesto")], 2, 480, 480), 960, q)[0],
                  "recorte_1": encode(crop, 4096, 95)[0]}
        critical = ["reemplaza un individuo cuya especie ya verifico una persona"] \
            if (a.get("identificacion") or {}).get("revision") else []
        return self._create(folder, "recorte", agent, reason, item=item, camera=path.parent.parent.name,
                            data={"recorte": crop_id, "animal": a.get("animal_id", 1)},
                            original={**self._original_file(path, rec), "cuadro": a.get("frame_number"),
                                      "recuadro": a.get("megadetector_bbox"),
                                      "confianza": a.get("megadetector_confidence")},
                            state=self._file_state(folder, path), confidence=confidence, critical=critical,
                            images=images, frame=frame, second=self.ev.second_of(info, frame), boxes=[box])

    def duplicate(self, folder: Path, agent: dict, crop_id: str, same_as: str, reason: str,
                  confidence: float | None = None) -> dict:
        _, rec, a = self.find_crop(folder, crop_id)
        _, rec2, b = self.find_crop(folder, same_as)
        if rec["video_filepath"] != rec2["video_filepath"] or a.get("animal_id") == b.get("animal_id"):
            raise AgentError("Los dos recortes deben ser de individuos distintos del mismo archivo.")
        item = self._media_id(folder, rec)
        path = self.ev.path(folder, item)
        fa = {x[0]: x[1:5] for x in a.get("trayectoria") or []}
        both = [f for f in (x[0] for x in b.get("trayectoria") or []) if f in fa]
        apart = [f for f, box in ((x[0], x[1:5]) for x in b.get("trayectoria") or []) if f in fa and iou(fa[f], box) < 0.3]
        warn = [f"MegaDetector los vio A LA VEZ y separados en {len(apart)} cuadro(s) (p. ej. c{apart[0]}): "
                "probablemente son dos animales."] if apart else []
        img = mosaic([(self.ev.crop(folder, crop_id, rec), f"quitar a{a.get('animal_id', 1)}"),
                      (self.ev.crop(folder, same_as, rec), f"conservar a{b.get('animal_id', 1)}")], 2, 480, 480)
        return self._create(folder, "duplicado", agent, reason, item=item, camera=path.parent.parent.name,
                            data={"recorte": crop_id, "animal": a.get("animal_id", 1), "mismo_que": same_as,
                                  "cuadros_simultaneos": len(both)},
                            original=self._original_file(path, rec), state=self._file_state(folder, path),
                            confidence=confidence, warnings=warn,
                            critical=(["quita un individuo cuya especie ya verifico una persona"]
                                      if (a.get("identificacion") or {}).get("revision") else []),
                            images={"comparacion": encode(img, 960, int(self.ev.cfg["jpeg_calidad"]))[0]})

    def not_animal(self, folder: Path, agent: dict, crop_id: str, reason: str, confidence: float | None = None) -> dict:
        """Un recorte sin animal en un archivo donde si hay otros: se quita solo ese."""
        _, rec, a = self.find_crop(folder, crop_id)
        item = self._media_id(folder, rec)
        path = self.ev.path(folder, item)
        return self._create(folder, "no_es_animal", agent, reason, item=item, camera=path.parent.parent.name,
                            data={"recorte": crop_id, "animal": a.get("animal_id", 1)}, original=self._original_file(path, rec),
                            state=self._file_state(folder, path), confidence=confidence, frame=a.get("frame_number"),
                            critical=(["quita un individuo cuya especie ya verifico una persona"]
                                      if (a.get("identificacion") or {}).get("revision") else []),
                            images={"recorte": encode(self.ev.crop(folder, crop_id, rec), 480, int(self.ev.cfg["jpeg_calidad"]))[0]})

    def count(self, folder: Path, agent: dict, item: str, count: int, reason: str, second: float | None = None,
              confidence: float | None = None) -> dict:
        path = self.ev.path(folder, item)
        rec, info = self.ev.record(folder, path), self.ev.info(path)
        if self.review.category_dirs[path.parent.name][1] != WITH:
            raise AgentError("El archivo esta como «sin animales»: use propose_missing_individual con los recuadros.")
        value = self.review._valid_count(count)
        frame = self.ev.frame_of(info, second)
        view = self.ev.view(folder, item, [frame])[0]
        n = len(ReviewService.animals_of(rec))
        warn = [f"Hay {n} recortes guardados y el conteo propuesto es {value}: "
                + ("faltan recortes de algunos animales." if value > n
                   else "algunos pueden ser el mismo animal repetido.")] if value != n else []
        return self._create(folder, "conteo", agent, reason, item=item, camera=path.parent.parent.name,
                            data={"conteo_propuesto": value}, original=self._original_file(path, rec),
                            state=self._file_state(folder, path), confidence=confidence, warnings=warn,
                            critical=self._human_note(folder, path), images={"contexto": view["jpeg"]},
                            frame=frame, second=view["segundo"])

    def false_positive(self, folder: Path, agent: dict, item: str, reason: str, confidence: float | None = None) -> dict:
        path = self.ev.path(folder, item)
        rec = self.ev.record(folder, path)
        if self.review.category_dirs[path.parent.name][1] != WITH:
            raise AgentError("El archivo ya esta como «sin animales».")
        first = next((a for a in ReviewService.animals_of(rec) if a.get("frame_number") is not None), None)
        view = self.ev.view(folder, item, [max(int((first or {}).get("frame_number") or 0),
                                               0 if self.ev.info(path)["tipo"] == "imagen" else 1)])[0]
        return self._create(folder, "falso_positivo", agent, reason, item=item, camera=path.parent.parent.name,
                            data={"clasificacion_final": WITHOUT}, original=self._original_file(path, rec),
                            state=self._file_state(folder, path), confidence=confidence,
                            critical=self._human_note(folder, path), images={"contexto": view["jpeg"]},
                            frame=view["cuadro"], second=view["segundo"])

    def approve_detections(self, folder: Path, agent: dict, items: list[str], reason: str,
                           confidence: float | None = None) -> dict:
        """Confirmar tal cual archivos pendientes que el agente reviso: destraba la Etapa 3 con aval humano."""
        listed = {i["id"]: i for i in self.review.list_items(folder)["items"]}
        items = list(dict.fromkeys(items))
        bad = [i for i in items if i not in listed or listed[i]["status"] != "pendiente"]
        if bad or not items:
            raise AgentError(f"Solo archivos pendientes de revision. No lo son: {', '.join(bad[:5]) or '(lista vacia)'}")
        log, recs = self._indexes(folder)
        states = {i: self._file_state(folder, self.ev.path(folder, i), log, recs) for i in items}
        limit = int(self.policy.cfg["umbral_masivo"])
        crit = [f"modificacion masiva: {len(items)} archivos (umbral {limit})"] if len(items) > limit else []
        cats = [listed[i]["category"] for i in items]
        people = sum(bool(listed[i]["persona"]) for i in items)
        return self._create(folder, "aprobar_deteccion", agent, reason, item="", camera="", data={"archivos": items},
                            original={"modelo": "MegaDetector", WITH: cats.count(WITH), WITHOUT: cats.count(WITHOUT)},
                            state=states, confidence=confidence, critical=crit,
                            warnings=[f"{people} archivo(s) con personas, que INGA no pudo ver"] if people else [])

    def _indexes(self, folder: Path) -> tuple[dict, dict]:
        return self.review._log(folder).latest_by_file(), {
            detections_json._norm(r.get("video_filepath", "")): r
            for r in detections_json.load(folder / self.review.settings.output["detections_json"])}

    def _verified_uuids(self, folder: Path) -> set[str]:
        out = set()
        for r in detections_json.load(folder / self.review.settings.output["detections_json"]):
            for a in ReviewService.animals_of(r):
                rev = (a.get("identificacion") or {}).get("revision") or {}
                if rev.get("etiqueta") and not str(rev.get("revisor", "")).startswith(AI_PREFIX):
                    out.add(rev["etiqueta"].split(";", 1)[0])
        return out

    def _species_critical(self, folder: Path, taxon, country: str | None, verified: set[str]) -> list[str]:
        out = conservation_reasons(taxon)
        if self.engine.taxonomy().geofenced(taxon.label, country):
            out.append(f"registro excepcional: {taxon.nombre_cientifico} no se espera en {country}")
        if taxon.nivel == "especie" and taxon.uuid not in verified:
            out.append(f"primer registro de {taxon.nombre_cientifico} verificado en esta campaña")
        return out

    @staticmethod
    def _named(tax, label: str):
        """Etiqueta, uuid o el nombre tal cual («Ave», «Dasyprocta punctata»), si nombra un solo taxon."""
        from .mosaics import match_taxon
        return tax.taxon(label or "") or match_taxon(tax, label)

    def species_fix(self, folder: Path, agent: dict, crop_id: str, label: str, reason: str, features: str = "",
                    confidence: float | None = None, blind: bool = False) -> dict:
        _, rec, a = self.find_crop(folder, crop_id)
        tax = self.engine.taxonomy()
        taxon = self._named(tax, label)
        if taxon is None or taxon.uuid not in tax.by_uuid or taxon.nivel == "ninguno":
            raise AgentError("Use una etiqueta o uuid devuelto por search_species_taxonomy. Si la especie no existe en "
                             "el diccionario, use propose_new_species, o proponga el genero o la familia.")
        ident = a.get("identificacion") or {}
        model, rev = ident.get("modelo") or {}, ident.get("revision")
        if (rev or {}).get("etiqueta") == taxon.label:
            raise AgentError("Ese recorte ya tiene esa especie verificada.")
        country = model.get("pais") or self.engine.cfg.get("country", "COL")
        crit = self._species_critical(folder, taxon, country, self._verified_uuids(folder))
        for other in {(rev or {}).get("etiqueta"), model.get("etiqueta")} - {None}:   # tambien si se descarta una amenazada
            crit += [f"descarta: {r}" for r in conservation_reasons(tax.taxon(other)) if "amenazada (" in r]
        if rev and not str(rev.get("revisor", "")).startswith(AI_PREFIX):
            crit.append(f"contradice la verificacion de {rev.get('revisor')}")
        pred = tax.taxon(model["etiqueta"]) if model.get("etiqueta") else None
        img, _, _ = encode(self.ev.crop(folder, crop_id, rec), int(self.ev.cfg["imagen_max"]), int(self.ev.cfg["jpeg_calidad"]))
        return self._create(
            folder, "especie", agent, reason, item=self._media_id(folder, rec),
            camera=Path(rec["video_filepath"]).parent.parent.name,
            data={"recorte": crop_id, "animal": a.get("animal_id", 1), "etiqueta": taxon.label, "nivel": taxon.nivel,
                  "nombre_comun": taxon.nombre_comun, "nombre_cientifico": taxon.nombre_cientifico,
                  "rasgos_visibles": features.strip(), "identificacion_a_ciegas": bool(blind)},
            original={"modelo": f"SpeciesNet {(model.get('top5') or {}).get('version_modelo', '')}".strip(),
                      "etiqueta": model.get("etiqueta"), "nombre_comun": pred.nombre_comun if pred else None,
                      "nivel": model.get("nivel"), "puntaje": model.get("puntaje"), "revision_previa": rev},
            state=self._species_state(a), confidence=confidence, critical=crit, images={"recorte_1": img},
            frame=a.get("frame_number"))

    def accept_species(self, folder: Path, agent: dict, crops: list[str], reason: str,
                       confidence: float | None = None, near: bool = False) -> dict:
        tax = self.engine.taxonomy()
        listed = {i["id"]: i for i in self.species.list_items(folder)["items"]}
        crops = list(dict.fromkeys(crops))
        bad = [c for c in crops if c not in listed or listed[c]["status"] != "pendiente" or not listed[c]["prediction"]]
        if bad or not crops:
            raise AgentError(f"Solo recortes con prediccion y sin verificar. No lo son: {', '.join(bad[:5]) or '(lista vacia)'}")
        limit, verified, crit, tally = int(self.policy.cfg["umbral_masivo"]), self._verified_uuids(folder), [], {}
        if len(crops) > limit:
            crit.append(f"modificacion masiva: {len(crops)} recortes (umbral {limit})")
        for c in crops:
            t = tax.taxon(listed[c]["prediction"]["etiqueta"])
            tally[t.nombre_comun] = tally.get(t.nombre_comun, 0) + 1
            if tally[t.nombre_comun] == 1:
                crit += self._species_critical(folder, t, listed[c]["country"], verified)
        sample = [(self.ev.crop(folder, c), listed[c]["prediction"]["nombre_comun"].encode("ascii", "ignore").decode()[:20])
                  for c in crops[:16] if not self._has_person(folder, listed[c]["video_id"])]
        images = {"muestra": encode(mosaic(sample, 4, 300, 300), 1200, 80)[0]} if sample else {}
        return self._create(folder, "aceptar_especies", agent, reason, item="", camera="",
                            data={"recortes": crops, "especies": tally, "de_cerca": near},
                            original={"modelo": "SpeciesNet", "especies": tally},
                            state={c: [listed[c]["prediction"]["etiqueta"], None] for c in crops},
                            confidence=confidence, critical=crit, images=images)

    def species_batch(self, folder: Path, agent: dict, crops: list[str], label: str, reason: str, features: str = "",
                      confidence: float | None = None, blind: bool = False, near: bool = False) -> dict:
        """La misma especie para varios recortes (p. ej. un evento): una sola decision para la persona."""
        tax = self.engine.taxonomy()
        taxon = self._named(tax, label)
        if taxon is None or taxon.uuid not in tax.by_uuid or taxon.nivel == "ninguno":
            raise AgentError("Use una etiqueta o uuid de search_species_taxonomy, o propose_new_species si no existe.")
        listed = {i["id"]: i for i in self.species.list_items(folder)["items"]}
        crops = list(dict.fromkeys(crops))
        bad = [c for c in crops if c not in listed or listed[c]["status"] != "pendiente"]
        if bad or not crops:
            raise AgentError("Solo recortes sin verificar; para cambiar uno ya verificado use propose_species_correction. "
                             f"No lo son: {', '.join(bad[:5]) or '(lista vacia)'}")
        limit, crit, before = int(self.policy.cfg["umbral_masivo"]), [], {}
        if len(crops) > limit:
            crit.append(f"modificacion masiva: {len(crops)} recortes (umbral {limit})")
        for country in {listed[c]["country"] for c in crops}:
            crit += self._species_critical(folder, taxon, country, self._verified_uuids(folder))
        for c in crops:
            pred = tax.taxon(listed[c]["prediction"]["etiqueta"]) if listed[c]["prediction"] else None
            before[pred.nombre_comun if pred else "sin identificar"] = before.get(pred.nombre_comun if pred else "sin identificar", 0) + 1
            crit += [f"descarta: {r}" for r in (conservation_reasons(pred) if pred else []) if "amenazada (" in r]
        return self._create(folder, "especie_lote", agent, reason, item="", camera="",
                            data={"recortes": crops, "etiqueta": taxon.label, "nivel": taxon.nivel,
                                  "nombre_comun": taxon.nombre_comun, "nombre_cientifico": taxon.nombre_cientifico,
                                  "rasgos_visibles": features.strip(), "identificacion_a_ciegas": bool(blind), "de_cerca": near},
                            original={"modelo": "SpeciesNet", "especies": before},
                            state={c: [(listed[c]["prediction"] or {}).get("etiqueta"), None] for c in crops},
                            confidence=confidence, critical=list(dict.fromkeys(crit)), images=self._sample(folder, crops, listed))

    def whole_video(self, folder: Path, ids: list[str]) -> list[str]:
        """La persona aplica la especie a todos los individuos del video. Los que faltan quedan en otra propuesta, que se deshace igual."""
        found = [self.get(folder, i) for i in ids]
        if any(p["tipo"] not in ("especie", "especie_lote") for p in found) or len({p["datos"]["etiqueta"] for p in found}) != 1:
            raise AgentError("Solo se aplica a todo el video una misma especie.")
        listed = {i["id"]: i for i in self.species.list_items(folder)["items"]}
        mine = {c for p in found for c in p["datos"].get("recortes") or [p["datos"]["recorte"]]}
        videos = {listed[c]["video_id"] for c in mine if c in listed}
        if len(videos) != 1:
            raise AgentError("Esa decisión toca varios videos: ábrala y decida video por video.")
        label, why = found[0]["datos"]["etiqueta"], "La persona aplicó esta especie a todos los individuos del video."
        rest = [i for c, i in listed.items() if i["video_id"] in videos and c not in mine and (i["final"] or {}).get("etiqueta") != label]
        left = {i["id"] for i in rest}
        old = [p["id"] for p in AgentStore(folder).proposals().values() if p["estado"] == "pendiente" and p["id"] not in ids and p["tipo"] in ("especie", "especie_lote", "aceptar_especies")
               and set(p["datos"].get("recortes") or [p["datos"].get("recorte")]) <= left]
        if old:
            self.reject(folder, old, "crAIX", why, human=False)
        agent, made = found[0]["agente"], []
        if wait := [i["id"] for i in rest if i["status"] == "pendiente"]:
            made.append(self.species_batch(folder, agent, wait, label, why)["id"])
        made += [self.species_fix(folder, agent, i["id"], label, why)["id"] for i in rest if i["status"] != "pendiente"]
        return made

    def _sample(self, folder: Path, crops: list[str], listed: dict) -> dict[str, bytes]:
        tiles = [(self.ev.crop(folder, c), str(k)) for k, c in enumerate(crops[:16], 1)
                 if not self._has_person(folder, listed[c]["video_id"])]
        return {"muestra": encode(mosaic(tiles, min(4, len(tiles)), 300, 300), 1200, 80)[0]} if tiles else {}

    def new_species(self, folder: Path, agent: dict, fields: dict, reason: str, crops: list[str] = (),
                    confidence: float | None = None) -> dict:
        """Especie que no esta en el diccionario. Siempre la decide una persona: el diccionario es de todas las campañas."""
        from ..species.taxonomy import CustomSpeciesError, check_custom_species
        tax = self.engine.taxonomy()
        try:
            clean = check_custom_species(tax, fields)
        except CustomSpeciesError as exc:
            raise AgentError(str(exc))
        listed = {i["id"]: i for i in self.species.list_items(folder)["items"]} if crops else {}
        crops = list(dict.fromkeys(crops))
        bad = [c for c in crops if c not in listed or listed[c]["status"] != "pendiente"]
        if bad:
            raise AgentError(f"Solo recortes sin verificar. No lo son: {', '.join(bad[:5])}")
        for p in AgentStore(folder).proposals().values():
            if p["tipo"] == "especie_nueva" and p["estado"] in LIVE and all(p["datos"][k] == clean[k] for k in ("genero", "especie", "familia")):
                raise AgentError(f"Ya hay una propuesta para agregarla: {p['id']}.")
        name = " ".join(x for x in (clean["genero"].capitalize(), clean["especie"]) if x) or \
            (clean["familia"] or clean["orden"] or clean["clase"]).capitalize()
        return self._create(folder, "especie_nueva", agent, reason, item="", camera="",
                            data={**clean, "nombre_cientifico": name, "recortes": crops},
                            original={"modelo": f"SpeciesNet {tax.version}", "en_diccionario": False},
                            state={c: [(listed[c]["prediction"] or {}).get("etiqueta"), None] for c in crops},
                            confidence=confidence, images=self._sample(folder, crops, listed),
                            critical=["amplia el diccionario de especies, que comparten todas las campañas"],
                            warnings=["Verifique la ortografia del nombre cientifico: INGA pudo equivocarse."])

    def _has_person(self, folder: Path, item: str) -> bool:
        rec = self.ev.record(folder, folder / item)
        return bool(((rec or {}).get("conteo") or {}).get("con_persona"))

    # ------------------------------------------------------------------ clasificacion preliminar
    def classify(self, folder: Path, proposal_id: str) -> dict:
        """SpeciesNet sobre el recorte preliminar de una propuesta. Queda en la propuesta, no en el registro."""
        from ..pipeline.stage3 import model_result
        from ..species.classifier import SpeciesClassifier
        self.policy.require("propuesta", "Clasificar un recorte preliminar")
        self.ev.require_idle("Clasificar un recorte")
        st = AgentStore(folder)
        p = self.get(folder, proposal_id)
        names = sorted(k for k in p["evidencia"] if k.startswith("recorte_"))
        if p["tipo"] not in ("individuo_faltante", "recorte") or not names:
            raise AgentError("Esa propuesta no tiene recortes nuevos para clasificar.")
        tax, cfg = self.engine.taxonomy(), self.engine.cfg
        arrays = [SpeciesClassifier.preprocess(st.evidence(p["evidencia"][n])) for n in names]
        out = []
        for n, (labels, scores) in zip(names, self.engine.classifier().predict(arrays)):
            r = model_result(tax, {"clases": labels, "puntajes": scores}, cfg.get("country", "COL"), float(cfg["threshold"]))
            out.append({"recorte": n, "prediccion": tax.taxon(r["etiqueta"]).nombre_comun, **r,
                        "top5": [{"nombre_comun": tax.taxon(c).nombre_comun, "puntaje": round(float(s), 4)}
                                 for c, s in zip(labels, scores)]})
        with st.lock:
            p = self.get(folder, proposal_id)
            p["clasificacion_preliminar"] = {"modelo": f"SpeciesNet {tax.version}", "fecha": now(), "recortes": out}
            st.save_proposal(p)
        return p["clasificacion_preliminar"]

    # ------------------------------------------------------------------ validacion
    def get(self, folder: Path, pid: str) -> dict:
        p = AgentStore(folder).proposals().get(pid)
        if not p:
            raise AgentError(f"No existe la propuesta {pid}.")
        return p

    def approve(self, folder: Path, ids: list[str], person: str, channel: str) -> list[dict]:
        """Solo desde la interfaz o una confirmacion que responde la persona: no es una herramienta del agente."""
        person = (person or "").strip()
        if not person or person.startswith(AI_PREFIX.strip()):
            raise AgentError("Escriba el nombre de la persona que valida.")
        st, out = AgentStore(folder), []
        with st.lock:
            for pid in ids:
                p = self.get(folder, pid)
                if p["estado"] != "pendiente":
                    raise AgentError(f"{pid} esta «{p['estado']}»: solo se aprueban propuestas pendientes.")
                out.append(p)
            for p in out:
                p["estado"] = "aprobada"
                p["validacion"] = {"responsable": person, "medio": channel, "fecha": now(), "humana": True}
            st.save_proposal(*out)
            for p in out:
                st.log("aprobada", person, propuesta=p["id"], medio=channel)
        return out

    def choose(self, folder: Path, ids: list[str], label: str, person: str) -> None:
        """La persona sabe cual es: la propuesta pasa a decir esa especie, y se conserva lo que habia dicho la IA."""
        person = (person or "").strip()
        if not person or person.startswith(AI_PREFIX.strip()):
            raise AgentError("Escriba el nombre de la persona que valida.")
        tax = self.engine.taxonomy()
        taxon = tax.taxon(label or "")
        if taxon is None or taxon.uuid not in tax.by_uuid or taxon.nivel == "ninguno":
            raise AgentError("Elija una especie de la lista.")
        st = AgentStore(folder)
        with st.lock:
            found = [self.get(folder, i) for i in ids]
            for p in found:
                if p["estado"] != "pendiente":
                    raise AgentError(f"{p['id']} esta «{p['estado']}»: ya no se puede cambiar.")
                if not (p["tipo"] in ("especie", "especie_lote") or (p["tipo"] == "aceptar_especies" and len(p["datos"]["especies"]) == 1)):
                    raise AgentError("En esta decisión no se puede elegir una sola especie.")
            for p in found:
                d = p["datos"]
                if d.get("etiqueta") == taxon.label:
                    continue
                p.setdefault("propuesta_ia", {"tipo": p["tipo"], **{k: d.get(k) for k in ("etiqueta", "nivel", "nombre_cientifico")},
                                              "nombre_comun": d.get("nombre_comun") or next(iter(d.get("especies") or {}), "")})
                p["tipo"] = "especie" if p["tipo"] == "especie" else "especie_lote"
                p["titulo"] = KINDS[p["tipo"]]
                d.update(etiqueta=taxon.label, nivel=taxon.nivel, nombre_comun=taxon.nombre_comun, nombre_cientifico=taxon.nombre_cientifico)
                st.save_proposal(p)
                st.log("especie_elegida", person, propuesta=p["id"], especie=taxon.nombre_cientifico, propuso_la_ia=p["propuesta_ia"]["nombre_comun"])

    def settle(self, folder: Path, ids: list[str]) -> list[str]:
        """La persona ya nombro esos recortes: lo que la IA proponia sobre los mismos deja de esperar una decision."""
        crops = lambda p: set(p["datos"].get("recortes") or [p["datos"].get("recorte")])                     # noqa: E731
        done = set().union(*(crops(self.get(folder, i)) for i in ids)) if ids else set()
        old = [p["id"] for p in AgentStore(folder).proposals().values() if p["estado"] == "pendiente" and p["id"] not in ids
               and p["tipo"] in ("especie", "especie_lote", "aceptar_especies", "especie_nueva") and crops(p) <= done]
        return self.reject(folder, old, "crAIX", "La persona ya identificó esos recortes.", human=False) if old else []

    def follow(self, folder: Path, crops=(), back: bool = False, files: bool = False, why: str = "La persona ya lo decidió en la pantalla de crAIX.") -> list[str]:
        """
        La persona decidio en las pantallas de crAIX y no en la sugerencia: lo que la IA proponia sobre lo mismo se retira solo. No es
        un rechazo: no vuelve en «Revisar los rechazados». De un lote sale solo lo decidido.
        crops: recortes que la persona nombro, quito o saco; con `back` deshizo, y lo propuesto vuelve si todo quedo como estaba.
        files: cambio algo de un archivo (aprobar, mover, contar, individuos): vale lo que siga partiendo del mismo estado.
        """
        crops, st, touched, gone, again = set(crops), AgentStore(folder), [], [], []
        with st.lock:
            rows = [p for p in st.proposals().values() if p["tipo"] != "accion" and (p["estado"] == "pendiente" or (p.get("cierre") or {}).get("sigue_a"))]
            if not rows:
                return []
            log, recs = self._indexes(folder) if files else ({}, {})
            listed = {i["id"]: i for i in self.species.list_items(folder)["items"]} if back and crops else {}

            def intact(item: str, state) -> bool:
                try:
                    return self._same(self._file_state(folder, self.ev.path(folder, item), log, recs), state)
                except ReviewError:                          # se movio o ya no esta
                    return False

            def unnamed(c: str, state) -> bool:
                i = listed.get(c)
                return bool(i) and self._same([(i["prediction"] or {}).get("etiqueta"), (i["final"] or {}).get("etiqueta") if i["status"] != "pendiente" else None], state)

            for p in rows:
                d, was = p["datos"], (p.get("cierre") or {}).get("sigue_a") if p["estado"] == "retirada" else ""
                key = "archivos" if p["tipo"] == "aprobar_deteccion" else "recortes" if p["tipo"] in GROUPED and isinstance(d.get("recortes"), list) else ""
                if key:
                    every, now_in = (p.get("antes") or {}).get("todos") or d[key], set() if was else set(d[key])
                    if key == "archivos":
                        keep = [x for x in every if intact(x, p["huella"][x])] if files else d[key]
                    elif back:
                        keep = [x for x in every if x in now_in or (x in crops and unnamed(x, p["huella"][x]))]
                    else:
                        keep = [x for x in every if x in now_in and x not in crops]
                    if not every or (files if key == "archivos" else bool(crops & set(every))) is False or set(keep) == now_in:
                        continue
                    if keep:
                        self._keep(p, key, every, keep)
                    alive, by = bool(keep), key
                elif d.get("recorte") in crops and p["tipo"] in ("especie", "no_es_animal"):
                    by = "recortes"
                    alive = back and (not was or was == by) and (unnamed(d["recorte"], p["huella"]) if p["tipo"] == "especie" else d["recorte"] in listed)
                elif files and p["tipo"] != "especie":
                    by, alive = "archivos", intact(p["archivo"], p["huella"])
                else:
                    continue
                if was and was != by:
                    continue
                if alive and was:
                    p["estado"] = "pendiente"
                    del p["cierre"]
                    again.append(p)
                elif not alive and not was:
                    p["estado"], p["cierre"] = "retirada", {"quien": "crAIX", "fecha": now(), "motivo": why, "sigue_a": by}
                    gone.append(p)
                elif not key or not alive:
                    continue
                touched.append(p)
            if touched:
                st.save_proposal(*touched)
            for p in gone:
                st.log("retirada", "crAIX", propuesta=p["id"], motivo=why)
            for p in again:
                st.log("vuelve", "crAIX", propuesta=p["id"])
        return [p["id"] for p in touched]

    def _keep(self, p: dict, key: str, every: list[str], keep: list[str]) -> None:
        """Deja el lote con esos elementos. `antes` guarda el lote completo y su imagen, que mostraba tambien lo ya decidido."""
        d, full = p["datos"], len(keep) == len(every)
        was = p.pop("antes", None) or {"todos": every, "evidencia": p["evidencia"]}
        d[key], p["evidencia"] = keep, was["evidencia"] if full else {}
        if not full:
            p["antes"] = was
        if key == "recortes" and isinstance((p["prediccion_original"] or {}).get("especies"), dict):
            tax, tally = self.engine.taxonomy(), {}
            for c in keep:
                t = tax.taxon(p["huella"][c][0]) if p["huella"][c][0] else None
                tally[t.nombre_comun if t else "sin identificar"] = tally.get(t.nombre_comun if t else "sin identificar", 0) + 1
            p["prediccion_original"]["especies"] = tally
            if "especies" in d:
                d["especies"] = tally

    def add_species(self, folder: Path, common: str, scientific: str, near: str, person: str):
        """La persona agrega una especie desde la tarjeta: el grupo sale de su genero, si se conoce, o del que propuso la IA."""
        import re
        from ..species.taxonomy import CustomSpeciesError, add_custom_species
        words = scientific.split()
        if len(words) != 2 or not all(re.fullmatch(r"[A-Za-z-]{2,}", w) for w in words):
            raise AgentError("Escriba el nombre científico completo: género y especie (p. ej. Amazilia tzacatl).")
        tax, (genus, name) = self.engine.taxonomy(), (w.lower() for w in words)
        base = next((t for t, _, _ in tax._index if t.genero == genus and t.familia), None) or tax.taxon(near or "")
        if base is None or not base.familia:
            raise AgentError(f"crAIX no conoce el género {words[0]}. Agréguela con su familia en «Diccionario de especies», en Identificar especies.")
        try:
            return add_custom_species(tax, {"clase": base.clase, "orden": base.orden, "familia": base.familia, "genero": genus, "especie": name,
                                            "nombre_comun": common}, person, f"Agregada al decidir una propuesta en «{folder.name}»")
        except CustomSpeciesError as exc:
            raise AgentError(str(exc))

    def suggested(self, folder: Path, near: str, query: str = "") -> list[dict]:
        """Especies que la IA propuso agregar y aun no estan en el diccionario."""
        t, words, out = self.engine.taxonomy().taxon(near or ""), query.lower().split(), []
        for p in AgentStore(folder).proposals().values():
            d = p["datos"]
            if p["estado"] == "pendiente" and p["tipo"] == "especie_nueva" and d.get("genero") and d.get("especie") and (
                    all(w in f"{d['nombre_comun']} {d['nombre_cientifico']}".lower() for w in words) if words else t and t.familia == d["familia"]):
                out.append({"nueva": True, "nombre_comun": d["nombre_comun"], "nombre_cientifico": d["nombre_cientifico"], "nivel": "especie", "en_pais": True})
        return out

    @staticmethod
    def _origin(p: dict) -> str:
        """Un recorte que nombro la persona es identificacion suya; en grupo no se sabe si los miro uno por uno."""
        return "manual" if p.get("propuesta_ia") and len(p["datos"].get("recortes") or [1]) == 1 else "propuesta_agente"

    def reject(self, folder: Path, ids: list[str], who: str, reason: str, human: bool) -> list[str]:
        st = AgentStore(folder)
        with st.lock:
            found = [self.get(folder, i) for i in ids]
            if any(p["estado"] not in LIVE for p in found):
                raise AgentError("Solo se rechazan propuestas pendientes o aprobadas sin aplicar.")
            if not human and any((p["validacion"] or {}).get("humana") for p in found):
                raise AgentError("Una persona ya aprobo esa propuesta: INGA no puede retirarla.")
            for p in found:
                p["estado"] = "rechazada" if human else "retirada"
                p["cierre"] = {"quien": who, "fecha": now(), "motivo": (reason or "").strip()}
            st.save_proposal(*found)
            for p in found:
                st.log(p["estado"], who, propuesta=p["id"], motivo=(reason or "").strip())
        return ids

    def agree(self, folder: Path, pid: str) -> bool:
        """La IA miro y ve lo mismo que crAIX: no hay nada que decidir. Se aplica a nombre de «IA · modelo», nunca de una persona,
        y se puede deshacer como cualquier otra decision."""
        if not self.policy.cfg.get("aceptar_coincidencias", True):
            return False
        st = AgentStore(folder)
        with st.lock:
            p = self.get(folder, pid)
            if p["estado"] != "pendiente" or p["tipo"] not in AGREED:
                return False
            if p["tipo"] == "aprobar_deteccion" and any(self.review.category_dirs.get(Path(i).parent.name, ("", ""))[1] == WITHOUT for i in p["datos"]["archivos"]):
                return False                                 # un archivo sin animales solo lo cierra una persona
            p |= {"estado": "aprobada", "critica": False, "motivos_criticos": [], "validacion": {
                "responsable": "crAIX y la IA coinciden", "medio": "coincidencia", "fecha": now(), "humana": False}}
            st.save_proposal(p)
            st.log("coincidencia", AI_PREFIX + p["agente"]["modelo"], propuesta=pid)
            self.apply(folder, pid, "crAIX")
        return True

    def alone(self, folder: Path, crop: dict) -> bool:
        """Aunque coincidan, lo confirma una persona: especie amenazada o que no se espera en el pais."""
        t = self.engine.taxonomy().taxon(crop["prediction"]["etiqueta"])
        return any("amenazada (" in r for r in conservation_reasons(t)) or bool(self.engine.taxonomy().geofenced(t.label, crop["country"]))

    # ------------------------------------------------------------------ aplicar
    def _reviewer(self, p: dict) -> str:
        v = p["validacion"]
        return v["responsable"] if v.get("humana") else AI_PREFIX + p["agente"]["modelo"]

    def _set_conteo(self, folder: Path, path: Path, value: dict | None) -> None:
        def fn(records):
            i = detections_json.find(records, path)
            if i is not None and value is not None:
                records[i]["conteo"] = copy.deepcopy(value)
        detections_json.update(folder / self.review.settings.output["detections_json"], fn)

    def _mark_origin(self, folder: Path, path: Path, animal_ids: list[int] | None, p: dict) -> None:
        """Deja en el individuo que lo propuso un agente, ademas de quien lo valido."""
        tag = {"propuesta": p["id"], "agente": p["agente"], "validado_por_persona": bool(p["validacion"].get("humana"))}

        def fn(records):
            i = detections_json.find(records, path)
            for a in ReviewService.animals_of(records[i]) if i is not None else []:
                if animal_ids is None or a.get("animal_id") in animal_ids:
                    a["propuesto_por"] = tag
        detections_json.update(folder / self.review.settings.output["detections_json"], fn)

    def _crops_payload(self, folder: Path, p: dict) -> list[dict]:
        st = AgentStore(folder)
        return [{"bbox": b, "crop_jpeg": base64.b64encode(st.evidence(p["evidencia"][f"recorte_{i}"]).read_bytes()).decode()}
                for i, b in enumerate(p["recuadros"], 1)]

    def _allowed(self, p: dict) -> None:
        if p["estado"] != "aprobada":
            raise AgentError(f"{p['id']} esta «{p['estado']}»: solo se aplican propuestas aprobadas por una persona.")
        agreed = p["tipo"] in AGREED and (p["validacion"] or {}).get("medio") == "coincidencia"
        if not agreed and not (p["validacion"] or {}).get("humana") and not self.policy.auto_approves(p["tipo"], p["critica"]):
            raise AgentError(f"{p['id']} se aprobo por una politica que ya no esta vigente: necesita una persona.")

    @staticmethod
    def _note(p: dict, reviewer: str) -> str:
        who = AI_PREFIX + p["agente"]["modelo"]
        if was := p.get("propuesta_ia"):
            return f"[{p['id']}] especie elegida por {reviewer}; {who} habia propuesto {was['nombre_comun']}"[:600]
        return f"[{p['id']}] propuesto por {who}: {p['justificacion']}"[:600]

    def apply_bulk(self, folder: Path, ids: list[str], actor: str) -> tuple[list[dict], list[dict]]:
        """Varias decisiones de especie (BULK) juntas: lo mismo que `apply` una por una, leyendo y guardando la campaña una sola vez."""
        st, failed, ready = AgentStore(folder), [], []
        with st.lock:
            every = st.proposals()
            for pid in dict.fromkeys(ids):
                try:
                    self._allowed(every[pid])
                    ready.append(every[pid])
                except AgentError as exc:
                    failed.append({"id": pid, "error": str(exc)})
            if not ready:
                return [], failed
            listed = {i["id"]: i for i in self.species.list_items(folder)["items"]}
            made = _twice(lambda: self.species.decide_batches(folder, [{
                "ids": self._unchanged(folder, p, listed), "reviewer": self._reviewer(p), "origin": self._origin(p), "comment": self._note(p, self._reviewer(p)),
                "label": p["datos"]["etiqueta"] if p["tipo"] == "especie_lote" else None} for p in ready]))
            for p, done in zip(ready, made):
                left = len(p["datos"]["recortes"]) - len(done)
                p["resultado"] = {"asignados": done, "etiqueta": p["datos"]["etiqueta"], "omitidos_por_cambios": left} if p["tipo"] == "especie_lote" \
                    else {"aceptados": done, "omitidos_por_cambios": left}
                p["estado"], p["aplicada"] = "aplicada", {"fecha": now(), "quien": actor}
            _twice(lambda: st.save_proposal(*ready))
            for p in ready:
                st.log("aplicada", actor, propuesta=p["id"], revisor_registrado=self._reviewer(p), resultado=p["resultado"])
        logger.info(f"Agente: {len(ready)} propuestas de especie aplicadas juntas.")
        return [{"id": p["id"], "resultado": p["resultado"]} for p in ready], failed

    def apply(self, folder: Path, pid: str, actor: str) -> dict:
        st = AgentStore(folder)
        with st.lock:
            p = self.get(folder, pid)
            self._allowed(p)
            before = None
            if p["tipo"] not in GROUPED:
                try:
                    before = self._state_of(folder, p)
                except ReviewError as exc:
                    self._stale(st, p, str(exc))
                if not self._same(before, p["huella"]):
                    self._stale(st, p, "el registro cambio despues de la propuesta")
            reviewer = self._reviewer(p)
            note = self._note(p, reviewer)
            p["resultado"] = getattr(self, "_do_" + p["tipo"])(folder, p, reviewer, note)
            p["estado"] = "aplicada"
            p["aplicada"] = {"fecha": now(), "quien": actor}
            st.save_proposal(p)
            st.log("aplicada", actor, propuesta=pid, revisor_registrado=reviewer, resultado=p["resultado"])
            if before is not None and p["tipo"] != "especie":
                self._refresh_siblings(folder, st, p, before)
        logger.info(f"Agente: {pid} aplicada ({p['tipo']}, revisor {reviewer}).")
        return p

    def _stale(self, st: AgentStore, p: dict, why: str):
        p["estado"] = "obsoleta"
        p["cierre"] = {"quien": "crAIX", "fecha": now(), "motivo": why}
        st.save_proposal(p)
        st.log("obsoleta", "crAIX", propuesta=p["id"], motivo=why)
        raise AgentError(f"{p['id']} quedo obsoleta: {why}. Revise el archivo y proponga de nuevo si hace falta.")

    def _refresh_siblings(self, folder: Path, st: AgentStore, p: dict, before) -> None:
        """Las demas propuestas del mismo archivo que partian del mismo estado siguen siendo validas."""
        item = p["resultado"].get("archivo", p["archivo"])
        path = self.ev.path(folder, item)
        after = self._file_state(folder, path)
        gone = p["datos"].get("recorte")
        for o in st.proposals().values():
            if o["id"] == p["id"] or o["estado"] not in LIVE or o["tipo"] in ("especie", *GROUPED):
                continue
            if o["archivo"] != p["archivo"] or not self._same(o["huella"], before) or (gone and o["datos"].get("recorte") == gone):
                continue
            if p["tipo"] == "falso_positivo":
                continue                         # el archivo dejo de tener animales: las otras ya no aplican
            o["archivo"], o["huella"] = item, after
            st.save_proposal(o)

    def _rows(self, folder: Path, pid: str) -> list[tuple[int, dict]]:
        return [(i, r) for i, r in self.review._log(folder).active_rows() if f"[{pid}]" in (r.get("comentario") or "")]

    def _do_individuo_faltante(self, folder, p, reviewer, note):
        path = self.ev.path(folder, p["archivo"])
        crops, count = self._crops_payload(folder, p), p["datos"]["conteo_propuesto"]
        if self.review.category_dirs[path.parent.name][1] == WITHOUT:
            res = self.review.decide(folder, p["archivo"], "mover", reviewer, note, p["segundo"], count=count, crops=crops)
            self._mark_origin(folder, folder / res["id"], None, p)
            return {"archivo": res["id"], "movido": True}
        rec = self.ev.record(folder, path)
        res = self.review.add_animals(folder, p["archivo"], reviewer, crops, p["segundo"], count,
                                      trace=self.species.trace_added(folder, reviewer, note))
        self._mark_origin(folder, path, res["added"], p)
        return {"archivo": p["archivo"], "agregados": res["added"], "conteo": res["count"],
                "conteo_antes": rec.get("conteo")}

    def _crop_id(self, folder: Path, path: Path, animal: int) -> str:
        a = next(x for x in ReviewService.animals_of(self.ev.record(folder, path)) if x.get("animal_id", 1) == animal)
        return self.review._rel(folder, Path(a["roi_filepath"]))

    def _do_recorte(self, folder, p, reviewer, note):
        path = self.ev.path(folder, p["archivo"])
        conteo = copy.deepcopy((self.ev.record(folder, path) or {}).get("conteo") or {})
        res = self.review.add_animals(folder, p["archivo"], reviewer, self._crops_payload(folder, p), p["segundo"],
                                      trace=self.species.trace_added(folder, reviewer, note))
        new = res["added"][0]
        try:
            self.species.remove_animal(folder, p["datos"]["recorte"], reviewer, note)
        except Exception:                        # nunca queda a medias: se retira el recorte recien agregado
            self.species.remove_animal(folder, self._crop_id(folder, path, new), reviewer, f"{note} (revertido)")
            self._set_conteo(folder, path, conteo)
            raise
        self._set_conteo(folder, path, conteo)   # cambiar un recorte no cambia cuantos animales hay
        self._mark_origin(folder, path, [new], p)
        return {"archivo": p["archivo"], "agregados": [new], "quitado": p["datos"]["animal"], "conteo_antes": conteo}

    def _do_duplicado(self, folder, p, reviewer, note):
        path = self.ev.path(folder, p["archivo"])
        conteo = copy.deepcopy((self.ev.record(folder, path) or {}).get("conteo") or {})
        res = self.species.remove_animal(folder, p["datos"]["recorte"], reviewer, note)
        return {"archivo": p["archivo"], "quitado": res["removed"], "quedan": res["left"], "conteo_antes": conteo}

    def _do_no_es_animal(self, folder, p, reviewer, note):
        left = ReviewService.animals_of(self.ev.record(folder, self.ev.path(folder, p["archivo"])))
        return (self._do_duplicado if len(left) > 1 else self._do_falso_positivo)(folder, p, reviewer, note)      # era el ultimo: archivo vacio

    def _do_conteo(self, folder, p, reviewer, note):
        rec = self.ev.record(folder, self.ev.path(folder, p["archivo"]))
        self.review.decide(folder, p["archivo"], "aprobar", reviewer, note, count=p["datos"]["conteo_propuesto"])
        return {"archivo": p["archivo"], "conteo": p["datos"]["conteo_propuesto"],
                "conteo_antes": (rec or {}).get("conteo")}

    def _do_falso_positivo(self, folder, p, reviewer, note):
        return {"archivo": self.review.decide(folder, p["archivo"], "mover", reviewer, note)["id"], "movido": True}

    def _do_aprobar_deteccion(self, folder, p, reviewer, note):
        log, recs = self._indexes(folder)
        ok = []
        for i in p["datos"]["archivos"]:
            try:
                if self._same(self._file_state(folder, self.ev.path(folder, i), log, recs), p["huella"][i]):
                    ok.append(i)
            except ReviewError:
                pass
        res = self.review.approve_many(folder, ok, reviewer, note)
        return {"aprobados": res["approved"], "omitidos_por_cambios": len(p["datos"]["archivos"]) - res["approved"]}

    def _do_especie(self, folder, p, reviewer, note):
        prev = copy.deepcopy((self.find_crop(folder, p["datos"]["recorte"])[2].get("identificacion") or {}).get("revision"))
        self.species.decide(folder, p["datos"]["recorte"], "corregir", reviewer, p["datos"]["etiqueta"],
                            self._origin(p), note)
        return {"recorte": p["datos"]["recorte"], "revision_antes": prev}

    def _unchanged(self, folder, p, current: dict | None = None) -> list[str]:
        current = {i["id"]: i for i in self.species.list_items(folder)["items"]} if current is None else current
        return [c for c in p["datos"]["recortes"] if (it := current.get(c)) and it["status"] == "pendiente"
                and self._same([(it["prediction"] or {}).get("etiqueta"), None], p["huella"][c])]

    def _do_aceptar_especies(self, folder, p, reviewer, note):
        done = self.species.decide_many(folder, self._unchanged(folder, p), reviewer, origin="propuesta_agente", comment=note)
        return {"aceptados": done, "omitidos_por_cambios": len(p["datos"]["recortes"]) - len(done)}

    def _assign(self, folder, p, label, reviewer, note) -> dict:
        done = self.species.decide_many(folder, self._unchanged(folder, p), reviewer, label, self._origin(p), note)
        return {"asignados": done, "etiqueta": label, "omitidos_por_cambios": len(p["datos"]["recortes"]) - len(done)}

    def _do_especie_lote(self, folder, p, reviewer, note):
        return self._assign(folder, p, p["datos"]["etiqueta"], reviewer, note)

    def _do_especie_nueva(self, folder, p, reviewer, note):
        from ..species.taxonomy import CustomSpeciesError, add_custom_species
        try:
            t = add_custom_species(self.engine.taxonomy(), p["datos"], reviewer, note)
        except CustomSpeciesError as exc:
            raise AgentError(str(exc))
        return {"uuid": t.uuid, **self._assign(folder, p, t.label, reviewer, note)}

    def _do_accion(self, folder, p, reviewer, note):
        return self.actions.execute(folder, p["datos"]["accion"], p["datos"]["datos"], reviewer)

    # ------------------------------------------------------------------ deshacer
    def undo(self, folder: Path, pid: str, who: str) -> dict:
        st = AgentStore(folder)
        with st.lock:
            p = self.get(folder, pid)
            if p["estado"] != "aplicada":
                raise AgentError(f"{pid} no esta aplicada.")
            r, kind, reviewer = p["resultado"], p["tipo"], self._reviewer(p)
            why = f"deshace {pid}"
            if kind == "accion":
                self.actions.undo(folder, r, who, why)
            elif kind == "especie":
                self._undo_species(folder, r["recorte"], p["datos"]["etiqueta"], r["revision_antes"], reviewer, why)
            elif kind == "aceptar_especies":
                self._reopen(folder, {c: p["huella"][c][0] for c in r["aceptados"]}, reviewer, why)
            elif kind in ("especie_lote", "especie_nueva"):
                if kind == "especie_nueva" and self.species.usage(folder, r["uuid"]) > len(r["asignados"]):
                    raise AgentError("Esa especie ya se uso en otros recortes: cambielos primero para poder retirarla.")
                self._reopen(folder, dict.fromkeys(r["asignados"], r["etiqueta"]), reviewer, why)
                if kind == "especie_nueva":
                    from ..species.taxonomy import CustomSpeciesError, delete_custom_species
                    try:
                        delete_custom_species(self.engine.taxonomy(), r["uuid"])
                    except CustomSpeciesError as exc:
                        raise AgentError(str(exc))
            elif kind in ("aprobar_deteccion", "conteo") or r.get("movido"):
                rows = self._rows(folder, pid)        # vacio: ya se deshizo con Ctrl+Z en la interfaz
                if rows:
                    self.review.undo(folder, reviewer, rows=rows)
                    if kind == "conteo":
                        self._set_conteo(folder, self.ev.path(folder, r["archivo"]), r["conteo_antes"])
            else:
                path = self.ev.path(folder, r["archivo"])
                rec = self.ev.record(folder, path) or {}
                have = {a.get("animal_id", 1) for a in ReviewService.animals_of(rec)}
                if "quitado" in r and r["quitado"] not in have:
                    self.species.restore_animal(folder, r["archivo"], r["quitado"], reviewer)
                for aid in r.get("agregados", []):
                    if aid in have:
                        self.species.remove_animal(folder, self._crop_id(folder, path, aid), reviewer, why)
                self._set_conteo(folder, path, r["conteo_antes"])
            p["estado"] = "deshecha"
            p["cierre"] = {"quien": who, "fecha": now(), "motivo": "deshecha"}
            st.save_proposal(p)
            st.log("deshecha", who, propuesta=pid)
        return p

    @staticmethod
    def _still_ours(name: str, current: dict, applied: str, why: str) -> None:
        if current.get("etiqueta") != applied or current.get("origen") not in ("propuesta_agente", "manual") or \
                (current["origen"] == "manual" and why.removeprefix("deshace ") not in current.get("comentario", "")):
            raise AgentError(f"{name} tiene una verificacion posterior; no se pisa.")

    def _reopen(self, folder: Path, applied: dict[str, str], reviewer: str, why: str) -> None:
        self.species.reopen_many(folder, list(applied), reviewer, why, lambda c, rev: self._still_ours(Path(c).name, rev, applied[c], why))

    def _undo_species(self, folder: Path, crop: str, applied: str, prev: dict | None, reviewer: str, why: str) -> None:
        path, _, a = self.find_crop(folder, crop)
        current = (a.get("identificacion") or {}).get("revision")
        if not current:
            return
        self._still_ours(path.name, current, applied, why)
        self.species.decide(folder, crop, "reabrir", reviewer, comment=why)
        if prev:                                 # vuelve la verificacion anterior, con su autor y su fecha
            def fn(records):
                for rec in records:
                    x = self._animal(rec, path)
                    if x:
                        x.setdefault("identificacion", {})["revision"] = prev
                        if rec.get("animales") and rec["animales"][0] is x and rec.get("roi_detection"):
                            rec["roi_detection"]["identificacion"] = x["identificacion"]
            detections_json.update(folder / self.review.settings.output["detections_json"], fn)
